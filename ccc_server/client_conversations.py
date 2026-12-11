"""Client conversations: one row per burst of client messages on one topic.

Reads client chat sources through small adapters, groups each chat's client
messages into conversations (a new one starts after a quiet gap, default 90
minutes, and optionally when the source says a new topic began), then joins
the WatchTower tickets each conversation produced.

Everything here is read-only. Sources are configured locally, never in the
repository, in ``<state dir>/client-conversations.json``::

    {"gap_minutes": 90, "topic_split": true,
     "sources": [
       {"type": "eve", "sessions_dir": "~/.claude/command-center/eve-sessions",
        "requests": "/path/to/requests.jsonl", "team_senders": ["Name"]},
       {"type": "intake", "db": "/path/to/intake.sqlite3",
        "labels": {"client-id": "Display name"}},
       {"type": "history", "snapshot": "/path/to/message-history.json",
        "system": "email"}
     ],
     "contacts": {"db": "/path/to/contacts.sqlite3", "cli": "/path/to/contacts",
                  "billing": "/path/to/billing-snapshot.json"},
     "watchtower_db": "~/.local/share/watchtower/queues.db"}

Adapters:
- ``eve``: CCC's eve session exports (one JSONL per chat, first line
  ``eve_session_meta``) plus the pilot's request log, which maps
  ``<eve run id>:turn_N:...`` idempotency keys to ticket refs.
- ``intake``: the client-intake SQLite store (``conversation_events``,
  ``route_decisions``, ``cases``, ``llm_usage_receipts``).
- ``history``: an atomically replaced JSON snapshot with a ``chats`` list.
  Each chat has a display name (``client``), route address (``chat``), and
  ``messages`` with ``timestamp`` (Unix seconds or ISO 8601), ``direction``
  (``inbound`` or ``outbound``) and ``text``. The producer reads providers
  independently of dashboard requests. An optional ``system`` labels the
  source's rows (for example ``email`` or ``imessage``); default ``history``.

Contacts (optional ``contacts`` block): a contact-directory SQLite store with
``contacts`` (id, name, kind, role, org_id, client, bym_org_id, stage,
next_step, check_date) and ``contact_channels`` (contact_id, channel, address,
status), plus ``contact_routes`` (client, address) when present. Each row's
chat address is normalised (E.164 phone, lower-case email, provider prefixes
removed) and matched to a contact; a matched row shows the contact's name and
the payload's ``contacts`` list carries each contact's stage, next step, check
date and, from the ``billing`` snapshot (``{"orgs": {<bym_org_id>: {...}}}``,
written by a separate job), its live billing. Contacts with a stage appear
even with no conversation. Status edits go through the directory's own CLI
(``<cli> set <id> --stage --next-step --check-date --source ...``) so its
validation and change history apply; this module never writes the store.

Cost rules (CLAUDE.md performance gates): every source file is parsed only
when its ``(mtime, size)`` changes, and parsed results persist to disk so a
dashboard restart does not re-read unchanged sources. WatchTower tickets are
read in one batched query per change of its store. The finished payload is
cached against all of those signatures, so a poll with nothing new does no
parsing and no queries.
"""
from __future__ import annotations

from bisect import bisect_left
import hashlib
import json
import math
import os
import re
import sqlite3
import threading
import time
from pathlib import Path

CONFIG_NAME = "client-conversations.json"
CACHE_NAME = "client-conversations-cache.json"
DEFAULT_GAP_MINUTES = 90
CACHE_VERSION = 6  # bump whenever a parser's output shape changes
STAGES = ("prospect", "trial", "unpaid", "paying", "churned", "other")
EDIT_SOURCE = "ccc client-inbox"
UNANSWERED_AFTER_S = 24 * 3600

_LOCK = threading.RLock()
_PARSED = {}          # source key -> {"sig": [...], "data": {...}}
_PARSED_LOADED = False
_WT = {"sig": None, "refs": frozenset(), "tickets": {}}
_PAYLOAD = {"key": None, "value": None}
# Work counters for the performance budget test.
COUNTERS = {"parse": 0, "wt_query": 0, "build": 0}

_REF_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*-\d+)")
# Close summaries are prose; only their opening words are a reliable verdict.
_FAIL_RE = re.compile(r"^\W*(abandon\w*|won'?t (?:do|fix)|wontfix|cancel+ed|could ?n[o']t|"
                      r"unable to|failed|not possible|not done|blocked)\b", re.I)
_DUP_RE = re.compile(r"^\W*(?:(?:burst|exact|retry|retried)[ -])?duplicate\b", re.I)


def _state_dir():
    try:
        from ccc_server import core
        return Path(core.COMMAND_CENTER_STATE_DIR)
    except Exception:
        return Path.home() / ".claude" / "command-center"


def config_path():
    return _state_dir() / CONFIG_NAME


def _cache_path():
    return _state_dir() / "cache" / CACHE_NAME


def load_config():
    try:
        cfg = json.loads(config_path().read_text())
    except (OSError, ValueError):
        return {}
    return cfg if isinstance(cfg, dict) else {}


def configured():
    sources = load_config().get("sources")
    return isinstance(sources, list) and bool(sources)


