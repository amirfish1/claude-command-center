# Copyright (c) 2026 Amir Fish. All rights reserved.
# SPDX-License-Identifier: FSL-1.1-MIT
"""MEMO-FIX-lineage: `ccc spawn --continue-from` and `ccc send
--new-if-large-and-stale`, plus the one delivery-time hook (`forward_target`)
that lets every continuation entry point (this module, the F2 "Continue in a
new session" button, unattended usage-limit auto-resume) share the same
"old sid -> successor sid" forwarding without a new data store.

Resuming an old session reloads its whole transcript into context (a real
case re-loaded 430k tokens to do a few merges). The fix is never to resume:
spawn a fresh session that starts from a short, curated brief instead. This
module is the one place that knows how to do that spawn, decide when a
`ccc send` should prefer it over a plain resume, and keep report-to routing
(CCC-1202) pointed at whichever session in a continuation chain is newest.

No new lineage data structure: recording a continuation is just embedding
the literal "Origin session id: <sid>" marker in the new session's first
prompt (via usage_limit.continuation_retrieval_block) -- ship_graph's
existing background transcript parser does the rest
(ccc_server/ship_graph.py's CONTINUATION_ORIGIN_RE).
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
import threading
import time

try:
    import fcntl
except ImportError:
    fcntl = None

from ccc_server import core as _core
from ccc_server import lineage as _lineage
from ccc_server import report_routes as _report_routes
from ccc_server import ship_graph as _sg
from ccc_server import test_isolation_active
from ccc_server import usage_limit as _usage_limit
from ccc_server.session_brief import _transcript_path, continuation_brief as _brief

DEFAULT_LARGE_TOKENS = 150_000
DEFAULT_STALE_SECONDS = 60 * 60

_SUPPORTED_ENGINES = ("claude", "codex", "kimi", "antigravity", "devin")

MAX_MANUAL_FORWARD_HOPS = 25
_SEND_CONTINUATION_LOCKS = tuple(threading.RLock() for _ in range(64))
_MANUAL_FORWARD_LOCK = threading.Lock()


def _manual_forward_path():
    if test_isolation_active():
        return os.path.join(
            tempfile.gettempdir(), f"ccc-test-manual-forwards-{os.getpid()}.json"
        )
    base = os.environ.get("CCC_STATE_DIR") or os.path.join(
        os.path.expanduser("~"), ".claude", "command-center"
    )
    return os.path.join(base, "manual-forwards.json")


def _load_manual_forwards(path=None):
    try:
        with open(path or _manual_forward_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_manual_forwards(state, path=None):
    path = path or _manual_forward_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, path)


def record_manual_forward(old_sid, new_sid, path=None, now=None):
    """Explicitly record `old_sid` -> `new_sid` outside a continuation spawn
    -- e.g. `ccc rebind-report-to`, which repoints report routes without
    spawning a successor, so there is no "Origin session id:" marker for
    ship_graph to index. `forward_target()` consults this map first, so
    anything already addressed to `old_sid` (a ticket submitter, a queue
    subscription, a report route) follows the same forward a spawned
    continuation gets for free."""
    if not old_sid or not new_sid or old_sid == new_sid:
        return
    path = os.fspath(path or _manual_forward_path())
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # Multiple engine/dashboard processes publish unrelated edges here.
    # Lock the whole read/modify/replace, not just the atomic file rename.
    with _MANUAL_FORWARD_LOCK, open(path + ".lock", "a") as lock:
        if fcntl is not None:
            fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            state = _load_manual_forwards(path)
            state[old_sid] = {"to": new_sid, "at": time.time() if now is None else now}
            _save_manual_forwards(state, path)
        finally:
            if fcntl is not None:
                fcntl.flock(lock, fcntl.LOCK_UN)


def manual_forward_target(sid, path=None):
    """Chain-resolved manual forward for `sid` (see `record_manual_forward`),
    or `sid` unchanged if none was ever recorded."""
    if not sid:
        return sid
    state = _load_manual_forwards(path)
    seen = {sid}
    current = sid
    for _ in range(MAX_MANUAL_FORWARD_HOPS):
        nxt = (state.get(current) or {}).get("to")
        if not nxt or nxt in seen:
            break
        seen.add(nxt)
        current = nxt
    return current


def manual_rebind(old_sid, new_sid):
    """Manual counterpart to `rebind_chain_to()`: every member of `old_sid`'s
    own continuation chain now manually forwards to `new_sid` too, the same
    way rebind_chain_to() repoints every member's report routes."""
    conn = _sg._get_connection()
    members = _lineage.continuation_chain_members(conn, old_sid) or [old_sid]
    for member in members:
        record_manual_forward(member, new_sid)


