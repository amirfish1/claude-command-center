# Copyright (c) 2026 Amir Fish. All rights reserved.
# SPDX-License-Identifier: FSL-1.1-MIT
"""Perf-event telemetry sink + breach-pattern ticket filer.

The frontend beacons two kinds of client-measured timings here:

- ``archive_load`` — how long ``/api/conversations/all`` took to paint,
  labeled warm/cold from the archive-load snapshot (see
  ``_archive_load_snapshot`` in server.py).
- ``conv_open`` — how long opening a single conversation took.
- ``conv_open_cached`` — click to the saved-copy (IndexedDB) paint of a reopened
  conversation; conv_open still measures click to the fresh render.

Each POST (``/api/perf-event``, wired in server.py) appends one line to a
JSONL sink and returns whether that sample breached its threshold. A
background daemon thread (``perf_ticket_loop``) periodically looks at the
last 24h of events; if a real regression pattern shows up (repeated
breaches, or one wildly-over-threshold sample) it self-files a WatchTower
bug ticket in the CCC queue, with a same-day / already-open dedupe so it
never spams. Everything here is best-effort: file IO, `wt` subprocess
calls, and JSON parsing all degrade to safe defaults rather than raising
into a request handler or crashing the daemon thread.

Names still living in server.py (state dir root, the archive-load
snapshot) are reached via ``_core`` at call time, same convention as
every other ccc_server module."""

from __future__ import annotations

from datetime import datetime, timezone
import collections
import json
import math
import os
from pathlib import Path
import re
import subprocess
import threading
import time

from ccc_server import cgroup_pressure as _cgroup_pressure
from ccc_server import core as _core

# ---------------------------------------------------------------------------
# State paths
# ---------------------------------------------------------------------------

PERF_EVENTS_FILE = _core.COMMAND_CENTER_STATE_DIR / "perf-events.jsonl"
PERF_TICKET_STATE_FILE = _core.COMMAND_CENTER_STATE_DIR / "perf-ticket-state.json"

# Test hook: point every state file under a tempdir instead of
# ~/.claude/command-center by setting this to a Path.
_STATE_DIR_OVERRIDE = None


def _state_override():
    """Tempdir for perf state, or None for the real one.

    CCC_PERF_STATE_DIR is set by the test package (tests/__init__.py): test
    servers built list replies through the real handler and appended them to
    the live perf log, where they read as real list_server samples (CCC-726).
    """
    if _STATE_DIR_OVERRIDE is not None:
        return _STATE_DIR_OVERRIDE
    env = os.environ.get("CCC_PERF_STATE_DIR", "").strip()
    return Path(env) if env else None


def _events_path():
    override = _state_override()
    if override is not None:
        return override / "perf-events.jsonl"
    return PERF_EVENTS_FILE


# App loads and freezes are a few rows a day beside tens of thousands of list
# and build samples. On a busy machine the 2 MB tail of the main sink covers
# an hour or two, so `ccc app speed` forgot them; they are also kept here.
_APP_KINDS = ("app_ready", "app_freeze")


def _app_events_path():
    return _events_path().with_name("perf-app-events.jsonl")


def _ticket_state_path():
    override = _state_override()
    if override is not None:
        return override / "perf-ticket-state.json"
    return PERF_TICKET_STATE_FILE


# ---------------------------------------------------------------------------
# Thresholds (env-overridable; module-level so tests can monkeypatch too)
# ---------------------------------------------------------------------------


def _env_int(name, default):
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _env_float(name, default):
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


ARCHIVE_COLD_MS = _env_int("CCC_PERF_ARCHIVE_COLD_MS", 5000)
ARCHIVE_WARM_MS = _env_int("CCC_PERF_ARCHIVE_WARM_MS", 1000)
CONV_OPEN_MS = _env_int("CCC_PERF_CONV_OPEN_MS", 5000)
# list_read = client-observed /api/conversations/list fetch+parse per poll;
# live_build = server-side live-activity rebuild (build_live_sessions_activity).
LIST_READ_MS = _env_int("CCC_PERF_LIST_READ_MS", 3000)
LIVE_BUILD_MS = _env_int("CCC_PERF_LIVE_BUILD_MS", 3000)
# tts_start = speaker click -> first audible audio (active time, one per read);
# tts_gap = longest silence between consecutive clips within one read.
TTS_START_MS = _env_int("CCC_PERF_TTS_START_MS", 300)
TTS_GAP_MS = _env_int("CCC_PERF_TTS_GAP_MS", 250)
# view_switch = left-rail click -> the target view painted (in-page core
# switch or a full navigation); rail_apps = the rail's /api/apps fetch.
VIEW_SWITCH_MS = _env_int("CCC_PERF_VIEW_SWITCH_MS", 3000)
RAIL_APPS_MS = _env_int("CCC_PERF_RAIL_APPS_MS", 1000)
# app_ready = an app page's navigation start -> ready to use: its own content
# drawn and, when it has one, the agent pane open and loading in place
# (static/app-kit.js; Q1831, CCC-462). detail carries the halves (content_ms,
# agent_start_ms, agent_ms) and full_ms, the wait until the pane showed its
# conversation.
APP_READY_MS = _env_int("CCC_PERF_APP_READY_MS", 1000)
# app_freeze = one stretch in which an open, visible app page could not run
# (its browser thread was blocked), as seen by a timer in static/app-kit.js.
# The page reports stretches from one second up; this is the length that
# counts as a freeze someone would call a hang.
APP_FREEZE_MS = _env_int("CCC_PERF_APP_FREEZE_MS", 2000)
# dash_boot = the dashboard's navigation start -> its application ready to
# use the session list (first list call). A boot list read that arrived
# earlier waits behind this; list_read sets that wait aside (CCC-696).
DASH_BOOT_MS = _env_int("CCC_PERF_DASH_BOOT_MS", 3000)
# list_poll = a background list refresh of the window already on screen.
# The user is not waiting on it, so it has its own looser gate (3 s p95)
# while list_read keeps the reads a user waits for (owner Q1416, CCC-691).
LIST_POLL_MS = _env_int("CCC_PERF_LIST_POLL_MS", 3000)
# list_fill = the full-window read behind a newest-500 preview that already
# painted: the background fill of owner Q1223's progressive load, which keeps
# its own metric. The complete paint it feeds is gated as archive_load, so it
# is recorded and summarized but never self-filed (CCC-742).
LIST_FILL_MS = _env_int("CCC_PERF_LIST_FILL_MS", 3000)
WARM_WINDOW_S = _env_int("CCC_PERF_WARM_WINDOW_S", 3600)