def _settings(cfg):
    try:
        gap = float(cfg.get("gap_minutes", DEFAULT_GAP_MINUTES))
    except (TypeError, ValueError):
        gap = DEFAULT_GAP_MINUTES
    gap = min(max(gap, 5.0), 24 * 60.0)
    return {"gap_minutes": gap, "topic_split": cfg.get("topic_split", True) is not False}


def save_settings(data):
    """Persist the two user settings; everything else in the config is kept."""
    if not isinstance(data, dict):
        raise ValueError("settings must be an object")
    with _LOCK:
        cfg = load_config()
        if "gap_minutes" in data:
            gap = float(data["gap_minutes"])
            if not (5 <= gap <= 24 * 60):
                raise ValueError("gap_minutes must be between 5 and 1440")
            cfg["gap_minutes"] = gap
        if "topic_split" in data:
            cfg["topic_split"] = bool(data["topic_split"])
        path = config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, indent=2))
        os.replace(tmp, path)
        return _settings(cfg)


def _expand(p):
    return Path(os.path.expanduser(str(p))) if p else None


def _stat_sig(path):
    """(mtime_ns, size) of a file plus its SQLite WAL, or None when missing."""
    out = []
    for p in (path, Path(str(path) + "-wal")):
        try:
            st = p.stat()
            out.append([st.st_mtime_ns, st.st_size])
        except OSError:
            out.append(None)
    return out if out[0] is not None else None


def _iso_ts(s):
    if not s:
        return None
    try:
        from datetime import datetime
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _ref(s):
    m = _REF_RE.match(str(s or "").strip())
    return m.group(1) if m else None


def _short(text, n=90):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


# ---------------------------------------------------------------- persistence

def _load_parsed():
    global _PARSED_LOADED
    if _PARSED_LOADED:
        return
    _PARSED_LOADED = True
    try:
        raw = json.loads(_cache_path().read_text())
        if raw.get("version") == CACHE_VERSION and isinstance(raw.get("entries"), dict):
            _PARSED.update(raw["entries"])
    except (OSError, ValueError, AttributeError):
        pass


def _save_parsed(live_keys):
    for k in list(_PARSED):
        if k not in live_keys:
            _PARSED.pop(k, None)
    path = _cache_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"version": CACHE_VERSION, "entries": _PARSED}))
        os.replace(tmp, path)
    except OSError:
        pass


def _cached(key, path, parser, changed):
    """Return parser(path), re-parsing only when (mtime, size) moved."""
    sig = _stat_sig(path)
    if sig is None:
        _PARSED.pop(key, None)
        return None
    hit = _PARSED.get(key)
    if hit and hit.get("sig") == sig:
        return hit["data"]
    COUNTERS["parse"] += 1
    try:
        data = parser(path)
    except Exception as e:  # a half-written source must not break the page
        data = {"error": f"{type(e).__name__}: {e}"}
    _PARSED[key] = {"sig": sig, "data": data}
    changed.append(key)
    return data


# ---------------------------------------------------------------- eve adapter

def _parse_eve_session(path):
    meta, inbound, outbound = {}, [], []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            kind = d.get("type")
            if kind == "eve_session_meta":
                meta = d
                continue
            ts = _iso_ts(d.get("timestamp"))
            msg = d.get("message") or {}
            if ts is None or not isinstance(msg, dict):
                continue
            blocks = msg.get("content")
            if isinstance(blocks, str):
                blocks = [{"type": "text", "text": blocks}]
            texts = [b.get("text", "") for b in blocks or [] if isinstance(b, dict) and b.get("type") == "text"]
            if kind == "user":
                for t in texts:
                    t = t.strip()
                    # Bracketed lines are system or team notes, not the client.
                    if not t or t.startswith("["):
                        continue
                    m = re.match(r"^([^:\n\[]{1,60}):\s*(.*)$", t, re.S)
                    sender, body = (m.group(1).strip(), m.group(2)) if m else ("", t)
                    body = re.sub(r"^\(sent [^)]*\)\s*", "", body)
                    if body.startswith("[Reaction:"):
                        continue  # an emoji reaction, not a message
                    inbound.append([ts, sender, _short(body, 160)])
            elif kind == "assistant" and texts:
                outbound.append([ts, msg.get("model") or ""])
    name = str(meta.get("name") or "")
    client = name.split("·", 1)[1].strip() if "·" in name else (meta.get("tenant") or name)
    agent = name.split("·", 1)[0].strip() if "·" in name else ""
    return {"session_id": meta.get("session_id") or Path(path).stem,
            "run_id": meta.get("eve_session_id") or "",
            "tenant": meta.get("tenant") or "", "client": client, "agent": agent,
            "chat": str(meta.get("chat") or ""),
            "model": meta.get("model") or "", "inbound": inbound, "outbound": outbound}


def _parse_eve_requests(path):
    by_run = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            key = str(d.get("idempotencyKey") or "")
            run = key.split(":", 1)[0] if ":" in key else ""
            ts = _iso_ts(d.get("createdAt"))
            if not run or ts is None:
                continue
            by_run.setdefault(run, []).append(
                [ts, d.get("ticketRef") or "", _short(d.get("title"), 90), d.get("id") or ""])
    return by_run