def session_context(query):
    """Resolve `query` (sid, unique prefix, or fuzzy search) to everything a
    continuation spawn needs, already pointed at the LATEST successor in its
    continuation chain: title, cwd, engine, model/effort, transcript path,
    current context size, idle time, and the session's own report-to parent
    (so a spawned continuation can inherit it, not just the sid it resolved
    from). Returns None if `query` matches nothing at all."""
    info = _brief(query)
    if not info.get("found"):
        return None
    sid = info["session_id"]
    conn = _sg._get_connection()
    latest = info.get("latest") or sid
    manual = manual_forward_target(latest)
    if manual != latest:
        latest = _lineage.latest_successor(conn, manual)
    if latest != sid:
        latest_info = _brief(latest)
        if latest_info.get("found"):
            info = latest_info
    conn = _sg._get_connection()
    engine = info.get("engine") or "claude"
    path = info.get("devin_path") if engine == "devin" else _transcript_path(conn, latest)
    if not path and info.get("unindexed") and latest == sid:
        path = info.get("transcript_path") or ""
    capture_path = None
    if engine == "codex" and not _core._codex_thread_row(latest) \
            and not _core._resolve_codex_rollout_path(latest):
        capture = _core._codex_capture_thread_row(latest) or {}
        capture_path = capture.get("_ccc_capture")
        if capture_path:
            path = capture_path
    row = _usage_limit._usage_limit_row_for_session(latest, engine=engine) or {}
    context_tokens = _usage_limit._usage_limit_context_tokens(engine, path, row)
    mtime = row.get("mtime")
    from ccc_server import continuation_usage
    usage = continuation_usage.snapshot(engine, path)
    context_known = context_tokens > 0 and bool(mtime)
    if usage:
        # The indexed row can lag an entire session or compaction. Actual
        # transcript usage and activity time supersede the archive snapshot.
        mtime = usage['mtime']
        if usage['tokens'] is not None:
            context_tokens = usage['tokens']
            context_known = True
        elif float(row.get('mtime') or 0) < mtime:
            context_known = False
    idle_seconds = max(0.0, time.time() - mtime) if mtime else 0.0
    report_to = _lineage.report_to_of(sid) or _lineage.report_to_of(latest)
    return {
        "session_id": sid,
        "latest": latest,
        "title": info.get("title") or "",
        "cwd": info.get("cwd") or "",
        "repo": info.get("repo") or "",
        "engine": engine,
        "transcript_path": path,
        "capture_path": capture_path,
        "context_tokens": context_tokens,
        "context_known": context_known,
        "idle_seconds": idle_seconds,
        "model": info.get("model") or row.get("model") or (usage or {}).get('model') or None,
        "effort": row.get("reasoning_effort") or info.get("effort"),
        "report_to": report_to,
    }


def build_continuation_prompt(user_prompt, ctx):
    """user_prompt plus the generated preamble, sharing one retrieval-block
    template (usage_limit.continuation_retrieval_block) with the F2 button
    and unattended usage-limit auto-resume so the three never drift out of
    wording with each other."""
    block, _label = _usage_limit.continuation_retrieval_block(
        ctx["engine"], ctx["latest"], ctx["context_tokens"],
        capture_path=ctx.get("capture_path"),
        devin_path=ctx.get("transcript_path") if ctx["engine"] == "devin" else None,
    )
    title = ctx["title"] or ctx["latest"]
    preamble = (
        f"You continue the work of session {ctx['latest']} ({title}).\n"
        f"Previous owner transcript: {ctx['transcript_path'] or '(not indexed yet)'}\n\n"
        f"{block}"
    )
    task = user_prompt.strip() if user_prompt else "Continue the work from where it left off."
    return f"{preamble}\n\nTask: {task}"


def rebind_chain_to(old_sid, new_sid):
    """Every child that reports to ANY member of `old_sid`'s continuation
    chain now reports to `new_sid` instead -- the successor picks up exactly
    the callbacks the old chain would have received. Returns the route ids
    moved."""
    conn = _sg._get_connection()
    members = _lineage.continuation_chain_members(conn, old_sid) or [old_sid]
    rebound = []
    for member in members:
        if member == new_sid:
            continue
        try:
            moved = _report_routes.rebind(new_sid, from_report_to=member)
        except ValueError:
            continue
        rebound.extend(moved)
    return rebound


