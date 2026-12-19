"""Optional local catalog describing who files queue tickets.

WatchTower resolves each ticket's ``filed_by`` (a routine name such as
``ux-watcher``, an agent session id, or a person). The catalog lets an
installation describe its own routines: a short row label plus free-form
details shown in the Workers row hover. It lives outside the repository at
``~/.claude/command-center/filers.json`` because the details (schedules,
hosts, code paths) are specific to each installation.

Format::

    {"filers": {"ux-watcher": {"short": "UX", "name": "UX watcher",
                               "about": "...", "schedule": "...", ...}}}

Every value is a string; unknown keys are passed through so the hover can
show them as extra rows. A missing or unreadable file yields an empty
catalog, which simply turns the row prefix off.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

CATALOG_PATH = Path.home() / ".claude" / "command-center" / "filers.json"

_MAX_BYTES = 256 * 1024
_MAX_FIELD = 2000
_lock = threading.Lock()
_cache: Dict[str, Any] = {"key": None, "value": None}


def _clean(raw: Any) -> Dict[str, Dict[str, str]]:
    out: Dict[str, Dict[str, str]] = {}
    filers = raw.get("filers") if isinstance(raw, dict) else None
    if not isinstance(filers, dict):
        return out
    for name, entry in filers.items():
        if not isinstance(name, str) or not name.strip() or not isinstance(entry, dict):
            continue
        fields = {
            str(k): str(v)[:_MAX_FIELD]
            for k, v in entry.items()
            if isinstance(k, str) and isinstance(v, (str, int, float)) and str(v).strip()
        }
        short = fields.get("short", "").strip()
        if short:
            fields["short"] = short[:16]
        out[name.strip()] = fields
    return out


def load_catalog(path: Optional[Path] = None) -> Dict[str, Any]:
    """Return ``{"filers": {...}, "version": "<mtime>-<size>"}``.

    Cached by (mtime, size) so the endpoint costs one ``stat`` per call.
    """
    p = Path(path) if path else CATALOG_PATH
    try:
        st = p.stat()
        key: Optional[Tuple[str, int, int]] = (str(p), st.st_mtime_ns, st.st_size)
    except OSError:
        key = None
    with _lock:
        if key is not None and _cache["key"] == key:
            return _cache["value"]
    filers: Dict[str, Dict[str, str]] = {}
    if key is not None and key[2] <= _MAX_BYTES:
        try:
            filers = _clean(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            filers = {}
    value = {"filers": filers, "version": f"{key[1]}-{key[2]}" if key else ""}
    with _lock:
        _cache["key"] = key
        _cache["value"] = value
    return value