def _eve_chats(src, idx, changed, live):
    sessions_dir = _expand(src.get("sessions_dir") or "~/.claude/command-center/eve-sessions")
    req_path = _expand(src.get("requests"))
    requests = {}
    if req_path:
        key = f"eve-req:{req_path}"
        live.add(key)
        requests = _cached(key, req_path, _parse_eve_requests, changed) or {}
        if "error" in requests:
            requests = {}
    team = {str(s).strip().lower() for s in src.get("team_senders") or []}
    chats = []
    try:
        files = sorted(p for p in sessions_dir.glob("*.jsonl") if p.is_file())
    except OSError:
        files = []
    for p in files:
        key = f"eve:{p}"
        live.add(key)
        data = _cached(key, p, _parse_eve_session, changed)
        if not data or "error" in data:
            continue
        inbound = [{"ts": ts, "text": text, "case": None, "new_topic": False}
                   for ts, sender, text in data["inbound"]
                   if not any(sender.lower().startswith(t) for t in team if t)]
        reqs = requests.get(data["run_id"], [])
        chats.append({
            "system": "eve", "source": idx, "client": data["client"],
            "chat": data["chat"],
            "chat_key": "eve:" + data["session_id"],
            "session_id": data["session_id"], "agent": data["agent"],
            "inbound": inbound,
            "outbound": [{"ts": ts, "model": m or data["model"]} for ts, m in data["outbound"]],
            "default_model": data["model"],
            "tickets_at": [{"ts": ts, "ref": ref, "title": title, "req": rid}
                           for ts, ref, title, rid in reqs],
            "receipts": [], "cases": {},
        })
    return chats


# ------------------------------------------------------------- intake adapter

def _parse_intake(path):
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2)
    try:
        con.row_factory = sqlite3.Row
        tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
        routes = {}
        if "route_decisions" in tables:
            for r in con.execute("select message_key, action, case_id, ref from route_decisions"):
                routes[r["message_key"]] = (r["action"] or "", r["case_id"] or "", r["ref"] or "")
        cases = {}
        if "cases" in tables:
            for r in con.execute("select case_id, primary_ref, status, subject, closed_at from cases"):
                cases[r["case_id"]] = [_ref(r["primary_ref"]) or "", r["status"] or "",
                                       _short(r["subject"], 90), r["closed_at"]]
        # One store serves one client deployment; its receipts carry the
        # deployment name rather than the event client id, so keep them all.
        receipts = []
        if "llm_usage_receipts" in tables:
            for r in con.execute("select model, recorded_at from llm_usage_receipts order by recorded_at"):
                receipts.append([r["recorded_at"], r["model"]])
        chats = {}
        rows = con.execute(
            "select client_id, case_id, direction, channel, chat_id, message_id, body_hash,"
            " body_excerpt, route_decision, created_at from conversation_events"
            " where channel = 'customer_group' order by created_at")
        echo = {}
        for r in rows:
            key = (r["client_id"], r["chat_id"])
            chat = chats.setdefault(key, {"client_id": r["client_id"], "inbound": [], "outbound": []})
            if r["direction"] == "outbound":
                chat["outbound"].append([r["created_at"]])
                echo.setdefault(key, set()).add(r["body_hash"])
                continue
            if r["body_hash"] in echo.get(key, ()):
                continue  # the bot's own message seen coming back in
            if str(r["body_excerpt"] or "").startswith("[Reaction:"):
                continue  # an emoji reaction, not a message
            action, case_id, ref = routes.get("id:" + (r["message_id"] or ""), ("", "", ""))
            inbound_case = r["case_id"] or case_id or ""
            chat["inbound"].append([r["created_at"], _short(r["body_excerpt"], 160),
                                    inbound_case, action, _ref(ref) or ""])
        out = []
        for (client_id, chat_id), chat in chats.items():
            if not chat["inbound"]:
                continue
            chat["chat_id"] = chat_id or ""
            chat["chat_hash"] = hashlib.sha1(f"{client_id}:{chat_id}".encode()).hexdigest()[:12]
            out.append(chat)
        return {"chats": out, "cases": cases, "receipts": receipts}
    finally:
        con.close()


def _intake_chats(src, idx, changed, live):
    path = _expand(src.get("db"))
    if not path:
        return []
    key = f"intake:{path}"
    live.add(key)
    data = _cached(key, path, _parse_intake, changed)
    if not data or "error" in data:
        return []
    labels = src.get("labels") or {}
    chats = []
    for chat in data["chats"]:
        cid = chat["client_id"]
        chats.append({
            "system": "intake", "source": idx, "chat": chat["chat_id"],
            "client": labels.get(cid) or src.get("label") or cid,
            "chat_key": "intake:" + chat["chat_hash"], "session_id": None, "agent": "",
            "inbound": [{"ts": ts, "text": text, "case": case or None,
                         "new_topic": action == "new_case", "ref": ref, "routed": bool(action)}
                        for ts, text, case, action, ref in chat["inbound"]],
            "outbound": [{"ts": o[0], "model": ""} for o in chat["outbound"]],
            "default_model": "",
            "tickets_at": [], "receipts": data["receipts"],
            "cases": data["cases"],
        })
    return chats


# ------------------------------------------------------------ history adapter

