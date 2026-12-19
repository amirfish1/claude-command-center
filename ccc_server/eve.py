"""Read-only eve agent sessions.

eve (the agent framework) keeps sessions in its own server, not in files CCC
can read. An eve deployment that wants its conversations in CCC exports each
session as a JSONL transcript into ``EVE_SESSIONS_DIR`` (one file per session,
Claude-style ``user``/``assistant`` records with text, ``tool_use`` and
``tool_result`` blocks). The first record is the metadata header::

    {"type": "eve_session_meta", "session_id": "<uuid>", "name": "...",
     "model": "...", "eve_session_id": "...", "cwd": "/optional/repo"}

Without ``cwd`` a session isn't tied to a repo and lists in every repo, like
Hermes chats. CCC never writes these files. A session is read-only unless its
header carries a send target::

    "send": {"url": "http://127.0.0.1:<port>/<path>", "chat": "<chat id>",
             "secret_file": "/path/to/secret"}

Then a message typed in CCC is POSTed there as ``{"chat", "text"}`` with the
secret (read at send time, never logged) in ``x-pilot-gateway-secret``. Only
loopback URLs are accepted, and redirects are not followed. What the
deployment does with the message (for example a private note to the agent) is
up to it; it rewrites the export afterwards, and CCC shows the result.
An export may also show what each model call was sent. A ``model_call`` record
marks the call's place in the transcript and lists its saved calls (id, tokens,
duration); the header's ``model_calls_dir`` names the private folder holding
``<id>.in.json`` (``sections`` of role and text, plus ``tools``) and
``<id>.out.json`` (``sections``). CCC reads one call when its row is opened.
Rows are cached by each file's (mtime, size), so a scan only re-reads files
that changed.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import threading as _threading_mod
from urllib.parse import urlsplit
from pathlib import Path
import threading
import time
import uuid

from ccc_server import core as _core


_EVE_ROW_CACHE = {}  # path -> ((mtime_ns, size), row)

# Returned by every write endpoint (send, Esc, force-restart, open terminal)
# for an eve session (and by send when its export has no send target), so a
# stale or scripted client gets a clear refusal instead of a resume attempt
# that fails with repo_required.
_EVE_READ_ONLY_ERROR = {
    "ok": False,
    "error": "eve session, read-only in CCC",
    "read_only": True,
}
_EVE_ROW_CACHE_LOCK = threading.Lock()


def _eve_sessions_dir():
    return Path(_core.EVE_SESSIONS_DIR)


def _eve_session_path(session_id):
    try:
        sid = str(uuid.UUID(str(session_id)))
    except (ValueError, TypeError, AttributeError):
        return None
    return _eve_sessions_dir() / f"{sid}.jsonl"


def _eve_transcript_paths():
    """Every exported transcript, for the archive corpus signature.

    The exporter rewrites a file after each agent turn, so the archive needs
    file granularity here (a directory mtime misses in-place rewrites)."""
    try:
        with os.scandir(_eve_sessions_dir()) as it:
            return [Path(e.path) for e in it if e.name.endswith(".jsonl")]
    except OSError:
        return []


def _is_eve_session(session_id):
    path = _eve_session_path(session_id)
    return path is not None and path.is_file()


def _eve_read_records(path):
    records = []
    try:
        with Path(path).open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    value = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(value, dict):
                    records.append(value)
    except OSError:
        pass
    return records


def _eve_metadata(records):
    for record in records[:4]:
        if record.get("type") == "eve_session_meta":
            return record
    return {}


_EVE_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}
_EVE_SECRET_MAX_BYTES = 4096
_EVE_SEND_FAST_FAIL_S = 4.0
_EVE_SEND_TIMEOUT_S = 600


def _eve_send_block(meta):
    """The validated send target from a session header, or None (read-only)."""
    send = meta.get("send") if isinstance(meta, dict) else None
    if not isinstance(send, dict):
        return None
    url = str(send.get("url") or "")
    chat = str(send.get("chat") or "")
    secret_file = str(send.get("secret_file") or "")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme != "http" or (parts.hostname or "") not in _EVE_LOOPBACK_HOSTS:
        return None
    if not chat or not secret_file or not Path(secret_file).is_absolute():
        return None
    return {"host": parts.hostname, "port": port or 80, "path": parts.path or "/",
            "chat": chat, "secret_file": secret_file}


def _eve_send_target(session_id):
    path = _eve_session_path(session_id)
    if path is None or not path.is_file():
        return None
    return _eve_send_block(_eve_metadata(_eve_read_records(path)))


def _eve_post(target, text):
    """POST one message to the deployment. Returns a result dict."""
    try:
        with open(target["secret_file"], "rb") as fh:
            secret = fh.read(_EVE_SECRET_MAX_BYTES + 1).decode("utf-8", "replace").strip()
    except OSError:
        return {"ok": False, "error": "eve send secret unreadable"}
    if not secret or len(secret) > _EVE_SECRET_MAX_BYTES:
        return {"ok": False, "error": "eve send secret unreadable"}
    body = json.dumps({"chat": target["chat"], "text": text}).encode("utf-8")
    conn = http.client.HTTPConnection(target["host"], target["port"], timeout=_EVE_SEND_TIMEOUT_S)
    try:
        conn.request("POST", target["path"], body=body, headers={
            "content-type": "application/json",
            "x-pilot-gateway-secret": secret,
        })
        resp = conn.getresponse()
        raw = resp.read(65536)
        status = resp.status
    except (OSError, http.client.HTTPException) as exc:
        return {"ok": False, "error": f"eve gateway unreachable: {exc.__class__.__name__}"}
    finally:
        conn.close()
    try:
        data = json.loads(raw.decode("utf-8", "replace") or "{}")
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    if 200 <= status < 300 and data.get("ok", True):
        return {"ok": True, "status": data.get("status"), "posted": bool(data.get("posted"))}
    return {"ok": False, "error": f"eve gateway refused ({status} {data.get('code') or data.get('error') or ''})".strip()}


def _eve_send_message(session_id, text):
    """Send a typed message to a writable eve session.

    The deployment answers only after the agent's turn, which can take a
    minute, so the POST runs on a thread. Fast failures (gateway down, bad
    secret, unknown chat) come back to the composer; a turn still running
    after a few seconds is reported as delivered and finishes on its own.
    """
    target = _eve_send_target(session_id)
    if target is None:
        return dict(_EVE_READ_ONLY_ERROR)
    outcome = {}

    def run():
        outcome.update(_eve_post(target, text))
        if outcome.get("ok"):
            _core._log_activity("inject", "EVE_SENT", f"{session_id} posted_to_chat={outcome.get('posted')}")
        else:
            _core._log_activity("inject", "EVE_SEND_FAILED", f"{session_id} {outcome.get('error')}")

    worker = _threading_mod.Thread(target=run, name=f"eve-send-{session_id[:8]}", daemon=True)
    worker.start()
    worker.join(_EVE_SEND_FAST_FAIL_S)
    if outcome and not outcome.get("ok"):
        return {"ok": False, "error": outcome.get("error") or "eve send failed", "via": "eve"}
    return {"ok": True, "via": "eve", "delivered": True, "effect": "delivered",
            "turn_finished": bool(outcome)}


def _eve_session_cwd(session_id):
    path = _eve_session_path(session_id)
    if path is None:
        return None
    return _eve_metadata(_eve_read_records(path)).get("cwd") or None


_EVE_TICKET_VERB_RE = re.compile(r"^[a-z][a-z0-9-]{0,23}$")
_EVE_TICKET_REF_RE = re.compile(r"^(?=.{3,64}$)[A-Z][A-Z0-9_]*(?:-[A-Za-z0-9]+)+$")
# The tracker ref (ticketRef) wins over the deployment's own request id.
_EVE_TICKET_REF_KEYS = ("ticketRef", "ref", "id", "requestId", "request_id", "ticket")


def _eve_ticket_tools(meta):
    """Tool name -> WatchTower verb, from the export's opt-in mapping."""
    raw = meta.get("ticket_tools")
    if not isinstance(raw, dict):
        return {}
    return {str(k): v for k, v in raw.items()
            if isinstance(k, str) and isinstance(v, str) and _EVE_TICKET_VERB_RE.match(v)}


