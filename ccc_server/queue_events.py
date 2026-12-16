# Copyright (c) 2026 Amir Fish. All rights reserved.
# SPDX-License-Identifier: FSL-1.1-MIT
"""Extracted from server.py (originally lines 32736-33990).

Part of the server.py decomposition; see
the private plans repo (server-py-decomposition). Names still living
in server.py are reached via `_core` at call time."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import collections
import copy
import json
import os
import re
import shutil
import threading
import time

from ccc_server import core as _core
from ccc_server.github_issues import github_rate_limited
from ccc_server.ticket_stages import stage_counts, stage_stuck_seconds, with_stages

# ---------------------------------------------------------------------------
# Queue / ticket-appearance events for replay (W22 / B4)
#
# CCC replays group chats on a message-ordered timeline; this derives queue
# events (a ticket appearing, being claimed, being resolved) from the SAME
# durable ticket store the health strip reads — no parallel event store. The
# item's created_at/claimed_at/closed_at timestamps ARE the event log; we fold
# them in time order so each event carries the queue's depth right after it, and
# the replay UI interleaves them without rescanning tickets per frame.
#
# Queue replay design notes are kept with the implementation and tests.
# ---------------------------------------------------------------------------
_QUEUE_REPLAY_MAX_EVENTS = 300           # newest-wins cap on returned events
_QUEUE_REPLAY_MAX_LOOKBACK_S = 14 * 24 * 3600  # ignore events older than this
_queue_replay_cache = {}  # (mtime_ns, size) -> {"events": [...], "truncated": bool}
_queue_replay_cache_lock = threading.Lock()


def _queue_store_path_for_cache():
    """Resolve the durable queue-store file so we can cache by (mtime, size).

    `_core._q` is watchtower.queue (a hard dependency, no fallback), which
    always exposes `_resolve_store_path()`. Returns a Path or None."""
    try:
        return Path(_core._q._resolve_store_path())
    except Exception:
        return None


def _queue_replay_events_uncached():
    """Derive + fold queue events from one _q.list_items() read.

    Depth semantics ("queue filling/draining over time"): a queue's depth is its
    set of ACTIVE tickets — created but not yet resolved. So `created` bumps
    depth +1, `resolved` drops it -1, and `claimed` annotates state without
    moving depth (the ticket is still in the queue, now being worked). Folding
    runs over the FULL history so `depth_after` stays absolute even after the
    lookback trim below drops old events from what we render."""
    try:
        items = _core._q.list_items()
    except Exception:
        items = []
    raw = []  # (ts, kind, base)
    for it in items:
        if not isinstance(it, dict):
            continue
        base = {
            "ref": str(it.get("ref") or "").strip(),
            "queue": (str(it.get("queue") or "").strip()
                      or str(it.get("project") or "").strip() or "?"),
            "project": str(it.get("project") or ""),
            "note": str(it.get("note") or "")[:200],
            "claimed_by": str(it.get("claimed_by") or ""),
        }
        created = _core._uxq_parse_ts(it.get("created_at"))
        claimed = _core._uxq_parse_ts(it.get("claimed_at"))
        closed = _core._uxq_parse_ts(it.get("closed_at"))
        if created:
            raw.append((created, "created", base))
        if claimed:
            raw.append((claimed, "claimed", base))
        if closed:
            raw.append((closed, "resolved", base))
    # Stable time order; created-before-resolved on identical stamps.
    _kind_rank = {"created": 0, "claimed": 1, "resolved": 2}
    raw.sort(key=lambda r: (r[0], _kind_rank.get(r[1], 1)))
    depth_by_queue = {}
    events = []
    for ts, kind, base in raw:
        q = base["queue"]
        depth = depth_by_queue.get(q, 0)
        if kind == "created":
            depth += 1
        elif kind == "resolved":
            depth = max(0, depth - 1)
        depth_by_queue[q] = depth
        ev = dict(base)
        ev["kind"] = kind
        ev["ts"] = ts
        ev["iso"] = datetime.fromtimestamp(
            ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        ev["depth_after"] = depth
        events.append(ev)
    cutoff = time.time() - _QUEUE_REPLAY_MAX_LOOKBACK_S
    events = [e for e in events if e["ts"] >= cutoff]
    truncated = False
    if len(events) > _QUEUE_REPLAY_MAX_EVENTS:
        events = events[-_QUEUE_REPLAY_MAX_EVENTS:]
        truncated = True
    return {"events": events, "truncated": truncated}


def _queue_replay_events():
    """Queue events for replay, memoised by the store file's (mtime, size).

    An unchanged store returns the cached, pre-folded list with zero JSON parse
    — the replay timeline is built once per group-chat read (already coalesced),
    never per frame (CLAUDE.md § Performance gates)."""
    store = _queue_store_path_for_cache()
    key = None
    if store is not None:
        try:
            st = store.stat()
            key = (st.st_mtime_ns, st.st_size)
        except OSError:
            key = None
    if key is not None:
        cached = _queue_replay_cache.get(key)
        if cached is not None:
            return cached
    result = _core._queue_replay_events_uncached()
    if key is not None:
        with _queue_replay_cache_lock:
            _queue_replay_cache.clear()  # only the current store snapshot matters
            _queue_replay_cache[key] = result
    return result


# ---------------------------------------------------------------------------
# All-queues history graph (CCC-903): open / needs_input / closed counts over
# time, for the "Queues" dashboard's all-queues header.
#
# Two-part construction, because only half the series has a real event log:
#   - open/closed are event-sourced (a ticket's created_at/closed_at ARE the
#     event), so history before this feature existed can be reconstructed
#     exactly by folding those timestamps — same technique as
#     _queue_replay_events_uncached above, just summed globally instead of
#     per-queue.
#   - needs_input is a live boolean flag with no timestamped transition, so
#     there is nothing to replay for the past. Real snapshots start
#     accumulating in a durable JSONL log from whenever this code first runs;
#     backfilled points before that carry needs_input=None + backfilled=True
#     so the frontend can visibly stop that series instead of drawing a false
#     flat line.
# ---------------------------------------------------------------------------
_QUEUE_HISTORY_SNAPSHOT_MIN_GAP_S = 15 * 60  # throttle: >=1 written row / 15min
_QUEUE_HISTORY_CACHE_TTL_S = 60.0
_queue_history_cache = {"ts": 0.0, "key": None, "result": None}
_queue_history_cache_lock = threading.Lock()


def _queue_history_path():
    return _core.COMMAND_CENTER_STATE_DIR / "queue-history.jsonl"


def _current_queue_counts(items):
    return {
        "open": sum(1 for it in items if it.get("status") not in ("closed", "in_progress", "in_review")),
        "in_progress": sum(1 for it in items if it.get("status") == "in_progress"),
        # WT-5 gate stage: not closed (dependents still wait), not claimable.
        "in_review": sum(1 for it in items if it.get("status") == "in_review"),
        "closed": sum(1 for it in items if it.get("status") == "closed"),
        "needs_input": sum(
            1 for it in items
            if it.get("status") == "blocked" or bool(it.get("needs_input"))
        ),
    }


def _record_queue_snapshot_if_due(items):
    """Append one row to the durable history log, throttled so a dashboard
    polling every few seconds doesn't spam the file — this IS the "updates
    every 15 minutes" cadence, driven by normal traffic rather than a new
    background timer/cron (no extra process to keep alive or restart)."""
    path = _queue_history_path()
    now = time.time()
    try:
        if path.exists():
            with open(path, "rb") as f:
                try:
                    f.seek(-2000, os.SEEK_END)
                except OSError:
                    f.seek(0)
                tail = f.read().decode("utf-8", "ignore").strip().splitlines()
            if tail:
                try:
                    last = json.loads(tail[-1])
                    if (last.get("status_counts_version") == 1
                            and now - float(last.get("ts", 0)) < _QUEUE_HISTORY_SNAPSHOT_MIN_GAP_S):
                        return
                except Exception:
                    pass
    except Exception:
        pass
    counts = _current_queue_counts(items)
    row = {
        "ts": now,
        "open": counts["open"] + counts["in_progress"] + counts["in_review"],
        "needs_input": counts["needs_input"],
        "closed": counts["closed"],
    }
    row.update(_queue_history_status_counts(items))
    row["status_counts_version"] = 1
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a") as f:
            f.write(json.dumps(row) + "\n")
    except Exception:
        pass


def _queue_history_status_counts(items):
    """One active total and four exclusive subsets, using WT dependencies."""
    counts = dict(open=0, needs_input=0, awaiting_worker=0, waiting_tickets=0, other=0)
    for item in with_waiting_on(items):
        status = item.get("status") or "open"
        if status == "closed":
            continue
        counts["open"] += 1
        wait = item.get("wait") or {}
        if item.get("waiting_on"):
            key = "waiting_tickets"
        elif (status in ("blocked", "awaiting_answer") or item.get("needs_input")) and wait.get("on") != "external":
            key = "needs_input"
        elif (status == "open" and not item.get("claimed_by")
              and item.get("claimable") is not False
              and item.get("readiness") not in _UNCLAIMABLE_READINESS
              and not item.get("duplicate_of")
              and not item.get("deferred_until")):
            key = "awaiting_worker"
        else:
            key = "other"
        counts[key] += 1
    return counts


def _hourly_queue_history(points, now, days, bucket_hours):
    """Last observation per hour; missing observations stay unknown, not zero."""
    bucket_s = bucket_hours * 3600
    end = int(now // bucket_s) * bucket_s
    start = end - days * 86400
    by_hour = {}
    for point in sorted(points, key=lambda p: p["ts"]):
        ts = float(point["ts"])
        if start <= ts <= now:
            by_hour[int(ts // bucket_s) * bucket_s] = point
    fields = ("open", "needs_input", "awaiting_worker", "waiting_tickets", "other")
    result = []
    for hour in range(start, end + 1, bucket_s):
        point = by_hour.get(hour, {})
        row = {"ts": hour}
        for field in fields:
            # Older snapshots have no breakdown by the current wait model.
            row[field] = point.get(field) if field == "open" or point.get("status_counts_version") == 1 else None
        result.append(row)
    return result


def _read_queue_history_rows():
    rows = []
    try:
        with open(_queue_history_path()) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except Exception:
                    continue
    except FileNotFoundError:
        pass
    return rows


def _backfill_queue_history(days, bucket_hours, items, before_ts):
    """Reconstruct open/closed bucket counts before `before_ts` (the earliest
    real snapshot, or now if there are none yet) by folding each item's
    created_at (+1 open) / closed_at (-1 open, +1 closed) in time order."""
    events = []
    for it in items:
        if not isinstance(it, dict):
            continue
        created = _core._uxq_parse_ts(it.get("created_at"))
        closed = _core._uxq_parse_ts(it.get("closed_at"))
        if created:
            events.append((created, 1))
        if closed:
            events.append((closed, -1))
    events.sort(key=lambda e: e[0])

    bucket_s = max(1, bucket_hours) * 3600
    start = before_ts - days * 86400
    idx = 0
    running_open = 0
    running_closed = 0
    while idx < len(events) and events[idx][0] < start:
        if events[idx][1] == 1:
            running_open += 1
        else:
            running_open = max(0, running_open - 1)
            running_closed += 1
        idx += 1
    points = []
    t = start
    while t < before_ts:
        boundary = min(t + bucket_s, before_ts)
        while idx < len(events) and events[idx][0] < boundary:
            if events[idx][1] == 1:
                running_open += 1
            else:
                running_open = max(0, running_open - 1)
                running_closed += 1
            idx += 1
        points.append({
            "ts": boundary, "open": running_open, "closed": running_closed,
            "needs_input": None, "backfilled": True,
        })
        t += bucket_s
    return points


def compute_queue_history(days=7, bucket_hours=1):
    """All-queues open/needs_input/closed series for the dashboard history
    graph. Cached briefly (repeated polls from an open dashboard tab must not
    re-read the item store and re-fold events on every call)."""
    days = max(1, min(int(days or 7), 30))
    bucket_hours = max(1, min(int(bucket_hours or 1), 24))
    now = time.time()
    key = (days, bucket_hours)
    with _queue_history_cache_lock:
        c = _queue_history_cache
        if c["result"] is not None and c["key"] == key and now - c["ts"] < _QUEUE_HISTORY_CACHE_TTL_S:
            return c["result"]

    # History is a display, not an authoritative queue operation. Reuse the
    # shared stale-while-refreshing snapshot instead of fetching every remote
    # queue on the HTTP thread. Only fresh data may become a durable sample.
    items = _core._wt_list_items_for_requests()
    with _core._wt_items_memo_lock:
        available = _core._wt_items_memo["items"] is not None or bool(items)
        fresh = (items is _core._wt_items_memo["items"]
                 and now - _core._wt_items_memo["at"] < _core._WT_ITEMS_SNAPSHOT_TTL_S)
    if fresh:
        _record_queue_snapshot_if_due(items)
        # Include the observation just written by this request. Its timestamp
        # is later than the request's initial clock reading, so using that
        # reading as the hourly cutoff drops the newest point from the chart.
        now = time.time()

    real_rows = _read_queue_history_rows()
    cutoff = now - days * 86400
    real_rows = [r for r in real_rows if float(r.get("ts", 0)) >= cutoff]
    real_rows.sort(key=lambda r: r.get("ts", 0))
    before_ts = real_rows[0]["ts"] if real_rows else now
    backfilled = (_backfill_queue_history(days, bucket_hours, items, before_ts)
                  if available else [])

    result = {
        "points": backfilled + real_rows,
        "hourly_points": _hourly_queue_history(backfilled + real_rows, now, days, bucket_hours),
        "days": days,
        "bucket_hours": bucket_hours,
        "generated_at": now,
        "refreshing": not fresh,
    }
    with _queue_history_cache_lock:
        if fresh:
            _queue_history_cache.update({"ts": now, "key": key, "result": result})
    return result


# Minutes a fixer can make no closing progress before its project's queue is
# judged STUCK (used by compute_ux_fixes_health). Mirrors the nudge watcher's
# "no progress" intuition; kept generous so a slow-but-working fix isn't flagged.
_UXQ_STUCK_NO_PROGRESS_S = 10 * 60


# Mirrors watchtower.queue.UNCLAIMABLE_READINESS. A ticket in one of these
# states is not work a drainer can pick up, so it must not count toward the
# depth that decides whether a queue is stuck.
_UNCLAIMABLE_READINESS = ("needs-shaping", "needs-spec", "needs-rationale")


def compute_ux_fixes_health(items=None):
    """Per-project queue-health snapshot used by /api/ux-fixes/health.

    Returns a list of dicts, one per project that has open tickets:

        {project, depth, oldest_open_age_seconds, fixer_session_id,
         fixer_live, fixer_idle_or_stale, stuck}

    `stuck` = depth > 0 AND (no resolvable live fixer OR the fixer has closed
    nothing for _UXQ_STUCK_NO_PROGRESS_S). A stuck project with no resolvable
    fixer is reported (a human / the UI handles spawning) but never auto-spawned.

    PERFORMANCE (CLAUDE.md "Performance gates"): this does ZERO O(all
    sessions/transcripts) work. The queue is one JSON file read once via the
    backend-agnostic list_items() API. Liveness is resolved ONLY for the single
    candidate fixer of a project that already has open tickets, through the
    cheap sidecar/live-id primitive `_archive_session_is_live` (a stat() plus
    the in-memory live-id set) — no per-row transcript parse and no subprocess
    fork per project/row.
    """
    try:
        items = _core._q.list_items() if items is None else items
    except Exception:
        items = []
    now = time.time()
    # Pre-scan: which projects have open tickets. The fixer-resolution and
    # liveness probe are candidacy-gated to these, so the spawn registry (read
    # below to resolve label-claimed fixers) is touched at most once per pass —
    # and only when there is open work to reach. No per-row file/subprocess.
    open_projects = {
        str(it.get("project") or "?") for it in items if it.get("status") == "open"
    }
    registry_by_name = _core._uxq_spawn_names_to_sids() if open_projects else {}
    # First pass: group by project. depth + oldest open age, and the most
    # recently active fixer (claimer) plus its highest closed seq (progress).
    by_project = {}  # project → bucket
    for it in items:
        proj = str(it.get("project") or "?")
        b = by_project.setdefault(proj, {
            "depth": 0,
            "oldest_open_ts": None,
            "fixer_session_id": None,
            "fixer_last_ts": 0.0,
            "fixer_progress_ts": 0.0,
            "last_activity_ts": 0.0,
        })
        status = it.get("status")
        if status == "open":
            b["depth"] += 1
            created = _core._uxq_parse_ts(it.get("created_at"))
            if created and (b["oldest_open_ts"] is None or created < b["oldest_open_ts"]):
                b["oldest_open_ts"] = created
        # Most recent touch across ANY ticket in the project (open or closed) —
        # drives the health-strip's reverse-chronological order (CCC-458), same
        # "newest activity first" convention as Current Sessions (CCC-421).
        touch_ts = max(
            _core._uxq_parse_ts(it.get("updated_at")),
            _core._uxq_parse_ts(it.get("closed_at")),
            _core._uxq_parse_ts(it.get("created_at")),
        )
        if touch_ts and touch_ts > b["last_activity_ts"]:
            b["last_activity_ts"] = touch_ts
        # Only resolve a fixer for projects that have open tickets (candidacy
        # gate). Prefer the additive real-session field, then a UUID label, then
        # a registry name match — see _uxq_resolve_fixer_sid.
        if proj not in open_projects:
            continue
        sid = _core._uxq_resolve_fixer_sid(it, registry_by_name=registry_by_name)
        if not sid:
            continue
        ts = _core._uxq_parse_ts(it.get("updated_at") or it.get("claimed_at"))
        if not ts or (now - ts) > _core._UXQ_NUDGE_LOOKBACK_S:
            continue
        # The fixer is the claimer whose activity is most recent.
        if ts > b["fixer_last_ts"]:
            b["fixer_last_ts"] = ts
            b["fixer_session_id"] = sid
        if status == "closed":
            closed_ts = _core._uxq_parse_ts(it.get("closed_at") or it.get("updated_at"))
            if closed_ts > b["fixer_progress_ts"]:
                b["fixer_progress_ts"] = closed_ts
    # Second pass: only projects WITH open tickets are candidates for the (cheap)
    # liveness probe — that is the candidacy gate. One probe per such project.
    out = []
    for proj, b in by_project.items():
        if b["depth"] <= 0:
            continue
        fixer = b["fixer_session_id"]
        fixer_live = bool(fixer) and _core._archive_session_is_live(fixer)
        # "Made no closing progress for N minutes" — also treat a fixer we never
        # saw close anything (progress_ts == 0) as stale once it has a claim.
        last_progress = b["fixer_progress_ts"] or b["fixer_last_ts"]
        idle_or_stale = (not last_progress) or ((now - last_progress) > _UXQ_STUCK_NO_PROGRESS_S)
        stuck = (not fixer_live) or idle_or_stale
        oldest_ts = b["oldest_open_ts"]
        last_activity_ts = b["last_activity_ts"]
        out.append({
            "project": proj,
            "depth": b["depth"],
            "oldest_open_age_seconds": int(now - oldest_ts) if oldest_ts else None,
            "last_activity_seconds": int(now - last_activity_ts) if last_activity_ts else None,
            "fixer_session_id": fixer,
            "fixer_live": fixer_live,
            "fixer_idle_or_stale": idle_or_stale,
            "stuck": stuck,
        })
    # Reverse-chronological (CCC-458): most-recently-touched queue first. A
    # queue with no resolvable activity timestamp sorts last, not first.
    out.sort(key=lambda r: (
        r["last_activity_seconds"] if r["last_activity_seconds"] is not None else float("inf"),
        r["project"],
    ))
    return out


_WORKER_PLAN_EFFORTS = ("low", "medium", "high", "xhigh", "max")
# Explicit remaps WatchTower keeps table-driven (watchtower.config.MODEL_ALIASES)
# plus its structural rule for claude's versioned short forms.
_WORKER_PLAN_MODEL_ALIASES = {"claude": {"opus-5": "claude-opus-5"}}
_WORKER_PLAN_CLAUDE_VERSIONED = re.compile(r"^(sonnet|opus|haiku|fable)-\d", re.IGNORECASE)
_WORKER_PLAN_PATH_CACHE = {}  # engine -> (checked_at, on_path)


def _worker_plan_engine_on_path(engine, ttl_s=60.0):
    """`shutil.which` with a short memo so the rollup never stats PATH per
    queue per health poll."""
    now = time.time()
    hit = _WORKER_PLAN_PATH_CACHE.get(engine)
    if hit and now - hit[0] < ttl_s:
        return hit[1]
    on_path = bool(shutil.which(engine))
    _WORKER_PLAN_PATH_CACHE[engine] = (now, on_path)
    return on_path


def _worker_plan_canonical_model(engine, model):
    """Mirror of `watchtower.config.canonical_model` for the display path."""
    eng = str(engine or "").strip().lower()
    value = str(model or "").strip()
    if not value:
        return ""
    aliased = _WORKER_PLAN_MODEL_ALIASES.get(eng, {}).get(value)
    if aliased:
        return aliased
    if eng == "claude" and _WORKER_PLAN_CLAUDE_VERSIONED.match(value) \
            and not value.lower().startswith("claude-"):
        return "claude-" + value
    return value


def compute_queue_worker_plan(conf, spawn_defaults):
    """The engine/model/effort a worker spawned for this queue RIGHT NOW would
    get, and where each came from (CCC-1036).

    Mirrors `watchtower.config.engine()/model()/effort()` on the same two
    inputs those read -- the queue's queue-config.json entry (``conf``) and
    CCC's spawn-defaults.json (``spawn_defaults``, as `_load_spawn_defaults`
    returns it) -- without importing watchtower (this module keeps that
    boundary, see compute_queues_health) or forking `wt`.

    Chain, per WT:
      engine: queue ``engine`` > spawn ``worker_engine`` > codex-if-on-PATH > claude
      model:  queue ``model`` > ``worker_model`` (only when ``worker_engine``
              is this engine) > spawn ``models[engine]`` > "" (engine ambient)
      effort: queue ``effort`` > ``worker_reasoning_effort`` > "" (engine ambient)

    Each ``*_source`` is one of ``queue`` (explicit `wt set` / gear-dialog
    override), ``ccc_worker_default``, ``ccc_default``, ``fallback`` (the
    codex/claude PATH guess) or ``engine_default`` (nothing configured; the
    CLI's own default applies). ``is_default`` is True when nothing on the
    queue itself pins the engine -- the dashboard prefixes "default" then.
    """
    conf = conf if isinstance(conf, dict) else {}
    sd = spawn_defaults if isinstance(spawn_defaults, dict) else {}
    explicit_engine = str(conf.get("engine") or "").strip().lower()
    worker_engine = str(sd.get("worker_engine") or "").strip().lower()
    if explicit_engine:
        engine, engine_source = explicit_engine, "queue"
    elif worker_engine:
        engine, engine_source = worker_engine, "ccc_worker_default"
    elif _worker_plan_engine_on_path("codex"):
        engine, engine_source = "codex", "fallback"
    else:
        engine, engine_source = "claude", "fallback"

    explicit_model = str(conf.get("model") or "").strip()
    worker_model = str(sd.get("worker_model") or "").strip()
    models = sd.get("models") if isinstance(sd.get("models"), dict) else {}
    shared_model = str(models.get(engine) or "").strip()
    if explicit_model:
        model, model_source = explicit_model, "queue"
    elif worker_model and worker_engine == engine:
        model, model_source = worker_model, "ccc_worker_default"
    elif shared_model:
        model, model_source = shared_model, "ccc_default"
    else:
        model, model_source = "", "engine_default"
    # WT prefixes `claude-` onto CCC's bare defaults before canonicalising
    # (its `_ccc_default_model` / `_ccc_worker_model_default`); an explicit
    # queue value only gets the alias/versioned-short-form treatment.
    if model_source != "queue" and engine == "claude" and model \
            and not model.lower().startswith("claude-"):
        model = "claude-" + model
    model = _worker_plan_canonical_model(engine, model)

    explicit_effort = str(conf.get("effort") or "").strip().lower()
    worker_effort = str(sd.get("worker_reasoning_effort") or "").strip().lower()
    if explicit_effort in _WORKER_PLAN_EFFORTS:
        effort, effort_source = explicit_effort, "queue"
    elif worker_effort in _WORKER_PLAN_EFFORTS:
        effort, effort_source = worker_effort, "ccc_worker_default"
    else:
        effort, effort_source = "", "engine_default"

    return {
        "engine": engine, "engine_source": engine_source,
        "model": model, "model_source": model_source,
        "effort": effort, "effort_source": effort_source,
        "is_default": engine_source != "queue",
    }


def _queue_worker_config_issue(plan):
    """Human-actionable fault in the queue's effective worker engine/model/effort,
    validated against WatchTower's own approval catalog (the same check
    `wt set` runs), else None.

    OPS-938: an invalid combo (e.g. effort 'high' on kimi-code/k3) is silently
    ignored at spawn time but makes `wt config` edits fail and confuses
    recovery from a stuck queue — the Queue tab must surface it. Only engines
    present in WT's catalog are judged; anything else passes."""
    try:
        cfg = _core._wt_config
    except Exception:
        return None
    if cfg is None:
        return None
    engine = str((plan or {}).get("engine") or "").strip().lower()
    model = str((plan or {}).get("model") or "").strip()
    # Only an explicit per-queue override is validated here, matching `wt
    # set`'s own guard (_validate_queue_worker_settings): an effort that
    # merely inherited the fleet-wide worker_reasoning_effort default isn't
    # a user choice for THIS engine, so it must not be judged against a
    # model's approved efforts -- kimi and antigravity models take no
    # explicit effort at all (baked into the model id), so every such queue
    # would otherwise show a permanent false-positive banner over a default
    # it never asked for.
    effort = (str((plan or {}).get("effort") or "").strip().lower()
              if (plan or {}).get("effort_source") == "queue" else "")
    if not engine:
        return None
    try:
        if not cfg.approved_models(engine):
            return None
        if model and not cfg.is_approved_model(engine, model):
            choices = ", ".join(cfg.approved_models(engine))
            return (f"configured model {model!r} is not approved by WatchTower's "
                    f"model catalog for {engine} (approved: {choices})")
        if effort and not cfg.is_approved_effort(engine, model, effort):
            supported = cfg.approved_efforts(engine, model)
            label = model or f"{engine} default model"
            suffix = (f"supported: {', '.join(supported)}" if supported
                      else "no explicit effort supported")
            return f"{label} does not support effort {effort!r} ({suffix})"
    except Exception:
        return None
    return None