def _parse_history(path):
    chats = []
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    for thread in snapshot["chats"]:
        address = thread["chat"]
        if not isinstance(address, str) or not address:
            continue
        inbound, outbound = [], []
        for message in thread["messages"]:
            timestamp = message.get("timestamp")
            if type(timestamp) not in (int, float):
                timestamp = _iso_ts(timestamp)
            if timestamp is None or not math.isfinite(timestamp) or timestamp <= 0:
                continue
            direction = message.get("direction")
            if direction == "inbound":
                inbound.append({"ts": timestamp, "text": _short(message.get("text"), 160)})
            elif direction == "outbound":
                outbound.append({"ts": timestamp, "model": ""})
        if inbound:
            chat_hash = hashlib.sha256(address.encode()).hexdigest()[:24]
            chats.append({
                "system": "history", "client": thread["client"], "chat": address,
                "contact": thread.get("contact") if isinstance(thread.get("contact"), str) else None,
                "chat_key": "history:" + chat_hash, "session_id": None, "agent": "",
                "inbound": inbound, "outbound": outbound, "default_model": "",
                "tickets_at": [], "receipts": [], "cases": {},
            })
    return {"chats": chats}


def _history_chats(src, idx, changed, live):
    path = _expand(src.get("snapshot"))
    if not path:
        return []
    key = f"history:{path}"
    live.add(key)
    data = _cached(key, path, _parse_history, changed) or {}
    system = str(src.get("system") or "history")
    chats = data.get("chats", [])
    return chats if system == "history" else [dict(c, system=system) for c in chats]


ADAPTERS = {"eve": _eve_chats, "intake": _intake_chats, "history": _history_chats}


# ------------------------------------------------------------------ contacts

_PHONE_RE = re.compile(r"^\+?[\d\s().-]{7,20}$")


def norm_address(addr):
    """One comparable key for a chat or channel address.

    Phones become E.164 (10 digits are taken as +1), emails lower-case, and
    provider wrappers (``iMessage;-;<handle>``, ``<digits>@s.whatsapp.net``,
    ``<digits>@c.us``) are reduced to the handle. Group ids stay as given."""
    a = str(addr or "").strip()
    if not a:
        return ""
    if a.startswith(("iMessage;-;", "SMS;-;", "any;-;")):
        a = a.split(";", 2)[2]
    for suffix in ("@s.whatsapp.net", "@c.us"):
        if a.endswith(suffix):
            a = "+" + a[: -len(suffix)].split(":", 1)[0]
    if "@" in a and "." in a.rpartition("@")[2] and " " not in a:
        return a.lower()
    if _PHONE_RE.match(a):
        digits = re.sub(r"\D", "", a)
        if a.startswith("+"):
            return "+" + digits
        if len(digits) == 10:
            return "+1" + digits
        if len(digits) == 11 and digits.startswith("1"):
            return "+" + digits
        return "+" + digits if len(digits) > 7 else a
    return a


def _parse_contacts(path):
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2)
    try:
        con.row_factory = sqlite3.Row
        tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
        if "contacts" not in tables:
            return {"contacts": [], "channels": [], "routes": []}
        cols = {r[1] for r in con.execute("pragma table_info(contacts)")}
        want = ("id", "name", "kind", "role", "org_id", "client", "bym_org_id", "stage", "next_step",
                "check_date")
        select = ", ".join(c if c in cols else f"null as {c}" for c in want)
        contacts = [dict(r) for r in con.execute(f"select {select} from contacts order by id")]
        channels = []
        if "contact_channels" in tables:
            channels = [[r["contact_id"], r["channel"], r["address"], r["status"]] for r in con.execute(
                "select contact_id, channel, address, status from contact_channels order by contact_id, id")]
        routes = []
        if "contact_routes" in tables:
            routes = [[r["client"], r["address"]] for r in con.execute(
                "select client, address from contact_routes order by client")]
        return {"contacts": contacts, "channels": channels, "routes": routes}
    finally:
        con.close()