def _eve_ticket_ref(value):
    """A ticket ref from a tool input dict or a JSON tool result, or None."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            return None
    if not isinstance(value, dict):
        return None
    for key in _EVE_TICKET_REF_KEYS:
        ref = value.get(key)
        if isinstance(ref, str) and _EVE_TICKET_REF_RE.match(ref):
            return ref
    return None


def _eve_result_text(block):
    content = block.get("content")
    if isinstance(content, list):
        return "".join(b.get("text", "") for b in content if isinstance(b, dict))
    return content if isinstance(content, str) else ""


def _eve_ticket_labels(records, tools):
    """tool_use id -> chip label like "wt add · REQ-1", for mapped tools."""
    if not tools:
        return {}
    uses, results = {}, {}
    for record in records:
        content = (record.get("message") or {}).get("content")
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use" and block.get("name") in tools and block.get("id"):
                uses[block["id"]] = block
            elif block.get("type") == "tool_result" and block.get("tool_use_id"):
                results[block["tool_use_id"]] = block
    labels = {}
    for use_id, block in uses.items():
        result = results.get(use_id)
        ref = None
        if result is not None and not result.get("is_error"):
            ref = _eve_ticket_ref(_eve_result_text(result))
        ref = ref or _eve_ticket_ref(block.get("input"))
        labels[use_id] = "wt " + tools[block["name"]] + (" · " + ref if ref else "")
    return labels


_EVE_DETAIL_KEYS = ("title", "query", "url", "path", "name", "note", "text", "domains", "requestId")


def _eve_tool_detail(tool_input):
    """One-line summary of an eve tool's input, like a Claude tool's detail.

    eve tools are the deployment's own (check_domains, file_request), so the
    Claude field names behind _tool_use_detail rarely match.
    """
    if not isinstance(tool_input, dict):
        return ""

    def flat(value):
        if isinstance(value, str):
            return value.strip()
        if isinstance(value, list) and value and all(isinstance(v, str) for v in value):
            return ", ".join(v.strip() for v in value)
        return ""

    keys = [k for k in _EVE_DETAIL_KEYS if k in tool_input] + [k for k in tool_input if k not in _EVE_DETAIL_KEYS]
    for key in keys:
        text = flat(tool_input.get(key))
        if text:
            return _core._prompt_fragment(" ".join(text.split()), 240)
    return ""


def _eve_tool_inputs(records):
    inputs = {}
    for record in records:
        content = (record.get("message") or {}).get("content")
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("id"):
                inputs[block["id"]] = block.get("input")
    return inputs


def _eve_tool_input(session_id, tool_use_id):
    """Full input of one tool call, for the transcript's input disclosure."""
    path = _eve_session_path(session_id)
    if path is None or not tool_use_id:
        return None
    inputs = _eve_tool_inputs(_eve_read_records(path))
    if tool_use_id not in inputs:
        return None
    return _core._tool_input_payload(inputs[tool_use_id])


