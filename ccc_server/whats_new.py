"""Release notes for the What's New modal, read from CHANGELOG.md.

The modal's hand-written feature cards in static/app.js went stale whenever a
release shipped without someone also writing a card (7.0.0 and 7.1.0 never got
one). This module turns the released sections of CHANGELOG.md into data the
modal renders automatically, so every release appears with no extra step.

Stdlib only. Parsed once per (mtime, size) of the changelog.
"""
from __future__ import annotations

import os
import re
import threading
from pathlib import Path

_VERSION_RE = re.compile(r"^## \[(\d+\.\d+\.\d+[^\]]*)\]\s*-\s*(\d{4}-\d{2}-\d{2})\s*$")
_SECTION_RE = re.compile(r"^### (.+?)\s*$")

_cache_lock = threading.Lock()
_cache: dict = {"key": None, "releases": []}


def parse_changelog(text: str) -> list[dict]:
    """Return released versions, newest first.

    Each item: {version, date, sections: {"Added": [...], ...}}. Bullet
    continuation lines are joined onto their bullet. [Unreleased] is skipped.
    """
    releases: list[dict] = []
    cur: dict | None = None
    section: str | None = None
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.startswith("## "):
            m = _VERSION_RE.match(line)
            cur = None
            section = None
            if m:
                cur = {"version": m.group(1), "date": m.group(2), "sections": {}}
                releases.append(cur)
            continue
        if cur is None:
            continue
        m = _SECTION_RE.match(line)
        if m:
            section = m.group(1)
            cur["sections"].setdefault(section, [])
            continue
        if section is None:
            continue
        items = cur["sections"][section]
        stripped = line.strip()
        if line.startswith("- "):
            items.append(stripped[2:].strip())
        elif stripped and items and (line.startswith(" ") or line.startswith("\t")):
            items[-1] = items[-1] + " " + stripped
    return releases


def releases(changelog_path: Path, limit: int = 3, max_items: int = 8) -> list[dict]:
    """Newest `limit` releases from the changelog, cached by (mtime, size)."""
    try:
        st = os.stat(changelog_path)
    except OSError:
        return []
    key = (str(changelog_path), st.st_mtime_ns, st.st_size)
    with _cache_lock:
        if _cache["key"] != key:
            try:
                text = Path(changelog_path).read_text(encoding="utf-8", errors="replace")
            except OSError:
                return []
            _cache["releases"] = parse_changelog(text)
            _cache["key"] = key
        rels = _cache["releases"][: max(0, int(limit))]
    # The modal shows only a handful of bullets; send counts plus the first
    # few of each section instead of the whole release (7.0.0 alone is ~100 KB).
    return [
        {
            "version": r["version"],
            "date": r["date"],
            "sections": {k: v[:max_items] for k, v in r["sections"].items()},
            "counts": {k: len(v) for k, v in r["sections"].items()},
        }
        for r in rels
    ]