def _parse_json(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _contacts_data(cfg, changed, live):
    block = cfg.get("contacts") if isinstance(cfg.get("contacts"), dict) else {}
    path = _expand(block.get("db"))
    if not path:
        return None, None
    key = f"contacts:{path}"
    live.add(key)
    data = _cached(key, path, _parse_contacts, changed)
    if not data or "error" in data:
        return None, None
    billing = None
    bpath = _expand(block.get("billing"))
    if bpath:
        bkey = f"billing:{bpath}"
        live.add(bkey)
        billing = _cached(bkey, bpath, _parse_json, changed)
        if billing and "error" in billing and "orgs" not in billing:
            billing = None
    return data, billing


def _today(now):
    return time.strftime("%Y-%m-%d", time.localtime(now))


def _contact_index(data):
    """address key -> contact id, from the contact's channels then its send routes."""
    by_id = {c["id"]: c for c in data["contacts"]}
    index = {}
    for cid, _channel, address, _status in data["channels"]:
        k = norm_address(address)
        if k and cid in by_id:
            index.setdefault(k, cid)
    by_client = {c["client"]: c["id"] for c in data["contacts"] if c.get("client")}
    for client, address in data["routes"]:
        k = norm_address(address)
        if k and client in by_client:
            index.setdefault(k, by_client[client])
    return by_id, index


def _contact_entries(data, billing, rows, now):
    """Contacts to show: every contact with a stage (own or its organisation's),
    every contact a conversation matched and every contact linked to a
    send-route client, with status and billing."""
    by_id = {c["id"]: c for c in data["contacts"]}
    today = _today(now)
    orgs = (billing or {}).get("orgs") if isinstance((billing or {}).get("orgs"), dict) else {}
    seen = {}
    for r in rows:
        if r.get("contact"):
            s = seen.setdefault(r["contact"], {"conversations": 0, "open": 0, "last_client": 0, "systems": []})
            s["conversations"] += 1
            s["open"] += r["outcome"] == "open"
            s["last_client"] = max(s["last_client"], r["last_client"])
            if r["system"] not in s["systems"]:
                s["systems"].append(r["system"])
    channels = {}
    for cid, channel, address, status in data["channels"]:
        channels.setdefault(cid, []).append({"channel": channel, "address": address, "status": status})
    out = []
    for c in data["contacts"]:
        org = by_id.get(c.get("org_id") or "")
        holder = c if c.get("stage") else (org if org and org.get("stage") else None)
        if not holder and c["id"] not in seen and not c.get("client"):
            continue  # linked contacts stay so a view can map its own client ids
        stats = seen.get(c["id"], {"conversations": 0, "open": 0, "last_client": None, "systems": []})
        check = (holder or {}).get("check_date")
        org_id = c.get("bym_org_id") or (org or {}).get("bym_org_id")
        bill = orgs.get(org_id) if org_id else None
        out.append({
            "id": c["id"], "name": c["name"], "kind": c.get("kind"), "role": c.get("role"),
            "client": c.get("client"),
            "org": {"id": org["id"], "name": org["name"]} if org else None,
            "stage": (holder or {}).get("stage"), "next_step": (holder or {}).get("next_step"),
            "check_date": check, "status_contact": (holder or c)["id"],
            "due": bool(check) and check <= today, "overdue": bool(check) and check < today,
            "bym_org_id": org_id, "billing": bill if isinstance(bill, dict) else None,
            "channels": channels.get(c["id"], []),
            "conversations": stats["conversations"], "open": stats["open"],
            "last_client": stats["last_client"] or None, "systems": stats["systems"],
        })
    out.sort(key=lambda e: (e["stage"] is None, e["check_date"] is None, e["check_date"] or "", e["name"]))
    return out


def save_contact_status(data):
    """Write stage / next step / check date through the contacts CLI.

    The CLI validates, logs the change with its source and owns the store;
    this only checks shape and passes the values on."""
    if not isinstance(data, dict):
        raise ValueError("request must be an object")
    cid = str(data.get("id") or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,63}", cid):
        raise ValueError("unknown contact id")
    args = []
    for field, flag in (("stage", "--stage"), ("next_step", "--next-step"), ("check_date", "--check-date")):
        if field not in data:
            continue
        v = data[field]
        v = "" if v is None else str(v)
        v = re.sub(r"\s+", " ", v).strip()
        if field == "stage" and v and v.lower() not in STAGES:
            raise ValueError("stage must be one of: " + ", ".join(STAGES))
        if field == "check_date" and v and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
            raise ValueError("check date must be YYYY-MM-DD")
        if field == "next_step" and len(v) > 500:
            raise ValueError("next step is longer than 500 characters")
        args += [flag, v.lower() if field == "stage" else v]
    if not args:
        raise ValueError("nothing to change")
    block = load_config().get("contacts") or {}
    cli = _expand(block.get("cli")) if isinstance(block, dict) else None
    if not cli or not cli.exists():
        raise ValueError("contacts CLI is not configured")
    import subprocess
    env = dict(os.environ, CONTACTS_ACTOR="ccc-client-inbox")
    if block.get("db"):
        env["CONTACTS_DB"] = str(_expand(block["db"]))
    run = subprocess.run([str(cli), "set", cid, *args, "--source", EDIT_SOURCE],
                         capture_output=True, text=True, timeout=20, env=env)
    if run.returncode != 0:
        try:
            msg = json.loads(run.stderr.strip().splitlines()[-1]).get("error")
        except (ValueError, IndexError, AttributeError):
            msg = None
        raise ValueError(msg or "contacts CLI refused the change")
    with _LOCK:
        _PAYLOAD.update(key=None, value=None)
    try:
        return json.loads(run.stdout)
    except ValueError:
        return {"ok": True}


# ----------------------------------------------------------------- clustering

def cluster(inbound, gap_s, topic_split=True):
    """Split time-sorted client messages into conversations.

    A conversation ends after ``gap_s`` without a client message. With
    ``topic_split`` a message the source marked as opening a new topic
    (``new_topic``, with a different ``case``) also starts one."""
    groups = []
    for m in sorted(inbound, key=lambda m: m["ts"]):
        cur = groups[-1] if groups else None
        start_new = cur is None or m["ts"] - cur[-1]["ts"] >= gap_s
        if not start_new and topic_split and m.get("new_topic") and m.get("case"):
            cases = {x.get("case") for x in cur if x.get("case")}
            start_new = bool(cases) and m["case"] not in cases
        if start_new:
            groups.append([m])
        else:
            cur.append(m)
    return groups


# ----------------------------------------------------------------- WatchTower

def _wt_path(cfg):
    return _expand(cfg.get("watchtower_db") or "~/.local/share/watchtower/queues.db")


def _ticket_summary(status, item, closed_ts):
    res = item.get("resolution") if isinstance(item.get("resolution"), dict) else {}
    models, engines = [], set()
    usage = item.get("token_usage") if isinstance(item.get("token_usage"), dict) else {}
    for att in usage.get("attempts") or []:
        if not isinstance(att, dict) or att.get("role", "worker") != "worker":
            continue
        engines.add(att.get("engine"))
        for m in att.get("models") or []:
            name = m.get("model") if isinstance(m, dict) else None
            if name and name not in models:
                models.append(name)
    # A session outside the worker run (a CLI hand-close) may have finished
    # it; usage telemetry only covers worker runs, so name its engine.
    if res.get("engine") and res["engine"] not in engines and res["engine"] not in models:
        models.append(res["engine"])
    summary = str(res.get("summary") or "")
    if status != "closed":
        outcome = "open"
    elif _DUP_RE.search(summary[:60]):
        outcome = "duplicate"
    elif (res.get("unresolved") and not res.get("unresolved_ack")) or _FAIL_RE.search(summary):
        outcome = "failed"
    else:
        outcome = "completed"
    return {"status": status, "outcome": outcome, "models": models,
            "closed_at": closed_ts or _iso_ts(item.get("closed_at")),
            "title": _short(item.get("title"), 90)}


def _wt_tickets(cfg, refs):
    """Ticket facts for ``refs`` from one batched read of the WatchTower store."""
    path = _wt_path(cfg)
    sig = _stat_sig(path) if path else None
    want = frozenset(r for r in refs if r)
    if sig is None:
        return {}, None
    if _WT["sig"] == sig and want <= _WT["refs"]:
        return _WT["tickets"], sig
    COUNTERS["wt_query"] += 1
    tickets = {}
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2)
        try:
            items = sorted(want)
            for i in range(0, len(items), 500):
                chunk = items[i:i + 500]
                q = ("select ref, status, item_json, closed_ts from items where ref in (%s)"
                     % ",".join("?" * len(chunk)))
                for ref, status, raw, closed_ts in con.execute(q, chunk):
                    try:
                        item = json.loads(raw)
                    except ValueError:
                        item = {}
                    tickets[ref] = _ticket_summary(status, item, closed_ts)
        finally:
            con.close()
    except sqlite3.Error:
        return {}, sig
    _WT.update(sig=sig, refs=want, tickets=tickets)
    return tickets, sig