_EVE_CALL_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,200}$")


def _eve_call_parts(raw, label):
    """``[{label, text}]`` from a saved call, with secret-looking text redacted."""
    parts = []
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, dict) and isinstance(item.get("text"), str):
            parts.append({label: str(item.get(label) or ""), "text": _core._tool_input_payload(item["text"])})
    return parts


def _eve_model_call(session_id, call_id):
    """The prompt and response of one saved model call, or None."""
    path = _eve_session_path(session_id)
    if path is None or not _EVE_CALL_ID_RE.match(str(call_id or "")):
        return None
    folder = _eve_metadata(_eve_read_records(path)).get("model_calls_dir")
    if not isinstance(folder, str) or not Path(folder).is_absolute():
        return None

    def load(kind):
        try:
            value = json.loads((Path(folder) / f"{call_id}.{kind}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return value if isinstance(value, dict) else None

    sent = load("in")
    if sent is None:
        return None
    return {"prompt": _eve_call_parts(sent.get("sections"), "role"),
            "tools": _eve_call_parts(sent.get("tools"), "name"),
            "response": _eve_call_parts((load("out") or {}).get("sections"), "role")}


def _eve_model_call_event(record, line):
    info = record.get("model_call")
    calls = info.get("calls") if isinstance(info, dict) else None
    calls = [c for c in calls if isinstance(c, dict) and _EVE_CALL_ID_RE.match(str(c.get("id") or ""))] if isinstance(calls, list) else []
    if not calls:
        return None
    return {"type": "model_call", "line": line, "ts": record.get("timestamp") or "",
            "model": str(info.get("model") or ""), "calls": calls}


def _eve_attachments(raw):
    """Files the chat message carried, as the exporter lists them: [{name, kind}]."""
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw[:20]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "file")[:200]
        kind = item.get("kind") if item.get("kind") in ("image", "video", "file") else "file"
        out.append({"name": name, "kind": kind})
    return out


def _eve_display_record(record):
    """Use the exporter's display copy without changing the source transcript."""
    view = record.get("eve")
    if not isinstance(view, dict):
        return record
    text = {"silent": "No reply", "internal": "Internal guidance"}.get(view.get("kind"))
    if view.get("body"):
        text = view["body"]
    if not isinstance(text, str):
        return record
    message = record.get("message") or {}
    return {**record, "message": {**message, "content": [{"type": "text", "text": text}]}}


def _eve_events(records, after_line=0):
    events = []
    line = 0
    labels = _eve_ticket_labels(records, _eve_ticket_tools(_eve_metadata(records)))
    inputs = _eve_tool_inputs(records)
    for record in records:
        if record.get("type") == "eve_session_meta":
            continue
        line += 1
        if record.get("type") == "model_call":
            event = _eve_model_call_event(record, line)
            if event:
                events.append(event)
            continue
        parsed = _core._parse_conversation_event(_eve_display_record(record), line)
        if parsed:
            view = record.get("eve")
            if isinstance(view, dict):
                parsed["eve"] = {k: view[k] for k in ("kind", "guidance") if isinstance(view.get(k), str)}
                files = _eve_attachments(view.get("attachments"))
                if files:
                    parsed["eve"]["attachments"] = files
            for block in parsed.get("blocks") or ():
                if block.get("kind") != "tool_use":
                    continue
                if not block.get("detail"):
                    block["detail"] = _eve_tool_detail(inputs.get(block.get("id")))
                label = labels.get(block.get("id"))
                if label:
                    block["cc_orch"] = [label]
            events.append(parsed)
    return [e for e in events if e["line"] > after_line], line


def _parse_eve_conversation(session_id, after_line=0):
    path = _eve_session_path(session_id)
    if path is None or not path.is_file():
        return {"events": [], "last_line": 0}
    records = _eve_read_records(path)
    events, last = _eve_events(records, after_line)
    # Authoritative composer mode for the open pane (the sidebar's startup
    # projections don't carry it).
    writable = _eve_send_block(_eve_metadata(records)) is not None
    return {"events": events, "last_line": last, "eve_writable": writable}


def _eve_text(record):
    record = _eve_display_record(record)
    content = (record.get("message") or {}).get("content")
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text")


def _eve_build_row(path, stat):
    records = _eve_read_records(path)
    meta = _eve_metadata(records)
    sid = meta.get("session_id")
    # Older runs keep working by permalink, but only the current chat is listed.
    if not sid or meta.get("history_only"):
        return None
    first = next((_eve_text(r) for r in records if r.get("type") == "user" and _eve_text(r)), "")
    last = next((_eve_text(r) for r in reversed(records) if r.get("type") == "assistant" and _eve_text(r)), "")
    if meta.get("awaiting_first_turn") and not first and not last:
        last = "Linked chat · No EVE messages yet"
    last_type = next((r.get("type") for r in reversed(records) if r.get("type") in ("user", "assistant")), "user")
    cwd = meta.get("cwd") or ""
    modified = stat.st_mtime
    name = meta.get("name") or first[:80] or "eve session"
    return {
        "id": sid, "session_id": sid, "source": "eve", "engine": "eve",
        "timestamp": "", "branch": "", "git_branch": "", "first_message": first[:200],
        "display_name": name, "ai_title": None, "name_overridden": True,
        "last_prompt": first[:200], "size": stat.st_size, "modified": modified,
        "modified_human": time.strftime("%Y-%m-%d %H:%M", time.localtime(modified)),
        "mtime": modified, "jsonl_path": str(path),
        "folder_label": _core._resolve_dir_case(cwd) if cwd else (meta.get("folder_label") or "eve"),
        "folder_path": cwd, "worktree_label": None, "session_cwd": cwd,
        "session_cwd_exists": bool(cwd and Path(cwd).is_dir()), "session_cwd_is_worktree": False,
        "worktree_dirty": False, "effective_branch": None, "effective_kind": None,
        "has_edit": False, "has_commit": False, "has_push": False, "last_edit_pos": 0,
        "last_commit_pos": 0, "last_push_pos": 0,
        "last_event_type": "result" if last_type == "assistant" else "user",
        "pending_tool": None, "pending_file": None, "pending_tool_ts": 0,
        "last_assistant_text": last, "tail_issue_number": None, "tail_pr_number": None,
        "tail_pr_url": None, "pr_state": None, "session_state": None,
        "archived": False, "trashed": False, "verified": False, "pinned_repo": False,
        "last_interacted": None, "is_live": False, "spawn_pid": None,
        "parent_session_id": "", "needs_approval": False, "needs_approval_message": "",
        "model": meta.get("model") or "", "reasoning_effort": "",
        "read_only": _eve_send_block(meta) is None, "eve_writable": _eve_send_block(meta) is not None,
    }


def _eve_rows(repo_path=None, include_old=True, repo_only=True, limit=None):
    try:
        entries = []
        for path in _eve_sessions_dir().glob("*.jsonl"):
            try:
                entries.append((path, path.stat()))
            except OSError:
                continue
    except OSError:
        return []
    entries.sort(key=lambda e: e[1].st_mtime, reverse=True)
    if limit:
        entries = entries[:limit]
    if repo_only:
        repo_path = _core.resolve_repo_path(repo_path)
    cutoff = _core._session_scan_cutoff_ts(include_old)
    rows = []
    seen = set()
    for path, stat in entries:
        seen.add(str(path))
        if not include_old and cutoff and stat.st_mtime < cutoff:
            continue
        key = (stat.st_mtime_ns, stat.st_size)
        with _EVE_ROW_CACHE_LOCK:
            cached = _EVE_ROW_CACHE.get(str(path))
        if cached and cached[0] == key:
            row = cached[1]
        else:
            row = _eve_build_row(path, stat)
            with _EVE_ROW_CACHE_LOCK:
                _EVE_ROW_CACHE[str(path)] = (key, row)
        if not row:
            continue
        cwd = row.get("session_cwd") or ""
        if repo_only and cwd and not _core._codex_cwd_matches_repo(cwd, Path(repo_path), {}):
            continue
        rows.append(dict(row))
    with _EVE_ROW_CACHE_LOCK:
        for stale in [p for p in _EVE_ROW_CACHE if p not in seen and not limit]:
            _EVE_ROW_CACHE.pop(stale, None)
    return rows


def find_eve_conversations(repo_path=None, include_old=True, repo_only=True, progress=None, limit=None, resolve_pr_states=True, resolve_worktree_dirty=True):
    rows = _eve_rows(repo_path=repo_path, include_old=include_old, repo_only=repo_only, limit=limit)
    if progress:
        progress("eve", state="done", count=len(rows), total=len(rows), detail=f"{len(rows)} eve session(s) ready.")
    return rows
