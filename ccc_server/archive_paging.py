"""Bounded, generation-consistent reads of the projected sidebar archive."""

import re
import threading
import time
import uuid

from ccc_server.archive_preview import activity

PAGE_SIZE = 250
_REFRESH_SECONDS = 60
_SEARCH_FIELDS = (
    "display_name", "first_message", "folder_label", "git_branch", "branch",
    "session_id", "id", "engine", "model", "source_platform", "hermes_source",
    "hermes_origin", "hermes_profile", "hermes_chat_type",
)


def _search_entry(row):
    text = " ".join(str(row.get(field) or "") for field in _SEARCH_FIELDS).lower()
    effort = str(row.get("reasoning_effort") or row.get("effort") or "").strip().lower()
    return text, effort


class ArchivePageUnavailable(Exception):
    pass


class ArchiveCursorExpired(Exception):
    pass


class ArchivePage:
    def __init__(self, projection, rows):
        self.token = uuid.uuid4().hex
        self.projection = projection
        self.rows = tuple(sorted(rows, key=activity, reverse=True))
        self.search_entries = tuple(map(_search_entry, self.rows))
        self.by_id = {str(row.get("session_id") or row.get("id")): row for row in self.rows}
        self.started_at = time.monotonic()

    def lookup(self, ids):
        return {"conversations": [self.by_id[sid] for sid in ids if sid in self.by_id]}

    def read(self, offset, query):
        if query:
            scoped = re.sub(r"^effort[:\s]+", "", query)
            matches = tuple(
                row for row, (text, effort) in zip(self.rows, self.search_entries, strict=True)
                if query in text or query == effort or (scoped != query and scoped and scoped in effort)
            )
        else:
            matches = self.rows
        end = min(offset + PAGE_SIZE, len(matches))
        return {
            "conversations": matches[offset:end],
            "total_count": len(self.rows),
            "match_count": len(matches),
            "cursor": f"{self.token}.{end}" if end < len(matches) else None,
        }


class ArchivePages:
    """Retain the current and immediately preceding cuts for active readers."""

    def __init__(self):
        self.current = None
        self.previous = None
        self.lock = threading.Lock()
        self.build_lock = threading.Lock()

    def read(self, build, query="", cursor="", ids=()):
        if cursor:
            with self.lock:
                token, offset = cursor.split(".", 1)
                snapshot = next((snap for snap in (self.current, self.previous)
                                 if snap is not None and snap.token == token), None)
            if snapshot is None:
                raise ArchiveCursorExpired()
            return snapshot.read(int(offset), query)
        snapshot = self.latest(build)
        return snapshot.lookup(ids) if ids else snapshot.read(0, query)

    def latest(self, build):
        snapshot = self.current
        if snapshot is not None and time.monotonic() - snapshot.started_at < _REFRESH_SECONDS:
            return snapshot
        with self.build_lock:
            snapshot = self.current
            if snapshot is None or time.monotonic() - snapshot.started_at >= _REFRESH_SECONDS:
                projected = build(snapshot)
                if projected is None:
                    raise ArchivePageUnavailable()
                snapshot = ArchivePage(*projected)
                with self.lock:
                    self.previous, self.current = self.current, snapshot
        return snapshot