# ------------------------------------------------------------------- building

def _rows_for_chat(chat, gap_s, topic_split, now):
    groups = cluster(chat["inbound"], gap_s, topic_split)
    outbound = sorted(chat["outbound"], key=lambda message: message["ts"])
    reply_times = [message["ts"] for message in outbound]
    rows = []
    for i, msgs in enumerate(groups):
        start = msgs[0]["ts"]
        until = groups[i + 1][0]["ts"] if i + 1 < len(groups) else float("inf")
        replies = outbound[bisect_left(reply_times, start):bisect_left(reply_times, until)]
        refs, topic = [], ""
        case_ids = []
        for m in msgs:
            if m.get("case") and m["case"] not in case_ids:
                case_ids.append(m["case"])
            if m.get("ref") and m["ref"] not in refs:
                refs.append(m["ref"])
        for cid in case_ids:
            case = chat["cases"].get(cid)
            if case:
                if case[0] and case[0] not in refs:
                    refs.append(case[0])
                topic = topic or case[2]
        pending = []
        for t in chat["tickets_at"]:
            if start - 60 <= t["ts"] < until:
                if t["ref"]:
                    if t["ref"] not in refs:
                        refs.append(t["ref"])
                else:
                    pending.append(t["req"])
                topic = topic or t["title"]
        topic = topic or msgs[0]["text"]
        reception = []
        for o in replies:
            if o["model"] and o["model"] not in reception:
                reception.append(o["model"])
        # The front agent answers within moments of the client; its model
        # calls after the client went quiet are worker updates, not reception.
        window_end = msgs[-1]["ts"] + 300
        for ts, model in chat["receipts"]:
            if start - 5 <= ts <= min(window_end, until) and model not in reception:
                reception.append(model)
        if not reception and chat["default_model"] and replies:
            reception.append(chat["default_model"])
        if not reception and any(m.get("routed") for m in msgs):
            reception.append("rules")  # routed without a model call
        rows.append({
            "id": f"{chat['chat_key']}:{int(start)}",
            "system": chat["system"], "client": chat["client"], "agent": chat["agent"],
            "contact": chat.get("contact"),
            "chat": chat["chat"],
            "session_id": chat["session_id"], "start": start,
            "last_client": msgs[-1]["ts"], "reply_ts": [o["ts"] for o in replies],
            "messages": len(msgs), "topic": _short(topic, 90),
            "first_message": _short(msgs[0]["text"], 160),
            "refs": refs, "pending_requests": pending, "reception_models": reception,
        })
    return rows


