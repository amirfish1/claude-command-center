"""Extracted from server.py (originally lines 29761-32667).

Part of the server.py decomposition; see
the private plans repo (server-py-decomposition). Names still living
in server.py are reached via `_core` at call time."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone, time as datetime_time
from pathlib import Path
import contextlib
import fcntl
import hashlib
import json
import os
import queue
import re
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import uuid

from ccc_server import core as _core
from ccc_server.paths import _is_pid_alive
from ccc_server import inject_receipts as _inject_receipts
from ccc_server import liveness as _liveness
from ccc_server import commit_compact as _commit_compact
from ccc_server import test_isolation_active as _test_isolation_active

_pending_queued_meta: dict = {}
_pending_queued_meta_lock = threading.Lock()
_pending_devin_steers: dict = {}


def _note_pending_queued(session_id, text, reason=None):
    """Record when and why ``text`` was queued for ``session_id``."""
    if not session_id or not text:
        return
    with _pending_queued_meta_lock:
        # Bound the table: forget entries for sessions with nothing queued.
        if len(_pending_queued_meta) > 256:
            with _core._pending_resume_lock:
                live = set(_core._pending_resume_queue.keys())
            for key in list(_pending_queued_meta.keys()):
                if key[0] not in live:
                    _pending_queued_meta.pop(key, None)
        _pending_queued_meta[(session_id, text)] = {
            "queued_at": time.time(),
            "reason": str(reason) if reason else None,
        }
_pending_resume_lock = threading.Lock()
_pending_resume_retry_after: dict = {}
_PENDING_RESUME_RETRY_DELAY_S = 60.0
_pending_terminal_input_lock = threading.Lock()
_pending_terminal_handoff_ids: dict = {}  # watcher-local handoff_id → path
_pending_input_recovery_registry = {}
_pending_input_recovery_registry_lock = threading.Lock()
_pending_primary_conflicts = {}
_pending_primary_conflicts_lock = threading.Lock()
_pending_metadata_backup_health = {
    "degraded": False,
    "last_error": None,
    "last_error_at": None,
    "primary_generation": 0,
    "backup_generation": 0,
    "durability_uncertain": False,
    "durability_error": None,
}
_PENDING_INPUT_CAS_PROTOCOL = 1
_PENDING_INPUT_CAS_CAPABILITY = "pending-input-cas-v1"
_pending_inputs_lock = threading.RLock()
_pending_inputs_file_lock_local = threading.local()
_pending_input_handoff_ingest_lock = threading.Lock()
_auto_resume_barrier_thread_lock = threading.RLock()
_auto_resume_barrier_local = threading.local()
_pending_inputs_watcher_lock_file = None
_pending_inputs_watcher_retry_started = False
_codex_queue_pump_locks = {}
_codex_queue_pump_locks_guard = threading.Lock()
_codex_queue_retry_timers = {}
_codex_queue_retry_timers_lock = threading.Lock()
_CODEX_QUEUE_RETRY_BACKSTOP_DELAY_S = 2.0
# Per-session Devin CLI resume pump lock. The watcher drains at most one
# message at a time per session so retries cannot create duplicate concurrent
# resumes (CCC robust-devin-session design, point 6).
_devin_queue_pump_locks = {}
_devin_queue_pump_locks_guard = threading.Lock()
# Per-session opt-in for unattended auto-resume ("continue") pokes. Default
# is NOT opted in -- see CCC-863 zombie-process incident (a leaked process
# running pre-fix code injected literal "continue" into a live Codex session
# 118 times because that path used to be opt-out). Persisted alongside the
# resume/terminal queues in PENDING_INPUTS_FILE so it survives a restart.
_auto_resume_opt_in: dict = {}   # session_id → True
_auto_resume_opt_in_lock = threading.Lock()


def _queued_text_key(value):
    """Queued text as the user sees it, for matching client-sent copies.

    Queue rows carry a sender-attribution header line; the browser renders,
    steers and cancels the text without it, so compare header-free text.
    """
    import sender_envelope as attribution
    return attribution.strip_header(str(value or "")).strip()


_RELAY_LABELS = {
    "wt-deliver": "WatchTower",
    "ccc-inject": "ccc send",
}


def _queued_origin(value):
    """Who sent a queued row that did not come from the dashboard composer.

    Composer input carries no sender header; peer sessions, WatchTower and
    services do. Returns None for header-less (composer) text so the tray
    can tell the two apart.
    """
    import sender_envelope as attribution
    raw = str(value or "")
    if attribution.COMPACT not in raw and attribution.HEADER not in raw:
        return None
    try:
        attr = attribution.from_text(raw)
    except Exception:
        attr = None
    if not attr:
        return None
    author = attr.get("author") or {}
    vias = []
    for hop in attr.get("relay") or []:
        via = str((hop or {}).get("via") or "")
        label = _RELAY_LABELS.get(via, via)
        if label and label not in vias:
            vias.append(label)
    reply = attr.get("reply_to") or {}
    return {
        "kind": str(author.get("kind") or "unknown"),
        "id": str(author.get("id") or ""),
        "name": str(author.get("name_at_send") or ""),
        "engine": str(author.get("engine") or ""),
        "via": vias,
        "msg_id": str(attr.get("message_id") or ""),
        "reply": str(reply.get("addr") or ""),
    }


def _new_pending_entry(text, *, attr=None):
    """A queue row for a message being enqueued right now.

    Only enqueue sites call this; decode paths rebuild rows with the id they
    already carry. A row created while a send is being routed takes that
    send's delivery_id, so the browser can match the queued card to the echo
    it already painted (ccc_server/delivery.py).
    """
    if isinstance(text, (_PendingInputEntry, _PendingInputHandoff)):
        return text
    from ccc_server import delivery as _delivery
    return _PendingInputEntry(text, _delivery.adopt(text), attr=attr)


class _PendingInputEntry(str):
    """String-compatible durable queue row with stable plain-entry identity."""

    def __new__(cls, text, pending_id=None, attr=None):
        value = super().__new__(cls, str(text or ""))
        value.pending_id = str(pending_id or uuid.uuid4())
        import sender_envelope as attribution
        value.attr = attr or getattr(text, "attr", None) or attribution.current()
        return value


def _decode_pending_queue_item(item):
    if isinstance(item, dict):
        pending_id = str(item.get("id") or "").strip()
        text = item.get("text")
        if pending_id and isinstance(text, str):
            return _PendingInputEntry(text, pending_id)
        return None
    if isinstance(item, str):
        return _PendingInputEntry(item)
    return None


def _pending_text_fingerprint(text):
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def _pending_safe_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return int(default)


def _pending_sidecar_valid_for_payload(sidecar, payload):
    if (
        not isinstance(sidecar, dict)
        or _pending_safe_int(sidecar.get("version"), 0) != 2
        or not isinstance(sidecar.get("resume_queue"), dict)
        or not isinstance(sidecar.get("terminal_queue"), dict)
    ):
        return False
    seen = set()
    for field in ("resume_queue", "terminal_queue"):
        queue_map = payload.get(field)
        if not isinstance(queue_map, dict):
            return False
        id_map = sidecar[field]
        for sid, rows in queue_map.items():
            metadata = id_map.get(sid)
            if not isinstance(rows, list) or not isinstance(metadata, list):
                return False
            if len(rows) != len(metadata):
                return False
            for row, meta in zip(rows, metadata):
                text = row.get("text") if isinstance(row, dict) else row
                if not isinstance(text, str) or not isinstance(meta, dict):
                    return False
                pending_id = str(meta.get("id") or "")
                if (
                    not pending_id
                    or pending_id in seen
                    or meta.get("fingerprint") != _pending_text_fingerprint(text)
                ):
                    return False
                seen.add(pending_id)
    return True


def _decode_pending_queue(
    items, pending_ids=None, seen_ids=None, *, sidecar_version=0,
):
    seen_ids = seen_ids if seen_ids is not None else set()
    rows = []
    for item in items:
        decoded = _decode_pending_queue_item(item)
        if decoded is not None:
            rows.append(str(decoded))
    metadata = pending_ids if isinstance(pending_ids, list) else []
    valid = len(rows) == len(items)
    candidate_ids = []
    if valid and sidecar_version == 2 and len(metadata) == len(rows):
        for text, meta in zip(rows, metadata):
            if not isinstance(meta, dict):
                valid = False
                break
            pending_id = str(meta.get("id") or "").strip()
            fingerprint = str(meta.get("fingerprint") or "")
            if (
                not pending_id
                or fingerprint != _pending_text_fingerprint(text)
                or pending_id in seen_ids
                or pending_id in candidate_ids
            ):
                valid = False
                break
            candidate_ids.append(pending_id)
    elif valid and sidecar_version == 1 and len(metadata) == len(rows):
        candidate_ids = [str(pending_id or "").strip() for pending_id in metadata]
        valid = bool(
            all(candidate_ids)
            and len(set(candidate_ids)) == len(candidate_ids)
            and not (set(candidate_ids) & seen_ids)
        )
    elif valid and items and all(isinstance(item, dict) for item in items):
        candidate_ids = [str(item.get("id") or "").strip() for item in items]
        valid = bool(
            all(candidate_ids)
            and len(set(candidate_ids)) == len(candidate_ids)
            and not (set(candidate_ids) & seen_ids)
        )
    else:
        valid = False
    if not valid:
        candidate_ids = [str(uuid.uuid4()) for _ in rows]
    decoded_items = [
        _PendingInputEntry(text, pending_id, attr=(metadata[index].get("attr") if valid and sidecar_version == 2 else None))
        for index, (text, pending_id) in enumerate(zip(rows, candidate_ids))
    ]
    seen_ids.update(candidate_ids)
    return decoded_items, (not valid or sidecar_version != 2 or any(
        isinstance(item, dict) for item in items
    ))


def _auto_resume_barrier_path():
    return _core.PENDING_INPUTS_FILE.with_suffix(".auto-resume.lock")


def _pending_inputs_file_lock_path():
    return _core.PENDING_INPUTS_FILE.with_suffix(".lock")


def _pending_inputs_metadata_backup_path():
    return _core.PENDING_INPUTS_FILE.with_suffix(".metadata.json")


def _pending_primary_conflict_dir():
    return _core.PENDING_INPUTS_FILE.with_suffix(".conflicts")


def _serialize_pending_conflict_item(item):
    value = {"text": str(item)}
    pending_id = getattr(item, "pending_id", None)
    handoff_id = getattr(item, "handoff_id", None)
    if pending_id:
        value["pending_id"] = str(pending_id)
    if handoff_id:
        value.update({
            "handoff_id": str(handoff_id),
            "handoff_path": str(getattr(item, "handoff_path", "") or ""),
            "handoff_front": bool(getattr(item, "handoff_front", False)),
        })
    return value


def _validate_pending_primary_conflict(record):
    if not isinstance(record, dict):
        return None
    body = dict(record)
    integrity = str(body.pop("integrity", "") or "")
    expected_integrity = hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    if integrity != expected_integrity or _pending_safe_int(
        body.get("version"), 0
    ) != 2:
        return None
    affected = body.get("affected_sessions")
    if (
        not isinstance(affected, list)
        or not affected
        or len(set(affected)) != len(affected)
        or any(not isinstance(sid, str) or not sid for sid in affected)
    ):
        return None
    intended_json = body.get("intended_json")
    if not isinstance(intended_json, str):
        return None
    intended_hash = hashlib.sha256(intended_json.encode("utf-8")).hexdigest()
    if intended_hash != body.get("intended_hash"):
        return None
    try:
        payload = json.loads(intended_json)
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    if intended_json != json.dumps(payload, indent=2, sort_keys=True):
        return None
    for field in (
        "resume_queue", "terminal_queue", "devin_steers",
        "auto_resume_opt_in", "applied_claim_journal_ids",
        "pending_queue_revisions",
    ):
        if not isinstance(payload.get(field), dict):
            return None
    if not _pending_sidecar_valid_for_payload(
        payload.get("pending_entry_ids"), payload,
    ):
        return None
    for field in ("resume_queue", "terminal_queue"):
        if any(not isinstance(sid, str) or not sid for sid in payload[field]):
            return None
    if any(
        not isinstance(sid, str) or not sid
        or not isinstance(text, str) or not text
        for sid, text in payload["devin_steers"].items()
    ):
        return None
    if any(
        not isinstance(sid, str) or not sid or value is not True
        for sid, value in payload["auto_resume_opt_in"].items()
    ):
        return None
    if any(
        not isinstance(journal_id, str) or not journal_id
        or not isinstance(created, int) or isinstance(created, bool) or created < 0
        for journal_id, created in payload["applied_claim_journal_ids"].items()
    ):
        return None
    revisions = payload["pending_queue_revisions"]
    if any(not isinstance(revisions.get(field), dict) for field in (
        "resume_queue", "terminal_queue",
    )):
        return None
    for field in ("resume_queue", "terminal_queue"):
        if any(
            not isinstance(sid, str) or not sid
            or not isinstance(revision, int) or isinstance(revision, bool)
            or revision < 0
            for sid, revision in revisions[field].items()
        ):
            return None
    for field in ("base_hash", "observed_hash", "intended_hash"):
        value = body.get(field)
        if value is not None and not re.fullmatch(r"[0-9a-f]{64}", str(value)):
            return None
    body["intended_payload"] = payload
    body["integrity"] = integrity
    return body


def _load_pending_primary_conflicts():
    directory = _pending_primary_conflict_dir()
    try:
        paths = list(directory.glob("*.json"))
    except OSError:
        return
    loaded = {}
    for path in paths:
        try:
            record = json.loads(path.read_text())
            record = _validate_pending_primary_conflict(record)
            if record is None:
                raise ValueError("invalid primary conflict record")
            for sid in record["affected_sessions"]:
                loaded[str(sid)] = {
                    **record,
                    "session_id": str(sid),
                    "path": str(path),
                }
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            try:
                path.replace(path.with_suffix(".invalid"))
            except OSError:
                pass
    if loaded:
        with _pending_primary_conflicts_lock:
            _pending_primary_conflicts.update(loaded)
        newest = max(loaded.values(), key=lambda item: item["recorded_at"])
        _pending_metadata_backup_health.update({
            "durability_uncertain": True,
            "durability_error": newest["error"],
        })


def _pending_input_claim_journal_dir():
    return _core.PENDING_INPUT_HANDOFF_DIR / "claim-recovery"


@contextlib.contextmanager
def _pending_inputs_file_exclusive_lock():
    """Serialize pending-input read/modify/write across every CCC process."""
    with _pending_inputs_lock:
        depth = int(getattr(_pending_inputs_file_lock_local, "depth", 0) or 0)
        if depth:
            _pending_inputs_file_lock_local.depth = depth + 1
            try:
                yield
            finally:
                _pending_inputs_file_lock_local.depth = depth
            return
        lock_path = _pending_inputs_file_lock_path()
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        with open(lock_path, "a+") as lock_fh:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
            _pending_inputs_file_lock_local.depth = 1
            try:
                yield
            finally:
                try:
                    fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
                finally:
                    _pending_inputs_file_lock_local.depth = 0


def _empty_pending_inputs_payload():
    return {
        "resume_queue": {},
        "devin_steers": {},
        "terminal_queue": {},
        "auto_resume_opt_in": {},
        "applied_claim_journal_ids": {},
        "pending_entry_ids": {
            "version": 2,
            "generation": 0,
            "resume_queue": {},
            "terminal_queue": {},
        },
        "pending_queue_revisions": {
            "resume_queue": {},
            "terminal_queue": {},
        },
    }


def _read_pending_inputs_authority_unlocked(*, missing_is_empty):
    """Read and normalize one immutable primary-file authority snapshot.

    The raw digest and stat identity deliberately come from the same open file
    descriptor as the JSON bytes.  Callers must not compose an authority
    boundary from later path reads because a legacy writer can replace the
    pathname between observations.
    """
    _load_pending_primary_conflicts()
    try:
        with open(_core.PENDING_INPUTS_FILE, "rb") as primary_handle:
            primary_bytes = primary_handle.read()
            primary_stat = os.fstat(primary_handle.fileno())
        data = json.loads(primary_bytes)
    except FileNotFoundError:
        if not missing_is_empty:
            return None
        return {
            "payload": _empty_pending_inputs_payload(),
            "primary_hash": None,
            "primary_stat": None,
        }
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    payload = dict(data)
    primary_hash = hashlib.sha256(primary_bytes).hexdigest()
    primary_sidecar = payload.get("pending_entry_ids")
    primary_generation = (
        _pending_safe_int(primary_sidecar.get("generation"), 0)
        if _pending_sidecar_valid_for_payload(primary_sidecar, payload) else 0
    )
    backup_path = _pending_inputs_metadata_backup_path()
    backup_present = backup_path.exists()
    try:
        backup = json.loads(backup_path.read_text())
    except (OSError, json.JSONDecodeError):
        backup = None
    if isinstance(backup, dict):
        backup_integrity = str(backup.get("integrity") or "")
        backup_body = {
            key: backup.get(key)
            for key in ((
                "version", "generation", "pending_entry_ids",
                "applied_claim_journal_ids",
                "pending_queue_revisions",
                "primary_hash",
            ) if _pending_safe_int(backup.get("version"), 1) >= 3 else (
                "version", "generation", "pending_entry_ids",
                "applied_claim_journal_ids",
            ))
        }
        expected_integrity = hashlib.sha256(
            json.dumps(backup_body, sort_keys=True, separators=(",", ":")).encode(
                "utf-8"
            )
        ).hexdigest()
        if backup_integrity != expected_integrity:
            backup = None
    backup_generation = 0
    if isinstance(backup, dict):
        backup_sidecar = backup.get("pending_entry_ids")
        backup_generation = _pending_safe_int(backup.get("generation"), 0)
        backup_ledger = backup.get("applied_claim_journal_ids")
        primary_ledger = dict(
            payload.get("applied_claim_journal_ids")
            if isinstance(payload.get("applied_claim_journal_ids"), dict) else {}
        )
        for journal_id, created in (
            backup_ledger if isinstance(backup_ledger, dict) else {}
        ).items():
            primary_ledger[journal_id] = max(
                _pending_safe_int(primary_ledger.get(journal_id), 0),
                _pending_safe_int(created, 0),
            )
        payload["applied_claim_journal_ids"] = primary_ledger
        if (
            isinstance(backup_sidecar, dict)
            and backup_generation > primary_generation
            and backup_generation == _pending_safe_int(
                backup_sidecar.get("generation"), -1
            )
            and backup.get("primary_hash") == primary_hash
            and _pending_sidecar_valid_for_payload(backup_sidecar, payload)
        ):
            payload["pending_entry_ids"] = backup_sidecar
            backup_revisions = backup.get("pending_queue_revisions")
            if isinstance(backup_revisions, dict):
                payload["pending_queue_revisions"] = backup_revisions
    for field in (
        "resume_queue", "devin_steers", "terminal_queue",
        "auto_resume_opt_in", "applied_claim_journal_ids",
    ):
        value = payload.get(field)
        if value is None:
            payload[field] = {}
        elif not isinstance(value, dict):
            if field == "applied_claim_journal_ids":
                payload[field] = {}
            else:
                return None
    sidecar = payload.get("pending_entry_ids")
    if not isinstance(sidecar, dict):
        payload["pending_entry_ids"] = {
            "version": 2, "generation": 0,
            "resume_queue": {}, "terminal_queue": {},
        }
    else:
        sidecar["version"] = _pending_safe_int(sidecar.get("version"), 0)
        sidecar["generation"] = _pending_safe_int(
            sidecar.get("generation"), 0
        )
        if not isinstance(sidecar.get("resume_queue"), dict):
            sidecar["resume_queue"] = {}
        if not isinstance(sidecar.get("terminal_queue"), dict):
            sidecar["terminal_queue"] = {}
    revisions = payload.get("pending_queue_revisions")
    if not isinstance(revisions, dict):
        revisions = {}
        payload["pending_queue_revisions"] = revisions
    for field in ("resume_queue", "terminal_queue"):
        if not isinstance(revisions.get(field), dict):
            revisions[field] = {}
    backup_matches_primary = bool(
        isinstance(backup, dict)
        and backup.get("primary_hash") == primary_hash
    )
    if backup_present and not isinstance(backup, dict):
        _pending_metadata_backup_health.update({
            "degraded": True,
            "last_error": "metadata_backup_invalid",
            "last_error_at": time.time(),
            "primary_generation": primary_generation,
            "backup_generation": 0,
        })
    elif isinstance(backup, dict) and not backup_matches_primary:
        _pending_metadata_backup_health.update({
            "degraded": True,
            "last_error": "metadata_backup_stale",
            "last_error_at": time.time(),
            "primary_generation": primary_generation,
            "backup_generation": backup_generation,
        })
    elif isinstance(backup, dict):
        _pending_metadata_backup_health.update({
            "degraded": False,
            "last_error": None,
            "last_error_at": None,
            "primary_generation": primary_generation,
            "backup_generation": backup_generation,
        })
    return {
        "payload": payload,
        "primary_hash": primary_hash,
        "primary_stat": (
            primary_stat.st_ino,
            primary_stat.st_mtime_ns,
            primary_stat.st_size,
        ),
    }


def _read_pending_inputs_payload_unlocked(*, missing_is_empty):
    snapshot = _read_pending_inputs_authority_unlocked(
        missing_is_empty=missing_is_empty,
    )
    return snapshot["payload"] if snapshot is not None else None


def _pending_inputs_session_snapshot(session_id):
    with _core._pending_resume_lock:
        resume = list(_core._pending_resume_queue.get(session_id) or [])
        steer = _core._pending_devin_steers.get(session_id)
    with _core._pending_terminal_input_lock:
        terminal = list(_core._pending_terminal_input_queue.get(session_id) or [])
    with _core._auto_resume_opt_in_lock:
        opt_in = bool(_core._auto_resume_opt_in.get(session_id))
    return {
        "resume": resume,
        "terminal": terminal,
        "steer": steer,
        "opt_in": opt_in,
    }


def _repair_pending_entry_ids_for_session(session_id):
    seen = set()
    repaired = False
    for queue, lock in (
        (_core._pending_resume_queue, _core._pending_resume_lock),
        (_core._pending_terminal_input_queue, _core._pending_terminal_input_lock),
    ):
        with lock:
            items = queue.get(session_id) or []
            for index, item in enumerate(list(items)):
                if isinstance(item, _PendingInputHandoff):
                    stable_id = f"handoff:{item.handoff_id}"
                    if stable_id in seen:
                        continue
                    seen.add(stable_id)
                    continue
                entry = item if isinstance(item, _PendingInputEntry) else _PendingInputEntry(item)
                if entry.pending_id in seen:
                    entry = _PendingInputEntry(str(entry), attr=entry.attr)
                    repaired = True
                elif entry is not item:
                    repaired = True
                items[index] = entry
                seen.add(entry.pending_id)
    return repaired


@contextlib.contextmanager
def _auto_resume_exclusive_lock():
    """Cross-process barrier for auto-resume queueing, delivery, and cancel.

    A successful cancellation cannot overlap an unattended ``continue``
    write or delivery. Real user text never takes this lock.
    """
    with _auto_resume_barrier_thread_lock:
        depth = int(getattr(_auto_resume_barrier_local, "depth", 0) or 0)
        if depth:
            _auto_resume_barrier_local.depth = depth + 1
            try:
                yield
            finally:
                _auto_resume_barrier_local.depth = depth
            return
        lock_path = _auto_resume_barrier_path()
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        with open(lock_path, "a+") as lock_fh:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
            _auto_resume_barrier_local.depth = 1
            try:
                yield
            finally:
                _auto_resume_barrier_local.depth = 0
                fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)


def _deliver_with_auto_resume_barrier(session_id, text, deliver):
    """Run an unattended delivery only while its durable permission is live."""
    if not _is_unattended_auto_continue(text):
        return deliver()
    try:
        with _core._codex_queue_pump_lock(session_id), \
             _core._auto_resume_exclusive_lock():
            if not _core._is_auto_resume_opted_in(session_id):
                return {"ok": True, "delivered": False, "disabled": True}
            return deliver()
    except OSError:
        # Fail closed. A missing safety lock must never turn into a send.
        return {"ok": True, "delivered": False, "disabled": True}


def _acquire_pending_inputs_watcher_lock(lock_path):
    """Return an exclusive process-wide watcher lock, or None when owned."""
    handle = None
    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(lock_path, "a+")
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return handle
    except OSError:
        if handle is not None:
            handle.close()
        return None


def _is_unattended_auto_continue(text):
    """Legacy bare markers require opt-in unless dashboard attribution proves a typed send."""
    if str(text or "").strip().lower() != "continue":
        return False
    attr = getattr(text, "attr", None) or {}
    return not _is_typed_dashboard_continue(text, attr)


def _is_typed_dashboard_continue(text, attr):
    import sender_envelope as attribution

    if str(text or "").strip().lower() != "continue" or not isinstance(attr, dict):
        return False
    author = attr.get("author")
    evidence = attr.get("evidence")
    return (
        isinstance(author, dict)
        and isinstance(evidence, dict)
        and author.get("kind") == "human"
        and evidence.get("source") == "dashboard"
        and evidence.get("text_digest") == attribution.prompt_digest(text)
    )


def _drop_unattended_auto_continues(queue):
    """Remove lone ``continue`` items from a pending-input list in place."""
    if not isinstance(queue, list):
        return False
    kept = [item for item in queue if not _is_unattended_auto_continue(item)]
    if kept == list(queue):
        return False
    queue[:] = kept
    return True


def _load_pending_inputs():
    """Load pending queues from PENDING_INPUTS_FILE into memory."""
    global _pending_resume_queue, _pending_terminal_input_queue, _pending_devin_steers
    try:
        with _pending_inputs_file_exclusive_lock():
            data = _read_pending_inputs_payload_unlocked(missing_is_empty=False)
    except OSError:
        return
    if data is None:
        return
    stripped = False
    stripped_sessions = set()
    object_migration_sessions = set()
    id_dirty_sessions = set()
    id_sidecar = data.get("pending_entry_ids") or {}
    sidecar_version = _pending_safe_int(id_sidecar.get("version"), 0)
    resume_ids = id_sidecar.get("resume_queue") or {}
    terminal_ids = id_sidecar.get("terminal_queue") or {}
    seen_by_sid = {}
    decoded_resume = {}
    decoded_terminal = {}
    for sid, items in (data.get("resume_queue") or {}).items():
        if isinstance(items, list):
            decoded, dirty = _decode_pending_queue(
                items, resume_ids.get(sid), seen_by_sid.setdefault(str(sid), set()),
                sidecar_version=sidecar_version,
            )
            decoded_resume[sid] = decoded
            if dirty:
                id_dirty_sessions.add(str(sid))
    for sid, items in (data.get("terminal_queue") or {}).items():
        if isinstance(items, list):
            decoded, dirty = _decode_pending_queue(
                items, terminal_ids.get(sid), seen_by_sid.setdefault(str(sid), set()),
                sidecar_version=sidecar_version,
            )
            decoded_terminal[sid] = decoded
            if dirty:
                id_dirty_sessions.add(str(sid))
    for field in ("resume_queue", "terminal_queue"):
        queues = data.get(field)
        if isinstance(queues, dict):
            for sid, items in queues.items():
                if isinstance(items, list) and any(isinstance(item, dict) for item in items):
                    object_migration_sessions.add(str(sid))
    with _core._pending_resume_lock:
        rq = data.get("resume_queue")
        if isinstance(rq, dict):
            _core._pending_resume_queue.update(decoded_resume)
        empty = []
        for sid, queue in list(_core._pending_resume_queue.items()):
            if _drop_unattended_auto_continues(queue):
                stripped = True
                stripped_sessions.add(sid)
            if not queue:
                empty.append(sid)
        for sid in empty:
            _core._pending_resume_queue.pop(sid, None)
        for sid in list(_core._pending_resume_queue):
            if _core._is_devin_cli_session(sid):
                _core._dedupe_devin_resume_queue_unlocked(sid)
        steers = data.get("devin_steers")
        if isinstance(steers, dict):
            _core._pending_devin_steers.update({
                str(sid): str(text)
                for sid, text in steers.items()
                if str(sid) and isinstance(text, str) and text
            })
    with _core._pending_terminal_input_lock:
        tq = data.get("terminal_queue")
        if isinstance(tq, dict):
            _core._pending_terminal_input_queue.update(decoded_terminal)
        empty = []
        for sid, queue in list(_core._pending_terminal_input_queue.items()):
            if _drop_unattended_auto_continues(queue):
                stripped = True
                stripped_sessions.add(sid)
            if not queue:
                empty.append(sid)
        for sid in empty:
            _core._pending_terminal_input_queue.pop(sid, None)
    with _core._auto_resume_opt_in_lock:
        flags = data.get("auto_resume_opt_in")
        if isinstance(flags, dict):
            _core._auto_resume_opt_in.update({
                str(sid): True
                for sid, v in flags.items()
                if v and not _core._is_session_auto_resume_disabled(sid)
            })
    if stripped:
        for sid in stripped_sessions:
            cleanup = _core._apply_pending_input_operations(sid, [
                {"field": "resume", "action": "drop_unattended"},
                {"field": "terminal", "action": "drop_unattended"},
            ])
            if not cleanup.get("ok"):
                print(f"  [pending-inputs] stale auto-continue cleanup failed: {sid}")
    for sid in (object_migration_sessions | id_dirty_sessions) - stripped_sessions:
        def migrate_legacy(sid=sid):
            if _core._is_devin_cli_session(sid):
                _core._dedupe_devin_resume_queue_unlocked(sid)
            return True

        migration = _core._mutate_pending_inputs({sid}, migrate_legacy)
        if not migration.get("ok"):
            print(f"  [pending-inputs] legacy queue migration failed: {sid}")
    _core._recover_pending_input_claim_journals()


def _write_pending_input_claim_journal(claim):
    if not isinstance(claim, dict):
        return "failed"
    item = claim.get("item")
    created_ns = int(claim.get("journal_created_ns") or time.time_ns())
    claim["journal_created_ns"] = created_ns
    claim_sequence = int(claim.get("claim_sequence") or time.monotonic_ns())
    claim["claim_sequence"] = claim_sequence
    if not getattr(item, "handoff_id", None) and not getattr(item, "pending_id", None):
        item = _PendingInputEntry(str(item))
        claim["item"] = item
    identity = {
        "session_id": str(claim.get("session_id") or ""),
        "queue_name": str(claim.get("queue_name") or "resume"),
        "index": int(claim.get("index") or 0),
        "text": str(item or ""),
        "pending_id": getattr(item, "pending_id", None),
        "handoff_id": getattr(item, "handoff_id", None),
        "handoff_front": getattr(item, "handoff_front", None),
        "created_ns": created_ns,
        "claim_sequence": claim_sequence,
    }
    journal_id = hashlib.sha256(
        json.dumps(identity, sort_keys=True).encode("utf-8")
    ).hexdigest()
    payload = {
        "version": 3,
        "id": journal_id,
        **identity,
        "handoff_path": str(getattr(item, "handoff_path", "") or ""),
        **({"attr": item.attr} if getattr(item, "attr", None) else {}),
    }
    if not payload["session_id"] or not payload["text"]:
        return "failed"
    directory = _pending_input_claim_journal_dir()
    tmp = None
    try:
        with _pending_inputs_file_exclusive_lock():
            authority = _read_pending_inputs_payload_unlocked(missing_is_empty=True)
        if journal_id in ((authority or {}).get("applied_claim_journal_ids") or {}):
            return "applied"
        directory.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".claim-", suffix=".tmp", dir=directory)
        tmp = Path(tmp_name)
        with os.fdopen(fd, "w") as handle:
            json.dump(payload, handle, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, directory / f"{payload['id']}.json")
        directory_fd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
        return "journaled"
    except OSError:
        return "failed"
    finally:
        if tmp is not None and tmp.exists():
            tmp.unlink(missing_ok=True)


def _validate_pending_claim_journal(path, payload):
    try:
        if not isinstance(payload, dict):
            raise ValueError
        version = int(payload.get("version") or 1)
        stat_ns = path.stat().st_mtime_ns
        identity = {
            "session_id": str(payload.get("session_id") or ""),
            "queue_name": str(payload.get("queue_name") or ""),
            "index": int(payload.get("index")),
            "text": str(payload.get("text") or ""),
            "pending_id": payload.get("pending_id"),
            "handoff_id": payload.get("handoff_id"),
            "handoff_front": payload.get("handoff_front"),
            "created_ns": int(payload.get("created_ns") or stat_ns),
            "claim_sequence": int(payload.get("claim_sequence") or stat_ns),
        }
        journal_id = str(payload.get("id") or "")
        candidate_identities = [dict(identity)]
        without_pending = dict(identity)
        without_pending.pop("pending_id", None)
        candidate_identities.append(without_pending)
        without_front = dict(without_pending)
        without_front.pop("handoff_front", None)
        candidate_identities.append(without_front)
        eighth_wave_identity = dict(without_front)
        eighth_wave_identity.pop("claim_sequence", None)
        candidate_identities.append(eighth_wave_identity)
        expected_ids = {
            hashlib.sha256(
                json.dumps(candidate, sort_keys=True).encode("utf-8")
            ).hexdigest()
            for candidate in candidate_identities
        }
        legacy_uuid = False
        try:
            legacy_uuid = str(uuid.UUID(journal_id)) == journal_id
        except (ValueError, AttributeError):
            pass
        if (
            version not in (1, 2, 3)
            or not identity["session_id"]
            or identity["queue_name"] not in ("resume", "terminal")
            or identity["index"] < 0
            or not identity["text"]
            or identity["created_ns"] <= 0
            or identity["claim_sequence"] <= 0
            or (journal_id not in expected_ids and not (version == 1 and legacy_uuid))
            or path.stem != journal_id
            or (
                version >= 3
                and identity["handoff_id"] is not None
                and not isinstance(identity["handoff_front"], bool)
            )
        ):
            raise ValueError
        payload["version"] = version
        payload["created_ns"] = identity["created_ns"]
        payload["claim_sequence"] = identity["claim_sequence"]
        if not identity["handoff_id"] and not identity["pending_id"]:
            payload["pending_id"] = str(uuid.uuid5(
                uuid.NAMESPACE_URL, f"ccc-pending-journal:{journal_id}",
            ))
        return payload
    except (TypeError, ValueError):
        try:
            path.replace(path.with_suffix(".invalid"))
        except OSError:
            pass
        return None


def _keep_pending_input_claim_in_memory(claim):
    if not isinstance(claim, dict):
        return False
    sid = str(claim.get("session_id") or "")
    queue_name = str(claim.get("queue_name") or "resume")
    item = claim.get("item")
    if not sid or queue_name not in ("resume", "terminal") or item is None:
        return False
    queue, lock = (
        (_core._pending_resume_queue, _core._pending_resume_lock)
        if queue_name == "resume"
        else (_core._pending_terminal_input_queue, _core._pending_terminal_input_lock)
    )
    with _core._codex_queue_pump_lock(sid):
        stable_id = (
            getattr(item, "handoff_id", None)
            or getattr(item, "pending_id", None)
        )
        existing_ids = set()
        for existing_queue, existing_lock in (
            (_core._pending_resume_queue, _core._pending_resume_lock),
            (_core._pending_terminal_input_queue, _core._pending_terminal_input_lock),
        ):
            with existing_lock:
                existing_ids.update(
                    getattr(existing, "handoff_id", None)
                    or getattr(existing, "pending_id", None)
                    for existing in (existing_queue.get(sid) or [])
                )
        with lock:
            items = queue.setdefault(sid, [])
            if stable_id and stable_id in existing_ids:
                already_present = True
            else:
                items.insert(
                    min(max(int(claim.get("index") or 0), 0), len(items)), item,
                )
                already_present = False
        with _pending_input_recovery_registry_lock:
            claims = _pending_input_recovery_registry.setdefault(sid, [])
            identity = (
                claim.get("queue_name"), claim.get("claim_sequence"),
                getattr(item, "handoff_id", None),
                getattr(item, "pending_id", None), str(item),
            )
            if not any((
                existing.get("queue_name"), existing.get("claim_sequence"),
                getattr(existing.get("item"), "handoff_id", None),
                getattr(existing.get("item"), "pending_id", None),
                str(existing.get("item")),
            ) == identity for existing in claims):
                claims.append(dict(claim))
    return True


def _pending_input_recovery_blocked(session_id):
    with _pending_primary_conflicts_lock:
        if _pending_primary_conflicts.get(session_id):
            return True
    with _pending_input_recovery_registry_lock:
        if _pending_input_recovery_registry.get(session_id):
            return True
    directory = _pending_input_claim_journal_dir()
    for path in directory.glob("*.json"):
        try:
            payload = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            try:
                path.replace(path.with_suffix(".invalid"))
            except OSError:
                pass
            continue
        payload = _validate_pending_claim_journal(path, payload)
        if payload is None:
            continue
        if str(payload.get("session_id") or "") == str(session_id):
            return True
    return False


def _pending_input_recovery_status(session_id):
    with _pending_primary_conflicts_lock:
        primary_conflict = _pending_primary_conflicts.get(session_id)
        primary_conflict_count = int(primary_conflict is not None)
        primary_conflict_volatile_count = int(
            primary_conflict is not None and not primary_conflict.get("path")
        )
    with _pending_input_recovery_registry_lock:
        volatile_count = len(
            _pending_input_recovery_registry.get(session_id) or []
        )
    blocked = _pending_input_recovery_blocked(session_id)
    conflict_details = []
    if primary_conflict is not None:
        try:
            with _pending_inputs_file_exclusive_lock():
                current_authority = _read_pending_inputs_authority_unlocked(
                    missing_is_empty=True,
                )
            current_hash = current_authority.get("primary_hash")
        except (AttributeError, OSError):
            current_hash = None
        conflict_details.append({
            "affected_sessions": list(
                primary_conflict.get("affected_sessions") or [session_id]
            ),
            "durable": bool(primary_conflict.get("path")),
            "volatile": not bool(primary_conflict.get("path")),
            "base_hash": primary_conflict.get("base_hash"),
            "observed_hash": primary_conflict.get("observed_hash"),
            "intended_hash": primary_conflict.get("intended_hash"),
            "current_hash": current_hash,
            "created_at": primary_conflict.get("recorded_at"),
            "resolution_options": ["accept_intended", "accept_current"],
        })
    writer_compatibility = _pending_writer_compatibility_status()
    return {
        "blocked": blocked,
        "volatile_claims": volatile_count,
        "primary_conflicts": primary_conflict_count,
        "primary_conflicts_volatile": primary_conflict_volatile_count,
        "recovery_volatile": (
            volatile_count > 0 or primary_conflict_volatile_count > 0
        ),
        "restart_safe": (
            volatile_count == 0 and primary_conflict_volatile_count == 0
        ),
        "pending_schema_version": 2,
        "pending_cas_protocol": _PENDING_INPUT_CAS_PROTOCOL,
        "writer_compatibility": writer_compatibility,
        "conflict_details": conflict_details,
        "metadata_backup": dict(_pending_metadata_backup_health),
    }


def _clear_pending_primary_conflict(record):
    path_value = record.get("path")
    if path_value:
        path = Path(path_value)
        try:
            path.unlink(missing_ok=True)
            directory_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except OSError:
            return False
    affected = set(record.get("affected_sessions") or [])
    if not affected and record.get("session_id"):
        affected.add(str(record["session_id"]))
    with _pending_primary_conflicts_lock:
        for sid in affected:
            current = _pending_primary_conflicts.get(sid)
            if current is not None and (
                not path_value or current.get("path") == path_value
            ):
                _pending_primary_conflicts.pop(sid, None)
        unresolved = bool(_pending_primary_conflicts)
    if not unresolved:
        _pending_metadata_backup_health.update({
            "durability_uncertain": False,
            "durability_error": None,
        })
    return True


def _replace_pending_primary_bytes_unlocked(intended_bytes, expected_hash):
    """CAS-replace primary with exact bytes while the global lock is held."""
    current = _read_pending_inputs_authority_unlocked(missing_is_empty=True)
    if current is None or current.get("primary_hash") != expected_hash:
        return {"ok": False, "code": "pending_input_authority_conflict"}
    tmp_path = None
    try:
        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{_core.PENDING_INPUTS_FILE.name}.",
            suffix=".reconcile.tmp", dir=_core.PENDING_INPUTS_FILE.parent,
        )
        tmp_path = Path(tmp_name)
        with os.fdopen(fd, "wb") as handle:
            handle.write(intended_bytes)
            handle.flush()
            os.fsync(handle.fileno())
        latest = _read_pending_inputs_authority_unlocked(missing_is_empty=True)
        if latest is None or latest.get("primary_hash") != expected_hash:
            return {"ok": False, "code": "pending_input_authority_conflict"}
        os.replace(tmp_path, _core.PENDING_INPUTS_FILE)
        tmp_path = None
        directory_fd = os.open(_core.PENDING_INPUTS_FILE.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
        with open(_core.PENDING_INPUTS_FILE, "rb") as handle:
            readback = handle.read()
        intended_hash = hashlib.sha256(intended_bytes).hexdigest()
        if hashlib.sha256(readback).hexdigest() != intended_hash:
            return {
                "ok": False,
                "code": "pending_primary_commit_uncertain",
            }
        return {"ok": True, "primary_hash": intended_hash}
    except OSError as exc:
        return {"ok": False, "code": "pending_input_persist_failed", "error": str(exc)}
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


def _reconcile_pending_primary_conflict(session_id, resolution=None):
    """Resolve a primary commit conflict under affected-session/global CAS."""
    sid = str(session_id or "").strip()
    if not sid or resolution not in (None, "accept_intended", "accept_current"):
        return {"ok": False, "code": "invalid_conflict_resolution"}
    _load_pending_primary_conflicts()
    with _pending_primary_conflicts_lock:
        initial = _pending_primary_conflicts.get(sid)
        record = dict(initial) if initial else None
    if record is None:
        return {"ok": True, "resolution": "no_conflict"}
    affected = set(record.get("affected_sessions") or [sid])
    with contextlib.ExitStack() as ownership:
        for affected_sid in sorted(affected):
            ownership.enter_context(_core._codex_queue_pump_lock(affected_sid))
        with _pending_inputs_file_exclusive_lock():
            with _pending_primary_conflicts_lock:
                current_record = _pending_primary_conflicts.get(sid)
                if current_record is None or current_record.get("intended_hash") != (
                    record.get("intended_hash")
                ):
                    return {"ok": False, "code": "pending_input_authority_conflict"}
            authority = _read_pending_inputs_authority_unlocked(
                missing_is_empty=True,
            )
            current_hash = authority.get("primary_hash") if authority else None
            intended_hash = record.get("intended_hash")
            base_hash = record.get("base_hash")
            if current_hash == intended_hash:
                chosen = "commit_won"
            elif resolution == "accept_current":
                chosen = "accept_current"
            elif current_hash == base_hash or resolution == "accept_intended":
                intended_json = record.get("intended_json")
                validated = _validate_pending_primary_conflict({
                    key: value for key, value in record.items()
                    if key not in ("path", "session_id", "intended_payload")
                })
                if validated is None or not isinstance(intended_json, str):
                    return {"ok": False, "code": "invalid_primary_conflict"}
                written = _replace_pending_primary_bytes_unlocked(
                    intended_json.encode("utf-8"), current_hash,
                )
                if not written.get("ok"):
                    return written
                chosen = "accept_intended"
            else:
                return {
                    "ok": False,
                    "code": "pending_primary_commit_uncertain",
                    "resolution_required": True,
                    "base_hash": base_hash,
                    "intended_hash": intended_hash,
                    "current_hash": current_hash,
                    "resolution_options": ["accept_intended", "accept_current"],
                }
            if not _clear_pending_primary_conflict(record):
                return {
                    "ok": False,
                    "code": "pending_conflict_cleanup_failed",
                }
    return {"ok": True, "resolution": chosen}


def _retry_pending_input_recovery(session_id):
    with _pending_input_recovery_registry_lock:
        claims = list(_pending_input_recovery_registry.get(session_id) or [])
    if not claims:
        _core._recover_pending_input_claim_journals()
        return not _pending_input_recovery_blocked(session_id)
    def clear_registry():
        with _pending_input_recovery_registry_lock:
            current = _pending_input_recovery_registry.get(session_id) or []
            claim_ids = {id(claim) for claim in claims}
            kept = [claim for claim in current if id(claim) not in claim_ids]
            if kept:
                _pending_input_recovery_registry[session_id] = kept
            else:
                _pending_input_recovery_registry.pop(session_id, None)

    transaction = _core._mutate_pending_inputs(
        {session_id}, lambda: True, on_commit=clear_registry,
    )
    if transaction.get("ok"):
        _core._recover_pending_input_claim_journals()
        return not _pending_input_recovery_blocked(session_id)
    journaled_claims = [
        claim for claim in claims
        if _core._write_pending_input_claim_journal(claim) in ("journaled", "applied")
    ]
    if journaled_claims:
        with _core._codex_queue_pump_lock(session_id), \
             _pending_input_recovery_registry_lock:
            current = _pending_input_recovery_registry.get(session_id) or []
            completed_ids = {id(claim) for claim in journaled_claims}
            kept = [claim for claim in current if id(claim) not in completed_ids]
            if kept:
                _pending_input_recovery_registry[session_id] = kept
            else:
                _pending_input_recovery_registry.pop(session_id, None)
        _core._recover_pending_input_claim_journals()
    return not _pending_input_recovery_blocked(session_id)


def _recover_pending_input_claim_journals():
    directory = _pending_input_claim_journal_dir()
    try:
        paths = sorted(directory.glob("*.json"))
    except OSError:
        return 0
    records = []
    for path in paths:
        try:
            payload = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            try:
                path.replace(path.with_suffix(".invalid"))
            except OSError:
                pass
            continue
        payload = _validate_pending_claim_journal(path, payload)
        if payload is None:
            continue
        try:
            claim_sequence = int(payload.get("claim_sequence"))
            created_ns = int(payload.get("created_ns"))
            if claim_sequence <= 0 or created_ns <= 0:
                raise ValueError
        except (TypeError, ValueError):
            try:
                path.replace(path.with_suffix(".invalid"))
            except OSError:
                pass
            continue
        records.append((claim_sequence, str(payload.get("id")), path, payload))
    recovered = 0
    for _, _, path, payload in sorted(
        records, reverse=True, key=lambda row: (row[0], row[1]),
    ):
        sid = str(payload.get("session_id") or "")
        queue_name = str(payload.get("queue_name") or "resume")
        text = str(payload.get("text") or "")
        if not sid or queue_name not in ("resume", "terminal") or not text:
            continue
        handoff_id = payload.get("handoff_id")
        if handoff_id:
            try:
                handoff_path = Path(payload.get("handoff_path") or "").resolve()
                handoff_root = _core.PENDING_INPUT_HANDOFF_DIR.resolve()
                source_handoff = _read_pending_input_handoff(handoff_path)
                if source_handoff is not None and payload.get("handoff_front") is None:
                    payload["handoff_front"] = bool(source_handoff["front"])
                valid_handoff = (
                    handoff_path.parent == handoff_root
                    and handoff_path.suffix == ".json"
                    and str(handoff_id) in handoff_path.name
                    and source_handoff is not None
                    and source_handoff["id"] == str(handoff_id)
                    and source_handoff["session_id"] == sid
                    and source_handoff["text"] == text
                    and queue_name == "terminal"
                    and isinstance(payload.get("handoff_front"), bool)
                    and bool(source_handoff["front"])
                    == bool(payload.get("handoff_front"))
                )
            except OSError:
                valid_handoff = False
            if not valid_handoff:
                try:
                    path.replace(path.with_suffix(".invalid"))
                except OSError as exc:
                    print(
                        f"  [pending-inputs] journal quarantine failed: {exc}",
                        flush=True,
                    )
                continue
        item = (
            _PendingInputHandoff(
                text, handoff_id, handoff_path,
                front=bool(payload.get("handoff_front")),
            )
            if handoff_id else _PendingInputEntry(
                text, payload.get("pending_id") or payload.get("id"),
                attr=payload.get("attr"),
            )
        )

        def restore():
            with _pending_inputs_file_exclusive_lock():
                authority = _read_pending_inputs_payload_unlocked(missing_is_empty=True)
            if str(payload.get("id")) in (
                (authority or {}).get("applied_claim_journal_ids") or {}
            ):
                return False
            queue, lock = (
                (_core._pending_resume_queue, _core._pending_resume_lock)
                if queue_name == "resume"
                else (_core._pending_terminal_input_queue, _core._pending_terminal_input_lock)
            )
            with lock:
                items = queue.setdefault(sid, [])
                if handoff_id and any(
                    getattr(existing, "handoff_id", None) == handoff_id
                    for existing in items
                ):
                    return False
                items.insert(min(max(int(payload.get("index") or 0), 0), len(items)), item)
                if handoff_id:
                    _core._pending_terminal_handoff_ids[handoff_id] = Path(
                        payload.get("handoff_path") or ""
                    )
                return True

        transaction = _core._mutate_pending_inputs(
            {sid}, restore, applied_journal_id=str(payload.get("id")),
        )
        if transaction.get("ok"):
            try:
                path.unlink(missing_ok=True)
            except OSError as exc:
                print(
                    f"  [pending-inputs] applied journal cleanup deferred: {exc}",
                    flush=True,
                )
            try:
                directory_fd = os.open(directory, os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
            except OSError:
                pass
            recovered += int(bool(transaction.get("value")))
    return recovered


def _refresh_pending_inputs_for_session(session_id):
    """Read/decode one session without implicitly repairing durable state."""
    session_id = str(session_id or "").strip()
    if not session_id:
        return False
    try:
        with _pending_inputs_file_exclusive_lock():
            authority = _read_pending_inputs_authority_unlocked(
                missing_is_empty=True,
            )
    except OSError:
        return False
    if authority is None:
        return False
    data = authority["payload"]
    resume_data = data.get("resume_queue")
    terminal_data = data.get("terminal_queue")
    steer_data = data.get("devin_steers")
    opt_in_data = data.get("auto_resume_opt_in")
    id_sidecar = data.get("pending_entry_ids") or {}
    sidecar_version = _pending_safe_int(id_sidecar.get("version"), 0)
    if not all(isinstance(value, dict) for value in (
        resume_data, terminal_data, steer_data, opt_in_data,
    )):
        return False

    resume_items = resume_data.get(session_id)
    seen_ids = set()
    resume_items, resume_ids_dirty = _decode_pending_queue(
        resume_items,
        (id_sidecar.get("resume_queue") or {}).get(session_id),
        seen_ids,
        sidecar_version=sidecar_version,
    ) if isinstance(resume_items, list) else ([], False)
    terminal_items = terminal_data.get(session_id)
    terminal_items, terminal_ids_dirty = _decode_pending_queue(
        terminal_items,
        (id_sidecar.get("terminal_queue") or {}).get(session_id),
        seen_ids,
        sidecar_version=sidecar_version,
    ) if isinstance(terminal_items, list) else ([], False)

    front_handoffs = []
    back_handoffs = []
    try:
        handoff_paths = sorted(_core.PENDING_INPUT_HANDOFF_DIR.glob("*.json"))
    except OSError:
        handoff_paths = []
    for handoff_path in handoff_paths:
        event = _read_pending_input_handoff(handoff_path)
        if event is None or event["session_id"] != session_id:
            continue
        item = _PendingInputHandoff(
            event["text"], event["id"], event["path"], front=event["front"],
        )
        (front_handoffs if event["front"] else back_handoffs).append(item)
        _core._pending_terminal_handoff_ids[event["id"]] = event["path"]

    with _core._pending_resume_lock:
        if resume_items:
            _core._pending_resume_queue[session_id] = resume_items
        else:
            _core._pending_resume_queue.pop(session_id, None)
        if steer_data.get(session_id):
            _core._pending_devin_steers[session_id] = steer_data[session_id]
        else:
            _core._pending_devin_steers.pop(session_id, None)
    with _core._pending_terminal_input_lock:
        refreshed_terminal = front_handoffs + terminal_items + back_handoffs
        if refreshed_terminal:
            _core._pending_terminal_input_queue[session_id] = refreshed_terminal
        else:
            _core._pending_terminal_input_queue.pop(session_id, None)
    with _core._auto_resume_opt_in_lock:
        if opt_in_data.get(session_id):
            _core._auto_resume_opt_in[session_id] = True
        else:
            _core._auto_resume_opt_in.pop(session_id, None)
    with _pending_input_recovery_registry_lock:
        recovery_claims = list(
            _pending_input_recovery_registry.get(session_id) or []
        )
    for claim in sorted(
        recovery_claims,
        key=lambda item: int(item.get("claim_sequence") or 0),
        reverse=True,
    ):
        queue, lock = (
            (_core._pending_resume_queue, _core._pending_resume_lock)
            if claim.get("queue_name") == "resume"
            else (_core._pending_terminal_input_queue, _core._pending_terminal_input_lock)
        )
        item = claim.get("item")
        stable_id = (
            getattr(item, "handoff_id", None)
            or getattr(item, "pending_id", None)
        )
        existing_ids = set()
        for existing_queue, existing_lock in (
            (_core._pending_resume_queue, _core._pending_resume_lock),
            (_core._pending_terminal_input_queue, _core._pending_terminal_input_lock),
        ):
            with existing_lock:
                existing_ids.update(
                    getattr(existing, "handoff_id", None)
                    or getattr(existing, "pending_id", None)
                    for existing in (existing_queue.get(session_id) or [])
                )
        if stable_id and stable_id in existing_ids:
            continue
        with lock:
            items = queue.setdefault(session_id, [])
            if getattr(item, "handoff_id", None) and any(
                getattr(existing, "handoff_id", None) == item.handoff_id
                for existing in items
            ):
                continue
            items.insert(
                min(max(int(claim.get("index") or 0), 0), len(items)), item,
            )
    return {
        "ok": True,
        "authority": authority,
        "ids_dirty": bool(resume_ids_dirty or terminal_ids_dirty),
    }


def _normalize_pending_session_ids(affected_session_ids):
    if isinstance(affected_session_ids, str):
        return {affected_session_ids}
    return {
        str(sid) for sid in affected_session_ids
        if sid is not None and str(sid)
    }


def _pending_authority_matches(snapshot, expected_authority):
    if not expected_authority:
        return True
    if snapshot.get("primary_hash") != expected_authority.get("primary_hash"):
        return False
    payload = snapshot.get("payload") or {}
    current_revisions = payload.get("pending_queue_revisions") or {}
    for field, expected_sessions in (
        expected_authority.get("revisions") or {}
    ).items():
        current_sessions = current_revisions.get(field) or {}
        for sid, expected_revision in (expected_sessions or {}).items():
            if _pending_safe_int(current_sessions.get(sid), 0) != _pending_safe_int(
                expected_revision, 0
            ):
                return False
    return True


def _pending_expected_authority(snapshot, affected):
    revisions = ((snapshot.get("payload") or {}).get(
        "pending_queue_revisions"
    ) or {})
    return {
        "primary_hash": snapshot.get("primary_hash"),
        "revisions": {
            field: {
                sid: _pending_safe_int((revisions.get(field) or {}).get(sid), 0)
                for sid in affected
            }
            for field in ("resume_queue", "terminal_queue")
        },
    }


def _pending_writer_compatibility_status():
    """Return current cross-process pending-input writer compatibility."""
    if os.environ.get("CCC_WORKER_PROCESS") == "1":
        return {
            "ok": True, "restart_required": False,
            "incompatible_writers": [],
        }
    incompatible = []
    try:
        state_root = _core.COMMAND_CENTER_STATE_DIR.resolve()
        pending_root = _core.PENDING_INPUTS_FILE.parent.resolve()
    except (AttributeError, OSError):
        state_root = pending_root = None
    try:
        worker = _core._get_worker_compat_cache()
    except (AttributeError, TypeError):
        worker = {}
    capabilities = set(worker.get("capabilities") or [])
    if (
        worker.get("reachable") is True
        and "engine-execution-v1" in capabilities
        and _PENDING_INPUT_CAS_CAPABILITY not in capabilities
    ):
        incompatible.append(
            f"worker:{worker.get('pid') or 'active'}"
        )
    if state_root is not None and pending_root == state_root:
        try:
            peers = _core._read_registry_pruned()
        except (AttributeError, OSError):
            peers = []
        for peer in peers:
            if not isinstance(peer, dict) or peer.get("pid") == os.getpid():
                continue
            if _pending_safe_int(peer.get("pending_input_protocol"), 0) < (
                _PENDING_INPUT_CAS_PROTOCOL
            ):
                incompatible.append(f"dashboard:{peer.get('pid') or 'active'}")
    return {
        "ok": not incompatible,
        "restart_required": bool(incompatible),
        "incompatible_writers": sorted(set(incompatible)),
    }


def _record_pending_primary_conflict(
    affected, intended_payload, intended_primary_bytes, base_hash,
    observed_hash, error,
):
    recorded_at = time.time()
    intended_json = intended_primary_bytes.decode("utf-8")
    intended_hash = hashlib.sha256(intended_primary_bytes).hexdigest()
    conflict_body = {
        "version": 2,
        "affected_sessions": sorted(affected),
        "base_hash": base_hash,
        "observed_hash": observed_hash,
        "intended_hash": intended_hash,
        "intended_json": intended_json,
        "error": str(error),
        "recorded_at": recorded_at,
    }
    conflict_record = {
        **conflict_body,
        "integrity": hashlib.sha256(
            json.dumps(
                conflict_body, sort_keys=True, separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest(),
    }
    with _pending_primary_conflicts_lock:
        for sid in affected:
            _pending_primary_conflicts[sid] = {
                **conflict_record,
                "session_id": sid,
                "intended_payload": intended_payload,
            }
    conflict_dir = _pending_primary_conflict_dir()
    conflict_tmp = None
    try:
        conflict_dir.mkdir(parents=True, exist_ok=True)
        conflict_id = hashlib.sha256(
            json.dumps(
                conflict_record, sort_keys=True, separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        conflict_fd, conflict_name = tempfile.mkstemp(
            prefix=".primary-conflict-", suffix=".tmp", dir=conflict_dir,
        )
        conflict_tmp = Path(conflict_name)
        with os.fdopen(conflict_fd, "w") as conflict_handle:
            json.dump(conflict_record, conflict_handle, sort_keys=True)
            conflict_handle.flush()
            os.fsync(conflict_handle.fileno())
        conflict_path = conflict_dir / f"{conflict_id}.json"
        os.replace(conflict_tmp, conflict_path)
        conflict_tmp = None
        directory_fd = os.open(conflict_dir, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
        with _pending_primary_conflicts_lock:
            for sid in affected:
                _pending_primary_conflicts[sid]["path"] = str(conflict_path)
    except OSError:
        # The in-memory record remains a fail-closed volatile fallback.
        pass
    finally:
        if conflict_tmp is not None:
            try:
                conflict_tmp.unlink(missing_ok=True)
            except OSError:
                pass
    _pending_metadata_backup_health.update({
        "durability_uncertain": True,
        "durability_error": str(error),
    })

def _persist_pending_inputs_current(
    affected, *, include_devin_steers=False, include_auto_resume=False,
    applied_journal_id=None, changed_queue_fields=None,
    expected_authority=None,
):
    for sid in affected:
        _repair_pending_entry_ids_for_session(sid)
    final = {sid: _pending_inputs_session_snapshot(sid) for sid in affected}
    tmp_path = None
    backup_tmp = None
    primary_committed = False
    try:
        with _pending_inputs_file_exclusive_lock():
            authority = _read_pending_inputs_authority_unlocked(
                missing_is_empty=True,
            )
            if authority is None:
                return False
            if not _pending_authority_matches(authority, expected_authority):
                return {
                    "ok": False,
                    "code": "pending_input_authority_conflict",
                }
            payload = authority["payload"]
            for sid in affected:
                resume_entries = [
                    item for item in final[sid]["resume"]
                    if not isinstance(item, _PendingInputHandoff)
                ]
                terminal_entries = [
                    item for item in final[sid]["terminal"]
                    if not isinstance(item, _PendingInputHandoff)
                ]
                resume_value = [str(item) for item in resume_entries]
                terminal_value = [str(item) for item in terminal_entries]
                for field, value in (
                    ("resume_queue", resume_value),
                    ("terminal_queue", terminal_value),
                ):
                    if value:
                        payload[field][sid] = value
                    else:
                        payload[field].pop(sid, None)
                id_sidecar = payload.setdefault("pending_entry_ids", {
                    "version": 2, "generation": 0,
                    "resume_queue": {}, "terminal_queue": {},
                })
                id_sidecar["version"] = 2
                id_sidecar["generation"] = max(
                    int(id_sidecar.get("generation") or 0) + 1,
                    time.time_ns(),
                )
                for field, entries in (
                    ("resume_queue", resume_entries),
                    ("terminal_queue", terminal_entries),
                ):
                    id_map = id_sidecar.setdefault(field, {})
                    if entries:
                        id_map[sid] = [{
                            "id": (
                                item.pending_id
                                if isinstance(item, _PendingInputEntry)
                                else _PendingInputEntry(item).pending_id
                            ),
                            "fingerprint": _pending_text_fingerprint(item),
                            **({"attr": item.attr} if getattr(item, "attr", None) else {}),
                        } for item in entries]
                    else:
                        id_map.pop(sid, None)
                if include_devin_steers:
                    if final[sid]["steer"]:
                        payload["devin_steers"][sid] = final[sid]["steer"]
                    else:
                        payload["devin_steers"].pop(sid, None)
                if include_auto_resume:
                    if final[sid]["opt_in"]:
                        payload["auto_resume_opt_in"][sid] = True
                    else:
                        payload["auto_resume_opt_in"].pop(sid, None)
                revisions = payload.setdefault("pending_queue_revisions", {
                    "resume_queue": {}, "terminal_queue": {},
                })
                for field in (changed_queue_fields or {}).get(sid, set()):
                    revision_map = revisions.setdefault(field, {})
                    revision_map[sid] = _pending_safe_int(
                        revision_map.get(sid), 0
                    ) + 1
            if applied_journal_id:
                ledger = payload.setdefault("applied_claim_journal_ids", {})
                ledger[str(applied_journal_id)] = time.time_ns()
                if len(ledger) > 512:
                    live_journals = {
                        path.stem
                        for path in _pending_input_claim_journal_dir().glob("*.json")
                    }
                    removable = sorted(
                        (
                            (int(created or 0), journal_id)
                            for journal_id, created in ledger.items()
                            if journal_id not in live_journals
                        )
                    )
                    for _, journal_id in removable[:max(0, len(ledger) - 512)]:
                        ledger.pop(journal_id, None)
            _core.PENDING_INPUTS_FILE.parent.mkdir(parents=True, exist_ok=True)
            intended_primary_bytes = json.dumps(
                payload, indent=2, sort_keys=True,
            ).encode("utf-8")
            intended_primary_hash = hashlib.sha256(
                intended_primary_bytes
            ).hexdigest()
            fd, tmp_name = tempfile.mkstemp(
                prefix=f".{_core.PENDING_INPUTS_FILE.name}.",
                suffix=".tmp", dir=_core.PENDING_INPUTS_FILE.parent,
            )
            tmp_path = Path(tmp_name)
            with os.fdopen(fd, "wb") as f:
                f.write(intended_primary_bytes)
                f.flush()
                os.fsync(f.fileno())
            if expected_authority:
                pre_replace_authority = _read_pending_inputs_authority_unlocked(
                    missing_is_empty=True,
                )
                if not _pending_authority_matches(
                    pre_replace_authority or {}, expected_authority,
                ):
                    return {
                        "ok": False,
                        "code": "pending_input_authority_conflict",
                    }
            os.replace(tmp_path, _core.PENDING_INPUTS_FILE)
            tmp_path = None
            directory_fsync_error = None
            try:
                primary_directory_fd = os.open(
                    _core.PENDING_INPUTS_FILE.parent, os.O_RDONLY
                )
                try:
                    os.fsync(primary_directory_fd)
                finally:
                    os.close(primary_directory_fd)
                with _pending_primary_conflicts_lock:
                    unresolved_primary_conflict = bool(
                        _pending_primary_conflicts
                    )
                if not unresolved_primary_conflict:
                    _pending_metadata_backup_health.update({
                        "durability_uncertain": False,
                        "durability_error": None,
                    })
            except OSError as fsync_error:
                directory_fsync_error = fsync_error
            try:
                with open(_core.PENDING_INPUTS_FILE, "rb") as readback_handle:
                    readback_bytes = readback_handle.read()
                    os.fstat(readback_handle.fileno())
                readback_hash = hashlib.sha256(readback_bytes).hexdigest()
            except OSError as readback_error:
                readback_hash = None
                conflict_error = readback_error
            else:
                conflict_error = "primary readback did not match intended commit"
            if readback_hash != intended_primary_hash:
                _record_pending_primary_conflict(
                    affected,
                    payload,
                    intended_primary_bytes,
                    authority.get("primary_hash"),
                    readback_hash,
                    conflict_error,
                )
                return {
                    "ok": False,
                    "code": "pending_primary_commit_uncertain",
                    "committed": True,
                }
            if directory_fsync_error is not None:
                _pending_metadata_backup_health.update({
                    "durability_uncertain": True,
                    "durability_error": str(directory_fsync_error),
                })
            primary_committed = True
            _pending_metadata_backup_health["primary_generation"] = int(
                payload["pending_entry_ids"].get("generation") or 0
            )
            try:
                backup_path = _pending_inputs_metadata_backup_path()
                backup_body = {
                    "version": 3,
                    "generation": int(
                        payload["pending_entry_ids"].get("generation") or 0
                    ),
                    "pending_entry_ids": payload["pending_entry_ids"],
                    "applied_claim_journal_ids": payload.get(
                        "applied_claim_journal_ids"
                    ) or {},
                    "pending_queue_revisions": payload.get(
                        "pending_queue_revisions"
                    ) or {},
                    "primary_hash": intended_primary_hash,
                }
                backup_payload = {
                    **backup_body,
                    "integrity": hashlib.sha256(
                        json.dumps(
                            backup_body,
                            sort_keys=True,
                            separators=(",", ":"),
                        ).encode("utf-8")
                    ).hexdigest(),
                }
                backup_fd, backup_name = tempfile.mkstemp(
                    prefix=f".{backup_path.name}.",
                    suffix=".tmp", dir=backup_path.parent,
                )
                backup_tmp = Path(backup_name)
                with os.fdopen(backup_fd, "w") as backup_handle:
                    json.dump(backup_payload, backup_handle, indent=2, sort_keys=True)
                    backup_handle.flush()
                    os.fsync(backup_handle.fileno())
                os.replace(backup_tmp, backup_path)
                backup_tmp = None
                directory_fd = os.open(backup_path.parent, os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
                _pending_metadata_backup_health.update({
                    "degraded": False,
                    "last_error": None,
                    "last_error_at": None,
                    "backup_generation": backup_body["generation"],
                })
            except OSError as backup_error:
                _pending_metadata_backup_health.update({
                    "degraded": True,
                    "last_error": str(backup_error),
                    "last_error_at": time.time(),
                })
                print(
                    f"  [pending-inputs] metadata backup degraded: {backup_error}",
                    flush=True,
                )
    except OSError as e:
        print(f"  [pending-inputs] save failed: {e}")
        return bool(primary_committed)
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
        if backup_tmp is not None:
            try:
                backup_tmp.unlink(missing_ok=True)
            except OSError:
                pass
    return True


def _mutate_pending_inputs(
    affected_session_ids, mutation, *, include_devin_steers=False,
    include_auto_resume=False, applied_journal_id=None, on_commit=None,
    expected_authority=None,
):
    """Run one explicit mutation against refreshed authoritative sessions."""
    affected = _normalize_pending_session_ids(affected_session_ids)
    if not affected:
        return {"ok": True, "value": None}
    with contextlib.ExitStack() as ownership:
        for sid in sorted(affected):
            ownership.enter_context(_core._codex_queue_pump_lock(sid))
        _load_pending_primary_conflicts()
        with _pending_primary_conflicts_lock:
            if any(_pending_primary_conflicts.get(sid) for sid in affected):
                return {
                    "ok": False,
                    "code": "pending_primary_commit_uncertain",
                }
        compatibility = _pending_writer_compatibility_status()
        if not compatibility.get("ok"):
            return {
                "ok": False,
                "code": "pending_writer_upgrade_required",
                "restart_required": True,
                "incompatible_writers": compatibility.get(
                    "incompatible_writers"
                ) or [],
            }
        refresh_authority = None
        for sid in sorted(affected):
            refresh_result = _core._refresh_pending_inputs_for_session(sid)
            if not refresh_result:
                return {"ok": False, "code": "pending_input_refresh_failed"}
            if isinstance(refresh_result, dict):
                if not refresh_result.get("ok"):
                    return {"ok": False, "code": "pending_input_refresh_failed"}
                candidate = refresh_result.get("authority")
                if candidate is not None:
                    if (
                        refresh_authority is not None
                        and candidate.get("primary_hash")
                        != refresh_authority.get("primary_hash")
                    ):
                        return {
                            "ok": False,
                            "code": "pending_input_authority_conflict",
                        }
                    refresh_authority = candidate
        effective_expected_authority = expected_authority
        if effective_expected_authority is None and refresh_authority is not None:
            effective_expected_authority = _pending_expected_authority(
                refresh_authority, affected,
            )
        if effective_expected_authority:
            try:
                with _pending_inputs_file_exclusive_lock():
                    current_authority = _read_pending_inputs_authority_unlocked(
                        missing_is_empty=True,
                    )
            except OSError:
                return {"ok": False, "code": "pending_input_refresh_failed"}
            if not _pending_authority_matches(
                current_authority or {}, effective_expected_authority,
            ):
                return {
                    "ok": False,
                    "code": "pending_input_authority_conflict",
                }
        snapshots = {
            sid: _pending_inputs_session_snapshot(sid)
            for sid in affected
        }

        def restore_memory():
            for sid, snapshot in snapshots.items():
                with _core._pending_resume_lock:
                    if snapshot["resume"]:
                        _core._pending_resume_queue[sid] = list(snapshot["resume"])
                    else:
                        _core._pending_resume_queue.pop(sid, None)
                    if snapshot["steer"]:
                        _core._pending_devin_steers[sid] = snapshot["steer"]
                    else:
                        _core._pending_devin_steers.pop(sid, None)
                with _core._pending_terminal_input_lock:
                    if snapshot["terminal"]:
                        _core._pending_terminal_input_queue[sid] = list(
                            snapshot["terminal"]
                        )
                    else:
                        _core._pending_terminal_input_queue.pop(sid, None)
                with _core._auto_resume_opt_in_lock:
                    if snapshot["opt_in"]:
                        _core._auto_resume_opt_in[sid] = True
                    else:
                        _core._auto_resume_opt_in.pop(sid, None)

        try:
            value = mutation()
        except Exception as exc:
            restore_memory()
            return {
                "ok": False,
                "code": "pending_input_mutation_failed",
                "error": str(exc),
            }
        from ccc_server.codex_queue_owner import native_queue_owned
        for sid, snapshot in snapshots.items():
            if not native_queue_owned(sid):
                continue
            current = _pending_inputs_session_snapshot(sid)
            if any(current[key] and current[key] != snapshot[key] for key in ("resume", "terminal")):
                restore_memory()
                return {"ok": False, "code": "codex_native_queue_owned",
                        "error": "This task uses the Codex queue. Open its Codex workspace to queue messages."}
        changed_queue_fields = {}
        for sid, snapshot in snapshots.items():
            current = _pending_inputs_session_snapshot(sid)
            changed_queue_fields[sid] = {
                field for field, key in (
                    ("resume_queue", "resume"),
                    ("terminal_queue", "terminal"),
                ) if current[key] != snapshot[key]
            }
        persist_result = _core._persist_pending_inputs_current(
            affected,
            include_devin_steers=include_devin_steers,
            include_auto_resume=include_auto_resume,
            applied_journal_id=applied_journal_id,
            changed_queue_fields=changed_queue_fields,
            expected_authority=effective_expected_authority,
        )
        persist_ok = (
            bool(persist_result.get("ok"))
            if isinstance(persist_result, dict) else bool(persist_result)
        )
        if not persist_ok:
            persist_code = (
                persist_result.get("code")
                if isinstance(persist_result, dict) else None
            )
            if persist_code == "pending_primary_commit_uncertain":
                return {
                    "ok": False,
                    "code": "pending_primary_commit_uncertain",
                }
            restore_memory()
            return {
                "ok": False,
                "code": persist_code or "pending_input_persist_failed",
            }
        if on_commit is not None:
            on_commit()
        return {"ok": True, "value": value}


def _apply_pending_input_operations(
    session_id, operations, *, expected_authority=None,
):
    """Apply explicit FIFO/flag operations to one authoritative session."""
    include_devin = any(op.get("field") == "devin_steer" for op in operations)
    include_auto = any(op.get("field") == "auto_resume" for op in operations)

    def mutate():
        results = []
        for op in operations:
            field = op.get("field")
            action = op.get("action")
            if field in ("resume", "terminal"):
                queue_map, queue_lock = (
                    (_core._pending_resume_queue, _core._pending_resume_lock)
                    if field == "resume"
                    else (
                        _core._pending_terminal_input_queue,
                        _core._pending_terminal_input_lock,
                    )
                )
                with queue_lock:
                    queue = queue_map.setdefault(session_id, [])
                    value = op.get("value")
                    if action in ("append_tail", "insert_front", "insert_before_matching"):
                        value = _new_pending_entry(value)
                    if action == "append_tail":
                        if not op.get("dedupe") or value not in queue:
                            queue.append(value)
                            results.append(True)
                        else:
                            results.append(False)
                    elif action == "insert_front":
                        if op.get("dedupe") and value in queue:
                            results.append(False)
                        elif op.get("dedupe_head") and queue and queue[0] == value:
                            results.append(False)
                        else:
                            queue.insert(0, value)
                            results.append(True)
                    elif action == "insert_before_matching":
                        match = op.get("match")
                        occurrence = int(op.get("occurrence") or 0)
                        seen = 0
                        insert_at = len(queue)
                        for index, item in enumerate(queue):
                            if item != match:
                                continue
                            if seen == occurrence:
                                insert_at = index
                                break
                            seen += 1
                        queue.insert(insert_at, value)
                        results.append(True)
                    elif action == "pop_head":
                        results.append(queue.pop(0) if queue else None)
                    elif action == "pop_head_claim":
                        results.append({
                            "item": queue.pop(0) if queue else None,
                            "claim_sequence": time.monotonic_ns(),
                        })
                    elif action == "pop_head_if_matching":
                        results.append(
                            queue.pop(0)
                            if queue and queue[0] == op.get("match") else None
                        )
                    elif action == "remove_matching":
                        occurrence = int(op.get("occurrence") or 0)
                        match = op.get("match")
                        seen = 0
                        removed = None
                        for index, item in enumerate(queue):
                            matched = (
                                getattr(item, "handoff_id", None) == match
                                if op.get("identity") == "handoff_id"
                                else getattr(item, "pending_id", None) == match
                                if op.get("identity") == "pending_id"
                                else _queued_text_key(item) == _queued_text_key(match)
                            )
                            if not matched:
                                continue
                            if seen == occurrence:
                                removed = queue.pop(index)
                                break
                            seen += 1
                        results.append(removed)
                    elif action == "remove_all_matching":
                        match = _queued_text_key(op.get("match"))
                        removed = [
                            item for item in queue
                            if _queued_text_key(item) == match
                        ]
                        queue[:] = [
                            item for item in queue
                            if _queued_text_key(item) != match
                        ]
                        results.append(removed)
                    elif action == "drop_unattended":
                        before = len(queue)
                        queue[:] = [
                            item for item in queue
                            if not _is_unattended_auto_continue(item)
                        ]
                        results.append(before - len(queue))
                    elif action == "clear":
                        removed = list(queue)
                        queue.clear()
                        results.append(removed)
                    if not queue:
                        queue_map.pop(session_id, None)
            elif field == "devin_steer":
                with _core._pending_resume_lock:
                    if action == "set":
                        _core._pending_devin_steers[session_id] = op.get("value")
                    elif action == "clear_if_matching":
                        removed = (
                            _core._pending_devin_steers.get(session_id)
                            == op.get("match")
                        )
                        if removed:
                            _core._pending_devin_steers.pop(session_id, None)
                    else:
                        _core._pending_devin_steers.pop(session_id, None)
                    results.append(removed if action == "clear_if_matching" else True)
            elif field == "auto_resume":
                with _core._auto_resume_opt_in_lock:
                    if action == "set" and op.get("value"):
                        _core._auto_resume_opt_in[session_id] = True
                    else:
                        _core._auto_resume_opt_in.pop(session_id, None)
                    results.append(True)
        return results

    tracked = [
        op for op in operations
        if op.get("field") in ("resume", "terminal")
        and op.get("action") not in _QUEUE_ACTIONS_NOT_REMOVING
    ]

    def logged_mutate():
        before = _queued_snapshot(session_id) if tracked else None
        results = mutate()
        if tracked:
            _log_queue_removals(session_id, before, _queued_snapshot(session_id), tracked)
        return results

    return _mutate_pending_inputs(
        {session_id}, logged_mutate,
        include_devin_steers=include_devin,
        include_auto_resume=include_auto,
        expected_authority=expected_authority,
    )


# Adds, and the temporary pop_head_claim a delivery attempt restores or
# commits (commits are logged as Q_COMMIT), never lose a message by
# themselves; every other queue operation that removes one is logged.
_QUEUE_ACTIONS_NOT_REMOVING = frozenset({
    "append_tail", "insert_front", "insert_before_matching", "pop_head_claim",
})


def _queued_snapshot(session_id):
    out = {}
    for name, queue_map, lock in (
        ("resume", _core._pending_resume_queue, _core._pending_resume_lock),
        ("terminal", _core._pending_terminal_input_queue, _core._pending_terminal_input_lock),
    ):
        with lock:
            out[name] = [str(item) for item in queue_map.get(session_id) or []]
    return out


def _log_queue_removals(session_id, before, after, operations):
    """One Q_REMOVE line per queued message an operation removed.

    A queued Codex message vanished on 2026-11-02 and nothing recorded which
    operation removed it; this is that record.
    """
    actions = ",".join(sorted({f"{op.get('field')}:{op.get('action')}" for op in operations}))
    for name in ("resume", "terminal"):
        remaining = list(after.get(name) or [])
        for text in before.get(name) or []:
            if text in remaining:
                remaining.remove(text)
                continue
            msg = _queued_msg_id(text)
            _core._log_activity(
                "inject", "Q_REMOVE",
                f"session={session_id} queue={name} actions={actions}"
                + (f" msg={msg}" if msg else "")
                + f" text={text[:80]!r}",
            )


def _queued_msg_id(text):
    match = re.search(r"\bmsg ([0-9a-f-]{8,36})", str(text)[:400])
    return match.group(1) if match else ""


def _save_pending_inputs(
    affected_session_ids, *, include_devin_steers=False,
    include_auto_resume=False,
):
    """Test/setup compatibility: explicitly replace selected live fields."""
    affected = _normalize_pending_session_ids(affected_session_ids)
    desired = {sid: _pending_inputs_session_snapshot(sid) for sid in affected}

    def replace():
        for sid in affected:
            with _core._pending_resume_lock:
                if desired[sid]["resume"]:
                    _core._pending_resume_queue[sid] = list(desired[sid]["resume"])
                else:
                    _core._pending_resume_queue.pop(sid, None)
                if include_devin_steers:
                    if desired[sid]["steer"]:
                        _core._pending_devin_steers[sid] = desired[sid]["steer"]
                    else:
                        _core._pending_devin_steers.pop(sid, None)
            with _core._pending_terminal_input_lock:
                if desired[sid]["terminal"]:
                    _core._pending_terminal_input_queue[sid] = list(
                        desired[sid]["terminal"]
                    )
                else:
                    _core._pending_terminal_input_queue.pop(sid, None)
            if include_auto_resume:
                with _core._auto_resume_opt_in_lock:
                    if desired[sid]["opt_in"]:
                        _core._auto_resume_opt_in[sid] = True
                    else:
                        _core._auto_resume_opt_in.pop(sid, None)

    return bool(_mutate_pending_inputs(
        affected, replace,
        include_devin_steers=include_devin_steers,
        include_auto_resume=include_auto_resume,
    ).get("ok"))


def _is_auto_resume_opted_in(session_id):
    """True only when `session_id` has explicitly opted in to unattended
    auto-resume ("continue") pokes. Default is NOT opted in -- see CCC-863
    zombie-process incident (opt-out by default is how a leaked process
    running pre-fix code burned a weekly quota unattended)."""
    if not session_id:
        return False
    if _core._is_session_auto_resume_disabled(session_id):
        return False
    with _core._auto_resume_opt_in_lock:
        return bool(_core._auto_resume_opt_in.get(str(session_id)))


def _set_auto_resume_opt_in(session_id, value=True):
    """Durably set (or clear) the per-session auto-resume opt-in flag."""
    if not session_id:
        return
    return bool(_core._apply_pending_input_operations(str(session_id), [{
        "field": "auto_resume",
        "action": "set" if value else "clear",
        "value": bool(value),
    }]).get("ok"))


def _apply_spawn_auto_resume_opt_in(payload, result):
    """Wire /api/sessions/spawn's `"auto_resume": true` field to the durable
    opt-in flag on the freshly spawned session. This is the main legitimate
    use case: a WatchTower queue-drain worker that is SUPPOSED to keep
    draining and should be nudged after a transient error opts in at spawn
    time, rather than every session getting unattended "continue" pokes by
    default. No-op when the spawn failed or the field was not requested."""
    if not isinstance(result, dict) or not result.get("ok"):
        return
    if not payload.get("auto_resume"):
        return
    session_id = result.get("session_id")
    if session_id:
        _core._set_auto_resume_opt_in(session_id, True)


class _PendingInputHandoff(str):
    """String-compatible queued input backed by an authoritative inbox file."""

    def __new__(cls, text, handoff_id, path, *, front=None):
        value = super().__new__(cls, text)
        value.handoff_id = handoff_id
        value.handoff_path = path
        value.handoff_front = front
        return value


def _write_pending_input_handoff(session_id, text, *, front=False):
    """Write a worker handoff, gating unattended auto-resume at the barrier."""
    if _is_unattended_auto_continue(text):
        try:
            with _core._codex_queue_pump_lock(session_id), \
                 _core._auto_resume_exclusive_lock():
                if not _core._is_auto_resume_opted_in(session_id):
                    return None
                return _write_pending_input_handoff_unlocked(
                    session_id, text, front=front,
                )
        except OSError:
            return None
    with _core._codex_queue_pump_lock(session_id):
        return _write_pending_input_handoff_unlocked(
            session_id, text, front=front,
        )


def _write_pending_input_handoff_unlocked(session_id, text, *, front=False):
    """Atomically hand one terminal retry from an engine worker to the watcher.

    Persistent engine workers do not own the dashboard's in-memory pending
    queues. Writing a unique inbox file avoids replacing pending-inputs.json
    from a worker's partial process-local snapshot.
    """
    session_id = str(session_id or "").strip()
    text = str(text or "")
    if not session_id or not text:
        return None
    from ccc_server.codex_queue_owner import native_queue_owned
    if native_queue_owned(session_id):
        return None
    handoff_id = str(uuid.uuid4())
    created_at = time.time()
    filename = f"{time.time_ns()}-{handoff_id}.json"
    target = _core.PENDING_INPUT_HANDOFF_DIR / filename
    tmp = _core.PENDING_INPUT_HANDOFF_DIR / f".{filename}.tmp"
    payload = {
        "id": handoff_id,
        "session_id": session_id,
        "text": text,
        "front": bool(front),
        "created_at": created_at,
    }
    try:
        _core.PENDING_INPUT_HANDOFF_DIR.mkdir(parents=True, exist_ok=True)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(payload, f, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(target)
        return target
    except OSError as e:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        print(f"  [pending-inputs] worker handoff failed: {e}", flush=True)
        return None


def _read_pending_input_handoff(path):
    try:
        with open(path) as f:
            payload = json.load(f)
    except (OSError, json.JSONDecodeError):
        payload = None
    if not isinstance(payload, dict):
        return None
    handoff_id = str(payload.get("id") or "").strip()
    session_id = str(payload.get("session_id") or "").strip()
    text = payload.get("text")
    created_at = payload.get("created_at")
    if (
        not handoff_id
        or not session_id
        or not isinstance(text, str)
        or not text
        or not isinstance(created_at, (int, float))
    ):
        return None
    return {
        "id": handoff_id,
        "session_id": session_id,
        "text": text,
        "front": bool(payload.get("front")),
        "created_at": float(created_at),
        "path": path,
    }


def _ingest_pending_input_handoffs():
    """Ingest handoffs behind the same barrier used by cancellation."""
    try:
        # Loading may strip stale auto-continues for unrelated sessions, so it
        # must run before the handoff barrier/ownership section.
        _core._load_pending_inputs()
        session_ids = set()
        for path in _core.PENDING_INPUT_HANDOFF_DIR.glob("*.json"):
            event = _read_pending_input_handoff(path)
            if event is not None:
                session_ids.add(event["session_id"])
        with contextlib.ExitStack() as ownership:
            for session_id in sorted(session_ids):
                ownership.enter_context(_core._codex_queue_pump_lock(session_id))
            with _core._auto_resume_exclusive_lock():
                return _ingest_pending_input_handoffs_unlocked(session_ids)
    except OSError:
        return 0


def _ingest_pending_input_handoffs_unlocked(owned_session_ids):
    """Expose authoritative worker retry files in the watcher-owned queue."""
    with _pending_input_handoff_ingest_lock:
        try:
            paths = sorted(_core.PENDING_INPUT_HANDOFF_DIR.glob("*.json"))
        except OSError:
            return 0
        if not paths:
            return 0

        events = []
        for path in paths:
            event = _read_pending_input_handoff(path)
            if event is None:
                try:
                    path.replace(path.with_suffix(".invalid"))
                except OSError:
                    pass
                print(
                    f"  [pending-inputs] invalid worker handoff: {path.name}",
                    flush=True,
                )
                continue
            if event["session_id"] not in owned_session_ids:
                continue
            if (
                _is_unattended_auto_continue(event["text"])
                and not _core._is_auto_resume_opted_in(event["session_id"])
            ):
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
                _core._pending_terminal_handoff_ids.pop(event["id"], None)
                continue
            events.append(event)
        if not events:
            return 0

        # Refresh immediately before merging so unrelated messages accepted by
        # the dashboard or a sibling process remain in memory. Handoff-backed
        # strings are deliberately excluded from pending-inputs.json; their
        # unique files remain authoritative until proven delivery.
        new_events = [
            event for event in events
            if event["id"] not in _core._pending_terminal_handoff_ids
        ]
        with _core._pending_terminal_input_lock:
            # Inserting newest-first at index zero preserves FIFO order among
            # multiple front-of-queue retry events.
            for event in reversed([
                item for item in new_events if item["front"]
            ]):
                _core._pending_terminal_input_queue.setdefault(
                    event["session_id"], []
                ).insert(0, _PendingInputHandoff(
                    event["text"],
                    event["id"],
                    event["path"],
                    front=event["front"],
                ))
            for event in (
                item for item in new_events if not item["front"]
            ):
                _core._pending_terminal_input_queue.setdefault(
                    event["session_id"], []
                ).append(_PendingInputHandoff(
                    event["text"],
                    event["id"],
                    event["path"],
                    front=event["front"],
                ))
        for event in new_events:
            _core._pending_terminal_handoff_ids[event["id"]] = event["path"]
        return len(new_events)


def _complete_pending_input_handoff(text):
    """Acknowledge one proven-delivered (or deliberately dropped) handoff."""
    if not isinstance(text, _PendingInputHandoff):
        return False
    tombstone = text.handoff_path.with_suffix(
        text.handoff_path.suffix + ".delivered"
    )
    try:
        try:
            text.handoff_path.replace(tombstone)
        except FileNotFoundError:
            if not tombstone.exists():
                _core._pending_terminal_handoff_ids.pop(text.handoff_id, None)
                return True
        _core._pending_terminal_handoff_ids.pop(text.handoff_id, None)
        tombstone.unlink(missing_ok=True)
    except OSError as e:
        print(
            f"  [pending-inputs] handoff cleanup failed: {e}",
            flush=True,
        )
        return False
    return True


def _queue_kimi_remote_busy_retry(session_id, text, *, front=False):
    """Return a Kimi remote-busy prompt to its process-appropriate queue."""
    if os.environ.get("CCC_WORKER_PROCESS") == "1":
        return _core._write_pending_input_handoff(
            session_id,
            text,
            front=front,
        ) is not None
    if front:
        _core._requeue_terminal_input_front(session_id, text)
    else:
        _core._queue_terminal_input(session_id, text, {"status": "running"})
    return True


# Session id -> stat identity of the durable queue file when this process last
# re-read that session from it. See _refresh_queued_view_if_file_changed.
_queued_view_file_identity = {}
_queued_view_file_identity_lock = threading.Lock()


def _refresh_queued_view_if_file_changed(session_id):
    """Re-read one session's queue when another process changed the file.

    The worker is a separate process that consumes queued input (for example a
    Steer it delivered) straight in the durable file. This process's in-memory
    copy then kept the delivered message, so the tray showed it as still
    queued. A stat per read keeps the refresh to real file changes.
    """
    try:
        st = os.stat(_core.PENDING_INPUTS_FILE)
        identity = (st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        identity = None
    with _queued_view_file_identity_lock:
        if _queued_view_file_identity.get(session_id) == identity:
            return
    if identity is None or _core._refresh_pending_inputs_for_session(session_id):
        with _queued_view_file_identity_lock:
            _queued_view_file_identity[session_id] = identity


def queued_wait_snapshot(now=None):
    """Per-session wait stats over the in-memory durable input queues.

    Returns {session_id: {"items": n, "wait_s": total_seconds}} so callers
    can join against session state without re-reading pending-inputs.json.
    """
    now = time.time() if now is None else now
    with _pending_resume_lock:
        resume = {s: list(v) for s, v in _core._pending_resume_queue.items()}
    with _pending_terminal_input_lock:
        term = {s: list(v) for s, v in _core._pending_terminal_input_queue.items()}
    out = {}

    def _add(session_id, text):
        if not session_id or not text:
            return
        with _pending_queued_meta_lock:
            meta = _pending_queued_meta.get((session_id, text)) or {}
        queued_at = float(meta.get("queued_at") or now)
        entry = out.setdefault(session_id, {"items": 0, "wait_s": 0.0})
        entry["items"] += 1
        entry["wait_s"] += max(0.0, now - queued_at)

    for sid, texts in resume.items():
        for text in texts:
            _add(sid, text)
    for sid, texts in term.items():
        for text in texts:
            _add(sid, text)
    return out


def _get_queued_events_for_session(session_id):
    """Get synthetic events for any queued messages of this session."""
    events = []
    if not session_id:
        return events
    _refresh_queued_view_if_file_changed(session_id)
    with _core._pending_resume_lock:
        resume_queue = list(_core._pending_resume_queue.get(session_id, []))
    with _core._pending_terminal_input_lock:
        term_queue = list(_core._pending_terminal_input_queue.get(session_id, []))
    # Every other event carries an ISO timestamp. This used to emit epoch
    # seconds, which the browser parsed as epoch milliseconds and rendered
    # as "Jan 21 1970" on queued rows.
    now = time.time()

    def _queued_event(text):
        visible_text = _core._strip_mode3_instruction(_queued_text_key(text))
        if not visible_text:
            return None
        with _pending_queued_meta_lock:
            meta = dict(_pending_queued_meta.get((session_id, text)) or {})
        since = float(meta.get("queued_at") or now)
        ev = {
            "line": None,
            "ts": datetime.fromtimestamp(since, timezone.utc).isoformat().replace("+00:00", "Z"),
            "type": "user_text",
            "text": visible_text,
            "images": [],
            "pending": True,
            "queued_for_s": max(0, int(now - since)),
        }
        # The same id the inject response returned, so the browser keys the
        # card by identity instead of normalised text.
        delivery_id = getattr(text, "pending_id", None)
        if delivery_id:
            ev["delivery_id"] = str(delivery_id)
        reason = meta.get("reason")
        if reason:
            ev["queued_reason"] = str(reason)
        origin = _queued_origin(text)
        if origin:
            ev["queued_from"] = origin
        return ev

    for text in resume_queue:
        ev = _queued_event(text)
        if ev:
            events.append(ev)
    for text in term_queue:
        ev = _queued_event(text)
        if ev:
            events.append(ev)
    # CCC-237: one block for input an explicit Stop held. The line id carries
    # the store revision, so each change renders a fresh block that replaces
    # the old one; an emptied record keeps emitting (items=[]) to clear it.
    try:
        held = _stop_held_inputs_view(session_id)
    except Exception:
        held = None
    if held and held["revision"]:
        events.append({
            "line": f"stopheld-{session_id[:8]}-{held['revision']}",
            "ts": datetime.fromtimestamp(
                held["updated_at"] or now, timezone.utc,
            ).isoformat().replace("+00:00", "Z"),
            "type": "system",
            "subtype": "stop_held_inputs",
            "session_id": session_id,
            "revision": held["revision"],
            "items": held["items"],
        })
    # Codex threads also surface durable desktop↔CCC coordination events
    # (external turn detected, input queued, CCC turn boundaries) so the
    # ownership story is part of the conversation, not just transient status.
    try:
        if _core._detect_session_engine(session_id) == "codex":
            events.extend(_core._get_codex_coordination_events_for_session(session_id))
            events.extend(_core._get_codex_app_server_item_events_for_session(session_id))
    except Exception:
        pass
    return events


def _merge_synthetic_conversation_events(events, synthetic_events):
    """Chronologically merge transcript and CCC-generated overlay events."""
    combined = list(events or []) + list(synthetic_events or [])

    def _epoch(event):
        value = event.get("ts") if isinstance(event, dict) else None
        if isinstance(value, (int, float)):
            return float(value)
        try:
            return datetime.fromisoformat(str(value or "").replace("Z", "+00:00")).timestamp()
        except (TypeError, ValueError):
            return float("inf")

    # Python's sort is stable, so equal/missing timestamps retain their source
    # order while old coordination rows move beside the turn that produced them.
    combined.sort(key=_epoch)
    return combined

_BUSY_SESSION_STATUSES = {"busy", "running"}


def _session_status_is_busy(status):
    return (status.get("status") or "").lower() in _BUSY_SESSION_STATUSES


def _terminal_queue_waits_for_active_acp(status):
    """Keep FIFO input parked while an ACP turn is running."""
    return status.get("kind") == "acp" and _core._session_status_is_busy(status)


def _pending_question_option_matches_text(session_id, text):
    """True when text is exactly one of the current terminal question options."""
    clean = str(text or "").strip()
    if not clean:
        return False
    pending = _core._pending_ask_user_question_for_session(session_id)
    if not isinstance(pending, dict):
        return False
    candidates = []
    options = pending.get("options")
    if isinstance(options, list):
        candidates.extend(options)
    option_details = pending.get("option_details")
    if isinstance(option_details, list):
        for detail in option_details:
            if isinstance(detail, dict):
                candidates.append(detail.get("label"))
    return any(str(candidate or "").strip() == clean for candidate in candidates)


def _drop_matching_terminal_queue_entries(session_id, text):
    """Remove stale duplicate answer clicks already parked in the terminal queue."""
    clean = str(text or "").strip()
    if not session_id or not clean:
        return 0
    transaction = _core._apply_pending_input_operations(session_id, [{
        "field": "terminal", "action": "remove_all_matching", "match": clean,
    }])
    removed_items = ((transaction.get("value") or [[]])[0] or [])
    if removed_items:
        for item in removed_items:
            _core._complete_pending_input_handoff(item)
    return len(removed_items)


def _claim_matching_pending_input(session_id, text, pending_id=None):
    """Take one queued row out of the queue ahead of delivering it.

    ``pending_id`` (the row's delivery_id, as the browser's queued card knows
    it) names the exact row; without it the first row with the same text is
    claimed, which is ambiguous when identical texts are queued twice.
    """
    clean = _queued_text_key(text)
    want = str(pending_id or "").strip()
    if not session_id or not (clean or want):
        return None
    def claim_one():
        for queue_name, queue, lock in (
            ("resume", _core._pending_resume_queue, _core._pending_resume_lock),
            ("terminal", _core._pending_terminal_input_queue, _core._pending_terminal_input_lock),
        ):
            with lock:
                items = queue.get(session_id)
                if not items:
                    continue
                for index, item in enumerate(items):
                    if want:
                        if str(getattr(item, "pending_id", "") or "") != want:
                            continue
                    elif _queued_text_key(item) != clean:
                        continue
                    claimed = items.pop(index)
                    if not items:
                        queue.pop(session_id, None)
                    claim = {
                        "session_id": session_id,
                        "queue_name": queue_name,
                        "index": index,
                        "item": claimed,
                        "claim_sequence": time.monotonic_ns(),
                    }
                    break
                else:
                    continue
            return claim
        return None
    transaction = _core._mutate_pending_inputs({session_id}, claim_one)
    if not transaction.get("ok"):
        return {
            "ok": False,
            "code": "queued_claim_persistence_failed",
            "error": "could not persist queued message claim",
        }
    return transaction.get("value")


def _commit_pending_input_claim(claim):
    """The claimed row was delivered: it leaves the queue for good.

    This is the one place a queued message is proven delivered, so it also
    settles the message's receipt (by id for rows minted with one, by text
    for worker handoff files that carry none).
    """
    if not isinstance(claim, dict) or "item" not in claim:
        return False
    item = claim.get("item")
    if isinstance(item, _PendingInputHandoff):
        if not _core._complete_pending_input_handoff(item):
            return False
    sid = str(claim.get("session_id") or "")
    try:
        msg = _queued_msg_id(str(item))
        _core._log_activity(
            "inject", "Q_COMMIT",
            f"session={sid} queue={claim.get('queue_name') or 'resume'}"
            + (f" msg={msg}" if msg else "") + f" text={str(item)[:80]!r}",
        )
    except Exception:
        pass
    pending_id = getattr(item, "pending_id", None)
    if sid and pending_id:
        from ccc_server import delivery as _delivery
        _delivery.settle(sid, pending_id, "landed")
    elif sid:
        try:
            _inject_receipts.close_receipt(sid, text=str(item))
        except Exception as e:  # pragma: no cover - best-effort bookkeeping
            print(f"  [pending-inputs] receipt settle failed: {e}", flush=True)
    return True


def _restore_pending_input_claim(claim):
    if not isinstance(claim, dict):
        return False
    sid = claim.get("session_id")
    queue_name = claim.get("queue_name")
    item = claim.get("item")
    if not sid or queue_name not in ("resume", "terminal") or item is None:
        return False
    queue, lock = (
        (_core._pending_resume_queue, _core._pending_resume_lock)
        if queue_name == "resume"
        else (_core._pending_terminal_input_queue, _core._pending_terminal_input_lock)
    )
    def restore():
        with lock:
            items = queue.setdefault(sid, [])
            already_restored = (
                isinstance(item, _PendingInputHandoff)
                and any(
                    isinstance(existing, _PendingInputHandoff)
                    and existing.handoff_id == item.handoff_id
                    for existing in items
                )
            )
            if not already_restored:
                index = max(0, min(int(claim.get("index") or 0), len(items)))
                items.insert(index, item)
        return True
    return bool(_core._mutate_pending_inputs({sid}, restore).get("ok"))


def _consume_matching_pending_input(session_id, text, pending_id=None):
    """Remove one queued copy before re-routing it through Steer.

    Duplicate prompts are valid, so consume at most one item. A ``pending_id``
    (the row's delivery_id) names the exact row and wins over the text match.
    Resume-queued input is checked first because it is the queue used by
    dormant Codex turns; the terminal queue is the fallback used by live
    terminal sessions.
    """
    clean = str(text or "").strip()
    if not session_id:
        return 0
    if pending_id and _core._consume_pending_input_id(session_id, pending_id):
        return 1
    if not clean:
        return 0
    for field in ("resume", "terminal"):
        transaction = _core._apply_pending_input_operations(session_id, [{
            "field": field, "action": "remove_matching", "match": clean,
        }])
        removed_item = ((transaction.get("value") or [None])[0])
        if removed_item is not None:
            _core._complete_pending_input_handoff(removed_item)
            return 1
    return 0


def _hold_queued_inputs_for_stop(session_id, reason="stop"):
    """CCC-237: an explicit Stop parks the session's queued after-turn input.

    The queued text was written for the plan the user just stopped; letting
    the queue pump deliver it when the stopped turn ends replays obsolete
    instructions as new turns. Atomically move every queued entry out of the
    delivery queues into ccc_server.stop_holds, where only an explicit
    release or cancel takes it out again. Returns the held item count.
    Call it BEFORE interrupting, so the turn cannot end and drain first.
    """
    from ccc_server import stop_holds
    if not session_id:
        return 0
    transaction = _core._apply_pending_input_operations(session_id, [
        {"field": "resume", "action": "clear"},
        {"field": "terminal", "action": "clear"},
    ])
    if not transaction.get("ok"):
        _core._log_activity(
            "inject", "Q_STOP_HOLD_FAILED",
            f"session={session_id} reason={reason} "
            f"error={transaction.get('error') or transaction.get('code') or '-'}",
        )
        return 0
    removed = transaction.get("value") or [[], []]
    entries = []
    for queue_name, items in zip(("resume", "terminal"), removed):
        for item in items or []:
            with _pending_queued_meta_lock:
                meta = dict(_pending_queued_meta.pop((session_id, item), None) or {})
            entries.append({
                "id": getattr(item, "pending_id", None),
                "text": str(item),
                "queue": queue_name,
                "queued_at": meta.get("queued_at"),
                "attr": getattr(item, "attr", None),
            })
    if not entries:
        return 0
    stop_holds.hold(session_id, entries, reason=reason)
    for items in removed:
        for item in items or []:
            _core._complete_pending_input_handoff(item)
    _core._log_activity(
        "inject", "Q_STOP_HELD",
        f"session={session_id} reason={reason} held={len(entries)} "
        f"text=\"{_core._activity_log_preview(_queued_text_key(entries[0]['text']))}\"",
    )
    return len(entries)


def _stop_held_inputs_view(session_id):
    """Client-facing held state: ids, header-free text, timestamps."""
    from ccc_server import stop_holds
    snap = stop_holds.snapshot(session_id) or {"revision": 0, "updated_at": 0, "items": []}
    return {
        "session_id": session_id,
        "revision": snap["revision"],
        "updated_at": snap["updated_at"],
        "items": [
            {
                "id": item.get("id"),
                "text": _core._strip_mode3_instruction(_queued_text_key(item.get("text"))),
                "queue": item.get("queue"),
                "held_at": item.get("held_at"),
                "reason": item.get("reason"),
            }
            for item in snap["items"]
        ],
    }


def _release_stop_held_inputs(session_id, ids=None):
    """Re-send held items (all, or the given ids) through the normal inject
    path, oldest first. A send still waits behind a running turn. Items that
    fail to send go back to the held list instead of being lost."""
    import sender_envelope as attribution
    from ccc_server import stop_holds
    taken = stop_holds.take(session_id, ids)
    released, failed, results = [], [], []
    for item in taken:
        stored = str(item.get("text") or "")
        kwargs = {
            "mode": "send",
            "source": "stop-hold-release",
            "allow_duplicate": True,
            "idempotency_key": f"stop-hold-release:{item.get('id')}",
            # The message keeps the id it was sent with: the browser card,
            # its receipt and a later cancel all still name it.
            "delivery_id": item.get("id"),
        }
        attr = (item.get("attr") if isinstance(item.get("attr"), dict) else None) \
            or attribution.from_text(stored)
        if attr:
            kwargs["attr"] = attr
        try:
            result = _core._inject_text_into_session(
                session_id, attribution.strip_header(stored) if attr else stored, **kwargs,
            )
        except Exception as e:  # keep the text: put it back below
            result = {"ok": False, "error": str(e) or "release failed"}
        results.append({"id": item.get("id"), "ok": bool(result.get("ok")),
                        "queued": bool(result.get("queued")),
                        "error": result.get("error") if not result.get("ok") else None})
        (released if result.get("ok") else failed).append(item)
    if failed:
        stop_holds.restore(session_id, failed)
    if taken:
        _core._log_activity(
            "inject", "Q_STOP_RELEASED",
            f"session={session_id} released={len(released)} failed={len(failed)}",
        )
    return {"ok": not failed, "released": len(released), "failed": len(failed),
            "results": results, "held": _stop_held_inputs_view(session_id)}


def _cancel_stop_held_inputs(session_id, ids=None):
    """Discard held items (all, or the given ids) without delivering them."""
    from ccc_server import inject_receipts, stop_holds
    taken = stop_holds.take(session_id, ids)
    for item in taken:
        try:
            inject_receipts.close_receipt(session_id, text=item.get("text"), outcome="dropped")
        except Exception:
            pass
    if taken:
        _core._log_activity(
            "inject", "Q_STOP_CANCELLED",
            f"session={session_id} cancelled={len(taken)}",
        )
    return {"ok": True, "cancelled": len(taken), "held": _stop_held_inputs_view(session_id)}


def _snapshot_matching_pending_input_id_quick(session_id, text):
    clean = str(text or "").strip()
    if not session_id or not clean:
        return None
    try:
        with _pending_inputs_file_exclusive_lock():
            authority = _read_pending_inputs_authority_unlocked(
                missing_is_empty=True,
            )
    except OSError:
        return None
    payload = authority["payload"]
    primary_hash = authority["primary_hash"]
    stat_identity = authority["primary_stat"]
    sidecar = (payload or {}).get("pending_entry_ids") or {}
    for field in ("resume_queue", "terminal_queue"):
        rows = ((payload or {}).get(field) or {}).get(session_id, [])
        ids = (sidecar.get(field) or {}).get(session_id, [])
        for index, item in enumerate(rows):
            item_text = item.get("text") if isinstance(item, dict) else item
            pending_id = (
                item.get("id") if isinstance(item, dict)
                else ids[index] if index < len(ids) else None
            )
            if isinstance(pending_id, dict):
                pending_id = (
                    pending_id.get("id")
                    if pending_id.get("fingerprint")
                    == _pending_text_fingerprint(item_text)
                    else None
                )
            if str(item_text or "").strip() == clean and pending_id:
                return {
                    "queue_name": (
                        "resume" if field == "resume_queue" else "terminal"
                    ),
                    "pending_id": str(pending_id),
                    "revision": _pending_safe_int(
                        (((payload or {}).get("pending_queue_revisions") or {}).get(
                            field
                        ) or {}).get(session_id),
                        0,
                    ),
                    "primary_stat": stat_identity,
                    "primary_hash": primary_hash,
                }
            if str(item_text or "").strip() == clean and not pending_id:
                texts = [
                    str(row.get("text") if isinstance(row, dict) else row)
                    for row in rows
                ]
                return {
                    "queue_name": (
                        "resume" if field == "resume_queue" else "terminal"
                    ),
                    "pending_id": None,
                    "index": index,
                    "text": str(item_text),
                    "boundary": hashlib.sha256(
                        json.dumps(texts, separators=(",", ":")).encode("utf-8")
                    ).hexdigest(),
                    "revision": _pending_safe_int(
                        (((payload or {}).get("pending_queue_revisions") or {}).get(
                            field
                        ) or {}).get(session_id),
                        0,
                    ),
                    "primary_stat": stat_identity,
                    "primary_hash": primary_hash,
                }
    return None


def _consume_deferred_pending_snapshot(session_id, snapshot):
    with _core._codex_queue_pump_lock(session_id):
        try:
            with _pending_inputs_file_exclusive_lock():
                authority_snapshot = _read_pending_inputs_authority_unlocked(
                    missing_is_empty=True,
                )
        except OSError:
            return 0
        authority = authority_snapshot["payload"]
        current_hash = authority_snapshot["primary_hash"]
        current_stat_identity = authority_snapshot["primary_stat"]
        field_name = (
            "resume_queue"
            if snapshot.get("queue_name") == "resume" else "terminal_queue"
        )
        current_revision = _pending_safe_int(
            (((authority or {}).get("pending_queue_revisions") or {}).get(
                field_name
            ) or {}).get(session_id),
            0,
        )
        if (
            tuple(snapshot.get("primary_stat") or ()) != current_stat_identity
            or current_revision != int(snapshot.get("revision") or 0)
            or snapshot.get("primary_hash") != current_hash
        ):
            return 0
        expected_authority = {
            "primary_hash": current_hash,
            "revisions": {field_name: {session_id: current_revision}},
        }
        if not _core._refresh_pending_inputs_for_session(session_id):
            return 0
        queue_name = snapshot.get("queue_name")
        if snapshot.get("pending_id"):
            return _core._consume_pending_input_id(
                session_id, snapshot["pending_id"], queue_name,
                expected_authority=expected_authority,
            )
        queue, lock = (
            (_core._pending_resume_queue, _core._pending_resume_lock)
            if queue_name == "resume"
            else (_core._pending_terminal_input_queue, _core._pending_terminal_input_lock)
        )
        with lock:
            items = list(queue.get(session_id) or [])
        boundary = hashlib.sha256(
            json.dumps([str(item) for item in items], separators=(",", ":")).encode(
                "utf-8"
            )
        ).hexdigest()
        index = int(snapshot.get("index") or 0)
        if (
            boundary != snapshot.get("boundary")
            or index >= len(items)
            or str(items[index]) != str(snapshot.get("text") or "")
        ):
            return 0
        pending_id = getattr(items[index], "pending_id", None)
        try:
            with _pending_inputs_file_exclusive_lock():
                migrated_authority = _read_pending_inputs_authority_unlocked(
                    missing_is_empty=True,
                )
        except OSError:
            return 0
        migrated_revision = _pending_safe_int(
            (((migrated_authority["payload"].get(
                "pending_queue_revisions"
            ) or {}).get(field_name) or {}).get(session_id)),
            0,
        )
        expected_authority = {
            "primary_hash": migrated_authority["primary_hash"],
            "revisions": {field_name: {session_id: migrated_revision}},
        }
        return _core._consume_pending_input_id(
            session_id, pending_id, queue_name,
            expected_authority=expected_authority,
        ) if pending_id else 0


def _snapshot_matching_pending_input_id(session_id, text):
    with _core._codex_queue_pump_lock(session_id):
        if not _core._refresh_pending_inputs_for_session(session_id):
            return None
        return _core._snapshot_matching_pending_input_id_quick(session_id, text)


def _consume_pending_input_id(
    session_id, pending_id, queue_name=None, *, expected_authority=None,
):
    if not session_id or not pending_id:
        return 0
    fields = (queue_name,) if queue_name in ("resume", "terminal") else (
        "resume", "terminal",
    )
    for field in fields:
        transaction = _core._apply_pending_input_operations(
            session_id,
            [{
                "field": field,
                "action": "remove_matching",
                "identity": "pending_id",
                "match": str(pending_id),
            }],
            expected_authority=expected_authority,
        )
        removed = ((transaction.get("value") or [None])[0])
        if transaction.get("ok") and removed is not None:
            _core._complete_pending_input_handoff(removed)
            return 1
    return 0


# Transports whose successful result means the message really did reach the
# session, so the durable queued copy must be withdrawn. Anything else leaves
# the queue untouched — a steer that never landed has to stay queued.
# Antigravity (CCC-946): a busy `agy acp` process takes a steer in place and
# reports `antigravity-acp-steer`; an idle one takes it as a normal turn
# (`antigravity-acp`, or `antigravity-stream` for a stream-json process).
_QUEUED_STEER_CONSUMING_VIA = frozenset({
    "codex-steer", "acp-prompt", "antigravity-ls",
    "antigravity-acp-steer", "antigravity-acp", "antigravity-stream",
})


def _steered_queue_origins(session_id, text, ids=(), texts=()):
    """(visible text, attribution) for each queued row a Steer replaces.

    The attribution is None for a row with no record, or a row the queue no
    longer holds. A sender header outranks the row's own record.
    """
    import sender_envelope as attribution
    _refresh_queued_view_if_file_changed(session_id)
    with _core._pending_resume_lock:
        rows = list(_core._pending_resume_queue.get(session_id) or ())
    with _core._pending_terminal_input_lock:
        rows += list(_core._pending_terminal_input_queue.get(session_id) or ())
    origins = []
    for index, item in enumerate(texts or [text]):
        want = ids[index] if index < len(ids) else ""
        found = [
            row for row in rows
            if (str(getattr(row, "pending_id", "") or "") == want if want
                else _queued_text_key(row) == _queued_text_key(item))
        ]
        origins += [
            (_core._strip_mode3_instruction(_queued_text_key(row)),
             attribution.from_text(row) or getattr(row, "attr", None))
            for row in found
        ] or [(item, None)]
    return origins


def _finalize_queued_steer_batch_result(session_id, texts, result, ids=None):
    """Commit a Steer-all: withdraw every queued copy the one prompt carried.

    The batch is delivered as a single concatenated prompt on purpose -- N
    separate steers against a busy ACP session means N cancel-and-resend
    rounds and N model turns to say what one turn could read at once. That is
    also why the single-item finaliser cannot be reused: it matches the queue
    against the text just delivered, and the delivered text here is the
    concatenation, which matches nothing. Consume the originals by their own
    texts instead.
    """
    result = dict(result or {})
    if result.get("ok") and result.get("via") in _QUEUED_STEER_CONSUMING_VIA:
        consumed = 0
        ids = list(ids or [])
        for index, item in enumerate(texts or []):
            consumed += _core._consume_matching_pending_input(
                session_id, item,
                pending_id=ids[index] if index < len(ids) else None,
            )
        if consumed:
            result["queued_consumed"] = consumed
        return result
    # Not delivered: reuse the single-item finaliser purely for its
    # error-code handling (pump restart, preserved-queue marking). It cannot
    # consume anything here -- it never reaches its consume branch.
    return _core._finalize_queued_steer_result(session_id, "", result)


def _finalize_queued_steer_result(session_id, text, result, pending_id=None):
    """Commit a queued-row Steer only when Codex confirmed delivery.

    The durable FIFO remains untouched for unavailable/failed steering. This
    prevents a retry from silently moving the selected item to the queue tail.
    """
    result = dict(result or {})
    if (result.get("queued_consumed") or 0) > 0:
        return result
    if result.get("code") == "queued_message_missing":
        return result
    if result.get("code") in {
        "queued_claim_persistence_failed",
        "queued_claim_refresh_failed",
        "queued_rollback_persistence_failed",
        "queued_handoff_commit_failed",
        "queued_ack_capacity_exhausted",
    }:
        return result
    # ACP harnesses (kimi/grok) steer by cancel-then-resend rather than a
    # Codex-style in-place steer, so a successful one comes back as
    # `acp-prompt`, not `codex-steer`. Matching only the Codex verb meant a
    # Kimi queued-row Steer delivered the message AND left the durable copy in
    # the queue: the UI reported "Queued" (an error toast) over a message that
    # had in fact just been sent, kept the tray card above the composer, and
    # the queue pump later delivered the same text a second time.
    if result.get("ok") and result.get("via") in _QUEUED_STEER_CONSUMING_VIA:
        consumed = _core._consume_matching_pending_input(
            session_id, text, pending_id=pending_id,
        )
        if consumed:
            result["queued_consumed"] = consumed
        return result
    if result.get("code") == "codex_no_active_turn":
        # Steer is meaningful only while a turn is running. If the turn ended
        # between rendering the queued row and the click, leave every durable
        # item in place and wake the normal pump. The pump owns FIFO selection,
        # delivery confirmation, and removal, so clicking a later row can never
        # jump it ahead of an older message.
        _core._schedule_codex_queue_pump(session_id)
        result.update({
            "ok": True,
            "queued": True,
            "queued_preserved": True,
            "queue_pump_started": True,
        })
        return result
    result["queued"] = True
    result["queued_preserved"] = True
    return result


_CCC_HOOK_SCRIPTS = _core.CCC_HOOK_SCRIPT_NAMES


def _is_ccc_hook_command(command):
    """True if a child process is one of our own Claude Code hook scripts.

    The PreToolUse hook blocks (in its own process group) while a relayed
    AskUserQuestion waits for an answer. That hook is NOT a tool the agent is
    running — counting it as one flips the sidecar to a phantom "Bash" command,
    which masks the question and suppresses the answer modal.
    """
    return any(name in (command or "") for name in _CCC_HOOK_SCRIPTS)


def _spawn_entry_active_tool_child(entry):
    """Return metadata for a transient child tool process under a spawned agent.

    Claude's long-lived MCP servers stay in the Claude process group. Bash/tool
    subprocesses are launched as their own process group, so a direct child with
    a different PGID is a strong signal that the session is still busy even when
    the sidecar says "waiting". Our own hook processes are skipped — a blocked
    question-relay hook is not a running tool.
    """
    try:
        parent_pid = int((entry or {}).get("pid") or 0)
    except (TypeError, ValueError):
        return None
    if parent_pid <= 0:
        return None
    try:
        proc = subprocess.run(
            ["ps", "-axo", "pid=,ppid=,pgid=,stat=,etime=,command="],
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return None
    if proc.returncode != 0:
        return None
    for raw in (proc.stdout or "").splitlines():
        parts = raw.strip().split(None, 5)
        if len(parts) < 5:
            continue
        try:
            pid = int(parts[0])
            ppid = int(parts[1])
            pgid = int(parts[2])
        except ValueError:
            continue
        if ppid != parent_pid or pgid == parent_pid:
            continue
        command = parts[5] if len(parts) > 5 else ""
        if _core._is_ccc_hook_command(command):
            continue
        # Derive the child's real start time from elapsed (ps etime) so the
        # UI shows the true tool age. Without this the caller stamps
        # time.time() every poll, freezing a hung child at "running <1s"
        # forever and dodging the frontend's 5-minute stale-tool cap.
        elapsed = _parse_ps_etime(parts[4])
        started_at = (time.time() - elapsed) if elapsed is not None else None
        return {
            "pid": pid,
            "pgid": pgid,
            "stat": parts[3],
            "command": command,
            "started_at": started_at,
        }
    return None


# How long an active tool child may hold QUEUED input before the drain loop
# stops waiting for it. A tool child normally means "mid-turn, input will land
# at the next boundary" — but a turn can wedge indefinitely on a child that
# outlives it (an agent-spawned `while true; ...; sleep 120` poll loop is the
# case seen in the wild, holding one session's queue for 4h22m). Past this
# bound the "it'll land shortly" assumption is simply false, and holding user
# text hostage is worse than delivering it a turn late — Claude queues
# mid-turn writes itself, so delivery here is safe either way.
_INJECT_TOOL_CHILD_MAX_HOLD_S = 600


def _tool_child_blocks_inject(spawn, now=None, require_open_turn=False, probe=None):
    """True if `spawn` has an active tool child young enough to justify holding
    queued input for it.

    ``probe`` (a ``liveness.Probe`` for the same session) supplies the child
    and turn state already read this attempt instead of forking a second
    ``ps``; the gate is the one place a slightly earlier read is harmless.

    With ``require_open_turn`` a child only blocks while the main turn is
    still open. After the turn's ``result`` the child belongs to background
    work (a subagent's Bash), so new input starts a fresh turn immediately
    instead of sitting on "sending..." for up to the hold cap (CCC-1294).
    Used by the queue-drain gate only; /clear and /compact keep the stricter
    check because they must not race a live tool.

    Deliberately NOT used by the retire/staleness call sites: those kill the
    process, where a false "not busy" would destroy real work. Here the only
    cost of being wrong is a message arriving at the next turn boundary.
    """
    child = (
        probe.tool_child() if probe is not None
        else _core._spawn_entry_active_tool_child(spawn)
    )
    if not child:
        return False
    if require_open_turn:
        turn_open = (
            probe.headless_turn() if probe is not None
            else _core._headless_turn_in_progress(spawn)
        )
        if not turn_open:
            return False
    started_at = child.get("started_at")
    if not started_at:
        return True
    age = (now if now is not None else time.time()) - started_at
    if age > _core._INJECT_TOOL_CHILD_MAX_HOLD_S:
        print(
            f"[terminal-queue] tool child pid={child.get('pid')} has held input for "
            f"{int(age)}s (> {_core._INJECT_TOOL_CHILD_MAX_HOLD_S}s); delivering anyway: "
            f"{str(child.get('command') or '')[:100]}",
            flush=True,
        )
        return False
    return True


def _parse_ps_etime(text):
    """Parse BSD ps ``etime`` ([[DD-]HH:]MM:SS) into elapsed seconds.

    Returns None on anything unparseable so callers can fall back.
    """
    text = (text or "").strip()
    if not text:
        return None
    days = 0
    if "-" in text:
        day_part, _, text = text.partition("-")
        try:
            days = int(day_part)
        except ValueError:
            return None
    bits = text.split(":")
    try:
        nums = [int(b) for b in bits]
    except ValueError:
        return None
    if len(nums) == 3:
        h, m, s = nums
    elif len(nums) == 2:
        h, m, s = 0, nums[0], nums[1]
    else:
        return None
    return days * 86400 + h * 3600 + m * 60 + s


# CCC-1002: distinct queued_reason for "queued only to preserve order behind
# an earlier queued message" — as opposed to the default reason, which says
# the LIVE turn is the obstacle and is wrong (and misleading enough to drive
# a destructive steer/interrupt) when the actual live turn has nothing to do
# with this message.
_TERMINAL_QUEUE_ORDER_REASON = (
    "waiting behind an earlier queued message for this session"
)


def _queue_terminal_input(session_id, text, status=None, reason_hint=None):
    """Queue terminal input, gating the unattended marker at the barrier."""
    with _core._codex_queue_pump_lock(session_id):
        if not _core._refresh_pending_inputs_for_session(session_id):
            return {"ok": False, "error": "failed to refresh pending inputs"}
        if _is_unattended_auto_continue(text):
            import sender_envelope as attribution

            attr = attribution.current()
            if _is_typed_dashboard_continue(text, attr):
                return _core._queue_terminal_input_unlocked(
                    session_id, _new_pending_entry(text, attr=attr), status, reason_hint,
                )
            try:
                with _core._auto_resume_exclusive_lock():
                    if not _core._is_auto_resume_opted_in(session_id):
                        return {
                            "ok": False,
                            "queued": False,
                            "error": "auto-resume not opted in for this session",
                            "auto_resume_opt_in_required": True,
                        }
                    return _core._queue_terminal_input_unlocked(
                        session_id, text, status, reason_hint,
                    )
            except OSError:
                return {
                    "ok": False,
                    "queued": False,
                    "error": "auto-resume safety barrier unavailable",
                }
        return _core._queue_terminal_input_unlocked(
            session_id, text, status, reason_hint,
        )


def _terminal_queue_dedupe_key(text):
    """Collapse key for slash commands that must not stack in one session's
    queue (/compact, /clear); None for ordinary text, which may repeat."""
    if not isinstance(text, str):
        return None
    if _core._COMPACT_TRIGGER_RE.match(text):
        return "/compact"
    if _core._CLEAR_TRIGGER_RE.match(text):
        return "/clear"
    return None


def _queue_terminal_input_unlocked(session_id, text, status=None, reason_hint=None):
    """Queue input until a live Claude session reports it is idle again."""
    def enqueue():
        deduped = False
        with _core._pending_terminal_input_lock:
            queue = _core._pending_terminal_input_queue.setdefault(session_id, [])
        # A second /compact (or /clear) queued while the first is still
        # pending would land on the already-compacted session and be refused
        # ("Not enough messages to compact."). One copy per session is the
        # whole intent; collapse the duplicate instead of stacking it.
            if _terminal_queue_dedupe_key(text) is not None and any(
                _terminal_queue_dedupe_key(item) == _terminal_queue_dedupe_key(text)
                for item in queue
            ):
                deduped = True
            else:
                queue.append(_new_pending_entry(text))
            return deduped, len(queue)
    transaction = _core._mutate_pending_inputs({session_id}, enqueue)
    if not transaction.get("ok"):
        return {
            "ok": False,
            "queued": False,
            "code": transaction.get("code") or "pending_input_persist_failed",
            "error": "failed to persist terminal queue input",
        }
    deduped, queued_count = transaction["value"]
    if deduped:
        # A worker-handoff copy is str-compatible; release its inbox file
        # now, since it will never be popped by the drain loop.
        _core._complete_pending_input_handoff(text)
    payload = {

        "ok": True,
        "queued": True,
        "via": "terminal-queued",
        "session_id": session_id,
        "queued_count": queued_count,
    }
    if deduped:
        payload["deduped"] = True
        payload["note"] = "Already queued for this session; not queued twice."
    if status:
        payload["pid"] = status.get("pid")
        payload["status"] = status.get("status")
        if (status.get("status") or "").lower() in _BUSY_SESSION_STATUSES | {"headless"}:
            payload["queued_reason"] = (
                "the current turn is still running; your message will send next"
            )
    # CCC-1002: a message queued only to preserve order behind an EARLIER
    # queued entry is not blocked by "the current turn is still running" —
    # that text told the user their live turn was the obstacle and drove
    # them to steer/interrupt it, which then aborted a turn that had nothing
    # to do with this message. Say what's actually true instead.
    if reason_hint:
        payload["queued_reason"] = reason_hint
    # CCC-796: a session already stuck as a foreign-writer hold (live
    # process, no recognized delivery channel) at submission time will NOT
    # clear on its own -- say so distinctly instead of the generic busy-turn
    # message, which implies it'll send "next" when nothing will deliver it
    # until a human opens a real terminal to the session.
    if _core._foreign_writer_hold_for_sid(session_id):
        payload["queued_reason"] = (
            "no delivery channel found for this session (it's live, but CCC lost its "
            "spawn registry entry -- open a real terminal to it to unblock)"
        )
        payload["queued_no_channel"] = True
    return payload


def _terminal_input_queue_has_pending(session_id):
    with _core._pending_terminal_input_lock:
        return bool(_core._pending_terminal_input_queue.get(session_id))


def _worker_owned_claude_input_state(session_id):
    """Ask the persistent engine owner about its live Claude FIFO."""
    result = _core._control_plane_engine_call(
        "claude", "input_state", {"session_id": session_id}, mutate=False,
    )
    if not isinstance(result, dict) or not result.get("ok"):
        return {}
    return result


def _terminal_queue_waits_for_headless_turn(session_id, status, probe=None):
    """Hold durable input while a CCC-owned Claude turn owes a result."""
    if isinstance(status, dict) and _core._is_real_tty(status.get("tty")):
        return False
    if probe is None:
        spawn = _core._find_live_spawn_entry_for_session(session_id)
        if spawn is not None and (spawn.get("engine") or "claude") == "claude":
            return _core._headless_turn_in_progress(spawn)
    else:
        spawn = probe.spawn()
        if spawn is not None and (spawn.get("engine") or "claude") == "claude":
            return probe.headless_turn()
    return bool(_worker_owned_claude_input_state(session_id).get("busy"))


def _load_daemon_roster():
    """Read Claude Code's background-agent roster, if the daemon is running."""
    try:
        data = json.loads(_core.DAEMON_ROSTER_FILE.read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _find_live_bg_agent_entry_for_session(session_id):
    """Return the daemon roster worker for a live background Claude session."""
    if not session_id:
        return None
    workers = (_load_daemon_roster().get("workers") or {})
    if not isinstance(workers, dict):
        return None
    for short, worker in workers.items():
        if not isinstance(worker, dict):
            continue
        if worker.get("sessionId") != session_id:
            continue
        entry = dict(worker)
        entry["short"] = short
        return entry
    return None


def _bg_agent_state_for_session(session_id, status=None):
    """Read ~/.claude/jobs/<short>/state.json for a background agent."""
    if not session_id:
        return None
    status = status or {}
    candidates = []
    job_id = status.get("job_id") or status.get("jobId") or ""
    if job_id:
        candidates.append(_core.CLAUDE_JOBS_ROOT / str(job_id) / "state.json")
    candidates.append(_core.CLAUDE_JOBS_ROOT / session_id[:8] / "state.json")

    seen = set()
    for path in candidates:
        if path in seen:
            continue
        seen.add(path)
        try:
            data = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        if data.get("sessionId") in (None, session_id) or data.get("resumeSessionId") == session_id:
            return data

    try:
        state_files = list(_core.CLAUDE_JOBS_ROOT.glob("*/state.json"))
    except OSError:
        return None
    for path in state_files:
        try:
            data = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        if data.get("sessionId") == session_id or data.get("resumeSessionId") == session_id:
            return data
    return None


def _bg_agent_ready_for_input(session_id, status=None):
    """Whether a live background agent has a prompt ready for user text.

    Claude's registry can report `busy` while the main agent is blocked for
    user input but a child local agent is still running. The jobs state is the
    better signal for background-agent input readiness.
    """
    sc = _core._read_sidecar_state(session_id)
    if sc and (sc.get("status") or "").lower() == "waiting":
        return True

    job_state = _bg_agent_state_for_session(session_id, status)
    if job_state:
        state = (job_state.get("state") or "").lower()
        if state in {"blocked", "done", "idle", "waiting"}:
            return True
        if state in {"active", "busy", "running", "working"}:
            return False

    status_text = ((status or {}).get("status") or "").lower()
    if status_text in {"idle", "waiting"}:
        return True
    if status_text in _BUSY_SESSION_STATUSES:
        return False
    return True


def _daemon_socket_path_allowed(path):
    """Clamp daemon socket use to Claude's per-user temp daemon directory."""
    if not path:
        return False
    try:
        real = os.path.realpath(path)
        daemon_dir = f"cc-daemon-{os.getuid()}"
        base_parents = {tempfile.gettempdir(), "/tmp", "/private/tmp"}
        for base_parent in base_parents:
            base = os.path.realpath(os.path.join(base_parent, daemon_dir))
            if real == base or real.startswith(base + os.sep):
                return True
        return False
    except (TypeError, ValueError, OSError):
        return False


def _clean_pty_prompt_text(text):
    """Drop terminal-control characters before writing into a background PTY."""
    text = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    return "".join(
        ch for ch in text
        if ch in ("\n", "\t") or (ord(ch) >= 32 and ord(ch) != 127)
    )


def _inject_bg_agent_via_pty_socket(worker, text, session_id=None):
    """Send text to a live `claude agents` background session.

    The daemon PTY socket uses framed messages:
      4-byte big-endian payload length, 1-byte channel, payload bytes.
    Channel 0 is PTY data. We bracket-paste the body so multi-line prompts
    land as text, then send Return to submit.
    """
    if not worker:
        return {
            "ok": False,
            "via": "bg-agent-pty",
            "error": "background agent is live, but its daemon worker was not found",
        }
    pty_sock = worker.get("ptySock") or ""
    if not _core._daemon_socket_path_allowed(pty_sock):
        return {
            "ok": False,
            "via": "bg-agent-pty",
            "error": "background agent PTY socket is outside the expected daemon directory",
        }
    try:
        mode = os.stat(pty_sock).st_mode
    except OSError as e:
        return {"ok": False, "via": "bg-agent-pty", "error": str(e)}
    if not stat.S_ISSOCK(mode):
        return {
            "ok": False,
            "via": "bg-agent-pty",
            "error": "background agent PTY path is not a socket",
        }

    clean_text = _clean_pty_prompt_text(text)
    if not clean_text.strip():
        return {"ok": False, "via": "bg-agent-pty", "error": "missing text"}
    payload = ("\x1b[200~" + clean_text + "\x1b[201~").encode("utf-8")
    frame = len(payload).to_bytes(4, "big") + b"\x00" + payload
    submit = b"\r"
    submit_frame = len(submit).to_bytes(4, "big") + b"\x00" + submit

    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(2)
    try:
        sock.connect(pty_sock)
        sock.sendall(frame)
        time.sleep(0.05)
        sock.sendall(submit_frame)
    except (OSError, socket.timeout) as e:
        return {"ok": False, "via": "bg-agent-pty", "error": str(e)}
    finally:
        try:
            sock.close()
        except OSError:
            pass
    # A successful socket write is NOT delivery (CCC-113): app-managed
    # bg-pty daemons accept the connection and silently discard the input
    # frames, so "ok" here used to mean "vanished without a trace". Confirm
    # the text actually lands in the transcript before claiming success.
    sid = session_id or worker.get("sessionId") or ""
    if sid and not _core._transcript_gains_text(sid, clean_text):
        _bg_pty_inject_failures[sid] = time.time()
        return {
            "ok": False,
            "via": "bg-agent-pty",
            "delivery_unconfirmed": True,
            "pid": worker.get("pid"),
            "error": (
                "The input was written to the session's pty socket but never "
                "appeared in its transcript — this app-managed terminal "
                "ignores socket input. Type in its window instead."
            ),
        }
    return {
        "ok": True,
        "via": "bg-agent-pty",
        "pid": worker.get("pid"),
        "session_id": worker.get("sessionId"),
    }


# sid → epoch of the last pty inject whose delivery could not be confirmed.
# The queue watcher backs off such sessions so parked messages don't churn
# through a known-broken channel every tick.
_bg_pty_inject_failures: dict = {}


def _transcript_gains_text(session_id, text, timeout_s=6.0):
    """True once `text`'s first line shows up in the session transcript tail.

    Polls the last 128KB of the JSONL for up to `timeout_s`. Callers queue
    ahead of this when the session is busy, so a working channel lands the
    text within a second or two of an idle inject.
    """
    needle = ""
    for line in str(text or "").splitlines():
        line = line.strip()
        if line:
            needle = line[:60]
            break
    if not needle:
        return True
    # JSONL stores the message JSON-encoded; escape so multi-byte and
    # quote-bearing needles match the on-disk form.
    needle_json = json.dumps(needle, ensure_ascii=False)[1:-1]
    path = _core._resolve_conversation_path(session_id)
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with open(path, "rb") as fh:
                fh.seek(0, 2)
                size = fh.tell()
                fh.seek(max(0, size - 131072))
                tail = fh.read().decode("utf-8", "replace")
            if needle_json in tail:
                return True
        except OSError:
            pass
        time.sleep(1.0)
    return False


def _transcript_peer_receipt(session_id, msg_id, body, start_offset=0, timeout_s=2.0):
    """Delivery receipt for a peer-socket send: "delivered", "held", "queued",
    "unknown".

    Scans only bytes appended to the transcript AT OR AFTER `start_offset`
    (the file's size measured right before the frame was sent), never the
    whole tail. A row is only evidence of THIS send if it landed after we
    sent it: scanning from file start (or an unbounded tail) lets a stale
    "Held peer message" row from an earlier message with the same 40-char
    preview match and report "held" for a frame that was never even sent
    yet, which is why start_offset exists.

    Four verdicts, checked in this order on every poll:
    - "delivered": Claude echoed our msg_id into origin.msg_id (idle user
      row, or an absorbed mid-turn attachment). The frame reached its
      destination.
    - "held": Claude logged a "Held peer message" system row quoting the
      body's preview. The frame was received but explicitly not delivered.
    - "queued": no delivered/held row yet, but a queue-operation/enqueue row
      for this body appeared. The frame sits in the receiver's inbox and
      Claude will deliver it at the next tool boundary or turn end, so the
      caller should NOT fall through to a legacy transport (that would
      duplicate it). Remembered once seen and re-checked at the deadline
      alongside any later delivered/held row.
    - "unknown": none of the above showed up before the deadline.

    A successful socket write is NOT a delivery; only this scan is.
    """
    msg_id = str(msg_id or "")
    if not msg_id:
        return "unknown"
    needle_id = json.dumps(msg_id, ensure_ascii=False)[1:-1]
    id_forms = ('"msg_id": "%s"' % needle_id, '"msg_id":"%s"' % needle_id)
    preview = ""
    for line in str(body or "").splitlines():
        line = line.strip()
        if line:
            preview = line[:40]
            break
    preview_json = json.dumps(preview, ensure_ascii=False)[1:-1] if preview else ""
    path = _core._resolve_conversation_path(session_id)
    start_offset = max(0, int(start_offset or 0))
    deadline = time.time() + timeout_s
    queued = False
    while True:
        try:
            with open(path, "rb") as fh:
                fh.seek(0, 2)
                size = fh.tell()
                if size > start_offset:
                    fh.seek(start_offset)
                    tail = fh.read().decode("utf-8", "replace")
                else:
                    tail = ""  # file shorter than start_offset: nothing appended yet
            if any(form in tail for form in id_forms):
                return "delivered"
            if preview_json and "Held peer message" in tail and preview_json in tail:
                return "held"
            if preview_json and not queued:
                for line in tail.splitlines():
                    if (
                        ('"type": "queue-operation"' in line or '"type":"queue-operation"' in line)
                        and ('"operation": "enqueue"' in line or '"operation":"enqueue"' in line)
                        and preview_json in line
                    ):
                        queued = True
                        break
        except OSError:
            pass
        if time.time() >= deadline:
            return "queued" if queued else "unknown"
        time.sleep(0.25)


def _resume_queue_engine_busy(sid):
    if _commit_compact.holding(sid):
        return True
    if _core._is_antigravity_session(sid):
        from ccc_server.antigravity_compact import is_active
        if is_active(sid):
            return True
        # A persistent stream-json process reports its own turn state (the
        # `result` event); an idle one is not busy however long it lives.
        from ccc_server import antigravity_stream
        stream_state = antigravity_stream.state(sid)
        if stream_state is not None:
            return bool(stream_state["busy"])
    if _core._is_devin_cli_session(sid):
        # An in-flight ACP turn on our shared `devin acp` conn is engine-busy
        # the same as a one-shot resume process — the pump must wait for it
        # instead of racing a `devin --resume -p` onto the locked session.
        try:
            snap = (
                _core._acp_session_snapshot(
                    "devin", _core._devin_cli_raw_id(sid))
                or {}
            )
            if snap.get("status") == "active":
                return True
        except Exception:
            pass
    for s in _core._spawned_sessions:
        if s.get("resumed_sid") != sid:
            continue
        engine = s.get("engine")
        if engine not in ("codex", "gemini", "cursor", "antigravity", "hermes", "opencode", "devin"):
            continue
        if _core._poll_spawn_entry(s) is not None:
            continue  # already exited
        if engine == "antigravity":
            # A headless Antigravity resume that's outlived the stale window
            # is a lingering/hung process, not a real in-flight turn (same
            # rule as resume_session_antigravity's own CCC-42/43 check) --
            # without this, a hung process makes this function report "busy"
            # forever and the durable resume queue never drains (CCC-1011).
            started = _core._spawn_entry_started_epoch(s)
            if started and (time.time() - started) > _core._antigravity_resume_stale_seconds():
                continue
            # Finished turn, lingering process: not busy (see
            # _antigravity_turn_finished); free the conversation.
            if (
                _core._antigravity_turn_finished(sid, pid=s.get("pid"))
                and _core._antigravity_reap_finished_process(sid, s.get("pid"))
            ):
                continue
        return True
    live_agy = _core._antigravity_live_resume_pid(sid)
    if live_agy is not None and _core._antigravity_turn_finished(sid, pid=live_agy):
        if _core._antigravity_reap_finished_process(sid, live_agy):
            live_agy = None
    if live_agy is not None:
        # Ground-truth fallback: `_spawned_sessions` lost track of a live
        # `agy` resume for this sid (registry reattach can drop a live PID
        # under load, CCC-1011) -- a real OS-level scan still finds it, so
        # treat this as busy instead of racing a second `agy` process onto
        # the same conversation.
        return True
    if _core._is_codex_session(sid):
        if _core._compact_request_in_flight(sid):
            return True
        # A live headless `codex exec` holds Codex's single-writer lock for its
        # whole run; any thread/resume or thread/read from our app-server fails
        # "already has an active writer" and the 60s retry repeats that for the
        # life of the worker (OPS-155). Wait without touching the app-server;
        # the 5s watcher delivers once the exec exits.
        if _core.find_headless_codex_exec_owner(sid):
            return True
        # Preserve proven external writers on the cheap stat/lsof path. Only an
        # ownership-unknown turn needs an authoritative passive read.
        snap = {}
        try:
            snap = _core._codex_thread_writer_snapshot(sid)
            _core._codex_note_external_writer_transition(sid, snap)
            if snap.get("external_active") and snap.get("writer") != "unknown":
                return True
        except Exception:
            snap = {}
        if _core._codex_app_server_thread_is_active(sid, start_if_needed=True):
            return True
        if snap.get("external_active"):
            # Re-check after idle reconciliation. A real CLI is still visible
            # through rollout activity; a phantom in-memory owner disappears.
            try:
                snap = _core._codex_thread_writer_snapshot(sid)
                _core._codex_note_external_writer_transition(sid, snap)
                if snap.get("external_active"):
                    return True
            except Exception:
                return True
    return False


def _pending_resume_retry_due(sid, now=None):
    now = time.time() if now is None else float(now)
    return now >= float(_core._pending_resume_retry_after.get(sid, 0.0) or 0.0)


def _mark_pending_resume_retry(sid, now=None, delay=None):
    now = time.time() if now is None else float(now)
    delay = _PENDING_RESUME_RETRY_DELAY_S if delay is None else float(delay)
    _core._pending_resume_retry_after[sid] = now + max(0.0, delay)


class _CodexQueueSessionLock:
    """Thread- and process-wide ownership for one Codex durable queue."""

    def __init__(self, lock_path):
        self._lock_path = lock_path
        self._thread_lock = threading.RLock()
        self._depth = 0
        self._handle = None

    def acquire(self, blocking=True):
        if not self._thread_lock.acquire(blocking=blocking):
            return False
        try:
            if self._depth == 0:
                self._lock_path.parent.mkdir(parents=True, exist_ok=True)
                handle = open(self._lock_path, "a+")
                operation = fcntl.LOCK_EX
                if not blocking:
                    operation |= fcntl.LOCK_NB
                try:
                    fcntl.flock(handle.fileno(), operation)
                except OSError:
                    handle.close()
                    self._thread_lock.release()
                    return False
                self._handle = handle
            self._depth += 1
            return True
        except BaseException:
            self._thread_lock.release()
            raise

    def release(self):
        if self._depth <= 0:
            raise RuntimeError("cannot release un-acquired Codex queue lock")
        try:
            self._depth -= 1
            if self._depth == 0:
                handle = self._handle
                self._handle = None
                if handle is not None:
                    try:
                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                    finally:
                        handle.close()
        finally:
            self._thread_lock.release()

    def __enter__(self):
        if not self.acquire():
            raise OSError("could not acquire Codex queue ownership")
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.release()


def _codex_queue_pump_lock(session_id):
    """Return cross-process delivery ownership for one Codex conversation."""
    durable_path = str(_core.PENDING_INPUTS_FILE)
    key = durable_path, str(session_id)
    digest = hashlib.sha256(str(session_id).encode("utf-8")).hexdigest()
    lock_path = (
        _core.PENDING_INPUTS_FILE.parent
        / "codex-queue-locks"
        / f"{digest}.lock"
    )
    with _codex_queue_pump_locks_guard:
        return _codex_queue_pump_locks.setdefault(
            key, _CodexQueueSessionLock(lock_path),
        )


def _devin_queue_pump_lock(session_id):
    """Return the process-local delivery lock for one Devin CLI session."""
    with _devin_queue_pump_locks_guard:
        return _devin_queue_pump_locks.setdefault(session_id, threading.Lock())


def _dedupe_devin_resume_queue_unlocked(session_id):
    """Collapse repeated existing Devin input without disturbing FIFO order."""
    queue = _core._pending_resume_queue.get(session_id) or []
    seen = set()
    deduped = []
    for item in queue:
        if item not in seen:
            seen.add(item)
            deduped.append(item)
    if deduped == queue:
        return False
    if deduped:
        _core._pending_resume_queue[session_id] = deduped
    else:
        _core._pending_resume_queue.pop(session_id, None)
    return True


def _queue_devin_resume_input(session_id, text):
    """Add a normal Devin follow-up once, preserving the existing FIFO."""
    transaction = _core._apply_pending_input_operations(session_id, [{
        "field": "resume", "action": "append_tail", "value": text,
        "dedupe": True,
    }])
    return bool((transaction.get("value") or [False])[0])


def _queue_devin_steer(session_id, text):
    """Store only the latest undeliverable Devin steer behind normal input."""
    before = _core._pending_devin_steers.get(session_id)
    transaction = _core._apply_pending_input_operations(session_id, [{
        "field": "devin_steer", "action": "set", "value": text,
    }])
    return bool(transaction.get("ok") and before != text)


def _schedule_codex_queue_pump(session_id):
    """Trigger FIFO delivery for one conversation without blocking the caller."""
    if not session_id:
        return
    threading.Thread(
        target=_core._pump_codex_resume_queue,
        args=(session_id,),
        daemon=True,
        name=f"codex-queue-pump-{session_id[:8]}",
    ).start()


def _schedule_codex_queue_retry(session_id):
    """Arm one short retry for a completion-vs-owner-snapshot race.

    Completion notifications normally wake the pump.  If a notification and a
    just-persisted queue row cross, though, the one wake can observe the old
    active owner and no later notification exists to re-arm it.  This is a
    one-shot backstop, not a polling loop: a busy backstop waits for the next
    real completion notification instead of scheduling itself again.
    """
    if not session_id:
        return False
    with _codex_queue_retry_timers_lock:
        existing = _codex_queue_retry_timers.get(session_id)
        if existing is not None and existing.is_alive():
            return False

        def retry():
            with _codex_queue_retry_timers_lock:
                _codex_queue_retry_timers.pop(session_id, None)
            _core._pump_codex_resume_queue(session_id, _backstop=True)

        timer = threading.Timer(_CODEX_QUEUE_RETRY_BACKSTOP_DELAY_S, retry)
        timer.daemon = True
        _codex_queue_retry_timers[session_id] = timer
        timer.start()
    return True


def _pump_codex_resume_queue(session_id, *, _backstop=False):
    """Ask the worker to own one authoritative queued-delivery transaction."""
    if not _core._pending_resume_retry_due(session_id):
        return {"ok": True, "waiting": "backoff"}
    if _core._resume_queue_engine_busy(session_id):
        retry_scheduled = bool(
            _core._schedule_codex_queue_retry(session_id)
            if not _backstop else False
        )
        return {
            "ok": True,
            "waiting": "busy",
            "retry_scheduled": retry_scheduled,
        }
    with _core._pending_resume_lock:
        best_effort_head = str(
            (_core._pending_resume_queue.get(session_id) or [""])[0] or ""
        )
    result = _core.resume_session_codex(
        session_id,
        best_effort_head,
        _from_queue=True,
        queued_delivery_transaction_protocol=1,
    )
    if result.get("ok") and (result.get("delivered") or result.get("empty")):
        _core._pending_resume_retry_after.pop(session_id, None)
    elif not result.get("ok"):
        _core._mark_pending_resume_retry(session_id)
    return result


_devin_pump_last_wait = {}


def _note_devin_pump_wait(session_id, reason, **fields):
    """Log why a queued Devin message is not being delivered, once per change.

    The pump ticks every 5s and used to wait silently, so a stuck queue left
    no trace in activity.log. One line per (session, reason) change keeps the
    log quiet while making the cause visible.
    """
    key = (reason, tuple(sorted(fields.items())))
    if _devin_pump_last_wait.get(session_id) == key:
        return
    _devin_pump_last_wait[session_id] = key
    detail = " ".join(f"{k}={v}" for k, v in fields.items())
    _core._log_activity(
        "inject", "Q_WAIT",
        f"session={session_id} engine=devin reason={reason} {detail}".rstrip(),
    )


def _pump_devin_resume_queue(session_id):
    """Deliver at most one durable Devin CLI message, preserving FIFO order.

    Unlike the Codex pump, this pump does not remove the message from the
    queue immediately on a successful ``Popen``. The message stays queued
    until the Devin CLI writes it to its own ``prompt_history`` table
    (proof-of-delivery). The ``_start_devin_delivery_proof_watchdog`` thread
    handles the actual removal or requeue.
    """
    lock = _core._devin_queue_pump_lock(session_id)
    if not lock.acquire(blocking=False):
        return {"ok": True, "waiting": "already-pumping"}
    try:
        if not _core._pending_resume_retry_due(session_id):
            return {"ok": True, "waiting": "backoff"}
        if _core._resume_queue_engine_busy(session_id):
            _note_devin_pump_wait(session_id, "engine-busy")
            return {"ok": True, "waiting": "busy"}
        raw_id = _core._devin_cli_raw_id(session_id)
        live_spawn = _core._find_live_spawn_entry_for_session(session_id)
        # Our own `devin acp` conn records its child pid in the session lock
        # file — that is CCC ownership, not an external owner. Without this
        # check every ACP-attached session would park its durable queue in
        # "external-owner" forever.
        acp_loaded = _core._devin_acp_session_loaded(raw_id)
        own_conn_holds_lock = False
        if (
            _core._devin_cli_session_live(raw_id)
            and live_spawn is None
            and not acp_loaded
        ):
            # A worker connection may retain the writer lock after losing
            # its loaded-session marker (conn re-created, worker restart).
            # It is ours, not an external client: re-attach through that same
            # conn below instead of waiting. Never race a `devin --resume -p`
            # onto it -- that can only fail with session_locked.
            owner_pid = _core._devin_cli_lock_pid(raw_id)
            if not (owner_pid and owner_pid == _core._acp_conn_pid("devin")):
                _note_devin_pump_wait(session_id, "external-owner", lock_pid=owner_pid)
                return {
                    "ok": True,
                    "queued": True,
                    "waiting": "external-owner",
                    "external_devin_owner": True,
                    "via": "devin-external-owner-queued",
                }
            own_conn_holds_lock = True
        with _core._pending_resume_lock:
            queue = _core._pending_resume_queue.get(session_id) or []
            text = queue[0] if queue else None
            delivery_slot = "resume"
            if text is None:
                text = _core._pending_devin_steers.get(session_id)
                delivery_slot = "steer"
        if text is None:
            return {"ok": True, "empty": True}

        # ACP-first drain: the conn already owns the session, or it is
        # dormant and loadable. `devin --resume -p` cannot attach to a
        # session our conn holds anyway, and cannot even start while the
        # CLI's interactive login has lapsed — the ACP drain covers both.
        # On an inconclusive result fall through to the CLI path.
        snap = _core._acp_session_snapshot("devin", raw_id) or {}
        if snap.get("status") == "active":
            return {"ok": True, "waiting": "busy"}
        acp_cwd = (
            snap.get("cwd")
            or _core._devin_cli_session_cwd(raw_id)
            or ""
        )
        acp_result = _core._devin_acp_try_steer(
            session_id, raw_id, acp_cwd, text, mode="send",
        )
        if acp_result and acp_result.get("ok"):
            drop = (
                {"field": "devin_steer", "action": "clear_if_matching",
                 "match": text}
                if delivery_slot == "steer"
                else {"field": "resume", "action": "pop_head_if_matching",
                      "match": text}
            )
            drop_tx = _core._apply_pending_input_operations(session_id, [drop])
            # The ACP prompt landed: settle the inject receipt too, or a
            # delivered message keeps showing as "outstanding" forever and
            # stuck-session triage chases a message that already arrived.
            _inject_receipts.close_receipt(session_id, text=text)
            return {"ok": True, "started": True, "via": "acp-prompt",
                    "result": acp_result,
                    "queue_cleanup_ok": bool((drop_tx or {}).get("ok"))}

        if own_conn_holds_lock:
            # The re-attach above did not land. Recycle only an idle conn
            # through its owner (never one that is mid-turn); the next tick
            # then finds the lock free and the ACP drain loads the session.
            recovery = _core._acp_close_idle_conn("devin")
            waiting = "owner-released" if recovery.get("closed") else "busy"
            _note_devin_pump_wait(session_id, waiting, lock_pid=_core._devin_cli_lock_pid(raw_id))
            return {"ok": True, "queued": True, "waiting": waiting}

        result = _core.resume_session_devin(
            session_id, text, _delivery_slot=delivery_slot,
        )
        # resume_session_devin already queues internally if a turn is running.
        # It starts both the startup-failure watchdog and the proof-of-delivery
        # watchdog. The durable queue is left intact until proof arrives.
        if result.get("queued"):
            _core._mark_pending_resume_retry(session_id)
            return {"ok": True, "waiting": "busy", "result": result}
        if not result or not result.get("ok"):
            _core._mark_pending_resume_retry(session_id)
            return {"ok": False, "waiting": "retry", "result": result}
        return {"ok": True, "started": True, "result": result}
    finally:
        lock.release()


def _codex_compaction_recovery_prompt(session_id, goals=None, recovery=None):
    goals = _core._codex_goals_snapshot() if goals is None else goals
    goal = goals.get(session_id) if isinstance(goals, dict) else None
    silent_turn = _core._codex_recovery_is_silent_turn(recovery)
    if isinstance(goal, dict) and str(goal.get("status") or "active").lower() == "active":
        if silent_turn:
            return (
                "Continue working toward the active goal after the previous turn went silent. "
                "Resume from the current repository and conversation state, do not "
                "repeat completed work, and finish and verify the original objective."
            )
        return (
            "Continue working toward the active goal after context compaction. "
            "Resume from the current repository and conversation state, do not "
            "repeat completed work, and finish and verify the original objective."
        )
    if silent_turn:
        return (
            "Continue the task after the previous turn went silent. Resume from the "
            "current repository and conversation state, do not repeat completed work, "
            "and finish and verify the original request."
        )
    return (
        "Continue the task that was interrupted by context compaction. Resume "
        "from the current repository and conversation state, do not repeat "
        "completed work, and finish and verify the original request."
    )


def _codex_compaction_recovery_suppress_unlocked(state, reason, now):
    recovery = state.get("compaction_recovery")
    if not isinstance(recovery, dict):
        return
    recovery["status"] = "suppressed"
    recovery["suppressed_reason"] = str(reason)
    label = (
        "Silent-turn recovery"
        if _core._codex_recovery_is_silent_turn(recovery)
        else "Compaction recovery"
    )
    recovery["reason"] = f"{label} suppressed: {reason}"
    recovery["suppressed_at"] = float(now)
    _core._codex_coordination_event_unlocked(
        state,
        _core._codex_recovery_event_kind(recovery, "suppressed"),
        detail=recovery["reason"],
        now=now,
    )


def _run_codex_compaction_recovery_once(session_id, now=None):
    """Advance one conversation's bounded post-compaction recovery episode."""
    sid = str(session_id or "").strip()
    now = time.time() if now is None else float(now)
    if not sid:
        return {"ok": False, "waiting": "missing-session"}

    goals = _core._codex_goals_snapshot()
    with _core._pending_resume_lock:
        has_user_input = bool(_core._pending_resume_queue.get(sid))

    with _core._CODEX_APP_SERVER_LOCK:
        state = _core._CODEX_APP_SERVER_THREAD_STATE.get(sid)
        recovery = state.get("compaction_recovery") if isinstance(state, dict) else None
        if not isinstance(recovery, dict):
            return {"ok": True, "waiting": "not-armed"}
        recovery_status = str(recovery.get("status") or "waiting")
        if recovery_status in _core._CODEX_COMPACTION_RECOVERY_TERMINAL:
            return {"ok": True, "waiting": "terminal"}
        silent_turn = _core._codex_recovery_is_silent_turn(recovery)

        suppressed = None
        known_turns = {
            str(recovery.get("compaction_turn_id") or ""),
            str(recovery.get("recovery_turn_id") or ""),
        }
        latest_turn = str(state.get("active_turn_id") or state.get("last_turn_id") or "")
        if not silent_turn and latest_turn and latest_turn not in known_turns:
            suppressed = "later-turn"
        elif state.get("thread_needs_approval") or _core._codex_app_server_pending_approval_item(state):
            suppressed = "approval"
        elif state.get("active_flags"):
            suppressed = "active-flag"
        elif has_user_input and not silent_turn:
            suppressed = "queued-user-input"
        else:
            goal = goals.get(sid) if isinstance(goals, dict) else None
            goal_status = str(goal.get("status") or "") if isinstance(goal, dict) else ""
            if goal_status.lower() in ("paused", "blocked", "complete", "completed"):
                suppressed = f"goal-{'complete' if goal_status.lower() == 'completed' else goal_status.lower()}"
        if suppressed:
            _codex_compaction_recovery_suppress_unlocked(state, suppressed, now)
            _core._save_codex_app_server_state_unlocked()
            return {"ok": True, "suppressed": suppressed}

        last_progress_at = float(
            max(
                float(recovery.get("last_progress_at") or 0.0),
                float(recovery.get("last_attempt_at") or 0.0),
                float(recovery.get("compacted_at") or 0.0),
            )
        )
        if (
            recovery_status == "recovering"
            and now - last_progress_at < _core._CODEX_COMPACTION_RECOVERY_STALL_S
        ):
            return {"ok": True, "waiting": "recovery-in-flight"}
        if (
            recovery_status == "waiting"
            and int(recovery.get("attempts") or 0) == 0
            and not silent_turn
            and now - last_progress_at < _core._CODEX_COMPACTION_RECOVERY_GRACE_S
        ):
            return {"ok": True, "waiting": "grace"}
        if now < float(recovery.get("next_attempt_at") or 0.0):
            return {"ok": True, "waiting": "backoff"}

        active_item = state.get("active_item") if isinstance(state.get("active_item"), dict) else None
        if active_item and active_item.get("in_flight", True):
            if active_item.get("type") == "contextCompaction":
                return {"ok": True, "waiting": "compacting"}
            return {"ok": True, "waiting": "active-tool"}

        # Successful turn/start RPCs consume the same bounded retry budget as
        # failed ones. A turn that never emits completion must not loop forever.
        if int(recovery.get("attempts") or 0) >= _core._CODEX_COMPACTION_RECOVERY_MAX_ATTEMPTS:
            recovery["status"] = "exhausted"
            recovery["reason"] = "Recovery attempts exhausted"
            _core._codex_coordination_event_unlocked(
                state, _core._codex_recovery_event_kind(recovery, "exhausted"),
                detail=recovery["reason"], now=now,
            )
            _core._save_codex_app_server_state_unlocked()
            return {"ok": True, "exhausted": True}

        active_turn = bool(
            state.get("active_turn_id")
            or str(state.get("status") or "").lower() == "active"
        )

    if active_turn:
        # CCC never interrupts a live turn on its own authority. File an
        # approval ask and hold the episode until the user answers it from
        # the dashboard (approve → interrupt below; dismiss → suppress).
        ask_reason = (
            "Codex turn went silent. Interrupt it so recovery can resume the task?"
            if silent_turn else
            "Codex turn stalled after context compaction. Interrupt it so recovery can resume the task?"
        )
        ask = _core._file_interrupt_ask(
            sid, "codex-recovery", ask_reason, {"kind": "codex-interrupt"})
        ask_status = (ask or {}).get("status") or "pending"
        if ask is None or ask_status == "pending":
            with _core._CODEX_APP_SERVER_LOCK:
                state = _core._CODEX_APP_SERVER_THREAD_STATE.get(sid) or {}
                recovery = state.get("compaction_recovery")
                if isinstance(recovery, dict):
                    recovery["reason"] = (
                        "Waiting for approval to interrupt the stalled turn"
                    )
                    recovery["next_attempt_at"] = now + 30.0
                    _core._save_codex_app_server_state_unlocked()
            return {"ok": True, "waiting": "interrupt-approval"}
        if ask_status == "dismissed":
            with _core._CODEX_APP_SERVER_LOCK:
                state = _core._CODEX_APP_SERVER_THREAD_STATE.get(sid) or {}
                if isinstance(state.get("compaction_recovery"), dict):
                    _codex_compaction_recovery_suppress_unlocked(
                        state, "interrupt-declined", now)
                    _core._save_codex_app_server_state_unlocked()
            return {"ok": True, "suppressed": "interrupt-declined"}
        # approved → the user said go; execute the interrupt.
        # Mark and persist before the RPC: Codex can emit turn/completed while
        # turn/interrupt is still waiting for its JSON-RPC response. Reset any
        # partial assistant delta so that interrupt completion cannot be
        # mistaken for a successful terminal reply.
        with _core._CODEX_APP_SERVER_LOCK:
            state = _core._CODEX_APP_SERVER_THREAD_STATE.get(sid) or {}
            recovery = state.get("compaction_recovery")
            if not isinstance(recovery, dict):
                return {"ok": False, "waiting": "not-armed"}
            recovery["status"] = "interrupting"
            recovery["reason"] = (
                "Interrupting silent stalled Codex turn"
                if _core._codex_recovery_is_silent_turn(recovery)
                else "Interrupting stalled Codex turn after compaction"
            )
            recovery["saw_agent_output"] = False
            recovery["last_attempt_at"] = now
            recovery["next_attempt_at"] = now + _core._CODEX_COMPACTION_RECOVERY_INTERRUPT_SETTLE_S
            _core._codex_coordination_event_unlocked(
                state,
                _core._codex_recovery_event_kind(recovery, "interrupting"),
                detail=recovery["reason"],
                now=now,
            )
            _core._save_codex_app_server_state_unlocked()
        interrupted = _core._codex_interrupt_via_app_server(sid)
        if interrupted.get("ok") and isinstance(ask, dict) and ask.get("id"):
            _core._mark_interrupt_ask(ask["id"], "executed")
        with _core._CODEX_APP_SERVER_LOCK:
            state = _core._CODEX_APP_SERVER_THREAD_STATE.get(sid) or {}
            recovery = state.get("compaction_recovery")
            if not isinstance(recovery, dict):
                return {"ok": False, "waiting": "not-armed"}
            if interrupted.get("ok"):
                # The interrupt RPC is authoritative. Clearing the volatile
                # local turn marker prevents a lost completion notification
                # from causing an unbounded interrupt loop; the normal writer
                # gate still re-checks Codex before starting the retry.
                state["status"] = "idle"
                state.pop("active_turn_id", None)
                state.pop("active_writer", None)
                queue_handoff = bool(
                    has_user_input and _core._codex_recovery_is_silent_turn(recovery)
                )
                if queue_handoff:
                    _codex_compaction_recovery_suppress_unlocked(
                        state, "queued-user-input", now
                    )
                _core._save_codex_app_server_state_unlocked()
                if queue_handoff:
                    _core._schedule_codex_queue_pump(sid)
                return {
                    "ok": True,
                    "interrupted": True,
                    "queue_handoff": queue_handoff,
                    "result": interrupted,
                }
            pump_after_save = False
            if str(recovery.get("status") or "") not in _core._CODEX_COMPACTION_RECOVERY_TERMINAL:
                recovery["status"] = "waiting"
                recovery["reason"] = interrupted.get("error") or "Could not interrupt stalled Codex turn"
                recovery["next_attempt_at"] = now + _core._CODEX_COMPACTION_RECOVERY_RETRY_S
                if interrupted.get("code") == "codex_no_active_turn":
                    state["status"] = "idle"
                    state.pop("active_turn_id", None)
                    recovery["next_attempt_at"] = now
                    pump_after_save = has_user_input
                else:
                    # turn/interrupt itself keeps erroring (e.g. the process
                    # behind the turn is gone but the app-server never says
                    # codex_no_active_turn) — unlike the "recovery turn didn't
                    # start" path below, this branch never incremented
                    # attempts, so it retried every _RETRY_S forever and
                    # active_turn_id/active_writer never cleared, wedging the
                    # writer gate and queuing every future send permanently
                    # (OPS-1098-class incident, 2026-09-11).
                    interrupt_attempts = int(recovery.get("interrupt_attempts") or 0) + 1
                    recovery["interrupt_attempts"] = interrupt_attempts
                    if interrupt_attempts >= _core._CODEX_COMPACTION_RECOVERY_MAX_ATTEMPTS:
                        recovery["status"] = "exhausted"
                        recovery["reason"] = "Could not interrupt stalled Codex turn after repeated attempts"
                        state["status"] = "idle"
                        state.pop("active_turn_id", None)
                        state.pop("active_writer", None)
                        _core._codex_coordination_event_unlocked(
                            state,
                            _core._codex_recovery_event_kind(recovery, "exhausted"),
                            detail=recovery["reason"],
                            now=now,
                        )
                        pump_after_save = has_user_input
            _core._save_codex_app_server_state_unlocked()
        if pump_after_save:
            _core._schedule_codex_queue_pump(sid)
        return {"ok": False, "interrupted": False, "result": interrupted}

    if has_user_input and silent_turn:
        # Turn is already idle and a real user message is waiting: deliver
        # that instead of the synthetic "went silent" nudge. Mirrors the
        # queue_handoff done above when an active stalled turn had to be
        # interrupted first.
        with _core._CODEX_APP_SERVER_LOCK:
            state = _core._CODEX_APP_SERVER_THREAD_STATE.get(sid) or {}
            recovery = state.get("compaction_recovery")
            if not isinstance(recovery, dict):
                return {"ok": False, "waiting": "not-armed"}
            _codex_compaction_recovery_suppress_unlocked(state, "queued-user-input", now)
            _core._save_codex_app_server_state_unlocked()
        _core._schedule_codex_queue_pump(sid)
        return {"ok": True, "suppressed": "queued-user-input", "queue_handoff": True}

    with _core._CODEX_APP_SERVER_LOCK:
        recovery_snapshot = dict(
            (_core._CODEX_APP_SERVER_THREAD_STATE.get(sid) or {}).get("compaction_recovery")
            or {}
        )
    prompt = _codex_compaction_recovery_prompt(
        sid, goals=goals, recovery=recovery_snapshot
    )
    with _core._CODEX_APP_SERVER_LOCK:
        state = _core._CODEX_APP_SERVER_THREAD_STATE.get(sid) or {}
        recovery = state.get("compaction_recovery")
        if not isinstance(recovery, dict):
            return {"ok": False, "waiting": "not-armed"}
        attempts = int(recovery.get("attempts") or 0) + 1
        recovery["attempts"] = attempts
        recovery["status"] = "recovering"
        recovery["reason"] = _core._codex_recovery_activity_text(recovery)
        recovery["saw_agent_output"] = False
        recovery["last_attempt_at"] = now
        recovery["next_attempt_at"] = now + _core._CODEX_COMPACTION_RECOVERY_RETRY_S
        _core._save_codex_app_server_state_unlocked()

    result = _core.resume_session_codex(sid, prompt, _from_queue=True)
    started = bool(result and result.get("ok") and not result.get("queued"))
    with _core._CODEX_APP_SERVER_LOCK:
        state = _core._CODEX_APP_SERVER_THREAD_STATE.get(sid) or {}
        recovery = state.get("compaction_recovery")
        if not isinstance(recovery, dict):
            return {"ok": False, "started": False, "result": result}
        # Notifications can prove execution resumed before turn/start returns.
        # Never overwrite that terminal latch with the RPC's older snapshot.
        if str(recovery.get("status") or "") in _core._CODEX_COMPACTION_RECOVERY_TERMINAL:
            return {"ok": bool(result and result.get("ok")),
                    "started": started, "result": result}
        if started:
            recovery["status"] = "recovering"
            recovery["reason"] = _core._codex_recovery_activity_text(recovery)
            if result.get("turn_id"):
                recovery["recovery_turn_id"] = str(result["turn_id"])
            _core._codex_coordination_event_unlocked(
                state,
                _core._codex_recovery_event_kind(recovery, "started"),
                detail=recovery["reason"],
                now=now,
            )
            _core._save_codex_app_server_state_unlocked()
            return {"ok": True, "started": True, "result": result}

        error = (result or {}).get("error") or "Codex recovery turn did not start"
        recovery["last_error"] = str(error)
        if int(recovery.get("attempts") or 0) >= _core._CODEX_COMPACTION_RECOVERY_MAX_ATTEMPTS:
            recovery["status"] = "exhausted"
            recovery["reason"] = (
                "Silent-turn recovery attempts exhausted"
                if _core._codex_recovery_is_silent_turn(recovery)
                else "Compaction recovery attempts exhausted"
            )
            _core._codex_coordination_event_unlocked(
                state,
                _core._codex_recovery_event_kind(recovery, "exhausted"),
                detail=str(error),
                now=now,
            )
            exhausted = True
        else:
            recovery["status"] = "waiting"
            recovery["reason"] = str(error)
            recovery["next_attempt_at"] = now + _core._CODEX_COMPACTION_RECOVERY_RETRY_S
            exhausted = False
        _core._save_codex_app_server_state_unlocked()
    return {
        "ok": False,
        "started": False,
        "exhausted": exhausted,
        "result": result,
    }


def _codex_reconcile_recovery_goal_threads(goals, now):
    """Rediscover active goal turns after a CCC server restart.

    Volatile writer/turn status is intentionally not restored from disk. A
    bounded thread/read observes those goal threads without acquiring a writer;
    the saved activity timestamp remains authoritative for the same turn.
    """
    if not isinstance(goals, dict):
        return
    for sid, goal in goals.items():
        if not isinstance(goal, dict):
            continue
        if str(goal.get("status") or "active").lower() != "active":
            continue
        with _core._CODEX_APP_SERVER_LOCK:
            state = _core._CODEX_APP_SERVER_THREAD_STATE.get(str(sid)) or {}
            status = str(state.get("status") or "").lower()
            if status in ("active", "idle") or state.get("active_turn_id"):
                continue
            last = float(_core._codex_recovery_reconciled_at.get(str(sid), 0.0) or 0.0)
            if now - last < _core._CODEX_RECOVERY_RECONCILE_S:
                continue
            _core._codex_recovery_reconciled_at[str(sid)] = float(now)
        try:
            _core._codex_app_server_thread_is_active(str(sid), start_if_needed=True)
        except Exception:
            continue


def _codex_recovery_watchdog_session_ids(goals, now):
    """Arm silent-turn episodes and return every nonterminal recovery sid."""
    with _core._pending_resume_lock:
        queued_sids = {
            str(sid) for sid, queue in _core._pending_resume_queue.items() if queue
        }
    changed = False
    session_ids = []
    with _core._CODEX_APP_SERVER_LOCK:
        for sid, state in _core._CODEX_APP_SERVER_THREAD_STATE.items():
            if not isinstance(state, dict):
                continue
            recovery = state.get("compaction_recovery")
            if (
                isinstance(recovery, dict)
                and str(recovery.get("status") or "")
                not in _core._CODEX_COMPACTION_RECOVERY_TERMINAL
            ):
                session_ids.append(str(sid))
                continue

            active = bool(
                state.get("active_turn_id")
                or str(state.get("status") or "").lower() == "active"
            )
            if not active:
                continue
            source_turn_id = str(
                state.get("active_turn_id") or state.get("last_turn_id") or ""
            )
            if not source_turn_id:
                continue
            goal = goals.get(str(sid)) if isinstance(goals, dict) else None
            active_goal = bool(
                isinstance(goal, dict)
                and str(goal.get("status") or "active").lower() == "active"
            )
            has_user_input = str(sid) in queued_sids
            if not active_goal and not has_user_input:
                continue
            if state.get("thread_needs_approval") or state.get("active_flags"):
                continue
            active_item = (
                state.get("active_item")
                if isinstance(state.get("active_item"), dict)
                else None
            )
            if active_item and active_item.get("in_flight", True):
                continue
            try:
                last_activity_at = float(
                    state.get("last_activity_at") or state.get("last_event_at") or 0.0
                )
            except (TypeError, ValueError):
                last_activity_at = 0.0
            if not last_activity_at or now - last_activity_at < _core._CODEX_SILENT_TURN_STALL_S:
                continue
            if (
                isinstance(recovery, dict)
                and _core._codex_recovery_is_silent_turn(recovery)
                and str(recovery.get("source_turn_id") or "") == source_turn_id
                and (
                    not has_user_input
                    or (
                        recovery.get("suppressed_reason") == "interrupt-declined"
                        and now - float(recovery.get("suppressed_at") or 0.0)
                        < _core._INTERRUPT_ASK_DISMISS_SNOOZE_S
                    )
                )
            ):
                # A queued user message normally justifies re-arming recovery
                # for the same stalled turn (new intent worth retrying for).
                # But when the last attempt was declined, `_file_interrupt_ask`
                # will just hand back the same dismissed entry for
                # _INTERRUPT_ASK_DISMISS_SNOOZE_S — re-arming on every 5s
                # watchdog tick during that window only spams
                # turn_recovery_armed/interrupt-declined events with no
                # chance of a different outcome (OPS-749).
                continue

            episode_id = f"silent-turn-{source_turn_id}"
            recovery = {
                "episode_id": episode_id,
                "trigger": "silent-turn",
                "source_turn_id": source_turn_id,
                # Existing bounded recovery machinery keys completion and
                # interrupt races through this compatibility field.
                "compaction_turn_id": source_turn_id,
                "triggered_at": float(now),
                "compacted_at": float(now),
                "last_progress_at": last_activity_at,
                "status": "waiting",
                "attempts": 0,
                "next_attempt_at": float(now),
                "reason": "Active Codex turn went silent without completing",
                "compaction_in_flight": False,
                "saw_agent_output": False,
            }
            state["compaction_recovery"] = recovery
            _core._codex_coordination_event_unlocked(
                state,
                "turn_recovery_armed",
                detail="Active goal turn went silent; preparing recovery",
                now=now,
            )
            session_ids.append(str(sid))
            changed = True
        if changed:
            _core._save_codex_app_server_state_unlocked()
    return session_ids


def _run_codex_recovery_watchdog_once(now=None):
    """Recover compaction episodes and silent active goal turns."""
    now = time.time() if now is None else float(now)
    _core._codex_load_coordination_state()
    goals = _core._codex_goals_snapshot()
    _codex_reconcile_recovery_goal_threads(goals, now)
    session_ids = _codex_recovery_watchdog_session_ids(goals, now)
    results = []
    for sid in session_ids:
        try:
            results.append((sid, _core._run_codex_compaction_recovery_once(sid, now=now)))
        except Exception as exc:
            results.append((sid, {"ok": False, "error": str(exc)}))
    return results


# ── Terminal-queue drain safety (CCC-455) ───────────────────────────────────
# A terminal-queue entry must NEVER be silently consumed: the 2026-07-02
# incident (dd6f2efe) popped an entry while a foreign `claude --resume` still
# owned the session, handed it to `wt send` (rc 0, transport=resume), and wt's
# then-broken resume adapter lost the text — queue empty, transcript never
# advanced. Three defenses below, all used by the watcher drain loop:
#   1. failed deliveries re-queue at the FRONT with a retry backoff;
#   2. wt-send deliveries are only PROVISIONALLY consumed — the receipt
#      (WT-77) is polled until the transcript proves `landed`, and a verified
#      `lost` re-queues the text and forces the retry to bypass wt;
#   3. undeliverable-forever drops (dead session) log loudly instead of
#      vanishing.
_pending_terminal_retry_after = {}
_TERMINAL_QUEUE_RETRY_DELAY_S = 60.0
_terminal_drain_receipts = []          # [{sid, text, receipt_id, deadline, last_check}]
_TERMINAL_DRAIN_RECEIPT_DEADLINE_S = 600.0
_TERMINAL_DRAIN_RECEIPT_POLL_S = 15.0
_terminal_drain_skip_wt = set()        # sids whose next drain attempt bypasses wt

# P0b: scoped 2-tick escalation for the foreign-live-writer hold (a live
# session with a pid CCC has no recognized channel to, after the WT-worker
# fifo fast path above also found nothing). {(sid, pid): {"first_seen",
# "escalated"}}. Keyed on pid too so a session whose process was replaced
# starts a fresh incident rather than inheriting stale escalated state.
_foreign_writer_hold_incidents = {}
_foreign_writer_hold_lock = threading.Lock()


def _note_foreign_writer_hold(sid, pid):
    """Track consecutive watcher observations of `sid` being held as a
    foreign live writer. Returns True exactly once per incident, on the
    SECOND consecutive observation (the watcher ticks every 5s, so this
    lands ~5-10s after the message was first queued, depending on tick
    phase) -- never on the very first. The WT-129/WT-131 postmortem this
    exists for was a message that queued for 15+ minutes with zero visible
    signal; escalating on a single momentary read would also false-alarm on
    a fresh worker whose workers.json entry hasn't landed on disk yet. A
    second observation ~5s later costs almost nothing and rules that out."""
    key = (sid, pid)
    with _core._foreign_writer_hold_lock:
        # A previous incident for this sid under a DIFFERENT pid (the
        # process was replaced) must not leave the new one pre-escalated.
        for stale in [k for k in _core._foreign_writer_hold_incidents if k[0] == sid and k[1] != pid]:
            _core._foreign_writer_hold_incidents.pop(stale, None)
        state = _core._foreign_writer_hold_incidents.get(key)
        if state is None:
            _core._foreign_writer_hold_incidents[key] = {
                "first_seen": time.time(), "escalated": False,
            }
            return False
        if state["escalated"]:
            return False
        state["escalated"] = True
        return True


def _clear_foreign_writer_hold(sid):
    """Call once `sid` leaves the held state (delivered, queue drained, or a
    channel became reachable) so a later, unrelated hold on the same sid
    starts its own fresh 2-tick window instead of inheriting stale state."""
    with _core._foreign_writer_hold_lock:
        for key in [k for k in _core._foreign_writer_hold_incidents if k[0] == sid]:
            _core._foreign_writer_hold_incidents.pop(key, None)


# P0c: a global, server-backed incident feed for the delivery-health banner.
# Two sources, both in-process (no `wt` subprocess anywhere in this path):
#   (a) active P0b foreign-writer holds -- auto-resolve, no ack needed.
#   (b) receipts.json rows newly transitioned to "lost" -- these are
#       permanent historical facts, not self-resolving, so they need a
#       durable per-ID ack. The very first read baselines every
#       already-lost receipt as acked ONCE EVER (never per-restart, so a
#       loss that happens while CCC is down still surfaces on the next
#       start) -- otherwise every one of the ~73 pre-existing losses would
#       paint the banner red immediately on first boot after this ships.
def _wt_receipts_path():
    """Mirrors watchtower.receipts._receipts_file(): lives next to the
    outbox. WatchTower has no dedicated env var for this file of its own --
    it derives the directory from $WATCHTOWER_OUTBOX_FILE, so honor that
    override too when set, for the same reason WATCHTOWER_WORKERS_FILE is
    honored above."""
    outbox_env = os.environ.get("WATCHTOWER_OUTBOX_FILE")
    if outbox_env:
        return Path(outbox_env).expanduser().parent / "receipts.json"
    return _core._WT_HOME / "receipts.json"


def _wt_read_receipts():
    """Receipt rows read straight from receipts.json, in-process. No
    subprocess, no `wt receipts` CLI call -- WT's daemon remains the
    sweeper/owner of this file; CCC only ever reads it."""
    try:
        with open(_core._wt_receipts_path()) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    rows = data.get("receipts") if isinstance(data, dict) else None
    return rows if isinstance(rows, list) else []


def _injection_health_state_path():
    if _test_isolation_active():
        return Path(tempfile.gettempdir()) / "ccc-test-injection-health.json"
    return _core.COMMAND_CENTER_STATE_DIR / "injection-health.json"


def _load_injection_health_state():
    try:
        with open(_core._injection_health_state_path()) as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("receipts_baselined", False)
    data.setdefault("acked_lost_receipt_ids", [])
    return data


def _save_injection_health_state(state):
    path = _core._injection_health_state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = str(path) + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f)
    os.replace(tmp, path)


def _active_foreign_writer_holds():
    """Escalated (2nd-consecutive-tick) P0b incidents still open. Auto-
    resolving -- there's no ack list for these, _clear_foreign_writer_hold
    already removes an entry the moment it stops being true."""
    with _core._foreign_writer_hold_lock:
        return [
            {"sid": sid, "pid": pid, "first_seen": state["first_seen"]}
            for (sid, pid), state in _core._foreign_writer_hold_incidents.items()
            if state.get("escalated")
        ]


def _foreign_writer_hold_for_sid(sid):
    """The escalated hold for this session, if any (CCC-796): a session with
    a live process but no recognized delivery channel (no spawn-registry
    entry, no tty, not a WatchTower-worker FIFO) gets queued input parked
    here forever -- there's no auto-recovery, only a human opening a real
    terminal to the session (which attaches a tty and unblocks it). Exposed
    per-sid on /api/session-status so a queued mode=send bubble can say so,
    instead of the generic "current turn is still running" (which implies
    it'll clear on its own)."""
    with _core._foreign_writer_hold_lock:
        for (hold_sid, pid), state in _core._foreign_writer_hold_incidents.items():
            if hold_sid == sid and state.get("escalated"):
                return {"pid": pid, "first_seen": state["first_seen"]}
    return None


def _build_injection_health():
    """The banner's single source of truth. Baselines historical losses on
    its very first call ever (persisted, not per-restart), then reports only
    NEWLY lost receipts (not yet acked) plus any active foreign-writer hold."""
    state = _load_injection_health_state()
    receipts = _wt_read_receipts()
    lost = [r for r in receipts if r.get("status") == "lost"]
    if not state["receipts_baselined"]:
        state["acked_lost_receipt_ids"] = list({
            str(r.get("id") or "") for r in lost if r.get("id")
        })
        state["receipts_baselined"] = True
        _save_injection_health_state(state)
    acked = set(state["acked_lost_receipt_ids"])
    new_lost = [r for r in lost if str(r.get("id") or "") not in acked]
    active_holds = _active_foreign_writer_holds()
    return {
        "active_holds": active_holds,
        "new_lost_receipts": [
            {
                "id": r.get("id"),
                "sid": r.get("sid"),
                "engine": r.get("engine"),
                "transport": r.get("transport"),
                "sent_at": r.get("sent_at"),
                # The message's own first ~60 chars, so a lost receipt reads
                # as "this specific message to this session" instead of a
                # bare id -- needed to tell which of several sends is at
                # fault when the same session shows up more than once.
                "preview": r.get("needle"),
                # A blank at_send.path means the receipt couldn't snapshot a
                # baseline at send time -- that's a proof-path gap, not
                # necessarily proof the message itself never landed.
                "proof_available": bool((r.get("at_send") or {}).get("path")),
            }
            for r in new_lost
        ],
        "any_active": bool(active_holds or new_lost),
    }


def _ack_injection_health(receipt_id=None, ack_all=False):
    """Durably dismiss one lost-receipt incident (or all currently known
    ones) so it doesn't keep alarming across reloads. Active foreign-writer
    holds aren't ack-able -- they clear themselves."""
    state = _load_injection_health_state()
    acked = set(state["acked_lost_receipt_ids"])
    if ack_all:
        for r in _wt_read_receipts():
            if r.get("status") == "lost" and r.get("id"):
                acked.add(str(r["id"]))
    elif receipt_id:
        acked.add(str(receipt_id))
    state["acked_lost_receipt_ids"] = sorted(acked)
    _save_injection_health_state(state)
    return _core._build_injection_health()


def _terminal_queue_retry_due(sid, now=None):
    now = time.time() if now is None else float(now)
    return now >= float(_core._pending_terminal_retry_after.get(sid, 0.0) or 0.0)


def _mark_terminal_queue_retry(sid, now=None, delay=None):
    now = time.time() if now is None else float(now)
    delay = _TERMINAL_QUEUE_RETRY_DELAY_S if delay is None else float(delay)
    _core._pending_terminal_retry_after[sid] = now + max(0.0, delay)


# Outcomes the SESSION ITSELF refused, as opposed to CCC failing to deliver.
# `compact_failed` is Claude Code answering a delivered /compact with
# `compact_result: "failed"` ("Not enough messages to compact." on a freshly
# compacted session). Retrying cannot change any of these, so the watcher
# must consume the entry instead of requeueing it at the front: observed
# 2026-08-26 (twice), a queued /compact that landed right after a successful
# compaction was re-sent every 60s until the dashboard restarted.
_TERMINAL_QUEUE_TERMINAL_CODES = frozenset({
    "compact_failed",
    "compact_unsupported_engine",
    "compact_needs_manual",
    "clear_unsupported_engine",
})


def _terminal_queue_result_is_terminal(result):
    """True when a drained entry's failure is final (drop it, don't retry)."""
    if not isinstance(result, dict):
        return False
    return str(result.get("code") or "") in _TERMINAL_QUEUE_TERMINAL_CODES


# CCC-984: several terminal-queue gates above (ask-question, active-acp,
# tty-busy, headless-turn-wait, bg-not-ready) `continue` with NO log line —
# a stuck item is invisible until it eventually resolves or falls into one
# of the few paths that DO log (INJECT_STALLED, "dropping ... dead
# session"). A session whose busy/ready check stays wrong indefinitely (the
# actual failure mode is elsewhere) then looks like total silence: no
# error, no retry evidence, nothing to grep — exactly what made CCC-984
# ("messages are not sent into the conversation") impossible to diagnose
# from logs alone. Throttle to once per sid+reason per 60s so a stuck item
# leaves a paper trail without adding log volume to the normal 5s poll.
_terminal_queue_hold_log_at = {}
_TERMINAL_QUEUE_HOLD_LOG_INTERVAL_S = 60.0


def _log_terminal_queue_hold(sid, reason):
    now = time.time()
    key = (sid, reason)
    last = _terminal_queue_hold_log_at.get(key, 0.0)
    if now - last < _TERMINAL_QUEUE_HOLD_LOG_INTERVAL_S:
        return
    _terminal_queue_hold_log_at[key] = now
    try:
        _core._log_activity(
            "inject", "Q_HELD",
            f"session={sid} reason={reason} — queued terminal input held, "
            "will keep retrying every 5s",
        )
    except Exception:
        pass


# CCC-1002: a held entry (ask-question / active-acp / tty-busy / headless-
# turn / bg-not-ready / tool-child-blocks-inject) previously retried every 5s
# forever. Observed holding 12 minutes, then firing the now-stale command
# into a live turn that started well after the command was queued, aborting
# it. Past this ceiling the head-of-queue entry is dropped instead of kept
# armed — the context it was queued for no longer exists.
_terminal_queue_hold_since: dict = {}
_TERMINAL_QUEUE_HOLD_TTL_S = 600.0  # 10 min


def _terminal_queue_clear_hold(sid):
    _core._terminal_queue_hold_since.pop(sid, None)


def _promote_codex_terminal_inputs(sid, *, prefix=""):
    """Move staged Codex prompts into its resume FIFO in one durable write."""
    def move():
        with _core._pending_terminal_input_lock:
            terminal = _core._pending_terminal_input_queue.get(sid) or []
            prompts, remaining = [], []
            for row in terminal:
                text = _queued_text_key(row)
                if (isinstance(row, _PendingInputHandoff)
                        or (_core._SLASH_COMMAND_TRIGGER_RE.match(text)
                            and text.split(None, 1)[0] in _core._CODEX_SLASH_NAME_SET)):
                    remaining.append(row)
                else:
                    prompts.append(row)
            if not prompts:
                return False
            if remaining:
                _core._pending_terminal_input_queue[sid] = remaining
            else:
                _core._pending_terminal_input_queue.pop(sid, None)
        first = prompts[0]
        if prefix and isinstance(first, _PendingInputEntry) and not _is_unattended_auto_continue(first):
            prompts[0] = _PendingInputEntry(f"{prefix}\n\n{first}", first.pending_id, first.attr)
        with _core._pending_resume_lock:
            _core._pending_resume_queue.setdefault(sid, []).extend(prompts)
        return True

    return _core._mutate_pending_inputs({sid}, move)


def _drop_dead_terminal_queue(sid, *, code):
    """Discard terminal input when there is no remaining delivery target.

    A fresh Claude hook sidecar says a session was recently alive, not that a
    one-shot process still has a tty, FIFO, or worker channel.  Terminal input
    cannot revive that process safely, so make the terminal outcome durable
    and visible instead of re-parking it for another failed inject.
    """
    transaction = _core._apply_pending_input_operations(sid, [{
        "field": "terminal", "action": "clear",
    }])
    dropped = list((transaction.get("value") or [[]])[0] or [])
    _core._pending_terminal_retry_after.pop(sid, None)
    _core._clear_foreign_writer_hold(sid)
    _terminal_queue_clear_hold(sid)
    for dropped_text in dropped:
        # A dropped entry will never land -- clear its receipt so the
        # outstanding-inject API stops reporting it once the (louder) Q_DROP
        # line below has already surfaced the failure.
        _inject_receipts.close_receipt(sid, text=dropped_text)
        _core._complete_pending_input_handoff(dropped_text)
        try:
            _core._log_activity(
                "inject", "Q_DROP",
                f"session={sid} code={code} text={str(dropped_text)[:40]!r} "
                "— no live delivery target; dropped as undeliverable",
            )
        except Exception:
            pass
    return dropped


# Holds that say "a turn is running" -- the only ones a wedged child can fake.
_RECOVERABLE_HOLD_REASONS = frozenset({
    "headless_turn", "tool_child_blocks_inject", "orphaned_spawn",
})


def _live_claude_spawn_for_recovery(sid):
    """Live Claude child for `sid`: this process's own spawn, else one the
    worker created after the dashboard booted (only in the shared on-disk
    registry). Without the fallback, force-restart and auto-recovery are blind
    to worker-spawned children and a stalled session can't be restarted."""
    spawn = _core._find_live_spawn_entry_for_session(sid)
    if spawn is None:
        from ccc_server import spawn_registry
        spawn = spawn_registry._disk_spawn_entry_for_session(sid)
    if spawn is None or (spawn.get("engine") or "claude") != "claude":
        return None
    return spawn


_ORPHAN_ADOPT_RETRY_S = 30.0
_orphan_adopt_last: dict = {}


def _adopt_orphaned_spawn(sid, now=None):
    """Re-adopt a live CCC-spawned Claude child this process lost track of.

    A dashboard or worker restart wipes the in-memory spawn list, but the
    child keeps reading its stdin FIFO and is still in the on-disk spawn
    registry. The engine owner (the worker when engines are routed, else
    this process) reattaches it from that registry, which verifies the pid
    is still a Claude process and reopens the FIFO writer. Never writes to a
    process that is not in CCC's own registry. Throttled per session, so a
    genuinely dead channel still falls through to hold + recovery.

    Returns True when the session now has a reachable channel; the caller
    re-evaluates on the next tick so the usual busy checks apply to it.
    """
    now = time.time() if now is None else now
    if now - _orphan_adopt_last.get(sid, 0.0) < _ORPHAN_ADOPT_RETRY_S:
        return False
    _orphan_adopt_last[sid] = now
    try:
        if _core._control_plane_routes_engines():
            adopted = _core._control_plane_request(
                "engine.adopt", {}, engine_timeout=True,
            )
            if not (isinstance(adopted, dict) and adopted.get("ok")):
                return False
            reachable = bool(_worker_owned_claude_input_state(sid).get("owned"))
        else:
            _core._reattach_spawned_orphans(
                skip_engines=("kimi", "grok", "freehand"),
                only_engines=("claude", "codex"),
            )
            reachable = _core._find_live_spawn_entry_for_session(sid) is not None
    except Exception:
        return False
    if reachable:
        _core._log_activity(
            "inject", "ADOPT",
            f"session={sid} — re-adopted a live CCC-spawned child after its "
            "spawn handle was lost (restart); delivering through its FIFO",
        )
    return reachable


def _inject_recovery_state_path():
    return str(_core.COMMAND_CENTER_STATE_DIR / "inject-recovery.json")


def _maybe_recover_stuck_hold(sid, reason, held_s, now):
    """CCC-27: recover a live CCC-owned Claude child that holds queued input
    while its own stdout log shows no progress. Returns True if it acted.

    All loop guards live in `inject_recovery.decide`; the attempt is persisted
    before the child is touched, and the message is re-delivered exactly once
    through `--resume` (mirrors the GH #71 stale-headless path).
    """
    if reason not in _RECOVERABLE_HOLD_REASONS:
        return False
    from ccc_server import inject_recovery as ir
    if not ir.enabled():
        return False
    spawn = _live_claude_spawn_for_recovery(sid)
    if spawn is None:
        return False
    with _core._pending_terminal_input_lock:
        queue = _core._pending_terminal_input_queue.get(sid) or []
        head = str(queue[0]) if queue else None
    if head is None:
        return False
    try:
        log_silent_s = now - os.stat(spawn.get("log") or "").st_mtime
    except OSError:
        log_silent_s = None
    started = _core._spawn_entry_started_epoch(spawn)
    path = _inject_recovery_state_path()
    msg_hash = ir.text_hash(head)
    action, why = ir.decide(
        ir.get(sid, path),
        held_s=held_s,
        log_silent_s=log_silent_s,
        spawn_age_s=(now - started) if started else None,
        tool_child=bool(_core._spawn_entry_active_tool_child(spawn)),
        msg_hash=msg_hash,
        now=now,
    )
    if action == ir.GIVE_UP:
        ir.mark_stuck(sid, why, now=now, path=path)
        _core._log_activity(
            "inject", "RECOVER_GIVEUP",
            f"session={sid} reason={why} — queued input is stuck behind a live "
            "child that is not progressing; auto-recovery exhausted, needs a "
            "manual force-restart",
        )
        return False
    if action != ir.RECOVER:
        return False
    # RESIL-5: shared wake ledger (cap per session, no second wake without
    # progress from the first). A refusal parks the session for a human.
    from ccc_server import wake_guard
    try:
        transcript = _core._usage_limit_session_path("claude", sid)
    except Exception:
        transcript = None
    allowed, guard_why = wake_guard.request(
        sid, source="inject-recovery", incident=msg_hash,
        transcript_path=str(transcript) if transcript else None, now=now,
        path=str(_core.COMMAND_CENTER_STATE_DIR / "session-wakes.json"),
    )
    if not allowed:
        if guard_why != "disabled":
            ir.mark_stuck(sid, f"wake_guard:{guard_why}", now=now, path=path)
        _core._log_activity(
            "inject", "RECOVER_GUARDED",
            f"session={sid} reason={guard_why} — wake ledger refused another "
            "automatic recovery; needs a manual force-restart",
        )
        return False
    ir.record_attempt(sid, msg_hash, now=now, path=path)
    transaction = _core._apply_pending_input_operations(sid, [{
        "field": "terminal", "action": "pop_head",
    }])
    text = ((transaction.get("value") or [None])[0])
    if text is None:
        return False
    _core._log_activity(
        "inject", "RECOVER",
        f"session={sid} pid={spawn.get('pid')} held={held_s:.0f}s "
        f"log_silent={log_silent_s:.0f}s reason={reason} — retiring the "
        "unresponsive child and re-delivering the queued message via resume",
    )
    _core._retire_unresponsive_spawn_entry(
        spawn, terminate=True, reason="inject_recovery",
        caller="terminal-queue-watcher",
    )
    _terminal_queue_clear_hold(sid)
    result = None
    try:
        result = _core.resume_session_headless(sid, text)
    except Exception:
        result = None
    if not (isinstance(result, dict) and result.get("ok")):
        # Delivery not proven: keep the text. The recovery attempt is already
        # spent, so the budget still bounds any retry.
        _requeue_terminal_input_front(sid, text)
    else:
        _inject_receipts.close_receipt(sid, text=text)
        _core._complete_pending_input_handoff(text)
    return True


def _force_restart_session(sid):
    """Manual "Force restart": retire this session's live CCC-owned Claude
    child and, if a message is queued for it, re-deliver that via resume.
    A human asked, so the auto-recovery budget is reset (`inject_stuck`
    cleared). Never touches sessions CCC does not own."""
    if _core._is_devin_cli_session(sid):
        return _force_restart_devin_session(sid)
    from ccc_server import inject_recovery as ir
    spawn = _live_claude_spawn_for_recovery(sid)
    if spawn is None:
        return {"ok": False, "error": "no live CCC-owned Claude process for this session"}
    ir.clear_stuck(sid, _inject_recovery_state_path())
    from ccc_server import wake_guard
    wake_guard.clear(sid, str(_core.COMMAND_CENTER_STATE_DIR / "session-wakes.json"))
    transaction = _core._apply_pending_input_operations(sid, [{
        "field": "terminal", "action": "pop_head",
    }])
    text = ((transaction.get("value") or [None])[0])
    _core._log_activity(
        "inject", "FORCE_RESTART",
        f"session={sid} pid={spawn.get('pid')} queued={text is not None} "
        "— manual restart requested from the UI",
    )
    _core._retire_unresponsive_spawn_entry(
        spawn, terminate=True, reason="force_restart", caller="api-force-restart",
    )
    _terminal_queue_clear_hold(sid)
    if text is None:
        return {"ok": True, "restarted": True, "redelivered": False}
    result = _core.resume_session_headless(sid, text)
    if not (isinstance(result, dict) and result.get("ok")):
        _requeue_terminal_input_front(sid, text)
        return {"ok": False, "restarted": True, "redelivered": False,
                "error": (result or {}).get("error") or "resume failed; message kept queued"}
    _inject_receipts.close_receipt(sid, text=text)
    _core._complete_pending_input_handoff(text)
    return {"ok": True, "restarted": True, "redelivered": True}


def _devin_cli_lock_pid_owner(sid, raw_id, pid):
    """Decide whether CCC owns the process recorded in a Devin CLI session
    lock file, so a manual restart never touches another client's session.

    Checked, in order, all without a subprocess: does ``pid`` match CCC's own
    `devin acp` connection transport (multiplexes many sessions — the lock
    holds one of its own child pids, not the transport pid itself, per
    ``_pump_devin_resume_queue``'s ownership comment), or a live CCC spawn
    entry for this session (a one-shot ``devin --resume -p``). If neither
    matches directly, one ``ps`` call resolves ``pid``'s parent — a human
    clicked a button, this is not a list/poll path. Owned when that parent is
    the ACP transport, the spawn entry, or this process directly.
    """
    acp_pid = _core._acp_conn_pid("devin")
    spawn = _core._find_live_spawn_entry_for_session(sid)
    spawn_pid = spawn.get("pid") if isinstance(spawn, dict) else None
    if pid == acp_pid:
        return {"owned": True, "via": "acp", "spawn": spawn, "cmd": ""}
    if pid == spawn_pid:
        return {"owned": True, "via": "spawn", "spawn": spawn, "cmd": ""}
    ppid, cmd = None, ""
    try:
        proc = subprocess.run(
            ["/bin/ps", "-o", "ppid=,command=", "-p", str(pid)],
            capture_output=True, text=True, timeout=2,
        )
        lines = (proc.stdout or "").strip().splitlines()
        if proc.returncode == 0 and lines:
            parts = lines[0].strip().split(None, 1)
            ppid = int(parts[0])
            cmd = parts[1].strip() if len(parts) > 1 else ""
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    if ppid is not None and ppid == acp_pid:
        return {"owned": True, "via": "acp", "spawn": spawn, "cmd": cmd}
    if ppid is not None and ppid == spawn_pid:
        return {"owned": True, "via": "spawn", "spawn": spawn, "cmd": cmd}
    if ppid is not None and ppid == os.getpid():
        return {"owned": True, "via": "direct", "spawn": spawn, "cmd": cmd}
    return {"owned": False, "via": None, "spawn": spawn, "cmd": cmd}


def _force_restart_devin_session(sid):
    """Manual "Restart session" for a devin-cli sid.

    Retires CCC's own stuck Devin owner — either the shared `devin acp`
    connection or a one-shot `devin --resume -p` spawn — clears a stale
    session lock left by a process that has since died, and re-arms the
    durable queue pump so anything parked with ``waiting: "external-owner"``
    gets a chance to drain. Refuses outright, and never kills anything, when
    a live *other* client (Devin Desktop, a `devin` TUI, another CCC
    instance) still holds the session lock, or when CCC's own owner is
    mid-turn (interrupting a turn is what Stop is for)."""
    raw_id = _core._devin_cli_raw_id(sid)
    pid = _core._devin_cli_lock_pid(raw_id)
    action = "none"
    if pid and _core._devin_cli_pid_alive(pid):
        owner = _devin_cli_lock_pid_owner(sid, raw_id, pid)
        if not owner["owned"]:
            short_cmd = (owner.get("cmd") or "?")[:80]
            return {
                "ok": False,
                "error": (
                    f"This Devin session is open in another client "
                    f"(pid {pid}: {short_cmd}). Close it there, then retry."
                ),
            }
        snap = _core._acp_session_snapshot("devin", raw_id) or {}
        if snap.get("status") == "active":
            return {"ok": False, "error": "Devin is mid-turn; use Stop first"}
        if owner["via"] == "spawn" and owner.get("spawn") is not None:
            _core._retire_unresponsive_spawn_entry(
                owner["spawn"], terminate=True, reason="force_restart",
                caller="api-force-restart-devin",
            )
            action = "retired_spawn"
        else:
            # The `devin acp` connection is shared by every Devin session;
            # closing it would kill another session's running turn. The conn
            # lives in the worker, so it decides.
            closed = _core._acp_close_idle_conn("devin")
            if closed.get("busy"):
                return {
                    "ok": False,
                    "error": (
                        f"{closed['busy']} other Devin session(s) are mid-turn on "
                        "the shared connection; retry when they finish"
                    ),
                }
            if closed.get("closed"):
                action = "retired_acp_conn"
            try:
                if _core._devin_cli_pid_alive(pid):
                    os.kill(pid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError, OSError, ValueError):
                pass
            if action == "none":
                action = "killed_pid"
        # Give the kill a brief, bounded window to land before deciding
        # whether the lock is stale enough to remove below — a fresh
        # SIGTERM often hasn't been reaped yet on the very next line.
        deadline = time.time() + 0.5
        while time.time() < deadline and _core._devin_cli_pid_alive(pid):
            time.sleep(0.05)

    # Clean up a now-stale lock file. Re-read right before unlinking so a
    # new owner that grabbed the lock in the meantime is never clobbered.
    for locks_dir in _core._devin_cli_locks_dirs():
        lock_path = locks_dir / f"{raw_id}.lock"
        try:
            text = lock_path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if not text:
            continue
        try:
            lock_pid = int(text.split()[0])
        except ValueError:
            continue
        if lock_pid == pid and not _core._devin_cli_pid_alive(lock_pid):
            lock_path.unlink(missing_ok=True)

    _core._pending_resume_retry_after.pop(sid, None)
    with _core._pending_resume_lock:
        had_queued = bool(_core._pending_resume_queue.get(sid)) or bool(
            _core._pending_devin_steers.get(sid)
        )
    result = _core._pump_devin_resume_queue(sid)
    _core._log_activity(
        "inject", "FORCE_RESTART",
        f"session={sid} engine=devin lock_pid={pid} action={action} "
        "— manual restart requested from the UI",
    )
    redelivered = bool(
        had_queued and isinstance(result, dict) and result.get("started")
    )
    return {"ok": True, "restarted": True, "redelivered": redelivered}


def _terminal_queue_hold_or_expire(sid, reason):
    """Record another tick of holding `sid`'s head entry, or — once held past
    `_TERMINAL_QUEUE_HOLD_TTL_S` — drop that stale entry instead. Either way
    the caller should `continue` to the next sid; returns nothing."""
    now = time.time()
    started = _core._terminal_queue_hold_since.setdefault(sid, now)
    if _maybe_recover_stuck_hold(sid, reason, now - started, now):
        return
    if now - started < _core._TERMINAL_QUEUE_HOLD_TTL_S:
        _core._log_terminal_queue_hold(sid, reason)
        return
    _core._terminal_queue_hold_since.pop(sid, None)
    transaction = _core._apply_pending_input_operations(sid, [{
        "field": "terminal", "action": "pop_head",
    }])
    dropped_text = ((transaction.get("value") or [None])[0])
    if dropped_text is None:
        return
    _inject_receipts.close_receipt(sid, text=dropped_text)
    _core._complete_pending_input_handoff(dropped_text)
    _core._pending_terminal_retry_after.pop(sid, None)
    try:
        _core._log_activity(
            "inject", "Q_DROP",
            f"session={sid} code=held_ttl_expired "
            f"text={str(dropped_text)[:40]!r} — queued input held "
            f"{_core._TERMINAL_QUEUE_HOLD_TTL_S:.0f}s (reason={reason}) with no "
            "delivery window; dropped as stale instead of firing into an "
            "unrelated later turn",
        )
    except Exception:
        pass


def _requeue_terminal_input_front(sid, text):
    """Put a popped-but-undelivered entry back where it came from (front,
    preserving order relative to anything queued behind it)."""
    with _core._codex_queue_pump_lock(sid):
        if _is_unattended_auto_continue(text):
            try:
                with _core._auto_resume_exclusive_lock():
                    if not _core._is_auto_resume_opted_in(sid):
                        _inject_receipts.close_receipt(sid, text=text, outcome="dropped")
                        _core._complete_pending_input_handoff(text)
                        return False
                    return _requeue_terminal_input_front_unlocked(sid, text)
            except OSError:
                _inject_receipts.close_receipt(sid, text=text, outcome="dropped")
                _core._complete_pending_input_handoff(text)
                return False
        return _requeue_terminal_input_front_unlocked(sid, text)


def _requeue_terminal_input_front_unlocked(sid, text):
    return bool(_core._apply_pending_input_operations(sid, [{
        "field": "terminal", "action": "insert_front", "value": text,
    }]).get("ok"))


def _verify_terminal_drain_receipts(now=None):
    """Poll in-flight wt-send receipts for drained terminal-queue entries.

    Bounded work: only entries this watcher actually handed to wt are tracked
    (normally zero), each polled at most every _TERMINAL_DRAIN_RECEIPT_POLL_S.
    `landed` = delivery proven against the transcript, done. `lost` = wt
    verified the text never arrived — re-queue it and make the retry skip wt.
    Deadline expiry with the receipt still unverified does NOT re-send (the
    transcript may have absorbed the text in a form the needle can't match;
    re-sending would double-deliver) — but it logs instead of vanishing."""
    now = time.time() if now is None else float(now)
    for item in list(_core._terminal_drain_receipts):
        if now - float(item.get("last_check") or 0.0) < _TERMINAL_DRAIN_RECEIPT_POLL_S:
            continue
        item["last_check"] = now
        rec = None
        try:
            wt_bin = _core._wt_cli_path() or "wt"
            proc = subprocess.run(
                [wt_bin, "receipts", "get", item["receipt_id"]],
                capture_output=True, text=True, timeout=10,
            )
            if proc.returncode == 0:
                rec = json.loads(proc.stdout or "")
        except (OSError, subprocess.TimeoutExpired, ValueError, json.JSONDecodeError):
            rec = None
        rec_status = (rec or {}).get("status") if isinstance(rec, dict) else None
        if rec_status == "landed":
            _core._terminal_drain_receipts.remove(item)
            _inject_receipts.close_receipt(item["sid"], text=item["text"])
            _core._complete_pending_input_handoff(item["text"])
        elif rec_status == "lost":
            _core._terminal_drain_receipts.remove(item)
            _core._terminal_drain_skip_wt.add(item["sid"])
            _core._requeue_terminal_input_front(item["sid"], item["text"])
            _core._mark_terminal_queue_retry(item["sid"], delay=5.0)
            print(
                f"[terminal-queue] wt-send receipt {item['receipt_id']} LOST — "
                f"re-queued input for {item['sid']} (next attempt bypasses wt)",
                flush=True,
            )
        elif now > float(item.get("deadline") or 0.0):
            _core._terminal_drain_receipts.remove(item)
            _inject_receipts.close_receipt(item["sid"], text=item["text"])
            _core._complete_pending_input_handoff(item["text"])
            print(
                f"[terminal-queue] wt-send receipt {item['receipt_id']} still "
                f"unverified after {int(_TERMINAL_DRAIN_RECEIPT_DEADLINE_S)}s — "
                f"treating as delivered for {item['sid']}",
                flush=True,
            )


# ── Stray process reaper ────────────────────────────────────────────────────
# A leaked server.py/ccc_worker.py process (e.g. escaped from a test harness
# with a faked $HOME) can sit around for days running stale code — and if it
# wins the pending-inputs watcher flock, that stale code runs with authority
# over live sessions. Incident: a 5-day-old orphan ran pre-fix auto-resume
# code and injected "continue" into a live Codex session 118 times before
# anyone noticed. This reaper runs inside the same watcher tick that already
# owns that flock, throttled to once per _STRAY_REAPER_INTERVAL_S so it never
# slows the 5s tick, and kills any candidate PID that: matches this repo's
# absolute server.py/ccc_worker.py path, is not this process, is not the
# dashboard's or worker's own launchd-managed PID, is not an
# --archive-refresh-worker child (this dashboard's own short-lived helper),
# and has been alive longer than _STRAY_REAPER_AGE_THRESHOLD_S.
_STRAY_REAPER_INTERVAL_S = 60
_STRAY_REAPER_AGE_THRESHOLD_S = 600
_STRAY_REAPER_LAST_RUN = {"ts": 0.0}
_STRAY_REAPER_LOG = []
_STRAY_REAPER_LOG_LOCK = threading.Lock()
_STRAY_REAPER_LAUNCHD_LABELS = (
    "com.github.claude-command-center.server",
    "com.github.claude-command-center",
    "com.github.claude-command-center.worker",
)
_STRAY_REAPER_PID_RE = re.compile(r'"PID"\s*=\s*(\d+);')


def _stray_reaper_recent_entries():
    """Last N reaped-process entries for /api/health. Never raises."""
    with _STRAY_REAPER_LOG_LOCK:
        return list(_core._STRAY_REAPER_LOG[-20:])


def _stray_reaper_target_paths():
    """Absolute paths of this repo's server.py and ccc_worker.py."""
    base = os.path.dirname(os.path.abspath(__file__))
    return (
        os.path.join(base, "server.py"),
        os.path.join(base, "ccc_worker.py"),
    )


def _stray_reaper_candidate_pids():
    """PIDs of any process whose command line mentions this repo's
    server.py or ccc_worker.py by absolute path. Never raises."""
    pids = set()
    for path in _core._stray_reaper_target_paths():
        try:
            out = subprocess.run(
                ["pgrep", "-f", path],
                capture_output=True, text=True, timeout=5,
            ).stdout
        except Exception:
            continue
        for line in (out or "").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                pids.add(int(line))
            except ValueError:
                pass
    return pids


def _stray_reaper_pid_args(pid):
    """Full command line for `pid`, or "" if the process is already gone."""
    try:
        out = subprocess.run(
            ["ps", "-p", str(pid), "-o", "args="],
            capture_output=True, text=True, timeout=5,
        ).stdout
    except Exception:
        return ""
    return (out or "").strip()


def _stray_reaper_pid_age_s(pid, now):
    """Seconds since `pid` started, or None if unknown (never guess)."""
    try:
        out = subprocess.run(
            ["ps", "-p", str(pid), "-o", "lstart="],
            capture_output=True, text=True, timeout=5,
        ).stdout
    except Exception:
        return None
    raw = (out or "").strip()
    if not raw:
        return None
    try:
        started = datetime.strptime(raw, "%a %b %d %H:%M:%S %Y")
    except ValueError:
        return None
    return now - started.timestamp()


def _stray_reaper_legitimate_pids():
    """PIDs launchd already recognizes as this dashboard's or worker's own,
    plus this process itself. A failed/absent launchctl lookup just means
    nothing is excluded from that label -- never raises."""
    legit = {os.getpid()}
    for label in _STRAY_REAPER_LAUNCHD_LABELS:
        try:
            out = subprocess.run(
                ["launchctl", "list", label],
                capture_output=True, text=True, timeout=5,
            ).stdout
        except Exception:
            continue
        m = _STRAY_REAPER_PID_RE.search(out or "")
        if m:
            try:
                legit.add(int(m.group(1)))
            except ValueError:
                pass
    return legit


def _stray_reaper_wait_for_death(pid, checks=6, interval=0.5):
    """Poll for up to ~checks*interval seconds for `pid` to exit."""
    for _ in range(checks):
        if not _is_pid_alive(pid, perm_alive=True):
            return True
        time.sleep(interval)
    return False


def _stray_reaper_reap(pid, args, age_s):
    """SIGTERM, then SIGKILL if still alive after the poll window. Never
    raises -- a kill race (already gone) or a permission failure (not ours
    to kill) just means no log entry."""
    try:
        os.kill(pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        return
    if not _stray_reaper_wait_for_death(pid):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except PermissionError:
            return
    entry = {
        "pid": pid,
        "args": args,
        "age_s": round(age_s),
        "killed_at": time.time(),
    }
    with _STRAY_REAPER_LOG_LOCK:
        _core._STRAY_REAPER_LOG.append(entry)
        del _core._STRAY_REAPER_LOG[:-20]
    print(f"[stray-reaper] killed pid {pid} (alive {round(age_s)}s): {args}", flush=True)


def _stray_reaper_scan_and_reap(now):
    legitimate = _stray_reaper_legitimate_pids()
    for pid in _stray_reaper_candidate_pids():
        if pid in legitimate:
            continue
        args = _stray_reaper_pid_args(pid)
        if not args:
            continue  # race: already gone
        if "--archive-refresh-worker" in args:
            continue  # this dashboard's own short-lived archive-refresh child
        age_s = _stray_reaper_pid_age_s(pid, now)
        if age_s is None:
            continue  # unknown age: never guess, skip
        if age_s <= _STRAY_REAPER_AGE_THRESHOLD_S:
            continue
        _stray_reaper_reap(pid, args, age_s)


def _run_stray_process_reaper_once(now=None):
    """Throttled entry point for the resume-queue watcher tick. Internally
    caps itself to once per _STRAY_REAPER_INTERVAL_S so the caller's 5s tick
    stays fast; never raises."""
    now = now if now is not None else time.time()
    if now - _core._STRAY_REAPER_LAST_RUN["ts"] < _STRAY_REAPER_INTERVAL_S:
        return
    _core._STRAY_REAPER_LAST_RUN["ts"] = now
    try:
        _stray_reaper_scan_and_reap(now)
    except Exception:
        pass


def _start_resume_queue_watcher() -> None:
    """Drain queued prompts once fire-and-watch engines or live terminal sessions go idle."""
    global _pending_inputs_watcher_lock_file, _pending_inputs_watcher_retry_started
    if _pending_inputs_watcher_lock_file is not None:
        return
    lock_path = _core.PENDING_INPUTS_FILE.with_suffix(".watcher.lock")
    lock_file = _core._acquire_pending_inputs_watcher_lock(lock_path)
    if lock_file is None:
        print("[pending-inputs] resume watcher owned by another CCC process", flush=True)
        # Do not permanently give up when an older sibling holds the lock. If
        # its watcher thread has died, its process still keeps the flock until
        # restart; this process must be ready to take over as soon as it drops.
        if not _pending_inputs_watcher_retry_started:
            _pending_inputs_watcher_retry_started = True

            def _retry_watcher_lock():
                global _pending_inputs_watcher_retry_started
                while _pending_inputs_watcher_lock_file is None:
                    time.sleep(5)
                    _core._start_resume_queue_watcher()
                _pending_inputs_watcher_retry_started = False

            threading.Thread(
                target=_retry_watcher_lock,
                daemon=True,
                name="resume-queue-watcher-lock-retry",
            ).start()
        return
    # Keep the lock handle local to the watcher wrapper. A global handle keeps
    # the flock alive if the thread exits unexpectedly, stranding every later
    # server behind a stale sibling process.
    _pending_inputs_watcher_lock_file = True
    _core._load_pending_inputs()
    _core._ingest_pending_input_handoffs()
    # Restore durable Codex coordination events before any app-server
    # notification persists (and would otherwise clobber) the state file.
    try:
        _core._codex_load_coordination_state()
    except Exception:
        pass
    def _watcher():
        while True:
            time.sleep(5)
            # Another local CCC may have accepted a message since the previous
            # pass. The single watcher owns delivery but always refreshes this
            # durable queue before draining it.
            _core._load_pending_inputs()
            _core._ingest_pending_input_handoffs()
            # Recovery is lower priority than every durable user message. Run
            # this before FIFO draining so a queued message suppresses its
            # conversation's automatic continuation instead of racing it.
            _core._run_codex_recovery_watchdog_once()
            _core._run_auto_handover_watchdog_once()
            # CCC-943: Antigravity turns a dead CCC process left running get a
            # continue note on their durable queue (drained just below).
            try:
                from ccc_server import antigravity_stream as _agy_stream
                _agy_stream.recover_interrupted_turns()
            except Exception:
                pass
            # Throttled internally to once per _STRAY_REAPER_INTERVAL_S; safe
            # to call every tick.
            _core._run_stray_process_reaper_once()
            with _core._pending_resume_lock:
                queued_sids = list(dict.fromkeys(
                    list(_core._pending_resume_queue.keys())
                    + list(_core._pending_devin_steers.keys())
                ))
            for sid in queued_sids:
                if _core._is_codex_session(sid):
                    _core._pump_codex_resume_queue(sid)
                    continue
                if _core._is_devin_cli_session(sid):
                    _core._pump_devin_resume_queue(sid)
                    continue
                # Share the delivery boundary with Antigravity's direct
                # sends so a new message cannot overtake a popped queue head.
                ownership = (_core._codex_queue_pump_lock(sid)
                             if _core._is_antigravity_session(sid) else None)
                if ownership is not None and not ownership.acquire(blocking=False):
                    continue
                try:
                    if not _core._pending_resume_retry_due(sid):
                        continue
                    if _core._resume_queue_engine_busy(sid):
                        continue
                    transaction = _core._apply_pending_input_operations(sid, [{
                        "field": "resume", "action": "pop_head",
                    }])
                    text = ((transaction.get("value") or [None])[0])
                    if text is None:
                        continue
                    result = None
                    try:
                        def _deliver_resume_queue_text():
                            if _core._is_codex_session(sid):
                                return _core.resume_session_codex(sid, text)
                            # Same ordered table as the inject router's tail
                            # (ccc_server/delivery.py); the hand-written copy
                            # that lived here had silently lost `aider`.
                            from ccc_server import delivery as _delivery
                            routed = _delivery.resume_via_transport(sid, text)
                            if routed is not None:
                                return routed
                            if _core._is_devin_cli_session(sid):
                                return _core._pump_devin_resume_queue(sid)
                            return {"ok": False}

                        result = _core._deliver_with_auto_resume_barrier(
                            sid, text, _deliver_resume_queue_text,
                        )
                    except Exception:
                        result = {"ok": False}
                    if result and result.get("blocked"):
                        # Circuit-breaker trip: drop, never requeue (see the
                        # terminal-queue watcher below for the same rule).
                        _core._pending_resume_retry_after.pop(sid, None)
                    elif not result or not result.get("ok"):
                        restored = _core._apply_pending_input_operations(sid, [{
                            "field": "resume", "action": "insert_front", "value": text,
                            "dedupe": True,
                        }])
                        if restored.get("ok"):
                            _core._mark_pending_resume_retry(sid)
                    elif result.get("auto_compacting"):
                        # Native compaction owns the queue until it exits.
                        # A trust refusal can finish immediately, so a generic
                        # 60s retry delay would still stall delivery.
                        _core._pending_resume_retry_after.pop(sid, None)
                    elif result.get("queued") or result.get("started"):
                        # "queued" means the engine already queued it internally.
                        # "started" (Devin) means the process launched but the
                        # durable queue is kept until prompt_history proves delivery.
                        _core._mark_pending_resume_retry(sid)
                    else:
                        _core._pending_resume_retry_after.pop(sid, None)
                finally:
                    if ownership is not None:
                        ownership.release()
            with _core._pending_terminal_input_lock:
                terminal_sids = list(_core._pending_terminal_input_queue.keys())
            for sid in terminal_sids:
                text = None
                try:
                    if _core._is_codex_session(sid):
                        from ccc_server.engines import _session_delivery_lock

                        with _session_delivery_lock(sid):
                            if _commit_compact.holding(sid) or _core._compact_request_in_flight(sid):
                                continue
                            promoted = _promote_codex_terminal_inputs(sid)
                        if not promoted.get("ok"):
                            continue
                        if promoted.get("value"):
                            _core._schedule_codex_queue_pump(sid)
                            continue
                    # CHEAP LIVENESS PRE-GATE (perf + stuck-queue cleanup):
                    # terminal input can only ever be injected into a LIVE
                    # session (tty / bg agent / live spawn). If the session
                    # isn't even a live candidate — no fresh sidecar, no live
                    # engine process — it is dead and its queued input is
                    # undeliverable forever. Without this gate the watcher ran
                    # the EXPENSIVE session_live_status() probe (~0.5s each) on
                    # every such dead sid every 5s, pinning a core on a session
                    # that closed weeks ago (observed: a 26-day-dead sid with 13
                    # stuck items). Drop the queue and skip the probe entirely.
                    # The memoized _archive_session_is_live is ~free and is a
                    # broad candidacy check, so it avoids expensive process
                    # probes for unquestionably old sessions.
                    # A compaction owns the session: its process is being
                    # swapped out, so liveness is false for a few seconds even
                    # though the session is coming back. Dropping here lost a
                    # message sent at the moment /compact ran (Q_DROP
                    # dead_session, 3s after INJECT). Hold it; the queue
                    # drains once the compaction commits.
                    if _commit_compact.holding(sid) or _core._compact_request_in_flight(sid):
                        _log_terminal_queue_hold(sid, "compact_in_progress")
                        continue
                    if not _core._archive_session_is_live(sid):
                        _core._drop_dead_terminal_queue(sid, code="dead_session")
                        continue
                    # Backoff gate (CCC-455): a sid whose last drain attempt
                    # failed or re-parked waits out its retry window before we
                    # spend another live-status probe on it.
                    if not _terminal_queue_retry_due(sid):
                        continue
                    # CRITICAL guard — never flush queued input while an
                    # AskUserQuestion is in-flight. The watcher previously
                    # only checked _session_status_is_busy() (status =
                    # busy/running), which can return False even when
                    # sidecar_tool == "AskUserQuestion" is still pending a
                    # user pick. Injecting queued text in that window made
                    # Claude Code synthesize a tool_result for the open
                    # AskUserQuestion (treating the queued text as the
                    # user's "answer") and continue the conversation —
                    # surfacing as "Claude continued silently past the
                    # question". The relay request file is the authoritative
                    # live signal; if a question is genuinely blocking, hold
                    # the queue until the user answers in the UI. Once the
                    # hook resolves it (deny-reply, no tool_result ever lands)
                    # the request file is gone and the queue drains — a plain
                    # transcript scan here would deadlock forever.
                    # One liveness snapshot for this sid this tick. Every
                    # gate below and the router call at the end read from
                    # it, so a status flicker between gate and delivery can
                    # no longer re-park a message that was just cleared
                    # (CCC-799), and the tool-child `ps` scan runs once.
                    probe = _liveness.Probe(sid)
                    status = probe.status
                    # `_archive_session_is_live` above admits fresh hook
                    # sidecars. That is intentionally broad for candidacy, but
                    # a just-exited `claude -p` leaves one fresh for 30 minutes:
                    # it has no process and no channel to receive a queued
                    # message. Require a real delivery target before popping
                    # the head, while retaining known worker/spawn channels
                    # whose registry status can momentarily lag.
                    if not status.get("live"):
                        live_spawn = probe.spawn()
                        wt_fifo = _core._wt_worker_fifo_entry_for_session(sid)
                        engine_worker = _worker_owned_claude_input_state(sid)
                        if (
                            live_spawn is None
                            and wt_fifo is None
                            and not engine_worker.get("owned")
                        ):
                            _core._drop_dead_terminal_queue(sid, code="dead_target")
                            continue
                    if _core._ask_question_blocking_inject(sid, status):
                        _core._terminal_queue_hold_or_expire(sid, "ask_question_blocking")
                        continue
                    if _commit_compact.holding(sid):
                        _core._terminal_queue_hold_or_expire(sid, "commit_compact")
                        continue
                    if _core._terminal_queue_waits_for_active_acp(status):
                        _core._terminal_queue_hold_or_expire(sid, "active_acp")
                        continue
                    if status.get("live") and status.get("tty") and _core._session_status_is_busy(status):
                        _core._terminal_queue_hold_or_expire(sid, "tty_busy")
                        continue
                    if _terminal_queue_waits_for_headless_turn(sid, status, probe=probe):
                        _core._terminal_queue_hold_or_expire(sid, "headless_turn")
                        continue
                    if status.get("live") and status.get("kind") == "bg":
                        if not _core._bg_agent_ready_for_input(sid, status):
                            _core._terminal_queue_hold_or_expire(sid, "bg_not_ready")
                            continue
                        # Channel recently proven broken (pty inject wrote ok
                        # but nothing landed) — hold instead of churning the
                        # queue through it every tick.
                        if time.time() - _bg_pty_inject_failures.get(sid, 0) < 600:
                            _core._terminal_queue_hold_or_expire(sid, "bg_pty_recent_failure")
                            continue
                    if status.get("live") and not status.get("tty"):
                        spawn = probe.spawn()
                        if spawn is not None and _core._tool_child_blocks_inject(
                            spawn, require_open_turn=True, probe=probe,
                        ):
                            _core._terminal_queue_hold_or_expire(sid, "tool_child_blocks_inject")
                            continue
                        # A live WatchTower-tracked worker's FIFO is a known,
                        # in-process-reachable channel even though CCC never
                        # spawned it itself. Recognizing it here keeps the
                        # foreign-writer hold below from blocking a message
                        # that _inject_text_into_session's own WT-worker fifo
                        # fast path (below) is about to be able to deliver.
                        wt_worker_reachable = (
                            spawn is None
                            and _core._wt_worker_fifo_entry_for_session(sid) is not None
                        )
                        engine_worker_reachable = (
                            spawn is None
                            and _worker_owned_claude_input_state(sid).get("owned")
                        )
                        # Foreign live writer (not ours, no channel): hold the
                        # queue until that process exits — injecting now would
                        # spawn a parallel resume and fork the transcript.
                        if (spawn is None and not wt_worker_reachable
                                and not engine_worker_reachable
                                and status.get("kind") != "bg" and status.get("pid")):
                            # A live child CCC itself spawned (worker-created
                            # after this dashboard booted) is recoverable,
                            # not foreign: let the hold/recovery path retire
                            # and resume it instead of parking forever.
                            if _live_claude_spawn_for_recovery(sid) is not None:
                                # Usually a restart dropped the in-memory
                                # handle while the child keeps reading its
                                # FIFO. Re-adopt it first; recovery (kill +
                                # resume) is only for a channel truly gone.
                                if _adopt_orphaned_spawn(sid):
                                    _core._clear_foreign_writer_hold(sid)
                                    continue
                                _core._terminal_queue_hold_or_expire(sid, "orphaned_spawn")
                                continue
                            if _core._note_foreign_writer_hold(sid, status.get("pid")):
                                _core._log_activity(
                                    "inject", "INJECT_STALLED",
                                    f"session={sid} pid={status.get('pid')} — "
                                    "live process, no recognized delivery "
                                    f"channel; wt send {sid} \"<text>\" reaches "
                                    "it directly",
                                )
                            continue
                        _core._clear_foreign_writer_hold(sid)
                    _terminal_queue_clear_hold(sid)
                    transaction = _core._apply_pending_input_operations(sid, [{
                        "field": "terminal", "action": "pop_head",
                    }])
                    text = ((transaction.get("value") or [None])[0])
                    if text is None:
                        continue
                    # CCC-455: a popped entry is only consumed by a PROVEN
                    # delivery. Failure re-queues at the front (with backoff);
                    # a wt-send handoff is tracked by receipt until the
                    # transcript confirms it landed.
                    result = None
                    try:
                        result = _core._deliver_with_auto_resume_barrier(
                            sid,
                            text,
                            lambda: _core._inject_text_into_session(
                                sid, text, _from_terminal_queue=True,
                                skip_wt=(sid in _core._terminal_drain_skip_wt),
                                source="terminal-queue-watcher",
                                probe=probe,
                            ),
                        )
                    except Exception:
                        result = None
                    _core._terminal_drain_skip_wt.discard(sid)
                    if not isinstance(result, dict):
                        result = {"ok": False}
                    if result.get("queued"):
                        # The inject re-parked it itself (foreign live writer,
                        # bg-undeliverable, invalid cwd) — entry is safe; back
                        # off so a held session isn't re-driven every 5s tick.
                        # CCC-28: this branch previously had no log line, so a
                        # message stuck re-parking itself every tick (never
                        # reaching a recognized hold reason above, never
                        # dropped) produced total silence forever — the exact
                        # "logged INJECT once, then nothing" symptom.
                        _log_terminal_queue_hold(sid, "requeued_self_queued")
                        _core._complete_pending_input_handoff(text)
                        if result.get("foreign_live_writer"):
                            # CCC-799: a foreign-live-writer re-park here can be
                            # a one-tick status race, not a persistently stuck
                            # session — the watcher's own gate above already
                            # confirmed a channel (spawn/wt-fifo/tty) via its
                            # OWN session_live_status() call this same tick,
                            # but _inject_text_into_session recomputes status
                            # independently and can catch the channel mid-
                            # flicker a beat later. The generic 60s backoff
                            # meant for genuinely stuck sessions was costing
                            # every real recovery an extra ~60-90s of queued-
                            # but-undelivered time (confirmed via
                            # activity.log: INJECT_STALLED to first delivery
                            # gaps landing right at ~60s + tick slack). Retry
                            # soon, same short window already used for the
                            # wt-receipt-lost case below.
                            _core._mark_terminal_queue_retry(sid, delay=5.0)
                        else:
                            _core._mark_terminal_queue_retry(sid)
                    elif result.get("blocked"):
                        # Circuit-breaker trip: TERMINAL, not a delivery
                        # failure. Requeueing at the front (the branch below)
                        # would re-offer the same blocked text every tick and
                        # turn a rate limit into a hot loop. Drop it; the
                        # attempt is in the held bucket for the human.
                        _inject_receipts.close_receipt(sid, text=text, outcome="dropped")
                        _core._complete_pending_input_handoff(text)
                        _core._pending_terminal_retry_after.pop(sid, None)
                    elif _core._terminal_queue_result_is_terminal(result):
                        # The session REFUSED the command (e.g. /compact on a
                        # just-compacted session: "Not enough messages to
                        # compact."). It was delivered; the answer is final.
                        # Requeueing would re-send it every backoff window
                        # forever. Consume it, loudly.
                        _inject_receipts.close_receipt(sid, text=text)
                        _core._complete_pending_input_handoff(text)
                        _core._pending_terminal_retry_after.pop(sid, None)
                        try:
                            _core._log_activity(
                                "inject", "Q_DROP",
                                f"session={sid} code={result.get('code')} "
                                f"text={str(text)[:40]!r} — session refused "
                                f"the queued command, not retrying: "
                                f"{result.get('error') or ''}",
                            )
                        except Exception:
                            pass
                    elif not result.get("ok"):
                        # CCC-28: a delivery attempt that fails outright
                        # (rather than being recognized as one of the named
                        # hold reasons above) also had no log line here,
                        # so a permanently-failing channel retried forever
                        # in total silence.
                        _log_terminal_queue_hold(sid, "requeued_after_failed_delivery")
                        _core._requeue_terminal_input_front(sid, text)
                        _core._mark_terminal_queue_retry(sid)
                    elif result.get("via") == "wt-send" and result.get("receipt_id"):
                        _core._terminal_drain_receipts.append({
                            "sid": sid,
                            "text": text,
                            "receipt_id": result["receipt_id"],
                            "deadline": time.time() + _TERMINAL_DRAIN_RECEIPT_DEADLINE_S,
                            "last_check": 0.0,
                        })
                    else:
                        _inject_receipts.close_receipt(sid, text=text)
                        _core._complete_pending_input_handoff(text)
                        _core._pending_terminal_retry_after.pop(sid, None)
                        _core._clear_foreign_writer_hold(sid)
                except Exception:
                    if isinstance(text, _PendingInputHandoff):
                        try:
                            _core._requeue_terminal_input_front(sid, text)
                            _core._mark_terminal_queue_retry(sid)
                        except Exception:
                            _core._pending_terminal_handoff_ids.pop(
                                text.handoff_id,
                                None,
                            )
            try:
                _core._verify_terminal_drain_receipts()
            except Exception:
                pass
    def _watcher_entry():
        global _pending_inputs_watcher_lock_file
        try:
            _watcher()
        finally:
            lock_file.close()
            _pending_inputs_watcher_lock_file = None
            # Restart locally as well: a transient watcher exception must not
            # leave this process dependent on a separate CCC instance.
            _core._start_resume_queue_watcher()

    threading.Thread(target=_watcher_entry, daemon=True, name="resume-queue-watcher").start()


# ── UX-fixes queue fixer resolution ─────────────────────────────────────────
# The old CCC-100 "continue" nudge watcher was removed: WatchTower now owns
# queue draining end-to-end (it pushes new work to a live worker's stream-json
# FIFO and resumes blocked sessions itself), so CCC injecting "continue" into
# queue workers is redundant — and worse, its loose claimer-resolution could
# match and double-wake a WT-spawned worker. The fixer-resolution helpers below
# survive because /api/ux-fixes/health still reports per-project liveness/stuck.
_UXQ_NUDGE_LOOKBACK_S = 48 * 3600
_UXQ_SESSION_ID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
# A UUID embedded anywhere in a free-form label (e.g. ``codex:<uuid>`` or
# ``codex-<uuid>``) — lets us recover a reachable id from an engine-prefixed
# claim label even when ``claimed_session_id`` was not supplied.
_UXQ_EMBEDDED_SESSION_ID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)


def _uxq_resolve_fixer_sid(item, *, registry_by_name=None):
    """Resolve a queue item's claimer to a reachable CCC session UUID, or "".

    Resolution order (cheapest first, all O(1) per item):
      1. ``claimed_session_id`` — the additive real-session field a worker can
         supply at claim time (preferred; exact).
      2. A UUID-shaped ``claimed_by`` (the historical happy path).
      3. A UUID embedded in an engine-prefixed ``claimed_by`` label.
      4. ``registry_by_name`` lookup — best-effort: if the label exactly matches
         a CCC-spawned session's launch ``name``, take that session's id. The
         caller passes a prebuilt name→sid map so this stays O(1) per item and
         the spawn registry is read at most once per health/nudge pass (no
         per-row file read, no subprocess).

    Returns "" when the claimer is a genuinely unreachable label (e.g. a ref
    like ``CCC-59`` or a free-form name with no spawn-registry match)."""
    claimed_sid = str((item or {}).get("claimed_session_id") or "").strip()
    if _UXQ_SESSION_ID_RE.match(claimed_sid):
        return claimed_sid
    label = str((item or {}).get("claimed_by") or (item or {}).get("closed_by") or "").strip()
    if not label:
        return ""
    if _UXQ_SESSION_ID_RE.match(label):
        return label
    m = _UXQ_EMBEDDED_SESSION_ID_RE.search(label)
    if m:
        return m.group(0)
    if registry_by_name:
        hit = registry_by_name.get(label)
        if hit and _UXQ_SESSION_ID_RE.match(hit):
            return hit
    return ""


def _uxq_spawn_names_to_sids():
    """name → session_id map from the spawn registry (read once per pass).

    Cheap: one file read via _load_spawn_registry(), no subprocess, no
    transcript parse. Used only to resolve label-claimed fixers for projects
    that already have open tickets (the candidacy gate is applied by callers)."""
    out = {}
    try:
        for entry in _core._load_spawn_registry():
            name = str(entry.get("name") or "").strip()
            sid = str(entry.get("session_id") or "").strip()
            if name and sid and _UXQ_SESSION_ID_RE.match(sid):
                out.setdefault(name, sid)
    except Exception:
        return {}
    return out


def _uxq_parse_ts(value):
    try:
        return datetime.fromisoformat(str(value or "").replace("Z", "+00:00")).timestamp()
    except (ValueError, TypeError):
        return 0
