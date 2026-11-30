#!/usr/bin/env python3
"""Acceptance gate over CCC's perf telemetry (perf-events.jsonl).

Used as a WatchTower ``cmd:`` gate on deep perf tickets, so "done" is the
measured symptom gone -- not a plausible cause fixed. Passes (exit 0) only when
enough recent samples of ``--kind``, measured on code that contains the fix,
meet the percentile budget. Fails (exit 1) with a reason a worker can act on:
too few post-deploy samples means "deploy and collect data" (``wt defer``), a
blown budget means "not fixed yet".

Which samples count, when ``--commit`` (default ``$WT_GATE_COMMIT``) is set:
  * the sample's server ``build`` stamp contains the commit (git ancestry), or
  * the only files changed between that build and the commit are ``static/``
    (served live from disk -- a page reload, not a restart, deploys them) and
    the sample was recorded after the commit was made.

``--where`` scores one slice of a kind, e.g. speaker starts whose first clip
was prepared (``--where head=ready --where target!=selection``); a value list
``head=none,generating`` matches any of them.

Stdlib only. Example:
    python3 scripts/perf_gate.py --kind conv_open --p95-ms 1000 --min-samples 20
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

DEFAULT_EVENTS = Path.home() / ".claude" / "command-center" / "perf-events.jsonl"
# Same steady-state rule as ccc_server/perf_events._exclusion_reason (CCC-168).
BOOT_EXCLUDE_S = int(os.environ.get("CCC_PERF_BOOT_EXCLUDE_S", "1800"))
_UTC_EVENT_PREFIX = re.compile(
    rb'^\{"ts": "(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.\d{6})?Z", "kind": '
)


def _fully_hidden(row):
    """A read that ran entirely while the tab was hidden: the client
    subtracts hidden time, so it reports 0 ms. Nobody waited on it; counted
    as a 0 ms sample it diluted the list_read p95 (CCC-689: 213 of 329)."""
    try:
        detail = row.get("detail") if isinstance(row.get("detail"), dict) else {}
        return float(row.get("ms") or 0) <= 0 and float(detail.get("hidden_ms") or 0) > 0
    except (TypeError, ValueError):
        return False


def _popout_boot(row):
    """dash_boot from a reader-only popout (an app's agent pane, a q2
    conversation frame) is not dashboard startup: its first list call follows
    a later user action. Same rule as perf_events._popout_boot (CCC-727)."""
    if row.get("kind") != "dash_boot":
        return False
    detail = row.get("detail") if isinstance(row.get("detail"), dict) else {}
    return bool(detail.get("framed")) or detail.get("popout") in ("conversation", "groupchat")


def _app_open_boot(row):
    """dash_boot whose startup ran under an open app: the list read waits for
    the app to close, so it timed the app, not startup. Same rule as
    perf_events._app_open_boot (CCC-751)."""
    if row.get("kind") != "dash_boot":
        return False
    detail = row.get("detail") if isinstance(row.get("detail"), dict) else {}
    return bool(detail.get("app_open"))


def _steady_reason(row):
    """Why a sample is not steady-state ('' when it counts)."""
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


def _parse_ts(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _git(repo, *args):
    try:
        proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True,
                              text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""
    return proc.returncode, proc.stdout.strip()


# The sink is append-only and never rotated (428 MB by Nov 2026), so reading it
# from byte 0 cost every check the whole history; three checks at once on a
# loaded host passed WatchTower's 30 s deadline (CCC-736). Rows are appended
# in write order with a server-stamped UTC ts; the real file's worst backwards
# step was 2 s. Starting an hour before the window keeps every row a full scan
# would keep, by a margin far wider than that disorder.
SEEK_MARGIN = timedelta(hours=1)
_SEEK_MIN_SPAN = 64 * 1024


def _first_prefix_at(f, offset):
    """UTC prefix of the first whole row at or after ``offset``, or None."""
    f.seek(offset)
    if offset:
        f.readline()  # Finish the row the offset landed in.
    for _ in range(64):
        line = f.readline()
        if not line:
            return None
        prefix = _UTC_EVENT_PREFIX.match(line)
        if prefix:
            return prefix[1]
    return None


def _window_start_offset(f, target):
    """Byte offset of a row boundary before every row stamped >= ``target``.

    Bisects on the leading UTC timestamp. The offset only advances past a row
    stamped before ``target``, so with disorder smaller than SEEK_MARGIN every
    row inside the real window lies after it. Callers still filter each row.
    """
    target_second = target.astimezone(timezone.utc).isoformat(timespec="seconds")[:19].encode("ascii")
    f.seek(0, os.SEEK_END)
    lo, hi = 0, f.tell()
    while hi - lo > _SEEK_MIN_SPAN:
        mid = (lo + hi) // 2
        prefix = _first_prefix_at(f, mid)
        if prefix is not None and prefix < target_second:
            lo = mid
        else:
            hi = mid
    if lo:
        f.seek(lo)
        f.readline()
        return f.tell()
    return 0


def _read_rows(path, since, kind=None):
    return _read_rows_for_kinds(path, since, (kind,) if kind else ())


def _read_rows_for_kinds(path, since, kinds):
    """Read all recent matching rows, even across out-of-order appends."""
    kind_pattern = (re.compile(b"|".join(
        re.escape(f'"kind": "{kind}"'.encode("utf-8")) for kind in kinds
    )) if kinds else None)
    # The writer puts a UTC timestamp first. Reject older whole seconds before
    # decoding JSON. Rows in the boundary second or in other layouts still get
    # the full timestamp comparison. A fixed tail would miss samples (CCC-144).
    cutoff_second = since.astimezone(timezone.utc).isoformat(timespec="seconds")[:19].encode("ascii")
    rows = []
    try:
        with open(path, "rb") as f:
            f.seek(_window_start_offset(f, since - SEEK_MARGIN))
            for line in f:
                prefix = _UTC_EVENT_PREFIX.match(line)
                if prefix and prefix[1] < cutoff_second:
                    continue
                if kind_pattern and not kind_pattern.search(line):
                    continue
                try:
                    row = json.loads(line.decode("utf-8", errors="replace"))
                except ValueError:
                    continue
                ts = _parse_ts(row.get("ts")) if isinstance(row, dict) else None
                if ts and ts >= since:
                    row["_ts"] = ts
                    rows.append(row)
    except OSError:
        return []
    return rows


# Client clocks and the commit clock can disagree by a little; a page loaded
# this close before the commit already had the edited files on disk.
PAGE_SKEW_S = 60


def page_loaded_at(row):
    """When the page that measured a client sample was loaded, or None.

    A row's `build` is the SERVER's code. The browser runs the scripts its
    page booted with, and a tab left open keeps them for days: in CCC-735,
    38 of 57 list_read gate samples came from one desktop tab loaded three
    days earlier, before the list reader existed, still reporting its
    background polls as list_read against a build that "contained" the fix.
    Pages send detail.page_t0 (navigation start, epoch ms); older list
    beacons carry start_nav_ms (read start, ms after navigation), which,
    with the read's wall time, gives a load time never earlier than the
    real one.
    """
    detail = row.get("detail") if isinstance(row, dict) else None
    if not isinstance(detail, dict):
        return None
    t0 = detail.get("page_t0")
    if isinstance(t0, (int, float)) and not isinstance(t0, bool) and math.isfinite(t0) and t0 > 0:
        try:
            return datetime.fromtimestamp(t0 / 1000.0, timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    nav = detail.get("start_nav_ms")
    ts = row.get("_ts")
    if (row.get("kind") in ("list_read", "list_poll", "list_fill") and ts is not None
            and isinstance(nav, (int, float)) and not isinstance(nav, bool)
            and math.isfinite(nav) and nav >= 0):
        wall = detail.get("wall_ms")
        if not isinstance(wall, (int, float)) or isinstance(wall, bool) or not math.isfinite(wall):
            wall = row.get("ms") if isinstance(row.get("ms"), (int, float)) else 0
        return ts - timedelta(milliseconds=nav + max(0, wall))
    return None


class _Deployed:
    """Memoised "does build B contain the fix" check."""

    def __init__(self, repo, commit):
        self.repo, self.commit, self.cache = repo, commit, {}
        rc, out = _git(repo, "show", "-s", "--format=%cI", commit) if commit else (1, "")
        self.commit_time = _parse_ts(out) if rc == 0 else None

    def __call__(self, row):
        if not self.commit:
            return True
        if self.commit_time and row.get("_ts") and row["_ts"] < self.commit_time:
            # Logged before the fix existed: no build could contain it. Skips
            # two git calls per old build (a 7-day window has ~190 builds).
            return False
        loaded = page_loaded_at(row)
        if (self.commit_time and loaded is not None
                and loaded < self.commit_time - timedelta(seconds=PAGE_SKEW_S)):
            # Measured by a page that booted before the fix: it runs the old
            # scripts whatever the server build says (CCC-735).
            return False
        build = str(row.get("build") or "")
        if build not in self.cache:
            self.cache[build] = self._verdict(build)
        mode = self.cache[build]
        if mode == "contains":
            return True
        if mode == "static-only":
            return bool(self.commit_time and row["_ts"] >= self.commit_time)
        return False

    def _verdict(self, build):
        if not build:
            return "unknown"
        rc, _ = _git(self.repo, "merge-base", "--is-ancestor", self.commit, build)
        if rc == 0:
            return "contains"
        rc, out = _git(self.repo, "diff", "--name-only", build, self.commit)
        if rc == 0 and out and all(p.startswith("static/") for p in out.splitlines()):
            return "static-only"
        return "missing"


def _parse_where(spec):
    """``key=a,b`` / ``key!=a,b`` -> (key, negate, {values})."""
    negate = "!=" in spec
    key, _, vals = spec.partition("!=" if negate else "=")
    if not key or not _:
        raise ValueError(f"bad --where {spec!r}: use key=value or key!=value")
    return key.strip(), negate, {v.strip() for v in vals.split(",")}


def _matches(row, wheres):
    detail = row.get("detail") if isinstance(row.get("detail"), dict) else {}
    for key, negate, vals in wheres:
        value = detail.get(key)
        hit = ("" if value is None else str(value)) in vals
        if hit == negate:
            return False
    return True


def _percentile(vals, pct):
    if not vals:
        return 0
    vals = sorted(vals)
    k = max(0, min(len(vals) - 1, math.ceil(pct / 100.0 * len(vals)) - 1))
    return vals[k]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--kind", required=True, help="perf-event kind, e.g. conv_open")
    ap.add_argument("--p95-ms", type=float, default=None)
    ap.add_argument("--p50-ms", type=float, default=None)
    ap.add_argument("--max-ms", type=float, default=None)
    ap.add_argument("--min-samples", type=int, default=20)
    ap.add_argument("--hours", type=float, default=24.0, help="look-back window")
    ap.add_argument("--exclude-status", action="append", default=[],
                    help="drop samples whose detail.status equals this (repeatable), "
                         "e.g. 304 for list reads that skipped the body")
    ap.add_argument("--where", action="append", default=[],
                    help="keep samples whose detail.KEY matches (repeatable): "
                         "KEY=a,b or KEY!=a,b, e.g. head=ready, target!=selection")
    ap.add_argument("--commit", default=os.environ.get("WT_GATE_COMMIT", ""),
                    help="only count samples measured on code containing this commit")
    ap.add_argument("--repo", default=os.environ.get("WT_GATE_REPO") or ".",
                    help="git repo for the deploy check")
    ap.add_argument("--events", default=str(DEFAULT_EVENTS))
    ap.add_argument("--steady-state", action="store_true",
                    help="count only calm-host samples: warmup=false, load1<=ncpu, "
                         ">=30 min after dashboard boot; prints included/excluded counts")
    args = ap.parse_args(argv)
    if args.p95_ms is None and args.p50_ms is None and args.max_ms is None:
        ap.error("give at least one budget: --p95-ms / --p50-ms / --max-ms")

    try:
        wheres = [_parse_where(w) for w in args.where]
    except ValueError as exc:
        ap.error(str(exc))
    since = datetime.now(timezone.utc) - timedelta(hours=args.hours)
    rows = [r for r in _read_rows(args.events, since, args.kind) if r.get("kind") == args.kind]
    excluded = {str(s) for s in args.exclude_status}
    if excluded:
        rows = [r for r in rows
                if str(((r.get("detail") or {}) if isinstance(r.get("detail"), dict) else {})
                       .get("status")) not in excluded]
    if wheres:
        rows = [r for r in rows if _matches(r, wheres)]
    deployed = _Deployed(args.repo, args.commit)
    counted = [r for r in rows if deployed(r)]
    steady_note = ""
    if args.steady_state:
        reasons = {}
        kept = []
        for r in counted:
            why = _steady_reason(r)
            if why:
                reasons[why] = reasons.get(why, 0) + 1
            else:
                kept.append(r)
        steady_note = (f"steady-state: {len(kept)} included, {len(counted) - len(kept)} "
                       "excluded (" + (", ".join(f"{k}={v}" for k, v in sorted(reasons.items()))
                                       or "none") + ")")
        counted = kept
    ms = [float(r.get("ms") or 0) for r in counted]

    label = f"{args.kind} over {args.hours:g}h" + (
        " where " + " ".join(args.where) if args.where else "")
    print(f"perf_gate: {label}: {len(rows)} samples, {len(counted)} on code with the fix"
          + (f" ({args.commit[:12]})" if args.commit else ""))
    if steady_note:
        print(f"perf_gate: {steady_note}")
    if len(counted) < args.min_samples:
        print(f"FAIL: need >= {args.min_samples} post-fix samples, have {len(counted)}. "
              "Deploy the fix (restart the dashboard for server changes; static/ changes "
              "need only a page reload), use the product to produce samples, then retry "
              "-- `wt defer` the ticket while they accumulate.")
        return 1
    stats = {"p50": _percentile(ms, 50), "p95": _percentile(ms, 95), "max": max(ms)}
    print("perf_gate: p50=%dms p95=%dms max=%dms" % (stats["p50"], stats["p95"], stats["max"]))
    failures = []
    for key, budget in (("p50", args.p50_ms), ("p95", args.p95_ms), ("max", args.max_ms)):
        if budget is not None and stats[key] > budget:
            failures.append(f"{key} {stats[key]:.0f}ms > budget {budget:.0f}ms")
    if failures:
        worst = sorted(counted, key=lambda r: -float(r.get("ms") or 0))[:5]
        print("FAIL: " + "; ".join(failures))
        for r in worst:
            print(f"  worst: {r.get('ts')} {r.get('ms')}ms warm={r.get('warm')} "
                  f"load1={r.get('load1')} conv={r.get('conv_id') or '-'}")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