def _finish(row, tickets, now, gap_s):
    ts = [dict(ref=r, **tickets[r]) if r in tickets else
          {"ref": r, "status": "unknown", "outcome": "open", "models": [], "closed_at": None, "title": ""}
          for r in row.pop("refs")]
    row["tickets"] = ts
    workers = []
    for t in ts:
        for m in t["models"]:
            if m not in workers:
                workers.append(m)
    row["worker_models"] = workers
    outcomes = {t["outcome"] for t in ts} - {"duplicate"}
    if row["pending_requests"]:
        outcomes.add("open")
    closes = [t["closed_at"] for t in ts if t.get("closed_at")]
    # A reply belongs to this conversation while the client is still talking
    # (one gap after their last message) or the work is still landing (half
    # an hour after its last ticket closed). Later updates are other news.
    horizon = max([row["last_client"] + gap_s] + [c + 1800 for c in closes])
    replies = [t for t in row.pop("reply_ts") if t <= horizon]
    row["replies"] = len(replies)
    row["last_reply"] = replies[-1] if replies else None
    ends = [x for x in (row["last_reply"], row["last_client"]) if x]
    if "open" in outcomes:
        outcome = "open"
    elif "failed" in outcomes:
        outcome = "failed"
    elif outcomes or replies:
        outcome = "completed"
    elif ts:
        outcome = "completed"  # only duplicates of work tracked elsewhere
    else:
        # Nothing filed and nothing said back: a thank-you or an aside.
        outcome = "open" if now - row["last_client"] < UNANSWERED_AFTER_S else "no_request"
    # Total time runs to the last ticket close when work was filed (replies
    # in a shared chat can belong to another ticket), else to the last reply.
    if outcome == "open":
        end = now
    elif closes:
        end = max(closes + [row["last_client"]])
    else:
        end = max(ends)
    row["outcome"] = outcome
    row["end"] = end
    row["duration_s"] = max(0, end - row["start"])
    return row