# Startup archive loads use the cold budget even when a persisted cache
# exists. Keep the warmup flag for attribution, but do not hide user-visible
# startup stalls from alerting. Conversation opens retain warmup suppression.
_PROCESS_STARTED_AT = time.time()
WARMUP_S = _env_int("CCC_PERF_WARMUP_S", 300)
# Ticket stats (CCC-168): the filed p95 counts only steady-state samples --
# warmup=false, load1 <= ncpu, and >= this long after the dashboard booted.
# Frequent sibling restarts plus an overloaded host otherwise dominate the
# p95; excluded samples are reported separately in the ticket body.
BOOT_EXCLUDE_S = _env_int("CCC_PERF_BOOT_EXCLUDE_S", 1800)

# Machine-saturation attribution (CCC-1154 option B). The recurring p1 "slow
# archive load" stream (CCC-1128/1138/1159) was whole-machine saturation, not
# an archive regression: loadavg hit ~138 on a ~12-core box while every heavy
# poll queued behind the GIL. Each sample now records the 1-minute load and
# core count; breach rows measured while load1 >= SATURATED_LOAD_PER_CPU per
# core are downgraded — they no longer qualify a per-kind perf ticket. Two
# carve-outs keep the signal honest:
#   - a single sample >= _SINGLE_SAMPLE_BREACH_FACTOR x its threshold still
#     files, saturated or not (a truly extreme sample is real either way);
#   - downgraded breaches file/refresh ONE explicit "machine saturated"
#     ticket instead of silence, so the overload itself stays visible.
SATURATED_LOAD_PER_CPU = _env_float("CCC_PERF_SATURATED_LOAD_PER_CPU", 2.0)
_SINGLE_SAMPLE_BREACH_FACTOR = 3
# Gross saturation: load this far past the saturation line (per core; 4x since CCC-1263, load 40-67 on 10 cores still filed 3x samples) means
# every endpoint stalled at once (CCC-39: load1 ~173 on 8 cores, a 40s
# conv_open next to 60s /api/queue/context and 30s /api/repo/worktrees). No
# single sample is attributable to CCC then, so the 3x carve-out above does
# not apply — the row rolls into the "machine saturated" alert instead.
GROSS_SATURATION_LOAD_PER_CPU = _env_float("CCC_PERF_GROSS_SATURATION_LOAD_PER_CPU", 4.0)
# Minimum gap between "still saturated" comments on an already-open
# saturation ticket — one refresh per few hours, not one per check cycle.
SAT_COMMENT_MIN_INTERVAL_S = _env_int("CCC_PERF_SAT_COMMENT_INTERVAL_S", 6 * 3600)


def _machine_load():
    """(load1, ncpu) right now; (None, None) when unavailable."""
    try:
        load1 = float(os.getloadavg()[0])
    except (OSError, AttributeError, IndexError, TypeError, ValueError):
        load1 = None
    try:
        ncpu = int(os.cpu_count() or 0) or None
    except (TypeError, ValueError):
        ncpu = None
    return load1, ncpu


def _load_saturated(load1, ncpu):
    try:
        if load1 is None or ncpu is None:
            return False
        return float(load1) >= SATURATED_LOAD_PER_CPU * float(ncpu)
    except (TypeError, ValueError):
        return False


def _row_grossly_saturated(row):
    try:
        load1, ncpu = row.get("load1"), row.get("ncpu")
        if load1 is None or ncpu is None:
            return False
        return float(load1) >= GROSS_SATURATION_LOAD_PER_CPU * float(ncpu)
    except (TypeError, ValueError):
        return False


def _row_saturated(row):
    """True when a recorded event row was measured under machine saturation.
    Rows without load data (pre-instrumentation, or platforms with no
    getloadavg) read as not saturated — fail toward filing, same as before."""
    return _load_saturated(row.get("load1"), row.get("ncpu"))


def machine_saturated():
    """True when the box's 1-minute load is >= SATURATED_LOAD_PER_CPU per
    core. server.py uses this to gate the detached archive-refresh spawn —
    never raises."""
    try:
        load1, ncpu = _machine_load()
        return _load_saturated(load1, ncpu)
    except Exception:
        return False


def _in_warmup(now=None):
    """True while the process sits inside its post-boot warmup window."""
    try:
        t = time.time() if now is None else float(now)
    except (TypeError, ValueError):
        return False
    return (t - _PROCESS_STARTED_AT) < WARMUP_S


_CLIENT_DIAG_KINDS = ("archive_initial_load", "archive_full_load")

_VALID_KINDS = ("archive_load", "conv_open", "list_read", "live_build",
                "tts_start", "tts_gap", "conv_open_cached",
                "view_switch", "rail_apps", "app_ready", "app_freeze",
                "dash_boot", "list_poll", "list_fill")
# Recorded and summarized with a breach verdict, but never self-filed: the
# speaker kinds are tracked by a standing deep ticket (CCC-144) and its gates;
# conv_open_cached (click -> saved-copy paint) by CCC-143 next to conv_open,
# which keeps measuring click -> fresh render. view_switch / rail_apps feed
# the health report (ccc_server/health_report.py) until their budgets are
# calibrated on real installs.
_NO_SELF_FILE_KINDS = ("tts_start", "tts_gap", "conv_open_cached",
                       "view_switch", "rail_apps", "list_fill")


def _perf_tickets_enabled():
    """Self-filing is opt-in: the daemon records and evaluates breaches on
    every install, but only a maintainer box that sets CCC_PERF_TICKETS=1
    opens WatchTower tickets. Regular users never spawn queue work."""
    return str(os.environ.get("CCC_PERF_TICKETS") or "").strip().lower() in (
        "1", "true", "yes", "on")


_TAIL_READ_BYTES = 2 * 1024 * 1024  # the JSONL sink grows forever; only tail this much
_OPEN_STATUSES = {"open", "in_progress", "claimed", "blocked",
                  "awaiting_answer", "in_review"}
_PERF_INVESTIGATION_STATUSES = _OPEN_STATUSES | {"awaiting_release"}
_PERF_TICKET_UPDATE_S = 6 * 3600


def _perf_topic(kind):
    # Initial paint and later list requests are two signals of the same
    # sidebar investigation. Conversation opens have a separate owner.
    return "sidebar" if kind in ("archive_load", "list_read", "list_poll", "list_fill") else kind


