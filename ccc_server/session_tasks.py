"""Per-session task checklist written by the agent (CCC-924).

When one message carries several asks, the agent records them with
``ccc tasks add`` and ticks them off with ``ccc tasks done``. The transcript
view shows the list as a collapsed one-line strip above the composer, only
while a list exists. The UI never edits it: the agent owns the list.

One small JSON file per session under ``<state>/session-tasks/``. Reads are
cached by (mtime, size), so the per-open lookup is a single ``stat``.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

from ccc_server.paths import COMMAND_CENTER_STATE_DIR

TASKS_DIR = COMMAND_CENTER_STATE_DIR / "session-tasks"
MAX_TASKS = 60
MAX_TEXT = 200
_SID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")
_LOCK = threading.Lock()
_CACHE = {}  # sid -> ((mtime_ns, size), payload)


def valid_sid(sid):
    return bool(_SID_RE.match(str(sid or ""))) and str(sid) not in (".", "..")


def _path(sid):
    return TASKS_DIR / f"{sid}.json"


def _empty(sid):
    return {"session_id": sid, "tasks": [], "updated_at": None}


def _view(payload):
    tasks = list(payload.get("tasks") or [])
    done = sum(1 for t in tasks if t.get("done"))
    nxt = next((t for t in tasks if not t.get("done")), None)
    return {
        "session_id": payload.get("session_id"),
        "tasks": tasks,
        "total": len(tasks),
        "done": done,
        "next": nxt["text"] if nxt else None,
        "updated_at": payload.get("updated_at"),
    }


def _read(sid):
    path = _path(sid)
    try:
        st = path.stat()
    except OSError:
        _CACHE.pop(sid, None)
        return _empty(sid)
    key = (st.st_mtime_ns, st.st_size)
    hit = _CACHE.get(sid)
    if hit and hit[0] == key:
        return hit[1]
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        payload = None
    if not isinstance(payload, dict) or not isinstance(payload.get("tasks"), list):
        payload = _empty(sid)
    payload["session_id"] = sid
    _CACHE[sid] = (key, payload)
    return payload


def get(sid):
    """The session's list view; an empty list when it has none."""
    if not valid_sid(sid):
        raise ValueError("invalid session id")
    return _view(_read(sid))


def _write(sid, payload):
    TASKS_DIR.mkdir(parents=True, exist_ok=True)
    path = _path(sid)
    if not payload["tasks"]:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        _CACHE.pop(sid, None)
        return
    tmp = path.with_suffix(f".json.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)
    _CACHE.pop(sid, None)


def _clean_text(text):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text[:MAX_TEXT]


def _numbers(raw):
    out = []
    for item in raw if isinstance(raw, (list, tuple)) else [raw]:
        try:
            n = int(str(item).strip())
        except (TypeError, ValueError):
            raise ValueError(f"not a task number: {item!r}")
        if n not in out:
            out.append(n)
    if not out:
        raise ValueError("give at least one task number")
    return out


def apply(sid, action, texts=None, ids=None):
    """Change the list. Returns the new view; raises ValueError on bad input."""
    if not valid_sid(sid):
        raise ValueError("invalid session id")
    action = str(action or "").strip().lower()
    with _LOCK:
        payload = dict(_read(sid))
        tasks = [dict(t) for t in payload.get("tasks") or []]
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        if action == "add":
            items = [_clean_text(t) for t in (texts or [])]
            items = [t for t in items if t]
            if not items:
                raise ValueError("give the text of at least one task")
            if len(tasks) + len(items) > MAX_TASKS:
                raise ValueError(f"a list holds at most {MAX_TASKS} tasks")
            next_id = max((int(t.get("id") or 0) for t in tasks), default=0) + 1
            for text in items:
                tasks.append({"id": next_id, "text": text, "done": False, "added_at": now})
                next_id += 1
        elif action in ("done", "undo", "remove"):
            wanted = _numbers(ids)
            known = {int(t.get("id") or 0) for t in tasks}
            missing = [n for n in wanted if n not in known]
            if missing:
                raise ValueError("no task numbered " + ", ".join(map(str, missing)))
            if action == "remove":
                tasks = [t for t in tasks if int(t.get("id") or 0) not in wanted]
            else:
                for t in tasks:
                    if int(t.get("id") or 0) in wanted:
                        t["done"] = action == "done"
                        if action == "done":
                            t["done_at"] = now
                        else:
                            t.pop("done_at", None)
        elif action == "clear":
            tasks = []
        else:
            raise ValueError("action must be add, done, undo, remove or clear")
        payload = {"session_id": sid, "tasks": tasks, "updated_at": now}
        _write(sid, payload)
        return _view(payload)