def payload(now=None):
    """All conversations, newest first, plus the settings that shaped them."""
    now = time.time() if now is None else now
    with _LOCK:
        cfg = load_config()
        settings = _settings(cfg)
        sources = cfg.get("sources") if isinstance(cfg.get("sources"), list) else []
        _load_parsed()
        changed, live = [], set()
        chats = []
        for idx, src in enumerate(sources):
            if not isinstance(src, dict):
                continue
            adapter = ADAPTERS.get(src.get("type"))
            if adapter:
                chats.extend(adapter(src, idx, changed, live))
        contacts_data, billing = _contacts_data(cfg, changed, live)
        if changed or set(_PARSED) - live:
            _save_parsed(live)
        source_sig = json.dumps([sorted(live), [_PARSED[k]["sig"] for k in sorted(live) if k in _PARSED]])
        wt_path = _wt_path(cfg)
        wt_sig = _stat_sig(wt_path) if wt_path else None
        key = (source_sig, json.dumps(wt_sig), json.dumps(settings, sort_keys=True), int(now // 60))
        if _PAYLOAD["key"] == key:
            return _PAYLOAD["value"]
        COUNTERS["build"] += 1
        gap_s = settings["gap_minutes"] * 60
        if contacts_data:
            # A matched chat shows the directory's name; the source label stays
            # the fallback. Copies, because parsed chats live in the cache.
            by_id, index = _contact_index(contacts_data)
            matched = []
            for chat in chats:
                cid = chat.get("contact") if chat.get("contact") in by_id else index.get(norm_address(chat["chat"]))
                if cid:
                    org = by_id.get(by_id[cid].get("org_id") or "")
                    chat = dict(chat, contact=cid, client=org["name"] if org else by_id[cid]["name"])
                else:
                    chat = dict(chat, contact=None)
                matched.append(chat)
            chats = matched
        rows = []
        for chat in chats:
            rows.extend(_rows_for_chat(chat, gap_s, settings["topic_split"], now))
        tickets, _ = _wt_tickets(cfg, {r for row in rows for r in row["refs"]})
        rows = [_finish(row, tickets, now, gap_s) for row in rows]
        rows.sort(key=lambda r: r["start"], reverse=True)
        value = {"configured": bool(sources), "settings": settings, "rows": rows,
                 "generated_at": now}
        if contacts_data is not None:
            value["contacts"] = _contact_entries(contacts_data, billing, rows, now)
            value["stages"] = list(STAGES)
            value["billing_status"] = {k: (billing or {}).get(k) for k in
                                       ("ok", "error", "last_success", "checked_at")} if billing else None
        _PAYLOAD.update(key=key, value=value)
        return value


# ------------------------------------------------------------------- activity

_TICKET_EVENTS = {"filed": "Filed", "claim": "Claimed by a worker", "comment": "Comment", "block": "Blocked",
                  "answer": "Answered", "close": "Closed", "reopen": "Reopened", "progress": "Progress",
                  "park": "Parked", "superseded": "Superseded", "release": "Released"}


def _eve_activity(path, start, end):
    """What the Eve agent did in one conversation window: reads, writes, replies."""
    out, results, req_refs = [], {}, {}
    calls = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            ts = _iso_ts(d.get("timestamp"))
            msg = d.get("message") or {}
            blocks = msg.get("content") if isinstance(msg, dict) else None
            if ts is None or not isinstance(blocks, list):
                continue
            for b in blocks:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_result":
                    raw = b.get("content")
                    if isinstance(raw, list):
                        raw = "".join(x.get("text", "") for x in raw if isinstance(x, dict))
                    try:
                        res = json.loads(raw) if isinstance(raw, str) else {}
                    except ValueError:
                        res = {}
                    results[b.get("tool_use_id")] = res if isinstance(res, (dict, list)) else {}
                    if isinstance(res, dict) and res.get("requestId") and res.get("ticketRef"):
                        req_refs[res["requestId"]] = res["ticketRef"]
                    if isinstance(res, dict) and res.get("id") and res.get("ticketRef"):
                        req_refs[res["id"]] = res["ticketRef"]
                elif b.get("type") == "tool_use":
                    calls.append((ts, b))
                elif b.get("type") == "text" and d.get("type") == "assistant" and start - 1 <= ts <= end:
                    text = (b.get("text") or "").strip()
                    if "stayed silent" in text:
                        out.append({"at": ts, "kind": "silent", "label": "Stayed silent", "text": ""})
                    elif text:
                        out.append({"at": ts, "kind": "reply", "label": "Replied in the chat",
                                    "text": _short(re.sub(r"^TO_CHAT:\s*", "", text), 600)})
    refs = set()
    for ts, b in calls:
        if not start - 1 <= ts <= end:
            continue
        name, inp = b.get("name") or "", b.get("input") or {}
        res = results.get(b.get("id")) or {}
        ref = ""
        if name == "add_to_request":
            ref = req_refs.get(inp.get("requestId")) or (res.get("ticketRef") if isinstance(res, dict) else "") or ""
            out.append({"at": ts, "kind": "write", "ref": ref, "label": "Added a note to " + (ref or "a request"),
                        "text": _short(inp.get("note"), 600)})
        elif name == "file_request":
            ref = (res.get("ticketRef") if isinstance(res, dict) else "") or ""
            out.append({"at": ts, "kind": "write", "ref": ref, "label": "Filed " + (ref or "a request"),
                        "text": _short(inp.get("title"), 200)})
        elif name == "list_my_requests":
            n = len(res) if isinstance(res, list) else len((res or {}).get("requests") or [])
            out.append({"at": ts, "kind": "read", "ref": "", "label": "Read the request list", "text": f"{n} request(s)"})
        else:
            out.append({"at": ts, "kind": "tool", "ref": "", "label": "Used " + name, "text": ""})
        if ref:
            refs.add(ref)
    out.sort(key=lambda e: e["at"])
    return out, refs


def _ticket_events(cfg, refs, since):
    path = _wt_path(cfg)
    if not refs or _stat_sig(path) is None:
        return {}, []
    tickets, events = {}, []
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2)
        try:
            marks = ",".join("?" * len(refs))
            for ref, status, raw, closed_ts in con.execute(
                    f"select ref, status, item_json, closed_ts from items where ref in ({marks})", sorted(refs)):
                try:
                    item = json.loads(raw)
                except ValueError:
                    continue
                tickets[ref] = dict(_ticket_summary(status, item, closed_ts), ref=ref)
                for h in (item.get("history") or [])[-80:]:
                    ts = _iso_ts(h.get("at"))
                    kind = h.get("event")
                    if ts is None or ts < since - 5 or kind not in _TICKET_EVENTS:
                        continue
                    who = (h.get("by") or {}).get("kind") or ""
                    text = h.get("text") or h.get("question") or h.get("summary") or ""
                    if kind == "close":
                        text = (h.get("resolution") or {}).get("summary") or text if isinstance(h.get("resolution"), dict) else text
                    events.append({"at": ts, "kind": "ticket", "ref": ref,
                                   "label": f"{ref} · {_TICKET_EVENTS[kind]}" + (f" ({who})" if who else ""),
                                   "text": _short(text, 600)})
        finally:
            con.close()
    except sqlite3.Error:
        pass
    return tickets, events


def activity(row_id, now=None):
    """WatchTower and agent activity for one conversation (read-only), oldest first."""
    now = time.time() if now is None else now
    rows = payload(now)["rows"]
    row = next((r for r in rows if r["id"] == row_id), None)
    if row is None:
        return None
    cfg = load_config()
    refs = {t["ref"] for t in row["tickets"]}
    events = []
    if row["system"] == "eve" and row.get("session_id"):
        src = next((x for x in cfg.get("sources") or [] if isinstance(x, dict) and x.get("type") == "eve"), {})
        d = _expand(src.get("sessions_dir") or "~/.claude/command-center/eve-sessions")
        sid = re.sub(r"[^0-9a-fA-F-]", "", str(row["session_id"]))
        path = d / f"{sid}.jsonl"
        end = max(row["last_client"], row.get("last_reply") or 0) + 180
        if path.is_file():
            got, more = _eve_activity(path, row["start"], end)
            events.extend(got)
            refs |= more
    tickets, tevents = _ticket_events(cfg, refs, row["start"])
    events.extend(tevents)
    events.sort(key=lambda e: e["at"])
    return {"id": row_id, "tickets": [tickets[r] for r in sorted(tickets)], "events": events}


def reset_for_tests():
    global _PARSED_LOADED
    with _LOCK:
        _PARSED.clear()
        _PARSED_LOADED = False
        _WT.update(sig=None, refs=frozenset(), tickets={})
        _PAYLOAD.update(key=None, value=None)
        for k in COUNTERS:
            COUNTERS[k] = 0