def spawn_continuation(query, prompt="", model=None, effort=None, report_to=None,
                        dry_run=False, rebind_chain=True, name=None,
                        task_key="", dedupe=False, engine=None, reuse_successor=False):
    """Continue a session; honor the same explicit dedupe contract as spawn.

    Unkeyed requests still create independent sessions. A task key denotes
    one task even after it finishes; dedupe=True matches a live raw prompt.
    """
    if reuse_successor:
        # Conditional sends can race each other and the transcript index.
        # Publish a successful spawn's forward before releasing this lock;
        # the caller delivers reuse results through the normal input route.
        with _SEND_CONTINUATION_LOCKS[hash(query) % len(_SEND_CONTINUATION_LOCKS)]:
            target = _latest_forward_target(query)
            if target != query:
                return {"ok": True, "dry_run": dry_run, "continue_from": query,
                        "reuse_session_id": target, "latest_session_id": target}
            return spawn_continuation(
                query, prompt=prompt, model=model, effort=effort, report_to=report_to,
                dry_run=dry_run, rebind_chain=rebind_chain, name=name,
                task_key=task_key, dedupe=dedupe, engine=engine,
            )
    ctx = session_context(query)
    if ctx is None:
        return {"ok": False, "error": f"no session found for {query!r}"}
    task_key = str(task_key or "").strip()[:200]
    prompt_hash = hashlib.sha256(prompt.encode("utf-8", "replace")).hexdigest()[:16]
    meta = {"task_key": task_key, "prompt_hash": prompt_hash,
            "task_summary": " ".join(prompt.split())[:200]}
    kwargs = dict(prompt=prompt, model=model, effort=effort, report_to=report_to,
                  dry_run=dry_run, rebind_chain=rebind_chain, name=name, _context=ctx,
                  engine=engine)
    if dry_run or not (task_key or dedupe):
        return _spawn_continuation(query, **kwargs)
    scope = str(ctx["cwd"] or "")
    key = (task_key or f"prompt:{prompt_hash}", scope)
    account_args = {"parent_session_id": ctx["latest"]}
    account_module = None
    if (engine or ctx["engine"]) == "antigravity":
        from . import antigravity_accounts as account_module
        key += ("antigravity", account_module.spawn_account(account_args))
    with _core._SPAWN_DEDUPE_LOCK:
        slot = _core._SPAWN_DEDUPE_INFLIGHT.get(key)
        owner = slot is None
        if owner:
            slot = {"event": threading.Event(), "result": None}
            _core._SPAWN_DEDUPE_INFLIGHT[key] = slot
    if not owner:
        if not slot["event"].wait(_core._SPAWN_DEDUPE_WAIT_S):
            return {"ok": False, "error": "timed out waiting for duplicate continuation",
                    "code": "dedupe_wait_timeout"}
        result = dict(slot["result"] or {})
        result.update(continue_from=ctx["session_id"], latest_session_id=ctx["latest"],
                      new_session_id=result.get("new_session_id") or result.get("session_id"),
                      dry_run=False)
        if result.get("ok"):
            result.update(existing=True, deduped="in_flight")
        return result
    result = None
    try:
        live, finished = _core._spawn_dedupe_lookup(
            task_key=task_key, prompt_hash=prompt_hash if dedupe else "", scope=scope,
        )
        if live is not None or finished is not None:
            result = _core._dedupe_existing_response(
                live if live is not None else finished, finished=finished is not None,
            )
            if account_module and not account_module.dedupe_matches(
                account_args, result.get("session_id"),
                result.get("log") or (live if live is not None else finished).get("log") or "",
            ):
                result = {"ok": False, "code": "antigravity_account_conflict",
                          "error": "This task belongs to another Antigravity account; use a new task key"}
                return result
            result.update(continue_from=ctx["session_id"], latest_session_id=ctx["latest"],
                          new_session_id=result.get("session_id"), dry_run=False)
            return result
        _usage_limit._set_spawn_request_meta(**meta)
        try:
            result = _spawn_continuation(query, **kwargs)
            spawn = result.get("spawn_result") or {}
            _core._tag_spawn_task_meta_in_registry(
                meta=meta, pid=spawn.get("pid"), session_id=result.get("session_id"),
            )
        finally:
            _usage_limit._clear_spawn_request_meta()
        return result
    finally:
        with _core._SPAWN_DEDUPE_LOCK:
            slot["result"] = result or {"ok": False, "error": "continuation spawn failed"}
            _core._SPAWN_DEDUPE_INFLIGHT.pop(key, None)
            slot["event"].set()