def _ticket_perf_topic(ticket):
    note = str(ticket.get("note") or "")
    marker = re.search(r"^Performance topic: ([a-z_]+)$", note, re.MULTILINE)
    if marker:
        return marker.group(1)
    title = str(ticket.get("title") or "").lower()
    for kind in ("archive_load", "list_read", "list_poll", "conv_open", "live_build"):
        if title.startswith("[perf] slow %s:" % kind.replace("_", " ")):
            return _perf_topic(kind)
    # Adopt investigations filed by people before topic markers existed.
    if re.match(r"(?:\[deep pilot\]\s*)?session-list refresh:", title):
        return "sidebar"
    if re.match(r"(?:\[deep pilot\]\s*)?opening a session:", title):
        return "conv_open"
    return None


def _existing_perf_ticket(topic):
    """Return (lookup complete, preferred matching investigation).

    Inspect the queue, not just the last auto-filed ref: another metric or
    a human may already have opened the investigation. A failed lookup
    must never be interpreted as an empty queue.
    """
    matching = []
    complete = True
    # WatchTower omits awaiting_release from "active". Read the release
    # holds first so an adoption between reads remains visible in "active".
    for status in ("awaiting_release", "active"):
        rc, out = _wt_run(["ls", "-q", "CCC", "--status", status,
                           "--limit", "0", "--json"])
        try:
            tickets = json.loads(out) if rc == 0 else None
        except (TypeError, ValueError):
            tickets = None
        if not isinstance(tickets, list) or any(not isinstance(t, dict) for t in tickets):
            complete = False
            continue
        matching.extend(t for t in tickets
                        if t.get("ref") and t.get("status") in _PERF_INVESTIGATION_STATUSES
                        and not t.get("duplicate_of") and _ticket_perf_topic(t) == topic)
    # Prefer an active owner and, among those, an explicit investigation.
    matching.sort(key=lambda t: (
        t.get("status") == "awaiting_release",
        str(t.get("title") or "").lower().startswith("[perf]"),
        t.get("created_at") or "", t["ref"]))
    return complete, matching[0] if matching else None


# ---------------------------------------------------------------------------
# Warm/cold classification
# ---------------------------------------------------------------------------

# Ledger of archive-cache build/refresh timestamps (epoch seconds). Fed by
# `_archive_response_cache_put` in server.py on every put, and seeded from
# the persisted cache's `cached_at` values when that cache loads from disk
# after a restart. "Warm" for a page load means: some build landed BEFORE
# the page started loading and within the warm window — a build the page
# itself triggered (t > page_start) must not count, otherwise every cold
# load would read as warm the instant its own scan finished.
_ARCHIVE_BUILD_TS = collections.deque(maxlen=256)
_ARCHIVE_BUILD_LOCK = threading.Lock()


def note_archive_build(ts=None):
    """Record that the archive response cache was (re)built at `ts`."""
    try:
        t = float(time.time() if ts is None else ts)
    except (TypeError, ValueError):
        return
    if t <= 0:
        return
    with _ARCHIVE_BUILD_LOCK:
        _ARCHIVE_BUILD_TS.append(t)


def archive_is_warm(page_start_ts=None, now=None):
    """True iff an archive build completed before `page_start_ts` and less
    than WARM_WINDOW_S earlier. Never raises."""
    try:
        now = time.time() if now is None else float(now)
        page_start = now if page_start_ts is None else float(page_start_ts)
        with _ARCHIVE_BUILD_LOCK:
            builds = list(_ARCHIVE_BUILD_TS)
        for t in reversed(builds):
            if t <= page_start and (page_start - t) < WARM_WINDOW_S:
                return True
        return False
    except Exception:
        return False


def _threshold_for(kind, warm):
    if kind == "archive_load":
        return ARCHIVE_WARM_MS if warm else ARCHIVE_COLD_MS
    if kind == "list_read":
        return LIST_READ_MS
    if kind == "live_build":
        return LIVE_BUILD_MS
    if kind == "tts_start":
        return TTS_START_MS
    if kind == "tts_gap":
        return TTS_GAP_MS
    if kind == "view_switch":
        return VIEW_SWITCH_MS
    if kind == "rail_apps":
        return RAIL_APPS_MS
    if kind == "app_ready":
        return APP_READY_MS
    if kind == "app_freeze":
        return APP_FREEZE_MS
    if kind == "dash_boot":
        return DASH_BOOT_MS
    if kind == "list_poll":
        return LIST_POLL_MS
    if kind == "list_fill":
        return LIST_FILL_MS
    return CONV_OPEN_MS


# ---------------------------------------------------------------------------
# Recording
# ---------------------------------------------------------------------------


