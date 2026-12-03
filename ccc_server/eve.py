"""Read-only eve agent sessions.

eve (the agent framework) keeps sessions in its own server, not in files CCC
can read. An eve deployment that wants its conversations in CCC exports each
session as a JSONL transcript into ``EVE_SESSIONS_DIR`` (one file per session,
Claude-style ``user``/``assistant`` records with text, ``tool_use`` and
``tool_result`` blocks). The first record is the metadata header::

    {"type": "eve_session_meta", "session_id": "<uuid>", "name": "...",
     "model": "...", "eve_session_id": "...", "cwd": "/optional/repo"}

Without ``cwd`` a session isn't tied to a repo and lists in every repo, like
Hermes chats. CCC never writes these files and can't send into the session.
Rows are cached by each file's (mtime, size), so a scan only re-reads files
that changed.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import threading
import time
import uuid

from ccc_server import core as _core


_EVE_ROW_CACHE = {}  # path -> ((mtime_ns, size), row)

# Returned by every write endpoint (send, Esc, force-restart, open terminal)
# for an eve session, so a stale or scripted client gets a clear refusal
# instead of a resume attempt that fails with repo_required.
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


def _eve_session_cwd(session_id):
    path = _eve_session_path(session_id)
    if path is None:
        return None
    return _eve_metadata(_eve_read_records(path)).get("cwd") or None


def _eve_events(records, after_line=0):
    events = []
    line = 0
    for record in records:
        if record.get("type") == "eve_session_meta":
            continue
        line += 1
        parsed = _core._parse_conversation_event(record, line)
        if parsed:
            events.append(parsed)
    return [e for e in events if e["line"] > after_line], line


def _parse_eve_conversation(session_id, after_line=0):
    path = _eve_session_path(session_id)
    if path is None or not path.is_file():
        return {"events": [], "last_line": 0}
    events, last = _eve_events(_eve_read_records(path), after_line)
    return {"events": events, "last_line": last}


def _eve_text(record):
    content = (record.get("message") or {}).get("content")
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text")


def _eve_build_row(path, stat):
    records = _eve_read_records(path)
    meta = _eve_metadata(records)
    sid = meta.get("session_id")
    if not sid:
        return None
    first = next((_eve_text(r) for r in records if r.get("type") == "user" and _eve_text(r)), "")
    last = next((_eve_text(r) for r in reversed(records) if r.get("type") == "assistant" and _eve_text(r)), "")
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
        "model": meta.get("model") or "", "reasoning_effort": "", "read_only": True,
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
