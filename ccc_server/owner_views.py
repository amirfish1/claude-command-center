"""Sessions the owner has opened in a dashboard.

Opening a Workers session puts it in "My work" as well, on every device, so
the dashboard stores which sessions were opened. Entries do not expire; the
oldest are dropped past ``MAX_VIEWS``.
"""

import json
import os
import threading
import time

MAX_VIEWS = 1000

_lock = threading.Lock()


def load(path):
    """Return {session_id: last_opened_at_epoch_seconds}."""
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {sid: float(ts) for sid, ts in data.items()
            if sid and isinstance(ts, (int, float)) and ts > 0}


def mark(path, session_id, now=None):
    """Record that one session was opened; returns the capped view map."""
    sid = str(session_id or "").strip()
    if not sid or len(sid) > 200:
        raise ValueError("missing or invalid session_id")
    with _lock:
        views = load(path)
        views[sid] = time.time() if now is None else now
        if len(views) > MAX_VIEWS:
            views = dict(sorted(views.items(), key=lambda kv: kv[1], reverse=True)[:MAX_VIEWS])
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(views, sort_keys=True))
        os.replace(tmp, path)
    return views