def _queue_spawn_issue(q, plan_engine, launch_failures, now_epoch):
    """The reconciler's last failed worker spawn for this queue, when recent
    (failed within 24h or still in cooldown), as a human sentence; else None.
    Prefers the entry for the queue's current plan engine."""
    if not launch_failures:
        return None
    entries = [e for (fq, fe), e in launch_failures.items() if fq == q]
    if not entries:
        return None
    entries.sort(key=lambda e: (str(e.get("engine") or "") != plan_engine,
                                -float(e.get("failed_at") or 0)))
    for entry in entries:
        failed_at = float(entry.get("failed_at") or 0)
        cooldown_until = float(entry.get("cooldown_until") or 0)
        recent = (failed_at and now_epoch - failed_at < 86400) or cooldown_until > now_epoch
        if not recent:
            continue
        reason = str(entry.get("reason") or "worker spawn failed").strip()
        engine = str(entry.get("engine") or "").strip()
        label = f"last worker spawn ({engine}) failed: {reason}" if engine else f"last worker spawn failed: {reason}"
        if cooldown_until > now_epoch:
            mins = int((cooldown_until - now_epoch + 59) // 60)
            label += f" — spawn cooldown, retrying in ~{mins} min"
        return label
    return None


def compute_queues_health(health=None, wt_workers=None, items=None):
    """Per-QUEUE snapshot for the dashboard's "Evergreen" sidebar section.

    WatchTower workers are ephemeral (spawned/reaped on a short TTL, so they
    flicker), but queues are durable — the right thing to watch over time. This
    folds three durable/semi-durable sources into one row per queue:

      - the configured-queue list (``watchtower.config.all_queues()``) so a
        queue with zero open work and zero live workers still shows;
      - per-project open depth + stuck flag from ``compute_ux_fixes_health()``;
      - live worker counts from the annotated ``wt_workers`` rows.

    Each row: ``{queue, depth, closed, total, oldest_open_age_seconds, workers,
    auto_drain, stuck, state, fixer_session_id}`` where ``state`` is one of
    ``stuck`` / ``draining`` / ``backlog``. ``depth`` is the open count;
    ``closed`` / ``total`` give a done/total progress count for the queue.

    PERFORMANCE: no O(all sessions/transcripts) work. It consumes the already
    computed ``health`` and ``wt_workers`` and reads the small queue-config file
    once (``all_queues()``). No subprocess, no per-row transcript parse.
    """
    if health is None:
        health = _core.compute_ux_fixes_health()
    if wt_workers is None:
        wt_workers = []

    def _norm(s):
        return str(s or "").strip().upper()

    # Live worker counts per queue (one pass over the annotated worker rows).
    # `effective` = the worker can actually be addressed/acted on — it carries
    # its cloud session_id. A live-pid worker row with no session identity is
    # an orphan the reconciler's nudges cannot reach ("nudged 0/1"), so it
    # must not count as staffing (OPS-938). `inert` = WT's own activity
    # evidence (log/rollout/wire mtime via _wt_worker_idle_fields) shows no
    # output for 30+ min — the second half of the incident's orphan shape
    # (no session, no output for hours). Engines with no session identity at
    # all (kimi print-mode) stay "0 effective" even while draining, so the
    # alarm path below requires inertness too, not just a missing session.
    worker_counts = {}
    effective_worker_counts = {}
    orphan_worker_counts = {}
    inert_orphan_counts = {}
    for w in (wt_workers or []):
        q = _norm(w.get("queue"))
        if not q:
            continue
        worker_counts[q] = worker_counts.get(q, 0) + 1
        if str(w.get("session_id") or "").strip():
            effective_worker_counts[q] = effective_worker_counts.get(q, 0) + 1
        else:
            orphan_worker_counts[q] = orphan_worker_counts.get(q, 0) + 1
            idle_s = w.get("idle_seconds")
            if isinstance(idle_s, (int, float)) and not isinstance(idle_s, bool) and idle_s >= 1800:
                inert_orphan_counts[q] = inert_orphan_counts.get(q, 0) + 1

    # Durable configured-queue list keyed by normalized name → auto_drain + repo_path.
    # Read the config file directly (no watchtower import dependency).
    cfg_drain = {}
    cfg_repo = {}
    cfg_claim = {}
    cfg_workers = {}
    cfg_backend = {}
    cfg_github_repo = {}
    cfg_group = {}
    cfg_raw = {}
    cfg_names = set()
    # Queues retired via `wt queue archive` carry archived:true in their
    # config entry; wt status hides them, so the dashboard must too.
    cfg_archived = set()
    try:
        for name, conf in (_core._wt_read_config() or {}).items():
            qn = _norm(name)
            cfg_names.add(qn)
            if isinstance(conf, dict) and conf.get("archived"):
                cfg_archived.add(qn)
            cfg_raw[qn] = conf if isinstance(conf, dict) else {}
            cfg_drain[qn] = bool((conf or {}).get("auto_drain", False))
            rp = str((conf or {}).get("repo_path") or "").strip()
            if rp:
                cfg_repo[qn] = rp
            ct = (conf or {}).get("claim_types", [])
            cfg_claim[qn] = [t for t in ct if t in ("bug", "feature")] if isinstance(ct, list) else []
            try:
                cfg_workers[qn] = max(1, int((conf or {}).get("desired_workers", 1) or 1))
            except (TypeError, ValueError):
                cfg_workers[qn] = 1
            cfg_backend[qn] = str((conf or {}).get("backend") or "").strip()
            cfg_github_repo[qn] = str((conf or {}).get("github_repo") or "").strip()
            cfg_group[qn] = str((conf or {}).get("queue_group") or "").strip()
    except Exception:
        cfg_drain = {}
        cfg_repo = {}
        cfg_claim = {}
        cfg_workers = {}
        cfg_backend = {}
        cfg_github_repo = {}
        cfg_group = {}
        cfg_raw = {}
        cfg_names = set()
        cfg_archived = set()
    # One read of spawn-defaults.json per rollup (not per queue) for the
    # effective worker plan below.
    try:
        spawn_defaults = _core._load_spawn_defaults() or {}
    except Exception:
        spawn_defaults = {}
    # One read of WatchTower's launch-failures.json per rollup: the
    # reconciler's last failed worker spawn per queue+engine (reason,
    # exit_code, cooldown). A queue that keeps nudging but can never spawn
    # reads "stuck" forever without this surfaced (OPS-938).
    try:
        launch_failures = _core._wt_read_launch_failures()
    except Exception:
        launch_failures = {}

    health_by_q = {_norm(r.get("project")): r for r in (health or [])}

    # Closed + total counts per queue from ONE list_items() pass (one JSON file
    # read, no per-row subprocess/transcript parse — see PERFORMANCE note above).
    # `open` stays = depth (from health); these add a done/total progress count.
    closed_by_q = {}
    total_by_q = {}
    gated_by_q = {}
    now_epoch = time.time()
    claimable_by_q = {}  # queue → open items a worker is ALLOWED to claim
    in_progress_by_q = {}  # queue → items currently claimed/in progress
    in_review_by_q = {}  # queue → items closed by a worker, awaiting a gate (WT-5)
    stages_by_q = {}  # queue → {stage: n} for gated tickets (CCC-1236)
    blocked_by_q = {}  # queue → open items waiting on an unsatisfied blocked_by (WT-4)
    last_activity_q = {}  # queue → most-recent item-touch epoch (any status)
    last_progress_q = {}  # queue → most-recent close OR claim epoch (WT health semantics)
    try:
        all_items = with_stages(with_waiting_on((_core._q.list_items() if items is None else items) or []))
        stages_by_q = stage_counts(all_items)
        for it in all_items:
            qn = _norm(it.get("project"))
            if not qn or qn == "?":
                continue
            total_by_q[qn] = total_by_q.get(qn, 0) + 1
            if it.get("status") == "closed":
                closed_by_q[qn] = closed_by_q.get(qn, 0) + 1
                # A close is queue progress (WT health.py semantics: last of
                # close/claim resets the stuck clock).
                close_ts = _core._uxq_parse_ts(it.get("closed_at"))
                if close_ts and close_ts > last_progress_q.get(qn, 0):
                    last_progress_q[qn] = close_ts
            if it.get("status") == "in_review":
                in_review_by_q[qn] = in_review_by_q.get(qn, 0) + 1
            if it.get("status") == "in_progress":
                in_progress_by_q[qn] = in_progress_by_q.get(qn, 0) + 1
                # A fresh claim means a worker just started on previously-idle
                # work — that is progress too.
                claim_ts = _core._uxq_parse_ts(it.get("claimed_at"))
                if claim_ts and claim_ts > last_progress_q.get(qn, 0):
                    last_progress_q[qn] = claim_ts
            if it.get("needs_input") and it.get("block_kind") == "rationale":
                gated_by_q[qn] = gated_by_q.get(qn, 0) + 1
            # Claimable depth honors the queue's claim_types filter. A bug-only
            # queue (claim_types=['bug']) whose open tickets are all features has
            # zero claimable work — the drainer is idle BY DESIGN, not stuck.
            # GitHub-backed WatchTower queues expose every open repo issue for
            # inventory, but only issues with the queue label carry
            # claimable=True; un-runnable issues must not trigger drain state.
            if it.get("status") == "open":
                if it.get("claimable") is False:
                    continue
                # A scheduled return is not runnable work, even after an
                # answer or a manual run request has been recorded.
                if (_core._uxq_parse_ts(it.get("deferred_until")) or 0) > now_epoch:
                    continue
                if it.get("duplicate_of") or it.get("needs_input"):
                    continue
                # Dependency gating (WT-4): WatchTower skips a ticket until
                # every blocked_by ref is closed as completed, so it is not
                # claimable work and must not read as an unstaffed queue.
                # waiting_on is WatchTower's own verdict (WT-9); an older WT
                # without it counts nothing as blocked.
                if it.get("waiting_on"):
                    blocked_by_q[qn] = blocked_by_q.get(qn, 0) + 1
                    continue
                # Readiness gating, the other half of WatchTower's claim
                # filter. `claim_next` skips needs-shaping/needs-spec tickets
                # unless it is explicitly shaping, and the WT reconciler counts
                # claimable depth through that same filter — so a queue whose
                # only open tickets are unshaped is NOT under-staffed, it is
                # correctly unstaffed, and WT will never spawn for it. CCC used
                # to copy only the claim_types half, which made those queues
                # read "stuck" forever: an alarm about work no worker is
                # allowed to touch, which no restart or spawn could ever clear.
                # A run request does not bypass WatchTower's readiness gate.
                readiness = str(it.get("readiness") or "").strip().lower()
                if readiness in _UNCLAIMABLE_READINESS:
                    continue
                types = cfg_claim.get(qn, [])
                # Untyped == bug (matches WatchTower's claim filter): a ticket
                # filed without a type must not silently vanish from a bugs-only
                # queue, so it counts as claimable there.
                ty = str(it.get("type") or it.get("item_type") or "").strip().lower()
                if ty not in ("bug", "feature"):
                    ty = "bug"
                if not types or ty in types:
                    claimable_by_q[qn] = claimable_by_q.get(qn, 0) + 1
            # Most recent touch = newest of updated/closed/created — drives the
            # "active in last N days" filter so a drained-but-recent queue still
            # shows while a long-dead queue drops off.
            ts = max(
                _core._uxq_parse_ts(it.get("updated_at")),
                _core._uxq_parse_ts(it.get("closed_at")),
                _core._uxq_parse_ts(it.get("created_at")),
            )
            if ts and ts > last_activity_q.get(qn, 0):
                last_activity_q[qn] = ts
    except Exception:
        closed_by_q = {}
        total_by_q = {}
        gated_by_q = {}
        last_activity_q = {}

    names = set()
    names.update(cfg_drain.keys())
    names.update(health_by_q.keys())
    names.update(worker_counts.keys())
    names.update(total_by_q.keys())
    names.discard("")
    names.discard("?")
    names -= cfg_archived

    # Drop explicitly-deleted queues (CCC-425 reopen) unless they've had NEW
    # activity since the deletion — a re-filed ticket legitimately resurrects
    # the queue, but stale closed-ticket history from before the delete must
    # not keep it pinned in the health strip forever.
    try:
        deletions = _core._wt_read_queue_deletions()
    except Exception:
        deletions = {}
    for qn, deleted_at in deletions.items():
        qn = _norm(qn)
        if qn in cfg_names:
            continue  # re-added to config since deletion — always show
        if last_activity_q.get(qn, 0) <= float(deleted_at or 0):
            names.discard(qn)

    out = []
    now_epoch = time.time()
    for q in names:
        hr = health_by_q.get(q) or {}
        depth = int(hr.get("depth") or 0)
        claimable = int(claimable_by_q.get(q, 0))
        workers = int(worker_counts.get(q, 0))
        effective_workers = int(effective_worker_counts.get(q, 0))
        orphan_workers = int(orphan_worker_counts.get(q, 0))
        auto = bool(cfg_drain.get(q, False))
        # A queue with a live WatchTower worker is NOT stuck — the worker is
        # draining it. The legacy fixer-based `stuck` (compute_ux_fixes_health)
        # only sees stuck because WT workers claim with a non-UUID worker_id and
        # never write their cloud session_id onto the ticket, so it can't resolve
        # a "live fixer". A hung worker is a worker-health concern surfaced on the
        # worker row, not a queue-level stuck. Trust WT ground-truth: workers > 0.
        #
        # `claimable` (not raw `depth`) gates stuck: a bug-only queue whose open
        # tickets are all features has open depth but ZERO claimable work, so the
        # drainer sitting idle is correct, not stuck. Those parked items show as
        # `backlog` (calm), never `stuck` (alarm).
        # Only an auto-drain queue can be "stuck": one with auto_drain OFF is a
        # deliberate parking lot (backlog), not a fire. `claimable` (not raw
        # `depth`) gates it so a bug-only queue full of features reads backlog.
        stuck = bool(hr.get("stuck")) and auto and claimable > 0 and workers == 0
        if stuck:
            state = "stuck"
        elif depth > 0 and claimable == 0:
            state = "backlog"   # open items exist but all filtered out by claim_types
        elif auto:
            state = "draining"
        else:
            state = "backlog"
        plan = compute_queue_worker_plan(cfg_raw.get(q), spawn_defaults)
        # Last progress = most recent close OR claim, falling back to the
        # oldest open item's creation (mirrors watchtower.health: a
        # never-touched queue ages from creation).
        progress_ts = last_progress_q.get(q, 0)
        since_progress_s = (
            int(now_epoch - progress_ts) if progress_ts
            else hr.get("oldest_open_age_seconds")
        )
        # Staffing alarm (OPS-938): auto-drain queue with claimable work but
        # no worker that can actually drain it. Two shapes: nothing tracked
        # at all (workers == 0 — the reconciler has not staffed the queue),
        # or every tracked worker is an orphan — no session identity for
        # nudges AND no activity output for 30+ min (the incident shape:
        # "nudged 0/1 live worker(s)" every ~5 min for 16h). A session-less
        # worker with FRESH activity (a kimi print-mode worker mid-drain)
        # does not alarm: fresh output is proof of staffing.
        all_tracked_inert_orphans = (
            workers > 0
            and effective_workers == 0
            and int(inert_orphan_counts.get(q, 0)) == workers
        )
        staffing_alarm = bool(
            auto and claimable > 0
            and (workers == 0 or all_tracked_inert_orphans)
        )
        out.append({
            "queue": q,
            "depth": depth,
            "claimable": claimable,
            "in_progress": int(in_progress_by_q.get(q, 0)),
            "in_review": int(in_review_by_q.get(q, 0)),
            "stage_counts": dict(stages_by_q.get(q) or {}),
            "stage_stuck_s": stage_stuck_seconds(),
            "blocked": int(blocked_by_q.get(q, 0)),
            "closed": int(closed_by_q.get(q, 0)),
            "total": int(total_by_q.get(q, 0)),
            "gated": int(gated_by_q.get(q, 0)),
            "oldest_open_age_seconds": hr.get("oldest_open_age_seconds"),
            "since_progress_s": since_progress_s,
            "workers": workers,
            "effective_workers": effective_workers,
            "orphan_workers": orphan_workers,
            "inert_orphan_workers": int(inert_orphan_counts.get(q, 0)),
            "auto_drain": auto,
            "stuck": stuck,
            "staffing_alarm": staffing_alarm,
            "state": state,
            "fixer_session_id": hr.get("fixer_session_id"),
            "repo_path": cfg_repo.get(q, ""),
            "claim_types": cfg_claim.get(q, []),
            "desired_workers": cfg_workers.get(q, 1),
            "backend": cfg_backend.get(q, ""),
            "github_repo": cfg_github_repo.get(q, ""),
            "group": cfg_group.get(q, ""),
            "configured": q in cfg_names,
            # Session that created this queue for itself, and whether it still
            # owes the human a "start N workers?" prompt (CCC-1225).
            "session_id": str(cfg_raw.get(q, {}).get("session_id") or "") or None,
            "offer_workers": bool(cfg_raw.get(q, {}).get("offer_workers")),
            "worker_plan": plan,
            "config_issue": _queue_worker_config_issue(plan),
            "spawn_issue": _queue_spawn_issue(q, str(plan.get("engine") or ""), launch_failures, now_epoch),
            "last_activity_seconds": (
                int(now_epoch - last_activity_q[q]) if q in last_activity_q else None
            ),
        })
    # Stuck first, then deepest, then most workers, then name — most-urgent top.
    out.sort(key=lambda r: (0 if r["stuck"] else 1, -r["depth"], -r["workers"], r["queue"]))
    return out


def with_waiting_on(items, extra=None):
    """Attach WatchTower's ``waiting_on`` (WT-9) to tickets with ``blocked_by``.

    WatchTower owns the blocker rule (``watchtower.queue.waiting_on``, the
    same one ``wt ls --json`` and the claim gate use); CCC keeps no copy. The
    ref index is built once per call, never per row; ``extra`` adds tickets
    that may hold cross-queue blockers outside ``items``. An older WatchTower
    without ``waiting_on`` returns ``items`` unchanged, so no chip shows.
    """
    fn = getattr(_core._q, "waiting_on", None)
    if not callable(fn) or not items or not any(
            isinstance(it, dict) and it.get("blocked_by") for it in items):
        return items
    by_ref = {}
    for it in list(extra or []) + list(items):
        if isinstance(it, dict) and it.get("ref"):
            by_ref[str(it["ref"])] = it
    return [
        dict(it, waiting_on=fn(it, by_ref))
        if isinstance(it, dict) and it.get("blocked_by") else it
        for it in items
    ]


def _list_items_with_waiting_on(status_filter, lane_filter, **kw):
    items = _core._q.list_items(status=status_filter, lane=lane_filter, **kw) or []
    needs_owner = kw.get("needs_owner")
    extra = None
    if status_filter or lane_filter or needs_owner:
        # A filtered list can miss its blockers; resolve against the full memo.
        with _ux_fixes_list_cache_lock:
            ent = _ux_fixes_list_cache.get(("", ""))
        extra = ent["items"] if ent else None
    items = with_stages(with_waiting_on(items, extra))
    # Enrich once per cached snapshot so slim and delta polls reuse its identity.
    return with_session_engine(items) if needs_owner else items


def _ticket_session_engine(item):
    """Engine that worked a ticket, from evidence only; "" when unknown."""
    attempts = (item.get("token_usage") or {}).get("attempts") or []
    recorded = ((item.get("claim_proc") or {}).get("engine")
                or (attempts[-1].get("engine") if attempts else None)
                or (item.get("prior_claim_proc") or {}).get("engine"))
    if recorded:
        return recorded
    sids = [item.get("claimed_session_id")]
    for event in reversed(item.get("history") or []):
        by = event.get("by")
        sids.append(by.get("session_id") if isinstance(by, dict) else event.get("session_id"))
    for sid in dict.fromkeys(s for s in sids if s):
        engine = _core._detect_session_engine(sid)
        # "claude" is the detector's fallback, so require the transcript.
        if engine != "claude" or _core._find_session_jsonl(sid):
            return engine
    return ""


def with_session_engine(items):
    """CCC-883: owner-wait rows name their engine (they reach peers trimmed)."""
    out = []
    for item in items:
        engine = _ticket_session_engine(item)
        out.append(dict(item, session_engine=engine) if engine else item)
    return out


_UX_FIXES_LIST_TTL = 10.0
_ux_fixes_list_cache = {}
_ux_fixes_list_cache_lock = threading.Lock()
_ux_fixes_list_refreshing = set()


def _ux_fixes_cache_ack(item, keys=("resolution", "history", "updated_at")):
    """Keep a successful resolution ack visible through cached list polls.

    Patch only fields ack_resolution writes (or ``keys``: wait-on passes its
    own), preserving computed list fields and the snapshot age. Copy the list
    so slim-mode memoization also expires.
    """
    ref = item.get("ref")
    changes = {key: item[key] for key in keys if key in item}
    with _ux_fixes_list_cache_lock:
        for scope, entry in list(_ux_fixes_list_cache.items()):
            if any(row.get("ref") == ref for row in entry["items"]):
                if len(scope) == 3:
                    # A wait reassignment can change membership in this list.
                    _ux_fixes_list_cache.pop(scope)
                    continue
                entry["items"] = [
                    dict(row, **changes) if row.get("ref") == ref else row
                    for row in entry["items"]
                ]
                entry.pop("board_delta_base", None)


def _ux_fixes_list_key(status_filter, lane_filter, needs_owner):
    key = (status_filter or "", lane_filter or "")
    return (*key, "needs_owner") if needs_owner else key


def _ux_fixes_list_refresh(status_filter, lane_filter, needs_owner=False):
    key = _ux_fixes_list_key(status_filter, lane_filter, needs_owner)
    try:
        # CCC-142: the unfiltered board is kept current by the helper's
        # GitHub watch; take its copy instead of rebuilding it here.
        if key == ("", "") and _gh_watch["subscribers"] > 0:
            with _ux_fixes_list_cache_lock:
                current = _ux_fixes_list_cache.get(key) or {}
            if (current.get("all_sig") or (None,))[0] != "bg-helper":
                _gh_proxy["board_rev"] = -1  # memo was rebuilt here: resend
            try:
                if _gh_queue_proxy_tick(want_items=True):
                    return
            except Exception:
                pass
        items = _list_items_with_waiting_on(
            status_filter, lane_filter, **({"needs_owner": True} if needs_owner else {}))
        with _ux_fixes_list_cache_lock:
            _ux_fixes_list_cache[key] = {"ts": time.time(), "items": items}
    except Exception:
        pass
    finally:
        with _ux_fixes_list_cache_lock:
            _ux_fixes_list_refreshing.discard(key)


def _ux_fixes_list_items_cached(status_filter=None, lane_filter=None, fresh=False, *, needs_owner=False):
    """TTL memo for /api/ux-fixes/list, stale-while-revalidate: past the TTL
    the last copy is served immediately and one background thread rebuilds —
    GitHub-backed queue merges (`gh issue list`) never block a request.

    fresh=True bypasses the memo for a synchronous rebuild (the queue
    panel's manual Refresh button) — callers should check
    `_github_sync_status()` first and skip `fresh` while rate-limited rather
    than spend quota chasing a backoff window.
    """
    key = _ux_fixes_list_key(status_filter, lane_filter, needs_owner)
    options = {"needs_owner": True} if needs_owner else {}
    if fresh:
        try:
            items = _list_items_with_waiting_on(status_filter, lane_filter, fresh=True, **options)
        except TypeError:
            if needs_owner:
                raise
            items = _list_items_with_waiting_on(status_filter, lane_filter)
        with _ux_fixes_list_cache_lock:
            _ux_fixes_list_cache[key] = {"ts": time.time(), "items": items}
        return items
    now = time.time()
    if key == ("", ""):
        _gh_proxy["read_at"] = now
    with _ux_fixes_list_cache_lock:
        ent = _ux_fixes_list_cache.get(key)
    if ent and now - ent["ts"] < _UX_FIXES_LIST_TTL:
        return ent["items"]
    if ent is not None:
        with _ux_fixes_list_cache_lock:
            if key not in _ux_fixes_list_refreshing:
                _ux_fixes_list_refreshing.add(key)
                threading.Thread(
                    target=_ux_fixes_list_refresh,
                    args=(status_filter, lane_filter, needs_owner),
                    daemon=True, name="uxq-list-refresh",
                ).start()
        return ent["items"]
    items = _list_items_with_waiting_on(status_filter, lane_filter, **options)
    with _ux_fixes_list_cache_lock:
        if len(_ux_fixes_list_cache) > 32:
            _ux_fixes_list_cache.clear()
        _ux_fixes_list_cache[key] = {"ts": time.time(), "items": items}
    return items


def _ux_fixes_list_synced_at(status_filter=None, lane_filter=None, *, needs_owner=False):
    """Epoch of the cache entry serving the given (status, lane) key, for the
    queue panel's "Last synced" label. None if nothing has been fetched yet."""
    key = _ux_fixes_list_key(status_filter, lane_filter, needs_owner)
    with _ux_fixes_list_cache_lock:
        ent = _ux_fixes_list_cache.get(key)
    return ent["ts"] if ent else None


# ---------------------------------------------------------------------------
# Slim list payload (?slim=1)
# ---------------------------------------------------------------------------
# The board polls the whole list, and closed tickets are ~97% of it: full issue
# bodies, resolution write-ups and per-event history text that only a ticket's
# detail view reads. Slim mode trims that prose on CLOSED rows only and leaves
# every field the list rows compute from (status, claims, history event/at/by,
# resolution.unresolved + acks) intact. Open and in-progress rows ship whole,
# so a detail pane over live work never paints from a trimmed row. Detail views
# hydrate through /api/ux-fixes/item, which reads the untrimmed memo.
#
# Opt-in, so the default response shape is unchanged for external callers.
_SLIM_TEXT_MAX = 240
_SLIM_EVENT_TEXT_MAX = 120
_SLIM_MEMO_MAX = 16
_SLIM_ITEM_MEMO_MAX = 4096
_SLIM_DETAIL_ONLY_KEYS = ("token_usage", "prior_claim_proc", "claim_proc", "plan", "release_event")
_slim_memo_lock = threading.Lock()
_slim_memo = collections.OrderedDict()  # scope -> (current items, slim items)
_slim_item_by_id = collections.OrderedDict()  # id(item) -> (item, slim_item)


def _slim_clip(value, limit):
    if isinstance(value, str) and len(value) > limit:
        return value[:limit] + "…"
    return value


def _slim_item(item):
    if not isinstance(item, dict) or str(item.get("status") or "") != "closed":
        return item
    out = dict(item)
    out.pop("_github_body", None)
    # Per-attempt token accounting, claim process records, the planner's plan
    # and the release record are detail-only. On a large queue they were ~5 MB
    # of the boot list download and parse (CCC-697).
    for key in _SLIM_DETAIL_ONLY_KEYS:
        out.pop(key, None)
    for key in ("text", "note"):
        if key in out:
            out[key] = _slim_clip(out[key], _SLIM_TEXT_MAX)
    res = out.get("resolution")
    if isinstance(res, dict) and "summary" in res:
        res = dict(res)
        summary = res["summary"]
        if isinstance(summary, list):
            res["summary"] = [_slim_clip(s, _SLIM_TEXT_MAX) for s in summary]
        else:
            res["summary"] = _slim_clip(summary, _SLIM_TEXT_MAX)
        for lk in ("caveats", "follow_ups"):
            if isinstance(res.get(lk), list):
                res[lk] = [_slim_clip(v, _SLIM_EVENT_TEXT_MAX) for v in res[lk]]
        out["resolution"] = res
    for key in ("history", "timeline"):
        events = out.get(key)
        if not isinstance(events, list):
            continue
        slim_events = []
        for ev in events:
            if isinstance(ev, dict):
                ev = {k: v for k, v in ev.items() if k != "resolution"}
                for tk in ("text", "question"):
                    if tk in ev:
                        ev[tk] = _slim_clip(ev[tk], _SLIM_EVENT_TEXT_MAX)
            slim_events.append(ev)
        out[key] = slim_events
    out["_slim"] = True
    return out


def _ux_fixes_slim_items(items, *, scope=None):
    """Reuse the current projection per filter and unchanged closed rows."""
    with _slim_memo_lock:
        cached = _slim_memo.get(scope)
        if cached is not None and cached[0] is items:
            _slim_memo.move_to_end(scope)
            return cached[1]
    slim = []
    new_closed = []
    for it in (items or []):
        if isinstance(it, dict) and str(it.get("status") or "") == "closed":
            it_id = id(it)
            with _slim_memo_lock:
                cached_it = _slim_item_by_id.get(it_id)
            if cached_it is not None and cached_it[0] is it and cached_it[0] == it:
                slim.append(cached_it[1])
            else:
                slim_it = _slim_item(it)
                slim.append(slim_it)
                new_closed.append((it_id, it, slim_it))
        else:
            slim.append(_slim_item(it))
    with _slim_memo_lock:
        for it_id, it, slim_it in new_closed:
            _slim_item_by_id[it_id] = (it, slim_it)
            _slim_item_by_id.move_to_end(it_id)
        while len(_slim_item_by_id) > _SLIM_ITEM_MEMO_MAX:
            _slim_item_by_id.popitem(last=False)
        # A second generation for this scope supersedes both full lists.
        # Deltas keep their own history of digests.
        _slim_memo[scope] = (items, slim)
        _slim_memo.move_to_end(scope)
        while len(_slim_memo) > _SLIM_MEMO_MAX:
            _slim_memo.popitem(last=False)
    return slim


# ---------------------------------------------------------------------------
# /api/queue/list?since=<version> deltas (CCC-142)
# ---------------------------------------------------------------------------
# The board list is multi-MB and boards refetch it on every queue change. Over
# a slow link one 2.8 MB body holds the browser's single HTTP/2 connection for
# 5-15s and every other request waits behind it. So each memo rebuild gets a
# version; a client that sends the version it holds receives only the tickets
# whose content changed plus the current ref order.
_QUEUE_LIST_VERSIONS_MAX = 32
_queue_list_versions_lock = threading.Lock()
_queue_list_versions = collections.OrderedDict()  # token -> (scope, {key: digest})
_queue_list_current = collections.OrderedDict()  # scope -> (items, token, keys, digests, by_key)
_queue_list_seq = [0]


def _queue_list_item_key(item, index):
    if isinstance(item, dict):
        key = item.get("ref") or item.get("id")
        if key:
            return str(key)
    return "#%d" % index


def _queue_list_version(scope, memo_items, items):
    """(token, keys, digests) for this memo snapshot, built once per rebuild."""
    with _queue_list_versions_lock:
        cur = _queue_list_current.get(scope)
        if cur is not None and cur[0] is memo_items:
            _queue_list_current.move_to_end(scope)
            return cur[1], cur[2], cur[3]
        prev_digests = cur[3] if cur is not None and len(cur) > 3 else None
        prev_items_by_key = cur[4] if cur is not None and len(cur) > 4 else None
    import hashlib
    keys, digests, items_by_key = [], {}, {}
    for i, it in enumerate(items or []):
        k = _queue_list_item_key(it, i)
        if k in digests:
            k = "#%d" % i
        keys.append(k)
        items_by_key[k] = it
        if (
            prev_items_by_key is not None
            and prev_digests is not None
            and k in prev_items_by_key
            and k in prev_digests
            and (prev_items_by_key[k] is it or prev_items_by_key[k] == it)
        ):
            digests[k] = prev_digests[k]
        else:
            digests[k] = hashlib.blake2b(
                json.dumps(it, sort_keys=True, default=str).encode(), digest_size=12).digest()
    with _queue_list_versions_lock:
        _queue_list_seq[0] += 1
        token = "%x.%d" % (os.getpid(), _queue_list_seq[0])
        _queue_list_current[scope] = (memo_items, token, keys, digests, items_by_key)
        _queue_list_current.move_to_end(scope)
        while len(_queue_list_current) > _QUEUE_LIST_VERSIONS_MAX:
            _queue_list_current.popitem(last=False)
        _queue_list_versions[token] = (scope, digests)
        while len(_queue_list_versions) > _QUEUE_LIST_VERSIONS_MAX:
            _queue_list_versions.popitem(last=False)
    return token, keys, digests


def _queue_list_delta(scope, since, items, token, keys, digests):
    """Delta body for a client holding `since`, or None when it must get the
    full list (unknown/expired version, or a different filter scope)."""
    with _queue_list_versions_lock:
        old = _queue_list_versions.get(since)
    if old is None or old[0] != scope:
        return None
    if since == token:
        return {"delta": True, "unchanged": True, "version": token, "count": len(keys)}
    prev = old[1]
    changed = {}
    for i, k in enumerate(keys):
        if k.startswith("#") or prev.get(k) != digests[k]:
            changed[k] = items[i]
    return {"delta": True, "version": token, "count": len(keys),
            "order": keys, "changed": changed}


# ---------------------------------------------------------------------------
# GitHub-backed queue freshness
# ---------------------------------------------------------------------------
# The queue-events SSE detects change by stat'ing the local ticket store, which
# a GitHub-backed queue never touches — its tickets live in GitHub Issues. The
# original cover for that was a blind 60s beat, but a beat only tells the client
# to refetch, and the endpoint it refetches is stale-while-revalidate: the first
# poll after a remote change serves the OLD list and merely schedules a rebuild,
# so the new issue does not surface until the NEXT beat. Two beats plus the
# backend's own 20s list cache put a freshly-filed issue up to ~2 minutes away,
# which is why a manual browser reload looked like the only thing that worked.
#
# So: poll deliberately instead of beating blindly. While at least one board has
# the SSE open, refresh the GitHub list on a fixed cadence, write the result
# into the very memo /api/queue/list serves, and bump a version counter when the
# ticket set actually changes. The SSE folds that counter into its change
# detection, so the push now means "there is something new AND it is already
# warm" — the client's refetch returns fresh data on the first try.
#
# Cost is bounded by subscribers, not by tabs: one `gh issue list` per interval
# while a board is open, zero when none is.
#
# 5s, not 20s: the requirement is "a new issue is on the board within 5s".
# That is affordable because WatchTower's list now revalidates with an ETag —
# an unchanged poll is a conditional GET that returns 304 in ~0.5s and costs
# nothing against the rate limit, so polling 4x more often consumes *less*
# quota than the old unconditional `gh issue list` every 20s.
_GH_POLL_INTERVAL_S = 5.0
_gh_watch_lock = threading.Lock()
_gh_watch = {"subscribers": 0, "thread": None, "version": 0, "sig": None}
_gh_watch_wake = threading.Event()


def _github_queue_configured():
    """True when any queue in queue-config.json is GitHub-backed."""
    try:
        cfg = _core._wt_read_config()
    except Exception:
        return False
    return any(
        isinstance(v, dict) and str(v.get("backend") or "") == "github"
        for v in cfg.values()
    )


def _gh_queue_signature(items):
    """Change fingerprint over GitHub-sourced tickets only.

    `github_repo` is stamped on every item the GitHub backend builds, so it
    identifies remote rows without trusting the user-settable `source` field.
    Sorted so list ordering can never masquerade as a change.
    """
    rows = sorted(
        (
            str(it.get("ref") or ""),
            str(it.get("status") or ""),
            str(it.get("updated_at") or ""),
        )
        for it in items
        if isinstance(it, dict) and it.get("github_repo")
    )
    return tuple(rows)


def _gh_queue_cheap_probe():
    """(GitHub rows, local-store stamp) without reading the whole store.

    The full soft list_items() re-reads and re-normalizes every local ticket
    (~1.7k rows, 0.25-0.5s CPU) on each 5s tick even though this poller only
    watches GitHub rows; it was the dashboard's largest CPU consumer (CCC-142).
    Per-project GitHub lists hit the backend's identity memo (~20-80ms) and the
    store's (mtime, size) stamp is one stat pair. Returns None when the engine
    lacks either hook (stdlib fallback, test stubs): callers do the full read.
    """
    q = _core._q
    projects_fn = getattr(q, "_github_projects", None)
    stamp_fn = getattr(q, "_db_stamp", None)
    path_fn = getattr(q, "_db_path", None)
    if not (callable(projects_fn) and callable(stamp_fn) and callable(path_fn)):
        return None
    try:
        stamp = stamp_fn(path_fn())
        rows = []
        for project in sorted(projects_fn()):
            rows.extend(q.list_items(project=project) or [])
    except Exception:
        return None
    return rows, stamp


def _gh_queue_poll_once():
    """One remote-list read. Warms the list memo, returns True on change."""
    probe = _gh_queue_cheap_probe()
    probe_sig = stamp = None
    if probe is not None:
        gh_rows, stamp = probe
        probe_sig = _gh_queue_signature(gh_rows)
        with _ux_fixes_list_cache_lock:
            existing = _ux_fixes_list_cache.get(("", ""))
            if (
                existing is not None
                and existing.get("store_stamp") == stamp
                and existing.get("gh_sig") == probe_sig
            ):
                # Nothing moved: keep the board's memo fresh, skip the rebuild.
                existing["ts"] = time.time()
                return _gh_queue_note_sig(probe_sig)
    try:
        # Soft read on purpose: the WatchTower daemon's background poller
        # already pays the live `gh` cost and persists a fresh snapshot every
        # few seconds, and a soft list_items() serves that snapshot (it
        # self-heals with an ETag-probed live read when the daemon is down).
        # A forced fresh=True here bypassed the snapshot and made every CCC
        # server pay its own full GraphQL fetch on busy repos — duplicating
        # the daemon's spend against the account's hourly quota.
        items = _core._q.list_items() or []
    except TypeError:
        # The stdlib fallback engine has no `fresh` kwarg — and no remote to
        # refresh either, so this degrades to a plain read.
        try:
            items = _core._q.list_items() or []
        except Exception:
            return False
    except Exception:
        return False

    # One signature source per poll mode, so the fast path and a rebuild can
    # never disagree and fire a phantom change.
    sig = probe_sig if probe is not None else _gh_queue_signature(items)
    all_sig = tuple(
        (str(it.get("ref") or ""), str(it.get("status") or ""), str(it.get("updated_at") or ""))
        for it in items if isinstance(it, dict)
    )
    with _ux_fixes_list_cache_lock:
        existing = _ux_fixes_list_cache.get(("", ""))
        if existing is None or existing.get("all_sig") != all_sig:
            existing = {"items": with_stages(with_waiting_on(items)), "all_sig": all_sig}
            _ux_fixes_list_cache[("", "")] = existing
        existing["ts"] = time.time()
        existing["store_stamp"] = stamp
        existing["gh_sig"] = probe_sig
    return _gh_queue_note_sig(sig)


def _gh_queue_note_sig(sig):
    with _gh_watch_lock:
        first = _gh_watch["sig"] is None
        changed = (not first) and sig != _gh_watch["sig"]
        _gh_watch["sig"] = sig
        if changed:
            _gh_watch["version"] += 1
    return changed


# CCC-142: when the background-helper process is up, the real poll runs
# there (ccc_server.bg_helper) and this loop only mirrors its result.
_GH_PROXY_INTERVAL_S = 1.0
# The board memo is ~16MB of JSON on a busy store (~0.18s to parse), so it is
# pulled only while something here reads it (a board is open).
_GH_PROXY_BOARD_READ_WINDOW_S = 60.0
_gh_proxy = {"version": None, "board_rev": -1, "read_at": 0.0}
_gh_proxy_tick_lock = threading.Lock()


def _apply_board_patch(patch, rows):
    result = []
    for item in patch:
        if type(item) is int and 0 <= item < len(rows):
            result.append(rows[item])
        elif isinstance(item, dict):
            result.append(item)
        else:
            return None
    return result


def _gh_queue_proxy_tick(want_items=None):
    """Mirror the helper's GitHub watch into this process. False when the
    helper is unavailable, so the caller polls in-process instead."""
    if not _gh_proxy_tick_lock.acquire(blocking=False):
        return True
    try:
        return _gh_queue_proxy_read(want_items)
    finally:
        _gh_proxy_tick_lock.release()


def _gh_queue_proxy_read(want_items):
    from ccc_server import bg_helper
    if bg_helper.is_child() or not bg_helper.ready():
        return False
    if want_items is None:
        want_items = time.time() - _gh_proxy["read_at"] < _GH_PROXY_BOARD_READ_WINDOW_S
    key = ("", "")
    with _ux_fixes_list_cache_lock:
        existing = _ux_fixes_list_cache.get(key) or {}
        have = _gh_proxy["board_rev"] if want_items else "skip"
        base = existing.get("items")
        epoch = existing.get("board_epoch") if (
            existing.get("all_sig") == ("bg-helper", have)
        ) else None
        can_patch = epoch is not None and existing.get("board_delta_base") is True
    reply = bg_helper.call(
        "gh_tick", timeout=10,
        have_board_rev=have, board_epoch=epoch, board_delta=True, board_base=can_patch,
    )
    if reply is None:
        return False
    board_rev = reply.get("board_rev")
    board_epoch = reply.get("board_epoch")
    board_ts = reply.get("board_ts")
    items = reply.get("items")
    patch = reply.get("board_patch")
    with _ux_fixes_list_cache_lock:
        current = _ux_fixes_list_cache.get(key) or {}
        # A patch applies only to the original helper snapshot, including
        # when a local ack replaces the list while the helper is running.
        if isinstance(patch, list):
            if (can_patch and epoch == board_epoch and reply.get("base_rev") == have
                    and current is existing and current.get("items") is base):
                items = _apply_board_patch(patch, base)
            if items is None:
                _gh_proxy["board_rev"] = -1
                return True
        if isinstance(items, list):
            _ux_fixes_list_cache[key] = {
                "items": items, "all_sig": ("bg-helper", board_rev),
                "board_epoch": board_epoch, "board_delta_base": True,
                "ts": float(board_ts or time.time()),
            }
            _gh_proxy["board_rev"] = board_rev
        elif (board_ts and current.get("all_sig") == ("bg-helper", board_rev)
              and current.get("board_epoch") == board_epoch):
            current["ts"] = max(float(current.get("ts") or 0), float(board_ts))
    version = reply.get("version")
    with _gh_watch_lock:
        if _gh_proxy["version"] is not None and version != _gh_proxy["version"]:
            _gh_watch["version"] += 1
        _gh_proxy["version"] = version
    return True


def _gh_queue_watch_loop():
    interval = _GH_POLL_INTERVAL_S
    while True:
        with _gh_watch_lock:
            if _gh_watch["subscribers"] <= 0:
                _gh_watch["thread"] = None
                return
        try:
            proxied = _gh_queue_proxy_tick()
        except Exception:
            proxied = False
        if proxied:
            _gh_watch_wake.wait(_GH_PROXY_INTERVAL_S)
            _gh_watch_wake.clear()
            continue
        # Helper down: forget its board revision so a recovery resends it.
        _gh_proxy["board_rev"] = -1
        # Re-read config every pass so a queue switched to the GitHub backend
        # starts being watched without needing a reconnect.
        if _github_queue_configured():
            # Refresh the shared rate-limit snapshot before spending GraphQL quota
            # via WatchTower's `gh issue list`. The check itself is cached, so the
            # extra call is cheap; if we are rate-limited or nearly out of quota,
            # skip this poll and back off instead of hammering the API.
            try:
                rl = github_rate_limited(refresh=True)
                if rl.get("rate_limited"):
                    interval = max(
                        _GH_POLL_INTERVAL_S,
                        min(rl.get("backoff_seconds", 60), 300),
                    )
                    _gh_watch_wake.wait(interval)
                    _gh_watch_wake.clear()
                    continue
            except Exception:
                pass
            interval = _GH_POLL_INTERVAL_S
            try:
                _gh_queue_poll_once()
            except Exception:
                pass
        _gh_watch_wake.wait(interval)
        _gh_watch_wake.clear()


def gh_queue_watch_enter():
    """Register an SSE subscriber; start the watcher if it is not running."""
    with _gh_watch_lock:
        _gh_watch["subscribers"] += 1
        if _gh_watch["thread"] is None:
            t = threading.Thread(
                target=_gh_queue_watch_loop, daemon=True, name="gh-queue-watch",
            )
            _gh_watch["thread"] = t
            t.start()


def gh_queue_watch_exit():
    with _gh_watch_lock:
        _gh_watch["subscribers"] = max(0, _gh_watch["subscribers"] - 1)
        idle = _gh_watch["subscribers"] <= 0
    if idle:
        # Let the loop notice and retire instead of sleeping out the interval.
        _gh_watch_wake.set()


def gh_queue_version():
    """Monotonic counter; changes when the remote ticket set changed."""
    with _gh_watch_lock:
        return _gh_watch["version"]


_UX_FIXES_HEALTH_TTL = 15.0
_ux_fixes_health_snapshot = {"ts": 0.0, "data": None}
_ux_fixes_health_snapshot_lock = threading.Lock()


def _github_sync_status():
    """Current GitHub sync health for the queue panel's degraded-sync notice.

    Reads the shared rate-limit snapshot (no `refresh` — that would spend
    quota on every /api/queue/status poll); the watch loop
    (_gh_queue_watch_loop) is what keeps the snapshot current while a queue
    board is open.
    """
    try:
        state = github_rate_limited(refresh=False)
    except Exception:
        return {"rate_limited": False, "backoff_seconds": 0, "retry_at": None}
    backoff = int(state.get("backoff_seconds") or 0)
    return {
        "rate_limited": bool(state.get("rate_limited")),
        "backoff_seconds": backoff,
        "retry_at": (time.time() + backoff) if backoff else None,
        "last_remaining": state.get("last_remaining"),
    }


def _attach_worker_claims(wt_workers, items):
    """Give each live worker the in-progress tickets it has claimed.

    The Workers view otherwise matches workers to tickets through the full
    queue list, which can lag minutes behind on a loaded host and leaves a
    working worker labelled "no listed ticket". This payload is cheap and
    polled often, so carrying the claim here keeps that row correct.
    """
    by_id = {}
    for w in wt_workers:
        if not isinstance(w, dict):
            continue
        for key in (w.get("worker_id"), w.get("session_id")):
            key = str(key or "").strip()
            if key:
                by_id.setdefault(key, w)
    if not by_id:
        return
    for it in items or []:
        if not isinstance(it, dict) or it.get("status") != "in_progress" or it.get("closed_at"):
            continue
        ref = str(it.get("ref") or it.get("id") or "").split(":")[0]
        if not ref:
            continue
        for key in (it.get("claimed_by"), it.get("claimed_session_id")):
            w = by_id.get(str(key or "").strip())
            if w is None:
                continue
            claims = w.setdefault("claimed_tickets", [])
            if not any(c["ref"] == ref for c in claims):
                title = str(it.get("title") or "").split("\n")[0][:200]
                claims.append({"ref": ref, "title": title,
                               "claimed_at": it.get("claimed_at") or ""})
            break


def _build_ux_fixes_health_payload_uncached():
    # One queue read for both builders — list_items() also merges GitHub-backed
    # queues via `gh issue list` subprocesses on cold cache, so calling it twice
    # per build doubled the dominant cost.
    try:
        items = _core._q.list_items() or []
    except Exception:
        items = []
    health = _core.compute_ux_fixes_health(items=items)
    # Live WT workers, read straight from workers.json (no watchtower import
    # dependency). Carries each worker's cloud session UUID so the dashboard can
    # link a worker row to its conversation.
    try:
        wt_workers = _core._wt_read_workers()
    except Exception:
        wt_workers = []
    # A released worker's process is deliberately kept alive (WatchTower
    # design: release detaches it from staffing but leaves the conversation
    # resumable) -- but it is no longer doing anything. Surfacing it here
    # reads as still-working (spinning "live" dot, claimed-ticket label, LIVE
    # badge) everywhere this payload's wt_workers/queues feed the UI, which is
    # actively misleading. Filter it out of every normal-view consumer; the
    # count survives separately so a debug affordance can still list them on
    # request (GET /api/wt/workers?include_released=1).
    wt_workers_released_count = sum(
        1 for w in wt_workers if isinstance(w, dict) and w.get("released_at")
    )
    wt_workers = [
        w for w in wt_workers
        if not (isinstance(w, dict) and w.get("released_at"))
    ]
    _attach_worker_claims(wt_workers, items)
    # Per-queue rollup (durable) for the dashboard's Evergreen section.
    try:
        queues = _core.compute_queues_health(health, wt_workers, items=items)
    except Exception:
        queues = []
    # Persistent ledger of every cloud session_id that was ever a WT worker
    # (survives pruning).
    try:
        worker_session_ids = _core._wt_read_worker_session_ids()
    except Exception:
        worker_session_ids = []
    # Durable worker_id -> session_id bindings recorded while each worker was
    # live (CCC-1179). WT's own ledger never learns devin worker sessions (WT
    # cannot resolve a `devin -p` session id), so union the map's sids into
    # worker_session_ids as well -- otherwise dead devin workers keep
    # lingering in the Current-sessions list the ledger exists to filter.
    try:
        worker_session_map = _core._wt_worker_session_map()
    except Exception:
        worker_session_map = {}
    for _sid in worker_session_map.values():
        if _sid and _sid not in worker_session_ids:
            worker_session_ids.append(_sid)
    # Past workers from the last 24h (log files, excluding live).
    try:
        past_workers = _core._wt_past_workers(hours=24)
    except Exception:
        past_workers = []
    return {
        "ok": True,
        "projects": health,
        "count": len(health),
        "wt_workers": wt_workers,
        "wt_workers_released_count": wt_workers_released_count,
        "queues": queues,
        "worker_session_ids": worker_session_ids,
        "worker_session_map": worker_session_map,
        "past_workers": past_workers,
        "github_sync": _github_sync_status(),
    }


_ux_fixes_health_refreshing = False


def _ux_fixes_health_from_helper(force=False):
    """CCC-142: the health payload built in the background-helper process,
    or None (build in-process). Only the JSON parse costs this process."""
    from ccc_server import bg_helper
    if bg_helper.is_child() or not bg_helper.ready():
        return None
    reply = bg_helper.call("ux_health", force=bool(force))
    if reply is None or not isinstance(reply.get("data"), dict):
        return None
    return reply["data"]


def _ux_fixes_health_refresh():
    global _ux_fixes_health_refreshing
    try:
        data = _ux_fixes_health_from_helper() or _build_ux_fixes_health_payload_uncached()
        with _ux_fixes_health_snapshot_lock:
            _core._ux_fixes_health_snapshot["data"] = data
            _core._ux_fixes_health_snapshot["ts"] = time.time()
    except Exception:
        pass
    finally:
        with _ux_fixes_health_snapshot_lock:
            _ux_fixes_health_refreshing = False


def build_ux_fixes_health_payload(force=False, *, cached_only=False):
    """Coalesced payload for /api/ux-fixes/health.

    The dashboard, detail rail, and foreground refocus paths can all ask for
    queue health at once. The uncached build touches WatchTower queue state and
    recent worker logs, so concurrent polls must share one fresh snapshot
    instead of each request rebuilding it in its own HTTP thread.

    cached_only also returns immediately on cold start, scheduling a refresh.
    Stale-while-revalidate: past the TTL, callers get the last snapshot
    immediately and ONE background thread rebuilds — no request thread ever
    waits on a WatchTower/gh issue-list merge again.
    """
    global _ux_fixes_health_refreshing
    snap = _core._ux_fixes_health_snapshot
    now = time.time()
    if not force and (cached_only or snap["data"] is not None):
        if snap["data"] is not None and now - snap["ts"] < _core._UX_FIXES_HEALTH_TTL:
            return copy.deepcopy(snap["data"])
        # A normal cold build can hold this lock across a remote queue read.
        # Service status must also stay responsive while that build is running.
        if _ux_fixes_health_snapshot_lock.acquire(blocking=not cached_only):
            try:
                if not _ux_fixes_health_refreshing:
                    _ux_fixes_health_refreshing = True
                    threading.Thread(
                        target=_ux_fixes_health_refresh,
                        daemon=True, name="uxq-health-refresh",
                    ).start()
            finally:
                _ux_fixes_health_snapshot_lock.release()
        return copy.deepcopy(snap["data"]) if snap["data"] is not None else {}
    with _ux_fixes_health_snapshot_lock:
        now = time.time()
        if not force and snap["data"] is not None and now - snap["ts"] < _core._UX_FIXES_HEALTH_TTL:
            return copy.deepcopy(snap["data"])
        data = (_ux_fixes_health_from_helper(force=force)
                or _build_ux_fixes_health_payload_uncached())
        snap["data"] = data
        snap["ts"] = time.time()
        return copy.deepcopy(data)


def _queue_codex_resume(session_id, text, pid=None, reason=None, *, only_if_pending=False, composer_attr=None):
    from ccc_server.pending_inputs import _is_typed_dashboard_continue

    typed_continue = _is_typed_dashboard_continue(text, composer_attr)
    unattended = not typed_continue and _core._is_unattended_auto_continue(text)

    def enqueue():
        with _core._pending_resume_lock:
            if only_if_pending and not _core._pending_resume_queue.get(session_id):
                return None
        # The unattended auto-resume marker ("continue") is opt-in per
        # session (CCC-863 zombie-process incident: opt-out by default let a
        # leaked stale process burn a weekly quota unattended). Real user
        # text is never gated here.
            if (
                unattended
                and not _core._is_auto_resume_opted_in(session_id)
            ):
                return {
                    "ok": False,
                    "queued": False,
                    "error": "auto-resume not opted in for this session",
                    "auto_resume_opt_in_required": True,
                }
            queue = _core._pending_resume_queue.setdefault(session_id, [])
        # Deduplicate identical text so a slow-to-confirm delivery (e.g. a
        # verifier report landing on a finished Codex thread) cannot pile up
        # duplicate queued copies that get re-injected repeatedly.
            if not any(
                item == text and _core._is_unattended_auto_continue(item) == unattended
                for item in queue
            ):
                queue.append(_core._new_pending_entry(text, attr=composer_attr))
                _core._pending_resume_queue[session_id] = queue
            return True

    transaction = _core._mutate_pending_inputs({session_id}, enqueue)
    if not transaction.get("ok"):
        return {"ok": False, "error": transaction.get("error") or "failed to persist queued Codex input", "code": transaction.get("code")}
    if transaction.get("value") is None:
        return None
    if isinstance(transaction.get("value"), dict):
        return transaction["value"]
    _core._schedule_codex_queue_pump(session_id)
    payload = {
        "ok": True,
        "queued": True,
        "via": "codex-resume-queued",
    }
    if reason:
        # Carry the real reason (e.g. "Codex thread is active") so the client can
        # show "Queued: <reason>" inline instead of a bare "Queued".
        payload["queued_reason"] = reason
        payload["error"] = reason
    approval_hint = _core._codex_pending_approval_hint(session_id)
    if approval_hint:
        payload["pending_approval"] = approval_hint
        if not reason or approval_hint not in reason:
            blocked = (
                f"blocked on a Codex approval: {approval_hint}. Answer it "
                "(approve button or POST /api/codex/approval) to release "
                "the queue"
            )
            payload["queued_reason"] = f"{reason} — {blocked}" if reason else blocked
            payload["error"] = payload["queued_reason"]
    if pid is not None:
        payload["pid"] = pid
    return payload


# ── Live Codex wake/turn status (feeds GET /api/codex-wake-status) ──────────
# The conversation pane polls this while "Codex resuming…" is up so the user
# sees the wake broken down moment to moment (stages, live tokens, context %)
# and, critically, learns when a turn produced nothing because the session hit
# its context limit. Everything here is single-session and cheap: the stage
# timeline merges the in-memory window with a bounded, cached ledger tail
# because engine wakes run in a separate worker process. The token/context
# readout comes from a ~16KB TAIL of one rollout file,
# cached by (path, mtime, size) so repeated polls of an unchanged file re-read
# nothing (perf gate).
_CODEX_WAKE_TAIL_CACHE = collections.OrderedDict()
_CODEX_WAKE_TAIL_LOCK = threading.Lock()
_CODEX_WAKE_TAIL_BYTES = 16 * 1024
_CODEX_WAKE_TAIL_MAX = 16
_CODEX_WAKE_LEDGER_BYTES = 128 * 1024
_CODEX_WAKE_LEDGER_CACHE = collections.OrderedDict()
_CODEX_WAKE_LEDGER_LOCK = threading.Lock()


def _codex_wake_events(session_id):
    """Read worker wake transitions without scanning the full lifecycle log.

    Cache each of the two rotating ledger tails by file identity/version;
    unchanged polls only stat them. Memory covers a local append that has not
    reached disk yet. Read the backup too so rotation cannot erase an active
    wake. Keep only the newest attempt, including for local-only callers.
    """
    events = []
    for ledger in (_core._RESUME_LEDGER_BACKUP, _core._RESUME_LEDGER_FILE):
        try:
            ledger = Path(ledger)
            st = ledger.stat()
            key = (str(ledger), st.st_ino, st.st_mtime_ns, st.st_size)
            with _CODEX_WAKE_LEDGER_LOCK:
                cached = _CODEX_WAKE_LEDGER_CACHE.get(str(ledger))
                if not cached or cached[0] != key:
                    by_sid = collections.OrderedDict()
                    with ledger.open("rb") as fh:
                        if st.st_size > _CODEX_WAKE_LEDGER_BYTES:
                            fh.seek(-_CODEX_WAKE_LEDGER_BYTES, os.SEEK_END)
                            fh.readline(_CODEX_WAKE_LEDGER_BYTES)
                        chunk = fh.read(_CODEX_WAKE_LEDGER_BYTES)
                    for raw in chunk.splitlines():
                        try:
                            row = json.loads(raw)
                        except (ValueError, UnicodeError):
                            continue
                        if not isinstance(row, dict):
                            continue
                        sid = row.get("sid")
                        if not isinstance(sid, str) or not str(row.get("event", "")).startswith("codex_wake"):
                            continue
                        if not isinstance(row.get("epoch"), (int, float)):
                            continue
                        if sid not in by_sid:
                            by_sid[sid] = collections.deque(maxlen=_core._CODEX_WAKE_PER_SID)
                        by_sid.move_to_end(sid)
                        by_sid[sid].append(row)
                        while len(by_sid) > _core._CODEX_WAKE_MAX_SIDS:
                            by_sid.popitem(last=False)
                    cached = (key, by_sid)
                    _CODEX_WAKE_LEDGER_CACHE[str(ledger)] = cached
                    _CODEX_WAKE_LEDGER_CACHE.move_to_end(str(ledger))
                    while len(_CODEX_WAKE_LEDGER_CACHE) > 2:
                        _CODEX_WAKE_LEDGER_CACHE.popitem(last=False)
                events.extend(cached[1].get(session_id, ()))
        except (OSError, ValueError, TypeError):
            continue
    with _core._RESUME_LEDGER_LOCK:
        events.extend(_core._CODEX_WAKE_EVENTS.get(session_id, ()))
    # Local entries also appear on disk; deduplicate before finding the last
    # attempt so equal-millisecond transitions retain their append order.
    unique = {}
    for row in events:
        unique.setdefault(json.dumps(row, sort_keys=True), row)
    events = list(unique.values())
    events.sort(key=lambda row: row.get("epoch", 0))
    for i in range(len(events) - 1, -1, -1):
        if events[i].get("event") == "codex_wake_attempt":
            return events[i:]
    return events


def _codex_wake_rollout_snapshot(session_id):
    """Latest model/effort + token/context numbers for a Codex session, read
    from the TAIL of its rollout jsonl. Cached by (path, mtime, size). Missing
    or unreadable rollout -> an all-None snapshot. Never raises."""
    empty = {
        "model": None, "effort": None,
        "context_used": None, "context_window": None, "context_pct": None,
        "input_tokens": None, "output_tokens": None,
        "task_complete_epoch": 0.0, "task_complete_turn_id": None,
        "no_agent_output": None,
    }
    try:
        path = _core._resolve_codex_rollout_path(session_id)
    except Exception:
        path = None
    if not path:
        return dict(empty)
    try:
        st = path.stat()
    except OSError:
        return dict(empty)
    key = (str(path), st.st_mtime_ns, st.st_size)
    with _CODEX_WAKE_TAIL_LOCK:
        hit = _CODEX_WAKE_TAIL_CACHE.get(str(path))
        if hit and hit[0] == key:
            _CODEX_WAKE_TAIL_CACHE.move_to_end(str(path))
            return dict(hit[1])
    snap = dict(empty)
    try:
        with open(path, "rb") as f:
            if st.st_size > _CODEX_WAKE_TAIL_BYTES:
                f.seek(-_CODEX_WAKE_TAIL_BYTES, os.SEEK_END)
                f.readline()  # drop the partial first line after the seek
            chunk = f.read()
        for raw in chunk.split(b"\n"):
            if not raw.strip():
                continue
            try:
                ev = json.loads(raw.decode("utf-8", "replace"))
            except (json.JSONDecodeError, ValueError):
                continue
            if not isinstance(ev, dict):
                continue
            payload = ev.get("payload") if isinstance(ev.get("payload"), dict) else {}
            ev_type = ev.get("type")
            ptype = payload.get("type")
            if ev_type == "turn_context":
                model = payload.get("model")
                if model:
                    snap["model"] = model
                settings = ((payload.get("collaboration_mode") or {}).get("settings") or {})
                eff = (
                    payload.get("effort")
                    or payload.get("reasoning_effort")
                    or (settings.get("reasoning_effort") if isinstance(settings, dict) else None)
                )
                if eff:
                    snap["effort"] = eff
                continue
            if ptype == "token_count":
                info = payload.get("info") if isinstance(payload.get("info"), dict) else {}
                window = _core._codex_int(info.get("model_context_window"))
                last = info.get("last_token_usage") if isinstance(info.get("last_token_usage"), dict) else {}
                inp = _core._codex_int(last.get("input_tokens"))
                out = _core._codex_int(last.get("output_tokens"))
                # Live context occupancy is the size of the LAST prompt sent
                # (last_token_usage.input_tokens), NOT the cumulative
                # total_token_usage.total_tokens (which sums every turn and
                # overflows the window). As the conversation fills, input_tokens
                # climbs toward model_context_window; at the cap it reads 100%.
                if window:
                    snap["context_window"] = window
                if inp:
                    snap["context_used"] = inp
                snap["input_tokens"] = inp
                snap["output_tokens"] = out
                continue
            if ptype == "task_complete":
                snap["task_complete_epoch"] = _core._codex_event_epoch(ev) or snap["task_complete_epoch"]
                snap["task_complete_turn_id"] = payload.get("turn_id")
                text = (payload.get("last_agent_message") or payload.get("message") or "").strip()
                snap["no_agent_output"] = not bool(text)
                continue
    except OSError:
        return dict(empty)
    cu, cw = snap.get("context_used"), snap.get("context_window")
    if cu is not None and cw:
        snap["context_pct"] = round(100.0 * cu / cw, 1)
    with _CODEX_WAKE_TAIL_LOCK:
        _CODEX_WAKE_TAIL_CACHE[str(path)] = (key, dict(snap))
        _CODEX_WAKE_TAIL_CACHE.move_to_end(str(path))
        while len(_CODEX_WAKE_TAIL_CACHE) > _CODEX_WAKE_TAIL_MAX:
            _CODEX_WAKE_TAIL_CACHE.popitem(last=False)
    return snap


def _codex_wake_stall_threshold_s():
    """Seconds of pre-`running` silence after which a wake is called stalled."""
    try:
        value = float(os.environ.get("CCC_CODEX_WAKE_STALL_SEC", "60"))
    except (TypeError, ValueError):
        value = 60.0
    return max(5.0, value)


def _codex_wake_stall_detail(quiet_s, app_transport):
    """Name the actual blocker so the pane reports a cause, not a spinner."""
    try:
        conflict = _core._codex_shared_state_conflict()
    except Exception:
        conflict = None
    if conflict:
        return conflict["message"]
    if not app_transport:
        return (
            f"No progress for {quiet_s}s - the Codex app-server never came up, "
            f"so the resume never started. Restart the bridge to retry."
        )
    return f"No progress for {quiet_s}s - the resume stalled before the turn started."


def build_codex_wake_status(session_id):
    """Assemble the live wake/turn breakdown for one Codex session. Reads the
    bounded worker-ledger tails plus a single rollout tail — no full log or
    all-sessions scan, no subprocess. Never raises (returns a safe shell)."""
    try:
        events = _codex_wake_events(session_id)
    except Exception:
        events = []
    now = time.time()

    def _last(evname, **match):
        for e in reversed(events):
            if e.get("event") != evname:
                continue
            if all(e.get(k) == v for k, v in match.items()):
                return e
        return None

    attempt = _last("codex_wake_attempt")
    connect = _last("codex_wake_stage", stage="connect")
    # "turn-start-fast" is the resume-skipped fast path — the daemon's thread
    # view was already current, so no thread/resume row belongs in the
    # timeline. A fast miss still falls through to the full resume path and
    # emits the usual "connect" stage.
    fast_turnstart = _last("codex_wake_stage", stage="turn-start-fast")
    turnstart = _last("codex_wake_stage", stage="turn-start") or fast_turnstart
    ok = _last("codex_wake_ok")
    warn = _last("codex_wake_warn")
    exec_ev = _last("codex_wake_exec")
    fail = _last("codex_wake_fail")
    queued = _last("codex_wake_queued")

    attempt_epoch = float((attempt or {}).get("epoch") or 0.0)

    snap = _codex_wake_rollout_snapshot(session_id)
    app_state = _core._codex_thread_state_resolved(session_id)
    app_transport = _core._codex_app_server_transport_kind()
    ctx_used = snap.get("context_used")
    ctx_win = snap.get("context_window")
    ctx_pct = snap.get("context_pct")

    running_reached = bool(ok or exec_ev)
    tc_epoch = float(snap.get("task_complete_epoch") or 0.0)
    wake_turn_id = (ok or {}).get("turn_id")
    completed_turn_id = snap.get("task_complete_turn_id")
    same_turn = not (wake_turn_id and completed_turn_id) or wake_turn_id == completed_turn_id
    # A native action such as context compaction writes its own task_complete
    # to the same rollout. It cannot determine the outcome of a prompt wake.
    turn_ended = bool(running_reached and same_turn and tc_epoch and tc_epoch >= (attempt_epoch - 1.0))

    # A hard failure that will not yield a turn: an exec-stage failure from
    # a historical one-shot exec attempt, or a queue fallback (message parked
    # for later). The current code only ever produces fallback "queue".
    hard_error = None
    if fail and float(fail.get("epoch") or 0.0) >= attempt_epoch:
        if fail.get("stage") == "exec" or fail.get("fallback") == "queue":
            hard_error = fail.get("error")
    if not hard_error and queued and float(queued.get("epoch") or 0.0) >= attempt_epoch and not turn_ended:
        hard_error = queued.get("reason") or queued.get("error")

    outcome = None
    outcome_detail = None
    if turn_ended:
        inp = snap.get("input_tokens") or 0
        out = snap.get("output_tokens") or 0
        empty = bool(snap.get("no_agent_output")) or (inp + out == 0)
        if not empty:
            outcome = "reply"
        elif ctx_pct is not None and ctx_pct >= 99:
            outcome = "empty_context_full"
            if ctx_used is not None and ctx_win:
                outcome_detail = f"context {ctx_used}/{ctx_win} ({ctx_pct}%), compact to continue"
            else:
                outcome_detail = "context full, compact to continue"
        else:
            outcome = "empty_other"
            outcome_detail = "turn ended with no output"
    elif hard_error:
        outcome = "error"
        outcome_detail = hard_error
    elif warn and float(warn.get("epoch") or 0.0) >= attempt_epoch:
        outcome = "warning"
        outcome_detail = warn.get("warning")

    # A wake that never reaches `running` produces no further events, so the
    # pane used to spin on "Thinking..." indefinitely -- observed 2026-09-06,
    # ten minutes on a resume whose app-server never came up. Once the turn IS
    # running, silence is just the model working (the stuck heuristic owns
    # that), so only pre-running silence counts as a stall.
    stalled_for = None
    if outcome is None and attempt and not running_reached:
        last_epoch = max(
            (float(e.get("epoch") or 0.0) for e in events),
            default=attempt_epoch,
        ) or attempt_epoch
        if last_epoch:
            quiet_s = now - last_epoch
            if quiet_s > _codex_wake_stall_threshold_s():
                stalled_for = round(quiet_s)
                outcome = "error"
                outcome_detail = _codex_wake_stall_detail(stalled_for, app_transport)

    # A shared app-server delay supersedes an earlier per-thread warning
    # while delivery is waiting. Preserve completed and already running turns.
    from ccc_server import codex_thread_wedge
    daemon_wedge = codex_thread_wedge.read_published(session_id)
    if daemon_wedge and (
        (daemon_wedge["scope"] == "server" and not running_reached)
        or (daemon_wedge["scope"] == "thread" and outcome is None)
    ):
        outcome = "error"
        outcome_detail = codex_thread_wedge.message(daemon_wedge) + "; " + (
            daemon_wedge.get("waiting") or "app-server recovery pending"
        )

    active = bool(attempt) and outcome is None

    # Stage timeline. Emit a stage only once it has STARTED; the current stage
    # is the emitted one with done=false (frontend renders a spinner there).
    resume_returned = bool(turnstart or ok or exec_ev or queued or hard_error)
    threadresume_done = bool(turnstart or ok or exec_ev or hard_error)
    turnstart_started = bool(turnstart or ok or exec_ev)
    turnstart_done = bool(ok or exec_ev)
    running_done = outcome is not None

    stages = []
    if attempt or connect or fast_turnstart:
        stages.append({
            "name": "connect",
            "ts": float((connect or attempt or {}).get("epoch") or 0.0) or None,
            "done": bool(resume_returned),
        })
        if not (fast_turnstart and connect is None):
            stages.append({
                "name": "thread-resume",
                "ts": float((turnstart or connect or attempt or {}).get("epoch") or 0.0) or None,
                "done": bool(threadresume_done),
            })
    if turnstart_started:
        stages.append({
            "name": "turn-start",
            "ts": float((turnstart or ok or exec_ev or {}).get("epoch") or 0.0) or None,
            "done": bool(turnstart_done),
        })
    if running_reached:
        stages.append({
            "name": "running",
            "ts": float((ok or exec_ev or {}).get("epoch") or 0.0) or None,
            "done": bool(running_done),
        })

    # turn_context may sit beyond the tail window on a long session; fall back
    # to the model/effort recorded on the wake attempt row so the readout is
    # never blank during an active wake.
    model = snap.get("model") or (attempt or {}).get("model")
    effort = snap.get("effort") or (attempt or {}).get("effort")

    return {
        "sid": session_id,
        "turn_id": wake_turn_id,
        "active": active,
        "stages": stages,
        "model": model,
        "rollout_model": snap.get("model"),
        "rollout_effort": snap.get("effort"),
        "effort": effort,
        "context_used": ctx_used,
        "context_window": ctx_win,
        "context_pct": ctx_pct,
        "input_tokens": snap.get("input_tokens"),
        "output_tokens": snap.get("output_tokens"),
        "app_server_state": app_state,
        "app_server_transport": app_transport,
        "managed_app_server": app_transport == "managed",
        "warning": warn.get("warning") if warn and float(warn.get("epoch") or 0.0) >= attempt_epoch else None,
        "elapsed_s": round(now - attempt_epoch, 1) if attempt_epoch else None,
        "outcome": outcome,
        "outcome_detail": outcome_detail,
        "stalled_s": stalled_for,
        "daemon_wedge": daemon_wedge,
    }


def _resume_session_codex_native_delivery(
    session_id, text, *, steer=False, idempotency_key=None,
):
    return _core.resume_session_codex(
        session_id,
        text,
        steer=steer,
        idempotency_key=idempotency_key,
        _native_delivery=True,
        # Normal native delivery owns a FIFO claim. Preserve that origin so
        # it neither queues behind its own tail nor appends a copy on busy.
        _from_queue=not steer,
    )


def _codex_queued_steer_transaction(
    session_id, text, *, preserve_queued_steer, idempotency_key,
    replace_queued_id=None,
):
    with _core._codex_queue_pump_lock(session_id):
        if not _core._retry_pending_input_recovery(session_id):
            return {
                "ok": False,
                "code": "pending_input_recovery_pending",
                "error": "queued input recovery must complete before delivery",
                **_core._pending_input_recovery_status(session_id),
            }
        claim = _core._claim_matching_pending_input(
            session_id, text, pending_id=replace_queued_id,
        )
        if isinstance(claim, dict) and claim.get("code"):
            result = dict(claim)
            result.setdefault("via", "codex-steer")
            result.setdefault("queued_consumed", 0)
            return result
        if preserve_queued_steer and claim is None:
            return {
                "ok": False,
                "via": "codex-steer",
                "code": "queued_message_missing",
                "queued_consumed": 0,
                "error": "queued message no longer exists",
            }

        ack_suppression = None
        if claim is not None:
            ack_suppression = _core._begin_codex_queued_steer_ack_suppression(
                session_id, text,
            )
            if isinstance(ack_suppression, dict):
                recovery = _codex_restore_or_journal_claim(claim)
                if recovery != "restored":
                    return {
                        "ok": False,
                        "via": "codex-steer",
                        "code": "queued_rollback_persistence_failed",
                        "queued_consumed": 0,
                        "error": "could not persist queued message rollback",
                        "recovery_journaled": recovery == "journaled",
                        "recovery_outcome": recovery,
                        "recovery_volatile": recovery == "failed",
                        "restart_safe": recovery != "failed",
                    }
                result = dict(ack_suppression)
                result.setdefault("via", "codex-steer")
                result.setdefault("queued_consumed", 0)
                return result

        try:
            delivery_kwargs = {"steer": True}
            if idempotency_key:
                delivery_kwargs["idempotency_key"] = idempotency_key
            result = _core._resume_session_codex_native_delivery(
                session_id, text, **delivery_kwargs,
            )
        except Exception:
            if claim is None:
                raise
            acknowledged = _core._finish_codex_queued_steer_ack_suppression(
                ack_suppression, delivered=False,
            )
            if acknowledged:
                if not _core._commit_pending_input_claim(claim):
                    return {
                        "ok": False,
                        "via": "codex-steer",
                        "code": "queued_handoff_commit_failed",
                        "queued_consumed": 1,
                        "delivered": True,
                        "error": "acknowledged queued message could not be committed",
                    }
                return {
                    "ok": True,
                    "via": "codex-steer",
                    "queued_consumed": 1,
                    "delivery_acknowledged": True,
                }
            recovery = _codex_restore_or_journal_claim(claim)
            if recovery != "restored":
                return {
                    "ok": False,
                    "via": "codex-steer",
                    "code": "queued_rollback_persistence_failed",
                    "queued_consumed": 0,
                    "error": "could not persist queued message rollback",
                    "recovery_journaled": recovery == "journaled",
                    "recovery_outcome": recovery,
                    "recovery_volatile": recovery == "failed",
                    "restart_safe": recovery != "failed",
                }
            raise

        result = dict(result or {})
        delivered = result.get("ok") and result.get("via") == "codex-steer"
        if claim is None:
            return result
        acknowledged = _core._finish_codex_queued_steer_ack_suppression(
            ack_suppression, delivered=bool(delivered),
        )
        if delivered or acknowledged:
            if not _core._commit_pending_input_claim(claim):
                return {
                    "ok": False,
                    "via": "codex-steer",
                    "code": "queued_handoff_commit_failed",
                    "queued_consumed": 1,
                    "delivered": True,
                    "error": "delivered queued message could not be committed",
                }
            if acknowledged and not delivered:
                result.pop("code", None)
                result.pop("error", None)
                result.update({
                    "ok": True,
                    "via": "codex-steer",
                    "delivery_acknowledged": True,
                })
            result["queued_consumed"] = 1
            return result
        recovery = _codex_restore_or_journal_claim(claim)
        if recovery != "restored":
            return {
                "ok": False,
                "via": "codex-steer",
                "code": "queued_rollback_persistence_failed",
                "queued_consumed": 0,
                "error": "could not persist queued message rollback",
                "recovery_journaled": recovery == "journaled",
                "recovery_outcome": recovery,
                "recovery_volatile": recovery == "failed",
                "restart_safe": recovery != "failed",
            }
        if preserve_queued_steer:
            result["queued"] = True
            result["queued_preserved"] = True
        return result


_CODEX_QUEUED_STEER_TRANSACTION_PROTOCOL = 1
_CODEX_QUEUED_DELIVERY_TRANSACTION_PROTOCOL = 1


def _codex_restore_or_journal_claim(claim):
    if _core._restore_pending_input_claim(claim):
        return "restored"
    outcome = _core._write_pending_input_claim_journal(claim)
    if outcome == "journaled":
        return "journaled"
    _core._keep_pending_input_claim_in_memory(claim)
    return "failed"


def _codex_wedge_gate(session_id):
    """Leave queued input in place while its app-server is unresponsive."""
    from ccc_server import codex, codex_thread_wedge

    decision = codex._codex_app_server_recover_wedge(session_id)
    if decision is None:
        return None
    decision.update(
        wedged=True, action="wait", reason=decision["waiting"],
        since=decision.get("since", decision.get("first_at")),
    )
    return {
        "ok": False,
        "delivered": False,
        "code": "codex_app_server_slow" if decision["scope"] == "server" else "codex_thread_wedged",
        "error": codex_thread_wedge.message(decision) + ": " + decision["waiting"],
        "wedge": decision,
    }


def _codex_queued_item_already_landed(session_id, item):
    """True when an earlier timed-out turn/start of this queued message is
    already in the rollout (so re-sending would duplicate it), else None."""
    try:
        from ccc_server import codex_turn_reconcile
        if not codex_turn_reconcile.already_delivered(session_id, str(item)):
            return None
    except Exception:
        return None
    _core._log_activity(
        "inject", "Q_RECONCILED",
        f"session={session_id} reason=timed-out-turn-start-landed "
        f"text={str(item)[:80]!r}",
    )
    return True


def _codex_queued_delivery_transaction(session_id, *, idempotency_key=None):
    # The ordinary queue lock guards each persisted mutation. Hold a separate
    # delivery lock through the RPC so a second pump cannot start the next
    # prompt while the first is between claim and acknowledgment.
    delivery_lock = _core._codex_queue_pump_lock("delivery:" + session_id)
    if not delivery_lock.acquire(blocking=False):
        return {"ok": True, "waiting": "already-pumping"}
    try:
        return _deliver_next_codex_queued_input(session_id, idempotency_key=idempotency_key)
    finally:
        delivery_lock.release()


def _deliver_next_codex_queued_input(session_id, *, idempotency_key=None):
    refusal = _codex_wedge_gate(session_id)
    if refusal is not None:
        return refusal
    with _core._codex_queue_pump_lock(session_id):
        if not _core._retry_pending_input_recovery(session_id):
            return {
                "ok": False,
                "code": "pending_input_recovery_pending",
                "error": "queued input recovery must complete before delivery",
                **_core._pending_input_recovery_status(session_id),
            }
        claim_result = _core._apply_pending_input_operations(session_id, [{
            "field": "resume", "action": "pop_head_claim",
        }])
    if not claim_result.get("ok"):
        return {
            "ok": False,
            "delivered": False,
            "code": claim_result.get("code") or "pending_input_persist_failed",
        }
    claim_value = ((claim_result.get("value") or [None])[0]) or {}
    item = claim_value.get("item")
    if item is None:
        return {"ok": True, "empty": True}
    claim = {
        "session_id": session_id,
        "queue_name": "resume",
        "index": 0,
        "item": item,
        "claim_sequence": int(claim_value.get("claim_sequence") or 0),
    }
    if _codex_queued_item_already_landed(session_id, item):
        if not _core._commit_pending_input_claim(claim):
            return {"ok": False, "code": "queued_handoff_commit_failed"}
        return {"ok": True, "delivered": True, "queued_consumed": 1,
                "via": "codex-reconciled-timeout"}
    ack = _core._begin_codex_queued_steer_ack_suppression(
        session_id, str(item), allow_unbound_ack=True,
    )
    if isinstance(ack, dict):
        recovery = _codex_restore_or_journal_claim(claim)
        if recovery != "restored":
            return {
                "ok": False,
                "code": (
                    "pending_input_rollback_journaled"
                    if recovery == "journaled" else "pending_input_recovery_failed"
                ),
                "recovery_journaled": recovery == "journaled",
                "recovery_volatile": recovery == "failed",
                "restart_safe": recovery != "failed",
            }
        return ack

    try:
        def deliver():
            kwargs = {"steer": False}
            if idempotency_key:
                kwargs["idempotency_key"] = idempotency_key
            previous_token = getattr(
                _core._CODEX_QUEUED_DELIVERY_CONTEXT, "token_id", None,
            )
            _core._CODEX_QUEUED_DELIVERY_CONTEXT.token_id = ack[1]
            try:
                return _core._resume_session_codex_native_delivery(
                    session_id, str(item), **kwargs,
                )
            finally:
                _core._CODEX_QUEUED_DELIVERY_CONTEXT.token_id = previous_token

        result = _core._deliver_with_auto_resume_barrier(
            session_id, item, deliver,
        )
    except Exception as exc:
        acknowledged = _core._finish_codex_queued_steer_ack_suppression(
            ack, delivered=False,
        )
        if acknowledged:
            _core._commit_pending_input_claim(claim)
            return {
                "ok": True, "delivered": True,
                "delivery_acknowledged": True,
            }
        recovery = _codex_restore_or_journal_claim(claim)
        if recovery != "restored":
            return {
                "ok": False,
                "code": (
                    "pending_input_rollback_journaled"
                    if recovery == "journaled" else "pending_input_recovery_failed"
                ),
                "recovery_journaled": recovery == "journaled",
                "recovery_volatile": recovery == "failed",
                "restart_safe": recovery != "failed",
            }
        return {"ok": False, "code": "codex_queue_delivery_exception", "error": str(exc)}

    result = dict(result or {})
    returned_turn_id = result.get("turn_id") or result.get("turnId")
    if returned_turn_id:
        _core._bind_codex_queued_delivery_ack_suppression(
            session_id, returned_turn_id, token_id=ack[1],
        )
    delivered = bool(result.get("ok") and not result.get("queued") and not result.get("disabled"))
    acknowledged = _core._finish_codex_queued_steer_ack_suppression(
        ack, delivered=delivered,
    )
    if delivered or acknowledged:
        if not _core._commit_pending_input_claim(claim):
            return {"ok": False, "code": "queued_handoff_commit_failed"}
        result.update({"ok": True, "delivered": True, "queued_consumed": 1})
        if acknowledged and not delivered:
            result["delivery_acknowledged"] = True
        return result
    recovery = _codex_restore_or_journal_claim(claim)
    if recovery != "restored":
        return {
            "ok": False,
            "code": (
                "pending_input_rollback_journaled"
                if recovery == "journaled" else "pending_input_recovery_failed"
            ),
            "recovery_journaled": recovery == "journaled",
            "recovery_volatile": recovery == "failed",
            "restart_safe": recovery != "failed",
        }
    return {"ok": False, "delivered": False, "result": result}


_CODEX_EPHEMERAL_LOCKS = tuple(threading.RLock() for _ in range(64))


def _codex_continue_ephemeral(
    session_id, text, *, cwd, capture_row, idempotency_key=None,
):
    from ccc_server import continuation as _continuation
    # Serialize the creation of a successor, including publication of the
    # forward. A second send may already have resolved the old ID before the
    # first request finished spawning, so recheck under the same lock.
    with _CODEX_EPHEMERAL_LOCKS[hash(session_id) % len(_CODEX_EPHEMERAL_LOCKS)]:
        successor = _continuation.manual_forward_target(session_id)
        if successor != session_id:
            result = _core._inject_duplicate_check(
                successor, text, idempotency_key=idempotency_key,
            )
            if result is None:
                result = _core.resume_session_codex(
                    successor, text, idempotency_key=idempotency_key,
                )
            if result.get("ok"):
                result = dict(result, via="codex-continuation",
                              continue_from=session_id, new_session_id=successor)
            return result
        return _codex_spawn_ephemeral_continuation(
            session_id, text, cwd=cwd, capture_row=capture_row,
            idempotency_key=idempotency_key,
        )


def _codex_spawn_ephemeral_continuation(
    session_id, text, *, cwd, capture_row, idempotency_key=None,
):
    """An --ephemeral `codex exec` run has no native thread to resume; start a
    fresh Codex session in the same folder that continues it from a brief."""
    from ccc_server import continuation as _continuation
    ctx = {
        "engine": "codex",
        "session_id": session_id,
        "latest": session_id,
        "title": capture_row.get("title") or "",
        "transcript_path": capture_row.get("_ccc_capture") or "",
        "capture_path": capture_row.get("_ccc_capture") or "",
        "context_tokens": 0,
    }
    prompt = _continuation.build_continuation_prompt(text, ctx)
    override = _core._get_session_override(session_id)
    override_model = (override or {}).get("model") if override else None
    effort = (override or {}).get("reasoning_effort") or ""
    model = (
        override_model
        or os.environ.get("CCC_CODEX_MODEL")
        or capture_row.get("model")
        or _core._spawn_fallback_model_for_engine("codex")
    )
    if _core._model_policy_blocks(model):
        model = _core._spawn_fallback_model_for_engine("codex")
    name = ("Continue " + (ctx["title"] or session_id))[:60]
    _core._resume_ledger_append(
        "codex_ephemeral_continuation", sid=session_id, cwd=cwd, model=model,
    )
    spawn = _core.spawn_session_codex(
        prompt, name=name, cwd=cwd, repo_path=cwd, model=model,
        reasoning_effort=effort or "", parent_session_id=session_id,
    )
    if not spawn or not spawn.get("ok"):
        return {
            "ok": False,
            "via": "codex-continuation",
            "code": (spawn or {}).get("code") or "codex_continuation_failed",
            "error": (spawn or {}).get("error")
                or "could not start a continuation session",
        }
    new_sid = spawn.get("session_id")
    if new_sid:
        # The first message was delivered as part of the new session's
        # initial prompt. Retries resolve to this successor before inject
        # dedupe, so record delivery under its ID before publishing it.
        _core._inject_dedupe_record(new_sid, text, idempotency_key=idempotency_key)
        try:
            _continuation.record_manual_forward(session_id, new_sid)
        except Exception:
            pass
        try:
            _continuation.rebind_chain_to(session_id, new_sid)
        except Exception:
            pass
    return {
        "ok": True,
        "via": "codex-continuation",
        "continue_from": session_id,
        "new_session_id": new_sid,
        "pid": spawn.get("pid"),
        "spawn_id": spawn.get("spawn_id"),
        "log": spawn.get("log"),
        "name": name,
        "cwd": cwd,
        "model": model,
        "ephemeral": True,
        "message": (
            "That Codex run was ephemeral (no native thread), so CCC started "
            "a new Codex session that continues it."
        ),
    }


_CODEX_SUBAGENT_RELAY_DEPTH = threading.local()
_CODEX_SUBAGENT_RELAY_MAX_DEPTH = 4


def _codex_subagent_relay_text(session_id, text, meta):
    agent = meta.get("agent_path") or "the sub-agent"
    who = f"{agent} ({meta['nickname']})" if meta.get("nickname") else agent
    return (
        f"[CCC relay] The user sent the message below to your sub-agent {who}, "
        f"thread {session_id}. Codex does not accept direct input to multi-agent "
        f"sub-agents, so forward it verbatim to {agent} with followup_task and "
        f"relay its answer. Answer it yourself only if that agent no longer exists.\n\n"
        f"{text}"
    )


def _codex_relay_subagent_input(session_id, text, *, steer, result):
    """Deliver input Codex refused for a multi-agent v2 sub-agent via its parent.

    Codex rejects direct app-server input to v2 sub-agents; the only path in is
    the parent's followup_task. Without this the message bounced back to the
    durable queue on every pump and every Steer click, forever. Steers the
    parent's running turn when it has one, else starts a turn on it. Returns
    None when the refusal is something else or no parent is known.

    The relay never writes the parent's durable queue: a busy parent comes back
    as queued/failed and the child's own claim is restored and retried, so a
    retry cannot duplicate the message.
    """
    if not _core._codex_error_is_subagent_input_forbidden(result):
        return None
    depth = getattr(_CODEX_SUBAGENT_RELAY_DEPTH, "value", 0)
    if depth >= _CODEX_SUBAGENT_RELAY_MAX_DEPTH:
        return None
    meta = _core._codex_subagent_meta(session_id)
    parent = meta.get("parent") or _core._codex_thread_parent_id(session_id)
    if not parent:
        return None
    framed = _codex_subagent_relay_text(session_id, text, meta)
    _core._resume_ledger_append(
        "codex_subagent_relay", sid=session_id, parent=parent,
        agent_path=meta.get("agent_path") or "", steer=bool(steer),
    )
    _CODEX_SUBAGENT_RELAY_DEPTH.value = depth + 1
    try:
        relayed = _core.resume_session_codex(
            parent, framed, steer=True, _native_delivery=True,
        )
        if not relayed.get("ok"):
            relayed = _core.resume_session_codex(
                parent, framed, steer=False, _native_delivery=True, _from_queue=True,
            )
    finally:
        _CODEX_SUBAGENT_RELAY_DEPTH.value = depth
    relayed = dict(relayed or {})
    relayed["relayed_via_parent"] = parent
    relayed["relay_agent_path"] = meta.get("agent_path") or ""
    relayed["relay_from_session_id"] = session_id
    if relayed.get("ok") and not relayed.get("queued"):
        relayed["relay_via"] = relayed.get("via")
        if steer:
            # The queued-steer transaction commits only a "codex-steer" result;
            # the message was delivered now, so the queued copy must go.
            relayed["via"] = "codex-steer"
    return relayed


def resume_session_codex(
    session_id, text, *, steer=False, _from_queue=False, idempotency_key=None,
    preserve_queued_steer=False, _native_delivery=False,
    queued_steer_transaction_protocol=None,
    queued_delivery_transaction_protocol=0,
    replace_queued_id=None,
    _steer_fallback=False, composer_attr=None, queue_for_compaction=False,
):
    """Resume a dormant Codex thread with a new prompt through the app-server.

    There is no `codex exec resume` fallback: when the app-server transport
    cannot deliver, the message is parked in the durable queue and retried.
    """
    transaction_protocol = (
        _CODEX_QUEUED_STEER_TRANSACTION_PROTOCOL
        if queued_steer_transaction_protocol is None
        else int(queued_steer_transaction_protocol or 0)
    )
    if not _native_delivery:
        compatibility = _core._pending_writer_compatibility_status()
        if not compatibility.get("ok"):
            return {
                "ok": False,
                "code": "pending_writer_upgrade_required",
                "restart_required": True,
                "incompatible_writers": compatibility.get(
                    "incompatible_writers"
                ) or [],
                "error": (
                    "Restart the CCC dashboard and worker before changing "
                    "pending input"
                ),
            }
        if queue_for_compaction:
            # Use the same queue the worker drains. By the time ordinary
            # routing reaches the app-server, the compact turn may have
            # finished and the engine may accept the send as a new turn.
            return _core._queue_codex_resume(
                session_id, _core._strip_ccc_session_state_instruction(text),
                reason="Waiting for Codex compaction to finish",
                composer_attr=composer_attr,
            )
        routed = _core._control_plane_engine_call(
            "codex", "resume", {
                "session_id": session_id,
                "text": text,
                "steer": bool(steer),
                "from_queue": bool(_from_queue),
                "preserve_queued_steer": bool(preserve_queued_steer),
                "queued_steer_transaction_protocol": transaction_protocol,
                "queued_delivery_transaction_protocol": int(
                    queued_delivery_transaction_protocol or 0
                ),
                **({"replace_queued_id": str(replace_queued_id)}
                   if replace_queued_id else {}),
                **({"steer_fallback": True} if _steer_fallback else {}),
                **({"composer_attr": composer_attr} if composer_attr else {}),
            },
            idempotency_key=idempotency_key,
        )
        if routed is not None:
            return routed
    text = _core._strip_ccc_session_state_instruction(text)
    if text and not _from_queue:
        # A WatchTower app-server worker is mid-task by construction: steer it
        # now rather than parking behind the writer gates below.
        hosted = _core._codex_wt_app_worker_delivery(session_id, text)
        if hosted is not None:
            return hosted
    if (
        _from_queue
        and not _native_delivery
        and int(queued_delivery_transaction_protocol or 0)
        >= _CODEX_QUEUED_DELIVERY_TRANSACTION_PROTOCOL
    ):
        return _codex_queued_delivery_transaction(
            session_id, idempotency_key=idempotency_key,
        )
    if not text:
        return {"ok": False, "error": "missing text"}
    queue_options = {"composer_attr": composer_attr} if composer_attr else {}
    if steer:
        refusal = _core._codex_headless_exec_refusal(session_id, "steered")
        if refusal is not None:
            return refusal
    if steer and not _native_delivery:
        if transaction_protocol >= _CODEX_QUEUED_STEER_TRANSACTION_PROTOCOL:
            return _codex_queued_steer_transaction(
                session_id,
                text,
                preserve_queued_steer=bool(preserve_queued_steer),
                idempotency_key=idempotency_key,
                replace_queued_id=replace_queued_id,
            )
        delivery_kwargs = {"steer": True}
        if idempotency_key:
            delivery_kwargs["idempotency_key"] = idempotency_key
        return _core._resume_session_codex_native_delivery(
            session_id, text, **delivery_kwargs,
        )
    if not steer and not _from_queue:
        queued_behind_earlier = _core._queue_codex_resume(
            session_id,
            text,
            reason="Waiting behind an earlier queued Codex message",
            only_if_pending=True,
            **queue_options,
        )
        if queued_behind_earlier is not None:
            return queued_behind_earlier
    image_paths = _core._extract_pasted_image_paths(text)
    resolved = _core._resolve_codex_bin()
    if not resolved["available"]:
        return {"ok": False, "error": resolved["reason"], "code": resolved.get("code")}
    active_resume_entry = None
    for s in list(_core._spawned_sessions):
        if s.get("engine") == "codex" and s.get("resumed_sid") == session_id:
            try:
                if _core._poll_spawn_entry(s) is None:
                    if _core._codex_exec_resume_entry_is_stale(s):
                        _core._retire_unresponsive_spawn_entry(
                            s, terminate=True, reason="exec_resume_wedged",
                            caller="resume_session_codex",
                        )
                        continue
                    active_resume_entry = s
                    break
            except Exception:
                pass
    row = _core._codex_thread_row(session_id) or {}
    spawned_ctx = _core._spawn_registry_entry_for_session(session_id, "codex") or {}
    try:
        capture_row = _core._codex_capture_thread_row(session_id) or {}
    except Exception:
        capture_row = {}
    cwd = (
        row.get("cwd")
        or capture_row.get("cwd")
        or spawned_ctx.get("cwd")
        or (active_resume_entry or {}).get("cwd")
        or _core.find_session_cwd(session_id)
    )
    cwd_error = None
    if not cwd or not Path(cwd).is_dir():
        try:
            cwd = _core.repo_from_session(session_id)["cwd"]
        except _core.RepoContextError as e:
            cwd_error = e
            cwd = None
    # A `codex exec --ephemeral` run left no native rollout and no state-DB
    # row — nothing exists that `codex exec resume` or the app-server could
    # resume, so a normal send continues it in a fresh session instead.
    try:
        native_rollout = _core._resolve_codex_rollout_path(session_id)
    except Exception:
        native_rollout = None
    ephemeral = bool(capture_row.get("_ccc_capture")) and not row and not native_rollout
    if ephemeral and not steer and not _from_queue:
        if not cwd:
            return {
                "ok": False,
                "code": "codex_ephemeral_no_cwd",
                "via": "codex-continuation",
                "error": (
                    "This Codex run was ephemeral (no native thread) and its "
                    "working folder is unknown, so it can't be continued."
                ),
            }
        return _codex_continue_ephemeral(
            session_id, text, cwd=cwd, capture_row=capture_row,
            idempotency_key=idempotency_key,
        )
    # Per-session override (set via the click-to-switch picker) wins over
    # the env-var default and the previous run's recorded model.
    override = _core._get_session_override(session_id)
    override_model = (override or {}).get("model") if override else None
    reasoning_effort = (override or {}).get("reasoning_effort") or ""
    model = override_model or os.environ.get("CCC_CODEX_MODEL") or row.get("model") or _core._spawn_fallback_model_for_engine("codex")
    if override_model:
        # A session that began on a policy-blocked model only got here after
        # the user confirmed that one explicit choice. Keep that confirmation
        # with the override, rather than rejecting the same model on every
        # later wake.
        model, model_error = _core._validate_codex_model(
            model,
            require_available=True,
            confirm_blocked=bool((override or {}).get("policy_confirmed")),
        )
        if model_error:
            return {
                "ok": False,
                "error": model_error,
                "code": "codex_model_unavailable",
                "known_codex_models": list(_core._ENGINE_KNOWN_MODELS["codex"]),
            }
    elif _core._model_policy_blocks(model):
        # An inherited model (env default or the previous run's recorded
        # model) that policy now blocks must not resume as-is: substitute
        # the allowed default and leave a ledger trail instead of failing
        # the wake, which would silently strand queue work.
        blocked_model = model
        model = _core._spawn_fallback_model_for_engine("codex")
        _core._resume_ledger_append(
            "codex_model_policy_substituted", sid=session_id,
            blocked=blocked_model, model=model,
        )
    _core._resume_ledger_append(
        "codex_wake_attempt", sid=session_id,
        cwd=cwd, model=model, effort=reasoning_effort, steer=bool(steer),
    )
    if steer and override_model:
        # turn/steer appends input to the existing turn; it cannot change
        # that turn's model. Read the rollout rather than thread defaults,
        # which thread/resume may already have updated for the NEXT turn.
        live_model = row.get("model") or ""
        if native_rollout:
            live_model = (
                _core._extract_codex_tail_meta(native_rollout).get("model")
                or live_model
            )
        if live_model and str(live_model).strip().lower() != str(model).strip().lower():
            return {
                "ok": False,
                "via": "codex-steer",
                "code": "codex_model_switch_pending",
                "current_model": live_model,
                "requested_model": model,
                "error": (
                    f"Send now cannot switch from {live_model} to {model} "
                    "during a running turn. Leave this message queued for "
                    "the next turn, or stop the current turn and send again."
                ),
            }
    from ccc_server.codex_client import resume_desktop_conversation
    desktop_result = resume_desktop_conversation(
        session_id, text, cwd=cwd, model=model, effort=reasoning_effort,
        image_paths=image_paths, steer=steer, action_id=idempotency_key,
    )
    if desktop_result is not None and desktop_result.get("fallback") != "queue":
        return desktop_result
    if steer:
        steered = _core._codex_steer_via_app_server(
            session_id,
            text,
            cwd=cwd,
            model=model,
            image_paths=image_paths,
        )
        relayed = _codex_relay_subagent_input(session_id, text, steer=True, result=steered)
        return relayed if relayed is not None else steered
    app_result = desktop_result if desktop_result is not None else _core._codex_resume_or_steer_via_app_server(
        session_id,
        text,
        cwd=cwd,
        model=model,
        image_paths=image_paths,
        allow_start=active_resume_entry is None,
        reasoning_effort=reasoning_effort,
    )
    relayed = _codex_relay_subagent_input(session_id, text, steer=False, result=app_result)
    if relayed is not None:
        if relayed.get("ok") and not relayed.get("queued"):
            return relayed
        # Parent busy or unreachable: keep the child's own queue/retry path,
        # which re-attempts the relay on the next pump.
        app_result = dict(app_result, error=relayed.get("error") or relayed.get("queued_reason") or app_result.get("error"))
    if app_result.get("ok"):
        # Accepted means the engine already started this turn. Re-queueing
        # the same text (especially a lone "continue") fires a second turn
        # when the first completes — the unattended quota burn. Still queue
        # below when the turn was not accepted.
        return app_result
    if app_result.get("fallback") == "queue":
        if _from_queue:
            reason = app_result.get("error") or "Codex thread is still active"
            return {
                "ok": True,
                "queued": True,
                "via": "codex-resume-queued",
                "queued_reason": reason,
                "error": reason,
            }
        queued = _core._queue_codex_resume(
            session_id,
            text,
            pid=(active_resume_entry or {}).get("pid"),
            reason=app_result.get("error"),
            **queue_options,
        )
        if app_result.get("writer"):
            queued["writer"] = app_result["writer"]
        if app_result.get("desktop_attached"):
            queued["desktop_attached"] = True
        return queued
    if active_resume_entry is not None:
        if _from_queue:
            return {
                "ok": True,
                "queued": True,
                "via": "codex-resume-queued",
                "pid": active_resume_entry.get("pid"),
            }
        return _core._queue_codex_resume(
            session_id, text, pid=active_resume_entry.get("pid"),
            **queue_options,
        )
    if cwd_error is not None:
        return cwd_error.as_payload()
    # No one-shot `codex exec resume` fallback: park the message in the
    # durable queue and let the pump retry the app-server transport. An
    # exec one-shot could only produce output CCC can't steer, orphan the
    # thread's native writer state, or (worse) double-post once the real
    # transport recovers — queueing keeps the message safe and ordered.
    reason = app_result.get("error") or "Codex app-server delivery failed"
    _core._resume_ledger_append(
        "codex_wake_queued", sid=session_id, stage="transport", reason=reason,
    )
    if _from_queue:
        return {
            "ok": True,
            "queued": True,
            "via": "codex-resume-queued",
            "queued_reason": reason,
            "error": reason,
        }
    return _core._queue_codex_resume(
        session_id, text, reason=reason,
        **queue_options,
    )


def _extract_codex_usage(session_id):
    empty = {
        "latest_input_tokens": 0,
        "peak_input_tokens": 0,
        "total_output_tokens": 0,
        "total_input_tokens": 0,
        "total_cache_creation_tokens": 0,
        "total_cache_read_tokens": 0,
        "model": "",
        "reasoning_effort": "",
        "context_limit": 0,
        "cost_usd": 0.0,
        "cost_breakdown_usd": {"input": 0.0, "cache_creation": 0.0,
                               "cache_read": 0.0, "output": 0.0},
    }
    path = _core._resolve_codex_rollout_path(session_id)
    row = _core._codex_thread_row(session_id) or {}
    if not path:
        return empty
    latest = {}
    latest_window = 0
    totals = collections.Counter()
    previous_totals = None
    lifetime_costs = collections.Counter()
    cost_meta = {}
    peak = 0
    context_limit = 0
    model = row.get("model") or ""
    reasoning_effort = row.get("reasoning_effort") or ""
    # Per-turn tail for the status-rail column graph — one entry per
    # billed counter increase (status notifications may repeat), same raw-count
    # shape Claude's turn_series uses.
    turn_series = collections.deque(maxlen=_core.USAGE_TURN_SERIES_MAX)
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                payload = ev.get("payload") if isinstance(ev.get("payload"), dict) else {}
                if ev.get("type") == "turn_context":
                    model = payload.get("model") or model
                    settings = ((payload.get("collaboration_mode") or {}).get("settings") or {})
                    effort = (
                        payload.get("effort")
                        or payload.get("reasoning_effort")
                        or (settings.get("reasoning_effort") if isinstance(settings, dict) else None)
                    )
                    reasoning_effort = effort or reasoning_effort
                if payload.get("type") != "token_count":
                    continue
                info = payload.get("info") if isinstance(payload.get("info"), dict) else {}
                model = (_core._throughput_codex_payload_model(info)
                         or _core._throughput_codex_payload_model(payload) or model)
                delta, previous_totals = _core._codex_usage_delta_from_event(ev, previous_totals)
                if delta:
                    totals.update(delta)
                    delta_totals = {
                        "total_input_tokens": max(delta["input_tokens"] - delta["cached_input_tokens"], 0),
                        "total_cache_read_tokens": delta["cached_input_tokens"],
                        "total_output_tokens": delta["output_tokens"],
                    }
                    cost_meta = _core._session_usage_cost("codex", model, delta_totals)
                    lifetime_costs.update(cost_meta["cost_breakdown_usd"])
                    turn_series.append({
                        "ts": ev.get("timestamp") or "",
                        "model": model,
                        "tokens_in": delta["input_tokens"],
                        "tokens_cached": delta["cached_input_tokens"],
                        "tokens_out": delta["output_tokens"],
                    })
                context_limit = _core._codex_int(info.get("model_context_window")) or context_limit
                usage = info.get("last_token_usage") or info.get("total_token_usage") or {}
                if not isinstance(usage, dict):
                    continue
                # Codex/OpenAI usage reports cached input as a subset of
                # input_tokens. Adding it again turns cumulative session usage
                # into impossible context-window numbers.
                raw_window = _core._codex_int(usage.get("input_tokens"))
                turn_total = _core._codex_int(usage.get("total_tokens"))
                turn_cached = _core._codex_int(usage.get("cached_input_tokens"))
                turn_out = _core._codex_int(usage.get("output_tokens"))
                if not (raw_window or turn_cached or turn_out or turn_total):
                    # A token_count with every field zeroed carries no size at
                    # all. Keep whatever the previous one said.
                    continue
                # Post-compaction marker: Codex writes a token_count whose
                # last_token_usage has every PER-TURN field zeroed and reports
                # the size of the freshly rebuilt context in total_tokens only.
                # Reading input_tokens straight off it made the context pill
                # claim "ctx 0" until the next real turn.
                window = raw_window or turn_total
                latest = usage
                latest_window = window
                peak = max(peak, window)
    except OSError:
        return empty
    if not latest:
        return {**empty, "override": _core._get_session_override(session_id)}
    latest_input = latest_window
    total_input = _core._codex_int(totals.get("input_tokens"))
    cache_read = _core._codex_int(totals.get("cached_input_tokens"))
    total_output = _core._codex_int(totals.get("output_tokens"))
    normalized_totals = {
        "total_input_tokens": max(total_input - cache_read, 0),
        "total_cache_creation_tokens": 0,
        "total_cache_read_tokens": cache_read,
        "total_output_tokens": total_output,
    }
    cost = dict(cost_meta) if cost_meta else _core._session_usage_cost("codex", model, normalized_totals)
    cost["cost_breakdown_usd"] = {key: round(lifetime_costs.get(key, 0), 6)
                                  for key in ("input", "cache_creation", "cache_read", "output")}
    cost["cost_usd"] = round(sum(lifetime_costs.values()), 6)
    return {
        **empty,
        "latest_input_tokens": latest_input,
        "peak_input_tokens": peak,
        **normalized_totals,
        "model": model,
        "reasoning_effort": reasoning_effort,
        "context_limit": context_limit,
        "override": _core._get_session_override(session_id),
        "turn_series": list(turn_series),
        **cost,
    }


def _extract_codex_timeline(session_id):
    path = _core._resolve_codex_rollout_path(session_id)
    if not path:
        return {"events": [], "total_turns": 0}
    from ccc_server.timeline_cache import read_timeline
    return read_timeline(path, _read_codex_timeline, namespace="codex", errors="replace")


def _read_codex_timeline(f):
    events = []
    pending_by_id = {}
    turn = 0
    for line in f:
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        payload = ev.get("payload") if isinstance(ev.get("payload"), dict) else {}
        ts = _core._codex_event_timestamp(ev)
        if ev.get("type") == "event_msg" and payload.get("type") == "agent_message":
            turn += 1
            continue
        if ev.get("type") != "response_item":
            continue
        if payload.get("type") == "function_call":
            name = payload.get("name") or ""
            args = _core._codex_args(payload.get("arguments"))
            cmd = _core._codex_tool_command(name, args)
            if not cmd:
                continue
            kind = None
            subject = ""
            if _core._TIMELINE_PR_CREATE_RE.search(cmd):
                kind = "pr"
                m = _core._TIMELINE_PR_TITLE_RE.search(cmd)
                if m:
                    subject = m.group(1)
            elif _core._TIMELINE_PUSH_RE.search(cmd):
                kind = "push"
            elif _core._TIMELINE_COMMIT_RE.search(cmd):
                kind = "commit"
                m = _core._TIMELINE_COMMIT_MSG_RE.search(cmd)
                if m:
                    subject = m.group(1)
            if not kind:
                continue
            events.append({
                "kind": kind,
                "turn": max(turn, 1),
                "ts": ts,
                "subject": subject,
                "success": None,
            })
            call_id = payload.get("call_id") or ""
            if call_id:
                pending_by_id[call_id] = len(events) - 1
        elif payload.get("type") == "function_call_output":
            call_id = payload.get("call_id") or ""
            if call_id not in pending_by_id:
                continue
            idx = pending_by_id.pop(call_id)
            entry = events[idx]
            entry["success"] = True
            text = payload.get("output") or ""
            if entry["kind"] == "commit":
                m = _core._TIMELINE_COMMIT_RESULT_RE.search(text)
                if m:
                    entry["sha"] = m.group(1)
                    if not entry.get("subject"):
                        entry["subject"] = m.group(2).strip()[:200]
            elif entry["kind"] == "pr":
                m = _core._TIMELINE_PR_NUMBER_FROM_URL_RE.search(text)
                if m:
                    entry["pr_number"] = int(m.group(1))
    return {"events": events, "total_turns": turn}