def _spawn_continuation(query, prompt="", model=None, effort=None, report_to=None,
                         dry_run=False, rebind_chain=True, name=None, _context=None,
                         engine=None):
    """Resolve `query` to its latest successor, spawn a fresh session that
    continues it, and (unless `dry_run`) rebind the old chain's report routes
    to the new session. `model`/`effort`/`report_to` override the old
    session's own values when given. `engine` moves the work to another
    engine, which never inherits the old engine's model or effort."""
    ctx = _context if _context is not None else session_context(query)
    if ctx is None:
        return {"ok": False, "error": f"no session found for {query!r}"}
    source_engine = ctx["engine"]
    engine = engine or source_engine
    if source_engine == "devin" and not ctx["cwd"]:
        return {"ok": False, "error": "The original Devin working directory is unavailable"}
    if engine not in _SUPPORTED_ENGINES:
        return {
            "ok": False,
            "error": f"continuation spawn not supported for engine {engine!r}",
            "supported_engines": list(_SUPPORTED_ENGINES),
        }
    full_prompt = build_continuation_prompt(prompt, ctx)
    same_engine = engine == source_engine
    final_model = model if model is not None else (ctx["model"] if same_engine else None)
    final_effort = effort if effort is not None else (ctx["effort"] if same_engine else None)
    final_report_to = report_to if report_to is not None else ctx["report_to"]
    name = str(name or "").strip() or ("Continue " + (ctx["title"] or ctx["latest"]))[:60]

    preview = {
        "ok": True,
        "dry_run": True,
        "continue_from": ctx["session_id"],
        "latest_session_id": ctx["latest"],
        "engine": engine,
        "cwd": ctx["cwd"],
        "model": final_model,
        "effort": final_effort,
        "report_to": final_report_to,
        "context_tokens": ctx["context_tokens"],
        "idle_seconds": ctx["idle_seconds"],
        "prompt": full_prompt,
    }
    account_kwargs = {}
    if engine == "antigravity":
        from . import antigravity_accounts
        account_kwargs["antigravity_account_id"] = antigravity_accounts.spawn_account({"parent_session_id": ctx["latest"]})
        preview.update(account_kwargs)
    if dry_run:
        return preview

    report_route = None
    if final_report_to:
        try:
            report_route = _report_routes.create(final_report_to)
        except Exception:
            report_route = None
    wrapped_prompt = full_prompt
    if final_report_to:
        wrapped_prompt = _core._wrap_prompt_with_return_address(
            full_prompt, final_report_to, engine=engine, route_id=report_route,
        )

    kwargs = dict(
        name=name, cwd=ctx["cwd"], repo_path=ctx["cwd"],
        model=final_model, parent_session_id=ctx["latest"],
    )
    if engine == "codex":
        spawn_result = _core.spawn_session_codex(
            wrapped_prompt, reasoning_effort=final_effort or "", **kwargs,
        )
    elif engine == "antigravity":
        spawn_result = _core.spawn_session_antigravity(wrapped_prompt, **account_kwargs, **kwargs)
    elif engine == "kimi":
        spawn_result = _core.spawn_session_kimi(wrapped_prompt, effort=final_effort, **kwargs)
    elif engine == "devin":
        spawn_result = _core.spawn_session_devin(
            wrapped_prompt, reasoning_effort=final_effort, **kwargs,
        )
    else:
        spawn_result = _core.spawn_session(
            wrapped_prompt, reasoning_effort=final_effort or "", **kwargs,
        )

    new_sid = (spawn_result or {}).get("session_id")
    if new_sid:
        # Do not wait for the background transcript parser to learn this
        # edge: another send can arrive while the new process is starting.
        record_manual_forward(ctx["latest"], new_sid)
        from ccc_server import continuation_topics
        try:
            continuation_topics.record_continuation(ctx["latest"], new_sid, title=ctx["title"])
        except (OSError, sqlite3.Error) as exc:
            print(f"[continuation-topics] could not persist resolved source topic: {exc}")
    if report_route and new_sid:
        try:
            _report_routes.set_child(report_route, new_sid)
        except Exception:
            pass
    rebound = []
    if rebind_chain and new_sid:
        rebound = rebind_chain_to(ctx["session_id"], new_sid)

    return {
        "ok": bool(new_sid),
        "dry_run": False,
        "continue_from": ctx["session_id"],
        "latest_session_id": ctx["latest"],
        "new_session_id": new_sid,
        "session_id": new_sid,
        "name": name,
        "engine": engine,
        "cwd": ctx["cwd"],
        "model": final_model,
        "effort": final_effort,
        "report_to": final_report_to,
        "report_route": report_route,
        "rebound": rebound,
        "spawn_result": spawn_result,
        **account_kwargs,
    }


