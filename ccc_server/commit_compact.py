# Copyright (c) 2026 Amir Fish. All rights reserved.
# SPDX-License-Identifier: FSL-1.1-MIT
"""Commit compaction: compact a worker session before its next message.

Preview flag ``commit_compact`` (off by default). When a WatchTower worker
session finished its last turn with a ``git commit``/``git push`` and its
context is at least ``COMMIT_COMPACT_MIN_TOKENS``, the inject router compacts
it before delivering the next message: the message is queued, compaction runs
in the background, and the message is delivered afterwards with a one-line
note pointing at `ccc brief` for earlier detail.

Why lazy (at the next message, not at the commit): a session that never gets
another message spends nothing. Why after a commit: the work is saved in git,
so a summary loses less than one written mid-task. A 30-day replay of hermes
sessions put the saving of this between-turn version at roughly 3-5% of
tokens; it is a trial whose quality still has to be audited.

Reads only the tail of one transcript, and only when the flag is on.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time

from ccc_server import core as _core

FLAG = "commit_compact"
COMMIT_COMPACT_MIN_TOKENS = 100_000
_TAIL_BYTES = 2 * 1024 * 1024
_GIT_RE = re.compile(r"\bgit\b[^\n]*?\b(commit|push)\b")


def _read_tail_lines(path, limit=_TAIL_BYTES):
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            if size > limit:
                fh.seek(size - limit)
                fh.readline()  # drop the partial first line
            data = fh.read()
    except OSError:
        return []
    out = []
    for raw in data.splitlines():
        try:
            out.append(json.loads(raw))
        except (ValueError, UnicodeDecodeError):
            continue
    return out


def _claude_user_prompt(rec):
    if rec.get("type") != "user" or rec.get("isMeta") or rec.get("isCompactSummary"):
        return False
    content = (rec.get("message") or {}).get("content")
    if isinstance(content, str):
        return not content.startswith(("<local-command", "<command-name>"))
    if isinstance(content, list):
        return not any(isinstance(c, dict) and c.get("type") == "tool_result" for c in content)
    return False


def last_turn_facts_claude(records):
    """(context_tokens, committed, compacted_since) for the last Claude turn."""
    start = 0
    for i in range(len(records) - 1, -1, -1):
        if _claude_user_prompt(records[i]):
            start = i
            break
    ctx, committed, compacted = 0, False, False
    for rec in records[start:]:
        if rec.get("type") == "system" and rec.get("subtype") == "compact_boundary":
            compacted = True
        msg = rec.get("message") or {}
        if rec.get("type") != "assistant":
            continue
        usage = msg.get("usage") or {}
        if usage:
            ctx = ((usage.get("input_tokens") or 0)
                   + (usage.get("cache_read_input_tokens") or 0)
                   + (usage.get("cache_creation_input_tokens") or 0))
        for block in msg.get("content") or []:
            if (isinstance(block, dict) and block.get("type") == "tool_use"
                    and block.get("name") == "Bash"
                    and _GIT_RE.search(str((block.get("input") or {}).get("command") or ""))):
                committed = True
    return ctx, committed, compacted


def last_turn_facts_codex(records):
    """(context_tokens, committed, compacted_since) for the last Codex turn."""
    start = 0
    for i in range(len(records) - 1, -1, -1):
        payload = records[i].get("payload") or {}
        if isinstance(payload, dict) and payload.get("type") == "task_started":
            start = i
            break
    ctx, committed, compacted = 0, False, False
    for rec in records[start:]:
        payload = rec.get("payload") or {}
        if not isinstance(payload, dict):
            continue
        kind = payload.get("type")
        if rec.get("type") == "compacted" or kind in ("context_compacted", "compacted"):
            compacted = True
        if kind == "token_count":
            last = ((payload.get("info") or {}).get("last_token_usage")) or {}
            if last:
                ctx = last.get("input_tokens") or 0
        elif kind in ("custom_tool_call", "function_call", "local_shell_call"):
            text = str(payload.get("input") or payload.get("arguments") or payload.get("action") or "")
            if _GIT_RE.search(text):
                committed = True
    return ctx, committed, compacted


def _transcript_path(session_id, engine):
    if engine == "codex":
        try:
            return _core._codex_rollout_path_from_row(_core._codex_thread_row(session_id))
        except Exception:
            return None
    try:
        return _core._find_session_jsonl(session_id)
    except Exception:
        return None


def _is_worker(session_id):
    try:
        first = _core._extract_first_message(session_id) or ""
    except Exception:
        first = ""
    try:
        return bool(_core._is_wt_worker_session(session_id, first))
    except Exception:
        return False


def decide(session_id):
    """Return a dict {compact: bool, reason, ctx, engine} for this session."""
    if not _core._feature_flag(FLAG):
        return {"compact": False, "reason": "flag_off"}
    engine = _core._detect_session_engine(session_id) or ""
    if engine not in ("claude", "codex"):
        return {"compact": False, "reason": "engine", "engine": engine}
    if not _is_worker(session_id):
        return {"compact": False, "reason": "not_worker", "engine": engine}
    path = _transcript_path(session_id, engine)
    if not path:
        return {"compact": False, "reason": "no_transcript", "engine": engine}
    records = _read_tail_lines(str(path))
    facts = last_turn_facts_codex(records) if engine == "codex" else last_turn_facts_claude(records)
    ctx, committed, compacted = facts
    if compacted:
        return {"compact": False, "reason": "already_compacted", "ctx": ctx, "engine": engine}
    if not committed:
        return {"compact": False, "reason": "no_commit", "ctx": ctx, "engine": engine}
    if ctx < COMMIT_COMPACT_MIN_TOKENS:
        return {"compact": False, "reason": "small", "ctx": ctx, "engine": engine}
    return {"compact": True, "reason": "committed", "ctx": ctx, "engine": engine}


_HOLD_MAX_S = 420.0  # under the terminal queue's 600 s hold TTL
_lock = threading.Lock()
_holding = {}   # sid -> monotonic start; queued messages wait while present
_done = {}      # sid -> decision of a successful commit compaction, until noted


def holding(session_id):
    """True while a commit compaction owns this session (queue must wait)."""
    with _lock:
        started = _holding.get(session_id)
        if started is None:
            return False
        if time.monotonic() - started > _HOLD_MAX_S:
            _holding.pop(session_id, None)
            return False
        return True


def note(session_id, decision):
    """One line prepended to the delivered message after a commit compaction."""
    k = round((decision.get("ctx") or 0) / 1000)
    return (f"[CCC compacted this session before this message: your last turn committed "
            f"and the context was {k}k tokens. If you need earlier detail (owner "
            f"constraints, open items, the previous ask), run `ccc brief {session_id}` "
            f"before acting.]")


def prefix_if_compacted(session_id, text):
    """At delivery: prepend the note once after a successful commit compaction."""
    with _lock:
        decision = _done.pop(session_id, None)
    if not decision:
        return text
    return note(session_id, decision) + "\n\n" + text


def _run(session_id, decision):
    ok, err = False, ""
    try:
        result = _core.compact_session_context(session_id) or {}
        ok = bool(result.get("ok"))
        err = "" if ok else str(result.get("code") or result.get("error") or "")
    except Exception as exc:
        err = repr(exc)
    finally:
        if decision.get("engine") == "codex":
            from ccc_server.engines import _session_delivery_lock
            from ccc_server.pending_inputs import _promote_codex_terminal_inputs

            # Publish the staged prompts before another send can overtake them.
            with _session_delivery_lock(session_id):
                try:
                    _promote_codex_terminal_inputs(
                        session_id, prefix=note(session_id, decision) if ok else "",
                    )
                finally:
                    with _lock:
                        _holding.pop(session_id, None)
            _core._schedule_codex_queue_pump(session_id)
        else:
            with _lock:
                if ok:
                    _done[session_id] = decision
                _holding.pop(session_id, None)
    try:
        _core._log_activity(
            "compact", "COMMIT_COMPACT",
            f"{session_id[:8]} engine={decision.get('engine')} ctx={decision.get('ctx')} ok={ok}"
            + (f" error={err}" if err else ""),
        )
    except Exception:
        pass


def maybe_start(session_id, text, probe=None):
    """Queue ``text`` and compact first when the trial applies.

    Returns the queue result when it took the message, else None (deliver as
    usual). Compaction runs in the background: WatchTower treats a delivery
    slower than 30 s as failed and retries, so the router must answer now.
    The queued message is held until the compaction ends, ok or not.
    """
    try:
        if not _core._feature_flag(FLAG):
            return None
        if holding(session_id) or (probe is not None and probe.busy):
            return None
        decision = decide(session_id)
        if not decision.get("compact"):
            return None
        with _lock:
            _holding[session_id] = time.monotonic()
        if decision.get("engine") == "codex":
            queued = _core._queue_terminal_input(
                session_id, text, reason_hint="Waiting for Codex compaction to finish",
            )
        else:
            queued = _core._queue_terminal_input(session_id, text, {"status": "running"})
        if not (isinstance(queued, dict) and queued.get("ok")):
            with _lock:
                _holding.pop(session_id, None)
            return None
        threading.Thread(target=_run, args=(session_id, decision),
                         name=f"commit-compact-{session_id[:8]}", daemon=True).start()
        out = dict(queued)
        out["commit_compact"] = True
        return out
    except Exception as exc:  # the trial must never cost a message
        with _lock:
            _holding.pop(session_id, None)
        try:
            _core._log_activity("compact", "COMMIT_COMPACT_ERROR", f"{session_id[:8]} {exc!r}")
        except Exception:
            pass
        return None


def offer(session_id, text):
    """WatchTower asks before its own Claude transports (FIFO, TTY, resume).

    CCC takes the message only when it can own delivery without racing
    another process: the session is idle and either dormant or a live
    CCC-owned spawn. A live process CCC does not own (a WatchTower FIFO
    worker, an interactive terminal) is declined, as is anything else
    unexpected; WatchTower then delivers as usual.
    """
    sid = (session_id or "").strip()
    if not sid or not isinstance(text, str) or not text.strip():
        return {"ok": True, "taken": False, "reason": "bad_request"}
    try:
        if not _core._feature_flag(FLAG):
            return {"ok": True, "taken": False, "reason": "flag_off"}
        if (_core._detect_session_engine(sid) or "") != "claude":
            return {"ok": True, "taken": False, "reason": "engine"}
        from ccc_server import liveness as _liveness
        probe = _liveness.ensure(None, sid)
        if probe.busy:
            return {"ok": True, "taken": False, "reason": "busy"}
        if probe.live and probe.spawn() is None:
            return {"ok": True, "taken": False, "reason": "live_not_ccc_owned"}
        taken = maybe_start(sid, text, probe)
    except Exception as exc:
        return {"ok": True, "taken": False, "reason": f"error: {exc!r}"}
    if taken is None:
        return {"ok": True, "taken": False, "reason": "not_eligible"}
    out = dict(taken)
    out.update({"ok": True, "taken": True})
    return out