def record_event(kind, ms, boot_id="", conv_id="", detail=None, automated=False):
    """Validate + persist one perf sample; returns the breach verdict.

    Raises ValueError on a bad kind or non-numeric/negative ms (the route
    handler turns that into a 400). All other failure modes (disk full,
    permission denied) are swallowed — a perf beacon must never itself
    become the thing that's slow or broken.
    """
    if kind not in _VALID_KINDS and kind not in _CLIENT_DIAG_KINDS:
        raise ValueError(f"invalid kind: {kind!r}")
    if isinstance(ms, bool) or not isinstance(ms, (int, float)):
        raise ValueError(f"non-numeric ms: {ms!r}")
    ms_f = float(ms)
    if not math.isfinite(ms_f) or ms_f < 0:
        raise ValueError(f"invalid ms: {ms!r}")

    if kind in _CLIENT_DIAG_KINDS:
        record_diag(kind, ms_f, detail)
        return {"ok": True, "kind": kind}

    now = time.time()
    warmup = _in_warmup(now)
    warm = False
    if kind == "archive_load":
        # The page started at least `ms` ago (the placeholder clock), and
        # `since_nav_ms` (navigation -> now) is longer still when present.
        since_ms = ms_f
        if isinstance(detail, dict):
            try:
                nav = float(detail.get("since_nav_ms") or 0)
                if math.isfinite(nav) and nav > since_ms:
                    since_ms = nav
            except (TypeError, ValueError):
                pass
        warm = archive_is_warm(page_start_ts=now - since_ms / 1000.0, now=now)
    threshold_ms = _threshold_for(kind, warm and not warmup)
    ms_int = int(round(ms_f))
    breach = ms_f >= threshold_ms
    load1, ncpu = _machine_load()

    try:
        build = str(getattr(_core, "_SERVER_CODE_REV", "") or "")
    except Exception:
        build = ""
    row = {
        "ts": _iso_now(),
        "kind": kind,
        "ms": ms_int,
        # Server git HEAD at process start: lets an acceptance gate count only
        # samples measured on a build that contains the fix (scripts/perf_gate.py).
        "build": build,
        "boot_id": str(boot_id or ""),
        "conv_id": str(conv_id or ""),
        "warm": warm,
        "warmup": warmup,
        # Seconds since this server process booted; ticket stats drop samples
        # inside BOOT_EXCLUDE_S of a restart.
        "up_s": int(max(0.0, now - _PROCESS_STARTED_AT)),
        "load1": load1,
        "ncpu": ncpu,
        "threshold_ms": threshold_ms,
        "breach": breach,
        "detail": detail if isinstance(detail, dict) else None,
    }
    if automated:
        # A scripted browser (navigator.webdriver or HeadlessChrome): its
        # deliberate empty-cache probes are not what a person waited for
        # (CCC-600). Kept for attribution; steady stats leave it out.
        row["automated"] = True
    try:
        path = _events_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        if kind in _APP_KINDS:
            with open(_app_events_path(), "a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
    except OSError:
        pass

    print(
        "[PERF] %s %s %dms %s %s"
        % (
            time.strftime("%H:%M:%S"),
            kind,
            ms_int,
            "warm" if warm else "cold",
            "BREACH" if breach else "ok",
        ),
        flush=True,
    )
    return {
        "ok": True,
        "warm": warm,
        "warmup": warmup,
        "saturated": _load_saturated(load1, ncpu),
        "threshold_ms": threshold_ms,
        "breach": breach,
    }


# Server-only diagnostic kinds (CCC-142): per-phase timings of the list
# request and of each archive rebuild. They share the JSONL sink so
# scripts/perf_gate.py --kind can read them, but stay out of _VALID_KINDS:
# no breach verdict, no summary row, no self-filed ticket, no [PERF] line
# (the list is polled every few seconds per tab).
# live_read (CCC-319) is the wait the sidebar's live-status poll really sees,
# now that live_build can run in the background behind a saved status.
_DIAG_KINDS = ("list_server", "archive_rebuild", "live_read", "gc_pause") + _CLIENT_DIAG_KINDS
# Rows that get cgroup throttle/pressure deltas (detail.cgroup) so a stall
# that was mostly off-CPU can be told apart from CCC's own work (CCC-713).
# Every recorded gc_pause (already >= 50 ms) and list reads slower than the
# usual 60-200 ms; costs one ~0.2 ms reading per row.
_CGROUP_DIAG_MIN_MS = {"gc_pause": 0.0, "list_server": 250.0}


def record_diag(kind, ms, detail=None):
    """Append one diagnostic sample. Never raises."""
    try:
        if kind not in _DIAG_KINDS:
            return
        ms_f = float(ms)
        if not math.isfinite(ms_f) or ms_f < 0:
            return
        min_ms = _CGROUP_DIAG_MIN_MS.get(kind)
        if (min_ms is not None and ms_f >= min_ms and isinstance(detail, dict)
                and "cgroup" not in detail):
            cgroup = _cgroup_pressure.attribution(ms_f / 1000.0)
            if cgroup is not None:
                detail = dict(detail, cgroup=cgroup)
        try:
            build = str(getattr(_core, "_SERVER_CODE_REV", "") or "")
        except Exception:
            build = ""
        load1, ncpu = _machine_load()
        row = {
            "ts": _iso_now(),
            "kind": kind,
            "ms": int(round(ms_f)),
            "build": build,
            "warmup": _in_warmup(),
            "load1": load1,
            "ncpu": ncpu,
            "detail": detail if isinstance(detail, dict) else None,
        }
        path = _events_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    except Exception:
        pass


def _iso_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _parse_iso(ts):
    if not ts:
        return None
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00")).timestamp()
    except (ValueError, TypeError):
        return None


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------


def read_events(since_ts):
    """Return JSONL rows with ts >= since_ts, reading only the file's tail.

    The sink is append-only and never rotated/truncated, so a full parse
    on every summary request would be an unbounded read on a long-running
    install. Seeking to the last ~2MB and discarding one partial leading
    line bounds the cost regardless of how big the file has grown.
    """
    events = _read_tail(_events_path(), since_ts)
    # App rows that have scrolled out of the main sink's tail.
    seen = {(r.get("ts"), r.get("kind")) for r in events if r.get("kind") in _APP_KINDS}
    older = [r for r in _read_tail(_app_events_path(), since_ts)
             if r.get("kind") in _APP_KINDS and (r.get("ts"), r.get("kind")) not in seen]
    if older:
        events = sorted(older + events, key=lambda r: str(r.get("ts") or ""))
    return events


def _read_tail(path, since_ts):
    try:
        size = path.stat().st_size
    except OSError:
        return []

    events = []
    try:
        with open(path, "rb") as f:
            if size > _TAIL_READ_BYTES:
                f.seek(size - _TAIL_READ_BYTES)
                f.readline()  # discard the partial line the seek landed inside
            for raw in f:
                line = raw.decode("utf-8", errors="ignore").strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(row, dict):
                    continue
                ts_epoch = _parse_iso(row.get("ts"))
                if ts_epoch is None or ts_epoch < since_ts:
                    continue
                events.append(row)
    except OSError:
        return events
    return events


def _percentile(sorted_vals, pct):
    if not sorted_vals:
        return 0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    idx = int(round(pct / 100.0 * (len(sorted_vals) - 1)))
    idx = max(0, min(idx, len(sorted_vals) - 1))
    return sorted_vals[idx]


def _worst_rows(rows, limit=5):
    ordered = sorted(rows, key=lambda r: r.get("ms") or 0, reverse=True)[:limit]
    return [
        {
            "ts": r.get("ts"),
            "ms": r.get("ms"),
            "warm": bool(r.get("warm")),
            "conv_id": r.get("conv_id") or "",
            "boot_id": r.get("boot_id") or "",
            # app_ready samples name the app page they measured.
            "app": _row_app(r),
            "cause": _freeze_cause(r),
        }
        for r in ordered
    ]


def _freeze_cause(row):
    """One phrase saying what held an app page during a freeze (CCC-926).

    Uses the attribution static/app-kit.js sends (CCC-923). A tab opened
    before that kit shipped sends none and only a reload fixes that, so the
    alert says so instead of looking like an unexplained hang.
    """
    if row.get("kind") != "app_freeze":
        return ""
    detail = row.get("detail") if isinstance(row.get("detail"), dict) else {}
    if "observer" not in detail:
        return "tab opened before freeze attribution shipped; reload it"
    ms = row.get("ms") or 0
    wall = detail.get("wall_ms")
    if isinstance(wall, (int, float)) and wall - ms > 5000:
        return "machine suspended (wall clock %ds, page clock %ds)" % (wall // 1000, ms // 1000)
    busy = detail.get("busy_ms")
    if busy is None:
        return "browser lists no long tasks"
    where = " in the agent pane" if detail.get("in_pane") else ""
    if busy >= ms / 2:
        script = detail.get("script") or "unknown script"
        return "script held the thread %dms%s (%s)" % (busy, where, script)
    return "browser did not run the page (busy %dms of %dms)" % (busy, ms)


def _row_app(row):
    detail = row.get("detail")
    app = detail.get("app") if isinstance(detail, dict) else ""
    return app if isinstance(app, str) else ""


def _app_ready_by_app(rows, freeze_rows=()):
    """app_ready stats per app page, so one slow app is not averaged away,
    plus how often that page froze (app_freeze samples over the budget)."""
    grouped, frozen = {}, {}
    for row in rows:
        grouped.setdefault(_row_app(row) or "?", []).append(row)
    for row in freeze_rows:
        if row.get("breach"):
            frozen.setdefault(_row_app(row) or "?", []).append(int(row.get("ms") or 0))
    out = {}
    for app in sorted(set(grouped) | set(frozen)):
        stats = _kind_stats(grouped.get(app, []))
        stats.pop("worst", None)
        stats["freezes"] = len(frozen.get(app, []))
        stats["longest_freeze_ms"] = max(frozen.get(app, [0]))
        out[app] = stats
    return out


def _kind_stats(rows):
    ms_vals = sorted(int(r.get("ms") or 0) for r in rows)
    return {
        "count": len(rows),
        "p50": _percentile(ms_vals, 50),
        "p95": _percentile(ms_vals, 95),
        "max": ms_vals[-1] if ms_vals else 0,
        "breaches": sum(1 for r in rows if r.get("breach")),
        "worst": _worst_rows(rows),
    }


def summarize(hours=24, now=None):
    now = time.time() if now is None else now
    try:
        hours_i = int(hours)
    except (TypeError, ValueError):
        hours_i = 24
    hours_i = max(1, min(720, hours_i))
    since_ts = now - hours_i * 3600
    since_iso = datetime.fromtimestamp(since_ts, tz=timezone.utc).isoformat().replace(
        "+00:00", "Z"
    )

    events = read_events(since_ts)
    kinds = {}
    for kind in _VALID_KINDS:
        rows = [e for e in events if e.get("kind") == kind]
        kinds[kind] = _kind_stats(rows)

    return {
        "hours": hours_i,
        "since": since_iso,
        "thresholds": {
            "archive_load_cold_ms": ARCHIVE_COLD_MS,
            "archive_load_warm_ms": ARCHIVE_WARM_MS,
            "conv_open_ms": CONV_OPEN_MS,
            "list_read_ms": LIST_READ_MS,
            "live_build_ms": LIVE_BUILD_MS,
            "tts_start_ms": TTS_START_MS,
            "tts_gap_ms": TTS_GAP_MS,
            "view_switch_ms": VIEW_SWITCH_MS,
            "rail_apps_ms": RAIL_APPS_MS,
            "app_ready_ms": APP_READY_MS,
            "app_freeze_ms": APP_FREEZE_MS,
            "dash_boot_ms": DASH_BOOT_MS,
            "list_poll_ms": LIST_POLL_MS,
            "list_fill_ms": LIST_FILL_MS,
        },
        "kinds": kinds,
        "apps": _app_ready_by_app(
            [e for e in events if e.get("kind") == "app_ready"],
            [e for e in events if e.get("kind") == "app_freeze"]),
        "ticket": _ticket_summary(_load_ticket_state()),
    }


# ---------------------------------------------------------------------------
# Breach-pattern detection
# ---------------------------------------------------------------------------


def _alert_rows(events):
    """Apply startup budgets to both new and previously recorded samples."""
    rows = []
    for event in events:
        if event.get("kind") in _NO_SELF_FILE_KINDS:
            continue
        # Scripted-browser probes never file or extend a perf ticket (CCC-668).
        if event.get("automated"):
            continue
        if _fully_hidden(event):
            continue
        if _popout_boot(event) or _app_open_boot(event):
            continue
        if event.get("warmup"):
            if event.get("kind") != "archive_load":
                continue
            threshold = ARCHIVE_COLD_MS
            event = dict(event, threshold_ms=threshold,
                         breach=(event.get("ms") or 0) >= threshold)
        rows.append(event)
    return rows


def _fully_hidden(row):
    """A read that ran entirely in a hidden tab reports 0 ms (hidden time is
    subtracted). It is not a fast sample: nobody waited (CCC-689)."""
    try:
        detail = row.get("detail") if isinstance(row.get("detail"), dict) else {}
        return float(row.get("ms") or 0) <= 0 and float(detail.get("hidden_ms") or 0) > 0
    except (TypeError, ValueError):
        return False


def _popout_boot(row):
    """dash_boot from a reader-only popout is not dashboard startup (CCC-727).

    A conversation/group-chat popout, including an app's agent pane (an
    iframe), never loads the session list while it starts; its first list
    call comes from a later user action such as the refreshes after a send.
    Navigation -> that call measured how long someone read the pane (130 s).
    New pages stop sending it; rows already recorded carry detail.framed.
    """
    if row.get("kind") != "dash_boot":
        return False
    detail = row.get("detail") if isinstance(row.get("detail"), dict) else {}
    return bool(detail.get("framed")) or detail.get("popout") in ("conversation", "groupchat")


def _app_open_boot(row):
    """dash_boot whose list call ran while an app still covered the dashboard.

    While an app covers the dashboard (a page loaded on /?ccc_app=<id>) its
    sidebar list read waits for the app to close, so navigation -> that call
    measured how long the app stayed open: 200 s and 57 min samples (CCC-751).
    The client now subtracts covered time up to the click that asked for the
    dashboard (detail.covered_ms) and still counts the rest; a call made with
    the app open (detail.app_open) had nobody waiting.
    """
    if row.get("kind") != "dash_boot":
        return False
    detail = row.get("detail") if isinstance(row.get("detail"), dict) else {}
    return bool(detail.get("app_open"))


def _exclusion_reason(row):
    """Why a row is left out of the filed p95, or '' when it counts.
    Rows predating the load/up_s fields count (fail toward filing)."""
    if row.get("warmup"):
        return "warmup"
    if row.get("automated"):
        return "automated"
    if _fully_hidden(row):
        return "hidden"
    if _popout_boot(row):
        return "popout"
    if _app_open_boot(row):
        return "app_open"
    try:
        load1, ncpu = row.get("load1"), row.get("ncpu")
        if load1 is not None and ncpu is not None and float(load1) > float(ncpu):
            return "load"
    except (TypeError, ValueError):
        pass
    try:
        up_s = row.get("up_s")
        if up_s is not None and float(up_s) < BOOT_EXCLUDE_S:
            return "boot"
    except (TypeError, ValueError):
        pass
    return ""


def _steady_split(rows):
    """(kept, excluded, reason_counts) for the filed ticket stats."""
    kept, excluded, reasons = [], [], {}
    for row in rows:
        reason = _exclusion_reason(row)
        if reason:
            excluded.append(row)
            reasons[reason] = reasons.get(reason, 0) + 1
        else:
            kept.append(row)
    return kept, excluded, reasons


def _extreme_sample(row):
    return (
        (row.get("ms") or 0) >= _SINGLE_SAMPLE_BREACH_FACTOR * (row.get("threshold_ms") or 1)
        and not _row_grossly_saturated(row)
    )


def evaluate_breach_pattern(events):
    """Pick the worst kind that looks like a real regression, or None.

    Qualifies when a kind has >= 2 breach events measured while the machine
    was NOT saturated, OR any single sample is >= 3x its own threshold (one
    truly awful sample is worth a ticket even under saturation). Among
    qualifying kinds, the one with the higher p95 wins.

    Startup archive rows use the cold-load budget; startup conversation
    rows remain suppressed. Saturated breaches route to a machine alert.
    """
    events = _alert_rows(events)
    best = None
    for kind in _VALID_KINDS:
        rows = [
            e for e in events if e.get("kind") == kind
        ]
        if not rows:
            continue
        breach_rows = [
            r for r in rows if r.get("breach") and not _row_saturated(r)
        ]
        if len(breach_rows) < 2 and not any(_extreme_sample(r) for r in rows):
            continue
        stats = _kind_stats(rows)
        candidate = {"kind": kind, **stats}
        candidate.pop("breaches", None)
        if best is None or candidate["p95"] > best["p95"]:
            best = candidate
    return best


def evaluate_saturation(events):
    """Summarize breach samples downgraded by machine saturation, or None.

    Runs only when evaluate_breach_pattern found nothing to file: breach
    rows recorded while the box was saturated are real symptoms and must
    not vanish silently — they roll up into the single "machine saturated"
    alert instead of a per-kind perf ticket.
    """
    saturated = [
        e
        for e in _alert_rows(events)
        if e.get("breach") and _row_saturated(e)
    ]
    if len(saturated) < 2 and not any(_row_grossly_saturated(r) for r in saturated):
        return None
    kind_counts = {}
    max_load1 = 0.0
    ncpu = None
    for row in saturated:
        kind_counts[row.get("kind")] = kind_counts.get(row.get("kind"), 0) + 1
        try:
            max_load1 = max(max_load1, float(row.get("load1") or 0))
        except (TypeError, ValueError):
            pass
        if ncpu is None and row.get("ncpu"):
            try:
                ncpu = int(row["ncpu"])
            except (TypeError, ValueError):
                pass
    return {
        "count": len(saturated),
        "kinds": kind_counts,
        "max_load1": max_load1,
        "ncpu": ncpu,
        "worst": _worst_rows(saturated),
    }


# ---------------------------------------------------------------------------
# Ticket state
# ---------------------------------------------------------------------------


def _load_ticket_state():
    try:
        raw = _ticket_state_path().read_text(encoding="utf-8")
    except OSError:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _save_ticket_state(state):
    try:
        path = _ticket_state_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    except OSError:
        pass


def _ticket_summary(state):
    return {
        "last_ref": state.get("last_ref"),
        "last_filed_date": state.get("last_filed_date"),
        "last_status": state.get("last_status"),
        "last_checked_at": state.get("last_checked_at"),
    }


# ---------------------------------------------------------------------------
# `wt` subprocess boundary — only ever called from the daemon thread, never
# from a request handler.
# ---------------------------------------------------------------------------

# Test hook: callable(args, timeout) -> (rc, stdout). None means "use the
# real wt CLI".
_WT_RUNNER = None


# `wt add` prints "FILED: <ref>" and then dispatches a worker for the new
# ticket (may spawn a whole session), so it can run well past the point the
# ticket exists. Give it a long leash, and on timeout still return whatever
# stdout was produced so the caller can recover the ref — otherwise a
# created-but-unrecorded ticket would be refiled every check (observed on
# the very first live run: CCC ticket filed, 20s timeout, no state saved).
_WT_ADD_TIMEOUT_S = 180
_WT_TIMEOUT_RC = 124  # coreutils `timeout` convention


def _wt_run(args, timeout=20):
    if _WT_RUNNER is not None:
        try:
            return _WT_RUNNER(args, timeout)
        except Exception:
            return (1, "")
    try:
        wt_path = _core._wt_cli_path()
    except Exception:
        wt_path = ""
    if not wt_path:
        return (127, "")  # shell "command not found" convention
    try:
        proc = subprocess.run(
            [wt_path] + list(args),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return (proc.returncode, (proc.stdout or "") + "\n" + (proc.stderr or ""))
    except subprocess.TimeoutExpired as e:
        partial = e.stdout or b""
        if isinstance(partial, bytes):
            partial = partial.decode("utf-8", errors="ignore")
        return (_WT_TIMEOUT_RC, partial)
    except Exception:
        return (1, "")


_TICKET_REF_RE = re.compile(r"\b([A-Z][A-Z0-9]{1,15}-\d+)\b")
_FILED_REF_RE = re.compile(r"FILED:\s*([A-Z][A-Z0-9]{1,15}-\d+)")


def _ref_status(ref):
    """Best-effort `wt find <ref> --json` status lookup. Returns the status
    string ('' when the ticket reports none), or None when the lookup itself
    failed — distinguishing "open" from "wt unreachable" matters to callers
    deciding between refresh and refile."""
    if not ref:
        return None
    rc, out = _wt_run(["find", ref, "--json"])
    if rc != 0 or not (out or "").strip():
        return None
    try:
        data = json.loads(out)
    except ValueError:
        return None
    if isinstance(data, list):
        data = data[0] if data else {}
    if not isinstance(data, dict):
        return None
    return str(data.get("status") or "").lower()


def refresh_ticket_status(state):
    """Update state['last_status'] from `wt find <ref> --json`, if any ref
    is on file. No-op (never raises) when there's no ref yet, or `wt` is
    unavailable/errors — the caller falls back to whatever status is
    already cached."""
    status = _ref_status(state.get("last_ref"))
    if status is None:
        return state
    if status:
        state["last_status"] = status
    state["last_checked_at"] = _iso_now()
    return state


def _build_note(pattern, state):
    lines = [
        "Thresholds: archive_load_cold_ms=%d archive_load_warm_ms=%d conv_open_ms=%d list_read_ms=%d live_build_ms=%d"
        % (ARCHIVE_COLD_MS, ARCHIVE_WARM_MS, CONV_OPEN_MS, LIST_READ_MS, LIVE_BUILD_MS),
        "kind=%s count=%d p50=%sms p95=%sms max=%sms"
        % (pattern["kind"], pattern["count"], pattern["p50"], pattern["p95"], pattern["max"]),
        "Stats count steady-state samples only: warmup=false, load1<=ncpu, >=%dmin after a dashboard boot."
        % (BOOT_EXCLUDE_S // 60),
        "Excluded: %d samples, p95=%sms (warmup=%d load1>ncpu=%d near-boot=%d)"
        % (
            pattern.get("excluded_count", 0),
            pattern.get("excluded_p95", 0),
            (pattern.get("excluded_reasons") or {}).get("warmup", 0),
            (pattern.get("excluded_reasons") or {}).get("load", 0),
            (pattern.get("excluded_reasons") or {}).get("boot", 0),
        ),
        "Startup archive loads use the cold-load budget (including persisted warm caches).",
    ]
    extreme = pattern.get("extreme_sample")
    if extreme:
        lines.extend((
            "",
            "Recent alert trigger: %sms against a %sms budget at %s (boot %s)."
            % (extreme["ms"], extreme.get("threshold_ms") or "?", extreme.get("ts") or "?",
               extreme.get("boot_id") or "?"),
        ))
        reason = _exclusion_reason(extreme)
        if reason:
            lines.append("This sample was outside the steady-state statistics (%s)." % reason)
    lines.extend(("", "Worst samples (ts  ms  warm/cold  conv_id):"))
    for row in pattern.get("worst") or []:
        lines.append(
            "%s  %sms  %s  %s"
            % (
                row.get("ts") or "?",
                row.get("ms") or 0,
                "warm" if row.get("warm") else "cold",
                row.get("conv_id") or row.get("app") or "-",
            )
            + ("  " + row["cause"] if row.get("cause") else "")
        )
    last_ref = state.get("last_ref")
    last_status = str(state.get("last_status") or "").lower()
    if last_ref and last_status == "closed" and state.get("last_kind") == pattern["kind"]:
        lines.append("")
        lines.append("Previous closed alert for this metric: %s." % last_ref)
    return "\n".join(lines)


def _build_saturation_note(sat):
    lines = [
        "Perf breach samples were recorded while the machine itself was",
        "saturated (load1 >= %.1f per core). The per-kind slow-load ticket was"
        % SATURATED_LOAD_PER_CPU,
        "downgraded into this single alert so the overload stays visible",
        "without refiling the false-positive slow-archive stream (CCC-1154).",
        "",
        "peak load1=%.1f  ncpu=%s  saturated breach samples (1h)=%d"
        % (sat["max_load1"], sat["ncpu"] or "?", sat["count"]),
        "kinds: %s"
        % "  ".join(
            "%s=%d" % (kind, sat["kinds"].get(kind, 0)) for kind in _VALID_KINDS
        ),
        "",
        "Worst samples (ts  ms  warm/cold  conv_id):",
    ]
    for row in sat.get("worst") or []:
        lines.append(
            "%s  %sms  %s  %s"
            % (
                row.get("ts") or "?",
                row.get("ms") or 0,
                "warm" if row.get("warm") else "cold",
                row.get("conv_id") or "-",
            )
        )
    lines.append("")
    lines.append(
        "Raw samples are still recorded with load1/ncpu; any single sample "
        "over %dx its threshold still files a normal perf ticket, unless load1 "
        "was >= %.0f per core (gross saturation)."
        % (_SINGLE_SAMPLE_BREACH_FACTOR, GROSS_SATURATION_LOAD_PER_CPU)
    )
    return "\n".join(lines)


def _saturation_ticket_check(events, now):
    """File or refresh the single machine-saturation alert.

    Runs only when no kind qualified for a normal perf ticket: breaches
    downgraded by machine saturation still need ONE explicit alert so the
    overload stays visible. An already-open saturation ticket gets a
    throttled 'still saturated' comment instead of a duplicate filing.
    Never raises (daemon-thread caller).
    """
    try:
        sat = evaluate_saturation(events)
        if sat is None:
            return "ok"
        state = _load_ticket_state()
        sat_ref = state.get("sat_ref")
        if sat_ref:
            status = _ref_status(sat_ref)
            if status is not None:
                state["sat_status"] = status
                state["sat_checked_at"] = _iso_now()
                _save_ticket_state(state)
            # Fall back to the cached status when `wt find` is unreachable —
            # refiling while a live ticket exists is the worse failure.
            effective = (
                status
                if status is not None
                else str(state.get("sat_status") or "").lower()
            )
            if effective in _OPEN_STATUSES:
                if status is not None:
                    last_comment = float(state.get("sat_last_comment_ts") or 0)
                    if now - last_comment >= SAT_COMMENT_MIN_INTERVAL_S:
                        text = (
                            "still saturated: peak load %.1f/ncpu %s; "
                            "%d downgraded breach samples in the last hour"
                            % (sat["max_load1"], sat["ncpu"] or "?", sat["count"])
                        )
                        _wt_run(["comment", sat_ref, text, "--by", "system"])
                        state["sat_last_comment_ts"] = now
                        _save_ticket_state(state)
                return f"saturated-open:{sat_ref}"
        today = datetime.fromtimestamp(now).strftime("%Y-%m-%d")
        if state.get("sat_filed_date") == today:
            return "saturated-filed-today"

        title = "[perf] machine saturated: load %.1f/ncpu %s" % (
            sat["max_load1"],
            sat["ncpu"] or "?",
        )
        rc, out = _wt_run(
            [
                "add",
                "-q",
                "CCC",
                "--type",
                "bug",
                # p2, not p1: the machine being overloaded is worth one
                # visible ticket, but it is not a CCC perf regression.
                "--priority",
                "p2",
                "--title",
                title,
                "--note",
                _build_saturation_note(sat),
            ],
            timeout=_WT_ADD_TIMEOUT_S,
        )
        if rc == 127:
            return "wt-unavailable"

        m = _FILED_REF_RE.search(out or "") or _TICKET_REF_RE.search(out or "")
        ref = m.group(1) if m else ""
        if not ref and rc != 0 and rc != _WT_TIMEOUT_RC:
            return "error"

        state["sat_ref"] = ref or state.get("sat_ref")
        state["sat_filed_date"] = today
        state["sat_status"] = "open"
        state["sat_checked_at"] = _iso_now()
        state["sat_last_comment_ts"] = now
        _save_ticket_state(state)
        print(f"[PERF] filed saturation alert {ref or '?'} (rc={rc})", flush=True)
        return f"saturated-filed:{ref or '?'}"
    except Exception:
        return "error"


def perf_ticket_check_once(now=None):
    """One pass of the self-filing check. Returns a short status string;
    never raises (the daemon loop would otherwise die on the first bug)."""
    now = time.time() if now is None else now
    try:
        if not _perf_tickets_enabled():
            return "disabled"
        # The 24-hour window supplies useful ticket context, but must not
        # resurrect an already-recovered incident after its old outliers keep
        # the aggregate above threshold. A ticket is actionable only when a
        # qualifying pattern is still present in the last hour.
        recent_events = read_events(now - _PERF_TICKET_RECENCY_S)
        recent_pattern = evaluate_breach_pattern(recent_events)
        if recent_pattern is None:
            return _saturation_ticket_check(recent_events, now)

        events = read_events(now - 24 * 3600)
        rows = [
            event
            for event in _alert_rows(events)
            if event.get("kind") == recent_pattern["kind"]
        ]
        if not rows:
            return "ok"
        kept, excluded, reasons = _steady_split(rows)
        # Lowest budget for the kind (archive: warm) -- fail toward filing.
        threshold = _threshold_for(recent_pattern["kind"], True)
        steady_breach = bool(kept) and _kind_stats(kept)["p95"] >= threshold
        # One extreme sample still files (startup archive stalls included);
        # otherwise a p95 that is only over budget because of warmup, an
        # overloaded host, or restart churn is not a CCC regression.
        extreme = max(
            (r for r in _alert_rows(recent_events)
             if r.get("kind") == recent_pattern["kind"] and _extreme_sample(r)),
            key=lambda r: r["ms"], default=None,
        )
        if not extreme and not steady_breach:
            return _saturation_ticket_check(recent_events, now)
        pattern = {"kind": recent_pattern["kind"], **_kind_stats(kept or rows)}
        pattern.pop("breaches", None)
        pattern["excluded_count"] = len(excluded)
        pattern["excluded_p95"] = _kind_stats(excluded)["p95"]
        pattern["excluded_reasons"] = reasons
        pattern["extreme_sample"] = extreme

        state = _load_ticket_state()
        topic = _perf_topic(pattern["kind"])
        topics = state.setdefault("topics", {})
        topic_state = topics.setdefault(topic, {})
        # Migrate the old single-ref ledger without making it the owner of
        # unrelated metrics. Keep the top-level fields for existing clients.
        if not topic_state and _perf_topic(state.get("last_kind") or pattern["kind"]) == topic:
            topic_state.update({k: v for k, v in state.items()
                                if k.startswith("last_")})
        topic_state = refresh_ticket_status(topic_state)
        today = datetime.fromtimestamp(now).strftime("%Y-%m-%d")  # local calendar day
        if topic_state.get("last_filed_date") == today:
            return "already-filed-today"

        lookup_ok, existing = _existing_perf_ticket(topic)
        if existing:
            ref = existing["ref"]
            # Throttled evidence updates preserve the ticket's claim, block,
            # and review state instead of asking the owner the same thing again.
            last_update = float(topic_state.get("last_update_ts") or 0)
            if topic_state.get("last_ref") != ref or now - last_update >= _PERF_TICKET_UPDATE_S:
                text = "Performance topic: %s\n%s" % (topic, _build_note(pattern, {}))
                rc, _ = _wt_run(["comment", ref, text, "--by", "system"])
                if rc == 0:
                    topic_state["last_update_ts"] = now
            topic_state.update(last_ref=ref, last_status=existing["status"],
                               last_checked_at=_iso_now(), last_kind=pattern["kind"])
            state.update({k: v for k, v in topic_state.items() if k.startswith("last_")})
            _save_ticket_state(state)
            return "open-ticket-exists"
        if str(topic_state.get("last_status") or "").lower() in _PERF_INVESTIGATION_STATUSES:
            return "open-ticket-exists"
        if not lookup_ok:
            return "wt-unavailable"

        kind_label = pattern["kind"].replace("_", " ")
        if extreme and not steady_breach:
            title = "[perf] slow %s: %sms against a %sms budget (last hour)" % (
                kind_label, extreme["ms"], extreme.get("threshold_ms") or "?",
            )
        else:
            title = "[perf] slow %s: p95 %sms over %s samples (24h)" % (
                kind_label, pattern["p95"], pattern["count"],
            )
        note = "Performance topic: %s\n%s" % (topic, _build_note(pattern, topic_state))

        rc, out = _wt_run(
            [
                "add",
                "-q",
                "CCC",
                "--type",
                "bug",
                "--priority",
                "p1",
                "--depth",
                "deep",
                "--dedupe-key",
                "ccc-perf:%s:%s" % (topic, today),
                "--title",
                title,
                "--note",
                note,
            ],
            timeout=_WT_ADD_TIMEOUT_S,
        )
        if rc == 127:
            return "wt-unavailable"

        m = _FILED_REF_RE.search(out or "") or _TICKET_REF_RE.search(out or "")
        ref = m.group(1) if m else ""
        if not ref and rc != 0 and rc != _WT_TIMEOUT_RC:
            # Clean failure, nothing printed: safe to retry next check.
            return "error"

        # A ref, or a timeout / odd exit AFTER wt may have created the ticket:
        # arm the same-day dedupe either way. Refiling is the worse failure.
        topic_state.update(last_ref=ref or topic_state.get("last_ref"),
                           last_filed_date=today, last_status="open",
                           last_checked_at=_iso_now(), last_kind=pattern["kind"])
        state.update({k: v for k, v in topic_state.items() if k.startswith("last_")})
        _save_ticket_state(state)
        print(f"[PERF] filed {ref or '?'} (rc={rc})", flush=True)
        return f"filed:{ref or '?'}"
    except Exception:
        return "error"


_PERF_TICKET_INITIAL_DELAY_S = 120
_PERF_TICKET_RECENCY_S = 60 * 60


def _perf_ticket_interval_s():
    return _env_int("CCC_PERF_TICKET_CHECK_INTERVAL_S", 900)


def perf_ticket_loop():
    """Daemon thread target. Mirrors `_telemetry_open_beacon_loop` in
    fleet_jobs.py: sleep past dashboard paint, then loop forever, treating
    every failure mode as "try again next interval" rather than crashing
    the thread."""
    try:
        time.sleep(_PERF_TICKET_INITIAL_DELAY_S)
    except Exception:
        return
    while True:
        try:
            perf_ticket_check_once()
        except Exception:
            pass
        try:
            time.sleep(_perf_ticket_interval_s())
        except Exception:
            return