def decide_send_path(query, large_threshold=DEFAULT_LARGE_TOKENS,
                      stale_seconds=DEFAULT_STALE_SECONDS):
    """Should `ccc send` deliver into `query` normally, or spawn a
    continuation instead? "new" only when BOTH large (context tokens at or
    above `large_threshold`) AND stale (idle at or above `stale_seconds`, the
    prompt-cache TTL -- so a resume would be a full cache miss anyway)."""
    try:
        ctx = session_context(query)
    except (OSError, sqlite3.Error):
        return {
            'path': 'normal', 'reason': 'Context metadata is unavailable; conditional send was not approved.',
            'context_known': False, 'context_tokens': 0, 'idle_seconds': 0,
            'resolved_session_id': None, 'latest_session_id': None,
        }
    if ctx is None:
        return {
            "path": "normal", "reason": f"no session found for {query!r}",
            "context_tokens": 0, "idle_seconds": 0,
            "context_known": False,
            "resolved_session_id": None, "latest_session_id": None,
        }
    if ctx.get('context_known') is False:
        return {
            'path': 'normal', 'reason': 'Context usage is unknown; conditional send was not approved.',
            'context_tokens': ctx['context_tokens'], 'idle_seconds': ctx['idle_seconds'],
            'context_known': False, 'resolved_session_id': ctx['session_id'],
            'latest_session_id': ctx['latest'],
        }
    large = ctx["context_tokens"] >= large_threshold
    stale = ctx["idle_seconds"] >= stale_seconds
    if large and stale:
        path = "new"
        reason = (
            f"{ctx['context_tokens']:,} tokens >= {large_threshold:,} and idle "
            f"{int(ctx['idle_seconds'])}s >= {stale_seconds}s (cache miss on resume)"
        )
    else:
        path = "normal"
        if not large:
            reason = f"{ctx['context_tokens']:,} tokens < {large_threshold:,} threshold"
        else:
            reason = f"idle {int(ctx['idle_seconds'])}s < {stale_seconds}s (still warm)"
    return {
        "path": path,
        "reason": reason,
        "context_tokens": ctx["context_tokens"],
        "context_known": True,
        "idle_seconds": ctx["idle_seconds"],
        "resolved_session_id": ctx["session_id"],
        "latest_session_id": ctx["latest"],
    }


def _has_delivery_transcript(conn, sid):
    paths = conn.execute("SELECT path FROM transcripts WHERE sid = ?", (sid,)).fetchall()
    # Only positive evidence of disappearance can disqualify a successor.
    if not paths:
        return True
    for (path,) in paths:
        try:
            os.stat(path)
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError:
            return True
        return True
    # An index entry can lag a moved transcript or a still-live process.
    state = (_core._sessions_state_snapshot() or {}).get(sid, {}).get("state")
    return bool(
        (state and state != "ended")
        or _core._claude_session_jsonl_path(sid)
        or _core._resolve_codex_rollout_path(sid)
        or _core._codex_capture_thread_row(sid)
    )


def _latest_forward_target(sid):
    """Read committed forwards without waiting for a background index writer."""
    manual = manual_forward_target(sid)
    try:
        conn = _sg._get_connection()
        return _lineage.latest_successor(
            conn, manual, eligible=lambda successor: _has_delivery_transcript(conn, successor),
        )
    except Exception:
        return manual


def forward_target(sid):
    """Delivery-time lineage forward (MEMO-FIX-lineage): once `sid` has a
    recorded continuation successor -- or a manual rebind (`ccc
    rebind-report-to`, see `manual_rebind()`) -- messages addressed to it --
    a child's report, a WatchTower ticket notice (they share this same
    inject-input delivery path), a peer message -- land on the successor
    instead, with no rewrite of whatever already has the old sid written
    down. Chains resolve (A->B->C), manual and spawned continuations compose
    (a manual rebind followed by a later continuation spawn still resolves to
    the newest member). Skipped while `sid` is still actively working its own
    turn: a forward must never race a reply that is already in flight."""
    if not sid:
        return sid
    target = _latest_forward_target(sid)
    if not target or target == sid:
        return sid
    try:
        state = (_core._sessions_state_snapshot() or {}).get(sid, {}).get("state")
    except Exception:
        state = None
    if state == "working":
        return sid
    return target
