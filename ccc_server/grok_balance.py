# Copyright (c) 2026 Amir Fish. All rights reserved.
# SPDX-License-Identifier: FSL-1.1-MIT
"""Grok Build credit exhaustion: detect it from Grok's own log.

Over ACP, Grok reports a failed turn only as ``"Internal error"``. The real
reason (for example ``API error (status 402 Payment Required): Grok Build
usage balance exhausted``) appears only in ``$GROK_HOME/logs/unified.jsonl``
as a ``turn.terminal_failure`` record. Without it, CCC kept starting new
Grok sessions on an empty balance; every one died at once with a bare
"Turn error" and its task was silently lost.

The log records failures but not successes, so the newest inference record
decides: a terminal 402 failure means the balance is out; a newer
``shell.turn.inference_start`` means a later attempt is running or has
succeeded. A turn that succeeds after a top-up therefore clears the state
without manual action.

Reads are a bounded tail and are cached by (mtime, size), so no call path
does work proportional to the log or to the number of sessions.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

TAIL_BYTES = 512 * 1024
_START = "shell.turn.inference_start"
_FAILURE = "turn.terminal_failure"

_lock = threading.Lock()
_cache = {"signature": None, "records": []}


def _grok_home():
    raw = os.environ.get("GROK_HOME", "").strip()
    return Path(os.path.expanduser(raw)) if raw else Path.home() / ".grok"


def log_path():
    override = os.environ.get("CCC_GROK_UNIFIED_LOG", "").strip()
    if override:
        return Path(os.path.expanduser(override))
    return _grok_home() / "logs" / "unified.jsonl"


def _records():
    """Inference start/failure records from the log tail, oldest first."""
    path = log_path()
    try:
        st = path.stat()
    except OSError:
        return []
    signature = (str(path), st.st_mtime_ns, st.st_size)
    with _lock:
        if _cache["signature"] == signature:
            return _cache["records"]
    records = []
    try:
        with open(path, "rb") as fh:
            if st.st_size > TAIL_BYTES:
                fh.seek(st.st_size - TAIL_BYTES)
                fh.readline()  # drop the partial first line
            for raw in fh:
                if b"inference_start" not in raw and b"terminal_failure" not in raw:
                    continue
                try:
                    event = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(event, dict) or event.get("msg") not in (_START, _FAILURE):
                    continue
                ctx = event.get("ctx") if isinstance(event.get("ctx"), dict) else {}
                records.append({
                    "msg": event["msg"], "ts": str(event.get("ts") or ""),
                    "sid": str(event.get("sid") or ""),
                    "status_code": ctx.get("status_code"),
                    "message": str(ctx.get("message") or "").strip(),
                })
    except OSError:
        return []
    with _lock:
        _cache.update(signature=signature, records=records)
    return records


def _is_balance_failure(rec):
    return (rec["msg"] == _FAILURE and (
        rec.get("status_code") == 402 or "balance exhausted" in rec["message"].lower()))


def balance_outage():
    """``{"since", "message", "session_id"}`` while Grok credit is exhausted, else None.

    ``since`` is the oldest 402 of the current run still in the log tail;
    ``last_failed_at`` is the newest."""
    latest = first = None
    failed_sids = set()  # sessions with a failure newer than the cursor
    for rec in reversed(_records()):
        if rec["msg"] == _START:
            if rec["sid"] in failed_sids:
                continue  # the start of a turn that failed later
            break  # a turn that is running or succeeded: no outage before it
        if not _is_balance_failure(rec):
            break
        failed_sids.add(rec["sid"])
        latest = latest or rec
        first = rec
    if latest is None:
        return None
    return {"since": first["ts"], "last_failed_at": latest["ts"],
            "message": latest["message"], "session_id": latest["sid"]}


def turn_failure_message(session_id, after_ts=""):
    """Grok's real reason for this session's latest failed turn, or ""."""
    sid = str(session_id or "")
    if not sid:
        return ""
    for rec in reversed(_records()):
        if rec["sid"] == sid and rec["msg"] == _FAILURE and rec["ts"] >= after_ts:
            return rec["message"]
    return ""


def describe(outage):
    """One plain sentence for spawn refusals and error rows."""
    return ("Grok Build credit is used up (HTTP 402; last refused at "
            + outage["last_failed_at"] + "). Grok turns fail immediately until"
            " the balance is topped up, so choose another engine.")
