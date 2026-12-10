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
       {"type": "history", "snapshot": "/path/to/message-history.json"}
     ],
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
  independently of dashboard requests.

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
CACHE_VERSION = 5  # bump whenever a parser's output shape changes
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
    return data.get("chats", [])


ADAPTERS = {"eve": _eve_chats, "intake": _intake_chats, "history": _history_chats}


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
        rows = []
        for chat in chats:
            rows.extend(_rows_for_chat(chat, gap_s, settings["topic_split"], now))
        tickets, _ = _wt_tickets(cfg, {r for row in rows for r in row["refs"]})
        rows = [_finish(row, tickets, now, gap_s) for row in rows]
        rows.sort(key=lambda r: r["start"], reverse=True)
        value = {"configured": bool(sources), "settings": settings, "rows": rows,
                 "generated_at": now}
        _PAYLOAD.update(key=key, value=value)
        return value


def reset_for_tests():
    global _PARSED_LOADED
    with _LOCK:
        _PARSED.clear()
        _PARSED_LOADED = False
        _WT.update(sig=None, refs=frozenset(), tickets={})
        _PAYLOAD.update(key=None, value=None)
        for k in COUNTERS:
            COUNTERS[k] = 0
