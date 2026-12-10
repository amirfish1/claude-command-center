"""Perf-event beacon sink + breach-pattern self-filing ticket checker.

Covers ccc_server/perf_events.py in isolation: state files are redirected
to a tempdir per test (never ~/.claude/command-center), and the `wt`
subprocess boundary is replaced with an in-memory fake so no real
WatchTower CLI is invoked. Fast / no server spawn — matches the rest of
tests/ (not tests/test_smoke.py).
"""

import json
import tempfile
import time
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import server  # noqa: F401 -- required so ccc_server.core's _core proxy can
                # resolve COMMAND_CENTER_STATE_DIR at perf_events import time.
from ccc_server import perf_events as pe


def _iso(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def _append_raw(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")


def _row(kind, ms, ts, threshold_ms, warm=False, conv_id="", boot_id="boot1"):
    return {
        "ts": _iso(ts),
        "kind": kind,
        "ms": ms,
        "boot_id": boot_id,
        "conv_id": conv_id,
        "warm": warm,
        "threshold_ms": threshold_ms,
        "breach": ms >= threshold_ms,
        "detail": None,
    }


class FakeWt:
    """Stand-in for the real `wt` CLI, injected via pe._WT_RUNNER."""

    def __init__(self):
        self.calls = []
        self.find_rc = 0
        self.find_status = "open"
        self.add_rc = 0
        self.add_ref = "CCC-501"
        self.tickets = []
        self.list_rc = 0

    def __call__(self, args, timeout):
        self.calls.append(list(args))
        if args[0] == "ls":
            status = args[args.index("--status") + 1]
            statuses = (status,)
            if status == "active":
                statuses = ("open", "in_progress", "in_review", "awaiting_answer")
            return (self.list_rc, json.dumps([
                ticket for ticket in self.tickets if ticket["status"] in statuses
            ]))
        if args[0] == "comment":
            return (0, "")
        if args[0] == "find":
            if self.find_rc != 0:
                return (self.find_rc, "")
            return (0, json.dumps({"status": self.find_status, "ref": args[1]}))
        if args[0] == "add":
            if self.add_rc != 0:
                return (self.add_rc, "")
            return (0, f"Filed ticket {self.add_ref}\n")
        return (1, "")


class PerfEventsTestBase(unittest.TestCase):
    def setUp(self):
        warmup = mock.patch.object(pe, "_PROCESS_STARTED_AT", time.time() - pe.WARMUP_S - 1)
        warmup.start()
        self.addCleanup(warmup.stop)
        # Self-filing is opt-in in production (CCC_PERF_TICKETS=1); tests that
        # exercise the filing path enable it explicitly here.
        enabled = mock.patch.object(pe, "_perf_tickets_enabled", lambda: True)
        enabled.start()
        self.addCleanup(enabled.stop)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._orig_override = pe._STATE_DIR_OVERRIDE
        pe._STATE_DIR_OVERRIDE = Path(self._tmp.name)
        self._orig_runner = pe._WT_RUNNER
        self.addCleanup(self._restore)

    def _restore(self):
        pe._STATE_DIR_OVERRIDE = self._orig_override
        pe._WT_RUNNER = self._orig_runner

    def events_path(self):
        return pe._events_path()


class TestRecordEvent(PerfEventsTestBase):
    def test_archive_load_cold_breach(self):
        with mock.patch.object(pe, "archive_is_warm", return_value=False):
            result = pe.record_event("archive_load", 6000)
        self.assertTrue(result["ok"])
        self.assertFalse(result["warm"])
        self.assertEqual(result["threshold_ms"], pe.ARCHIVE_COLD_MS)
        self.assertTrue(result["breach"])

        lines = self.events_path().read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(lines), 1)
        row = json.loads(lines[0])
        self.assertEqual(row["kind"], "archive_load")
        self.assertEqual(row["ms"], 6000)
        self.assertFalse(row["warm"])
        self.assertTrue(row["breach"])

    def test_automated_browser_sample_is_tagged_and_not_steady(self):
        # CCC-600: scripted empty-cache probes are not user experience.
        pe.record_event("list_read", 2500, automated=True)
        pe.record_event("list_read", 200)
        rows = [json.loads(line) for line in
                self.events_path().read_text(encoding="utf-8").splitlines()]
        self.assertTrue(rows[0]["automated"])
        self.assertNotIn("automated", rows[1])
        self.assertEqual(pe._exclusion_reason(rows[0]), "automated")

    def test_list_poll_is_a_sidebar_kind_with_its_own_budget(self):
        # Owner Q1416 (CCC-691): background refreshes have a 3 s budget.
        result = pe.record_event("list_poll", pe.LIST_POLL_MS + 1)
        self.assertEqual(result["threshold_ms"], pe.LIST_POLL_MS)
        self.assertTrue(result["breach"])
        self.assertFalse(pe.record_event("list_poll", 1500)["breach"])
        self.assertEqual(pe._perf_topic("list_poll"), "sidebar")
        self.assertEqual(pe._ticket_perf_topic({"title": "[perf] slow list poll: p95 4000ms"}), "sidebar")
        self.assertIn("list_poll_ms", pe.summarize()["thresholds"])

    def test_list_fill_is_recorded_but_never_self_filed(self):
        # Owner Q1223 (CCC-742): the full read behind a painted preview keeps
        # its own metric; the complete paint is gated as archive_load.
        result = pe.record_event("list_fill", pe.LIST_FILL_MS + 1)
        self.assertEqual(result["threshold_ms"], pe.LIST_FILL_MS)
        self.assertEqual(pe._perf_topic("list_fill"), "sidebar")
        self.assertIn("list_fill_ms", pe.summarize()["thresholds"])
        row = {"kind": "list_fill", "ms": 9000, "detail": {}}
        self.assertEqual(pe._alert_rows([row]), [])

    def test_fully_hidden_read_is_not_a_zero_ms_sample(self):
        row = {"kind": "list_read", "ms": 0, "detail": {"wall_ms": 900, "hidden_ms": 900}}
        self.assertEqual(pe._exclusion_reason(row), "hidden")
        self.assertEqual(pe._alert_rows([row]), [])
        self.assertEqual(pe._exclusion_reason(dict(row, ms=5)), "")

    def test_automated_breaches_never_file(self):
        rows = [{"kind": "archive_load", "ms": 20000, "threshold_ms": 5000, "breach": True,
                 "warmup": False, "load1": 1, "ncpu": 4, "up_s": 60, "automated": True}] * 3
        self.assertIsNone(pe.evaluate_breach_pattern(rows))
        human = [dict(r) for r in rows]
        for r in human:
            r.pop("automated")
        self.assertEqual(pe.evaluate_breach_pattern(human)["kind"], "archive_load")

    def test_archive_load_warm_no_breach(self):
        with mock.patch.object(pe, "archive_is_warm", return_value=True):
            result = pe.record_event("archive_load", 500, conv_id="c1", boot_id="b1")
        self.assertTrue(result["warm"])
        self.assertEqual(result["threshold_ms"], pe.ARCHIVE_WARM_MS)
        self.assertFalse(result["breach"])

    def test_conv_open_breach_ignores_warm(self):
        with mock.patch.object(pe, "archive_is_warm", return_value=True):
            result = pe.record_event("conv_open", pe.CONV_OPEN_MS + 1)
        # conv_open never reads as warm, regardless of archive_is_warm.
        self.assertFalse(result["warm"])
        self.assertTrue(result["breach"])

    def test_bad_kind_raises(self):
        with self.assertRaises(ValueError):
            pe.record_event("not_a_real_kind", 100)

    def test_tts_kinds_record_with_own_thresholds(self):
        start = pe.record_event("tts_start", pe.TTS_START_MS + 1,
                                detail={"cache": "none", "voice": "af_heart"})
        gap = pe.record_event("tts_gap", pe.TTS_GAP_MS - 1)
        self.assertEqual(start["threshold_ms"], pe.TTS_START_MS)
        self.assertTrue(start["breach"])
        self.assertEqual(gap["threshold_ms"], pe.TTS_GAP_MS)
        self.assertFalse(gap["breach"])
        rows = [json.loads(l) for l in self.events_path().read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["kind"] for r in rows], ["tts_start", "tts_gap"])
        self.assertEqual(rows[0]["detail"]["cache"], "none")

    def test_tts_breaches_never_self_file(self):
        # CCC-144 tracks the speaker kinds; repeated or extreme breaches must
        # not open a parallel perf ticket or a machine-saturation alert.
        now = time.time()
        rows = [_row("tts_start", 30000, now - i, pe.TTS_START_MS) for i in range(5)]
        rows += [dict(_row("tts_gap", 9000, now - i, pe.TTS_GAP_MS), load1=999, ncpu=1)
                 for i in range(5)]
        self.assertIsNone(pe.evaluate_breach_pattern(rows))
        self.assertIsNone(pe.evaluate_saturation(rows))

    def test_conv_open_cached_records_but_never_self_files(self):
        # CCC-143: the saved-copy paint is measured apart from conv_open
        # (click -> fresh render) and must not open its own perf ticket.
        verdict = pe.record_event("conv_open_cached", 40, conv_id="c1",
                                  detail={"age_ms": 5000})
        self.assertEqual(verdict["threshold_ms"], pe.CONV_OPEN_MS)
        rows = [json.loads(l) for l in self.events_path().read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["kind"] for r in rows], ["conv_open_cached"])
        now = time.time()
        breaches = [_row("conv_open_cached", 30000, now - i, pe.CONV_OPEN_MS) for i in range(5)]
        self.assertIsNone(pe.evaluate_breach_pattern(breaches))

    def test_non_numeric_ms_raises(self):
        with self.assertRaises(ValueError):
            pe.record_event("conv_open", "abc")

    def test_negative_ms_raises(self):
        with self.assertRaises(ValueError):
            pe.record_event("conv_open", -1)


class TestReadEvents(PerfEventsTestBase):
    def test_filters_by_since_and_skips_corrupt_lines(self):
        now = time.time()
        path = self.events_path()
        _append_raw(path, _row("conv_open", 1000, now - 3600, pe.CONV_OPEN_MS))
        with open(path, "a", encoding="utf-8") as f:
            f.write("{not valid json\n")
        _append_raw(path, _row("conv_open", 2000, now - 10, pe.CONV_OPEN_MS))

        events = pe.read_events(now - 60)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["ms"], 2000)

        events_all = pe.read_events(now - 7200)
        self.assertEqual(len(events_all), 2)

    def test_missing_file_returns_empty(self):
        self.assertEqual(pe.read_events(0), [])

    def test_app_samples_survive_the_main_sink_scrolling_past_its_tail(self):
        """A busy machine fills the 2 MB tail in an hour; app loads are kept apart."""
        now = time.time()
        pe.record_event("app_ready", 1800, detail={"app": "ski"})
        pe.record_event("app_freeze", 6000, detail={"app": "ski"})
        with mock.patch.object(pe, "_TAIL_READ_BYTES", 4096):
            filler = _row("conv_open", 100, now, pe.CONV_OPEN_MS)
            for _ in range(200):
                _append_raw(self.events_path(), filler)
            events = pe.read_events(now - 3600)
            apps = pe.summarize(hours=1)["apps"]
        kinds = [e["kind"] for e in events]
        # Each app row once, even though both files hold it.
        self.assertEqual(kinds.count("app_ready"), 1)
        self.assertEqual(kinds.count("app_freeze"), 1)
        self.assertEqual(apps["ski"]["count"], 1)
        self.assertEqual(apps["ski"]["freezes"], 1)

    def test_app_samples_are_not_doubled_while_still_in_the_tail(self):
        pe.record_event("app_ready", 900, detail={"app": "ski"})
        events = pe.read_events(time.time() - 60)
        self.assertEqual([e["kind"] for e in events], ["app_ready"])


class TestSummarize(PerfEventsTestBase):
    def test_percentiles_and_breaches(self):
        now = time.time()
        path = self.events_path()
        for ms in (100, 200, 300, 6000, 7000):
            _append_raw(path, _row("archive_load", ms, now - 60, pe.ARCHIVE_COLD_MS))

        summary = pe.summarize(hours=24, now=now)
        kind = summary["kinds"]["archive_load"]
        self.assertEqual(kind["count"], 5)
        self.assertEqual(kind["max"], 7000)
        self.assertEqual(kind["breaches"], 2)
        self.assertEqual(kind["p50"], 300)
        self.assertIn(kind["p95"], (6000, 7000))
        self.assertEqual(len(kind["worst"]), 5)
        self.assertEqual(kind["worst"][0]["ms"], 7000)
        self.assertEqual(summary["thresholds"]["archive_load_cold_ms"], pe.ARCHIVE_COLD_MS)
        self.assertIn("ticket", summary)

    def test_app_ready_is_budgeted_summarized_per_app_and_alertable(self):
        # An app page reports navigation -> fully ready (content drawn and
        # agent pane showing). Over the budget it is a breach, it is grouped
        # per app, and unlike view_switch it can file a ticket.
        # A calm machine: samples taken under saturation never file a ticket.
        calm = mock.patch.object(pe, "_machine_load", return_value=(0.5, 8))
        calm.start()
        self.addCleanup(calm.stop)
        fast = pe.record_event("app_ready", pe.APP_READY_MS - 200,
                               detail={"app": "trips", "content_ms": 80, "agent_ms": 700})
        self.assertTrue(fast["ok"])
        self.assertFalse(fast["breach"])
        for ms in (pe.APP_READY_MS + 500, pe.APP_READY_MS + 900):
            self.assertTrue(pe.record_event("app_ready", ms, detail={"app": "trips"})["breach"])
        pe.record_event("app_ready", 300, detail={"app": "notes"})

        summary = pe.summarize(hours=24)
        self.assertEqual(summary["thresholds"]["app_ready_ms"], pe.APP_READY_MS)
        self.assertEqual(summary["kinds"]["app_ready"]["count"], 4)
        self.assertEqual(summary["kinds"]["app_ready"]["worst"][0]["app"], "trips")
        self.assertEqual(summary["apps"]["trips"]["count"], 3)
        self.assertEqual(summary["apps"]["trips"]["breaches"], 2)
        self.assertEqual(summary["apps"]["notes"]["breaches"], 0)
        self.assertNotIn("worst", summary["apps"]["trips"])

        # A freeze is counted per app once it is long enough to feel like a hang.
        pe.record_event("app_freeze", pe.APP_FREEZE_MS - 500, detail={"app": "trips"})
        pe.record_event("app_freeze", pe.APP_FREEZE_MS + 2500, detail={"app": "trips"})
        summary = pe.summarize(hours=24)
        self.assertEqual(summary["thresholds"]["app_freeze_ms"], pe.APP_FREEZE_MS)
        self.assertEqual(summary["kinds"]["app_freeze"]["count"], 2)
        self.assertEqual(summary["apps"]["trips"]["freezes"], 1)
        self.assertEqual(summary["apps"]["trips"]["longest_freeze_ms"], pe.APP_FREEZE_MS + 2500)
        self.assertEqual(summary["apps"]["notes"]["freezes"], 0)

        self.assertNotIn("app_ready", pe._NO_SELF_FILE_KINDS)
        self.assertNotIn("app_freeze", pe._NO_SELF_FILE_KINDS)
        pattern = pe.evaluate_breach_pattern(pe.read_events(0))
        self.assertIsNotNone(pattern)
        self.assertEqual(pattern["kind"], "app_ready")

    def test_dash_boot_is_its_own_gated_topic(self):
        # Dashboard startup is measured on its own (CCC-696): a slow startup
        # breaches dash_boot and files under its own topic, not the sidebar
        # list investigation.
        calm = mock.patch.object(pe, "_machine_load", return_value=(0.5, 8))
        calm.start()
        self.addCleanup(calm.stop)
        self.assertFalse(pe.record_event("dash_boot", pe.DASH_BOOT_MS - 500,
                                         detail={"scripts": 92})["breach"])
        for ms in (pe.DASH_BOOT_MS + 400, pe.DASH_BOOT_MS + 900):
            self.assertTrue(pe.record_event("dash_boot", ms)["breach"])
        summary = pe.summarize(hours=24)
        self.assertEqual(summary["thresholds"]["dash_boot_ms"], pe.DASH_BOOT_MS)
        self.assertEqual(summary["kinds"]["dash_boot"]["count"], 3)
        self.assertEqual(pe._perf_topic("dash_boot"), "dash_boot")
        self.assertEqual(pe._ticket_perf_topic(
            {"title": "Dashboard startup", "note": "x\nPerformance topic: dash_boot\n"}), "dash_boot")
        pattern = pe.evaluate_breach_pattern(pe.read_events(0))
        self.assertEqual(pattern["kind"], "dash_boot")

    def test_popout_dash_boot_is_not_startup(self):
        # CCC-727: an app's agent pane (a framed conversation popout) calls
        # the list only after a user action, here a send 130 s after it
        # opened. That is reading time, not dashboard startup: it must not
        # file or count toward dash_boot, in the server or in perf_gate.
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
        import perf_gate
        calm = mock.patch.object(pe, "_machine_load", return_value=(0.5, 8))
        calm.start()
        self.addCleanup(calm.stop)
        for detail in ({"framed": True, "client": "ios-app", "scripts": 4},
                       {"popout": "conversation"}, {"popout": "groupchat"}):
            self.assertTrue(pe.record_event("dash_boot", 130835, detail=detail)["breach"])
        rows = pe.read_events(0)
        self.assertEqual(len(rows), 3)
        for row in rows:
            self.assertEqual(pe._exclusion_reason(row), "popout")
            self.assertEqual(perf_gate._steady_reason(row), "popout")
        self.assertIsNone(pe.evaluate_breach_pattern(rows))
        # A flow popout boots its list at startup, and other kinds keep the
        # framed field without being excluded.
        flow = {"kind": "dash_boot", "ms": 9000, "detail": {"popout": "flow"}}
        self.assertEqual(pe._exclusion_reason(flow), "")
        self.assertEqual(perf_gate._steady_reason(flow), "")
        framed_open = {"kind": "conv_open", "ms": 9000, "detail": {"framed": True}}
        self.assertEqual(pe._exclusion_reason(framed_open), "")
        # Real dashboard boots still file.
        for ms in (pe.DASH_BOOT_MS + 400, pe.DASH_BOOT_MS + 900):
            pe.record_event("dash_boot", ms, detail={"client": "ios-app"})
        pattern = pe.evaluate_breach_pattern(pe.read_events(0))
        self.assertEqual(pattern["kind"], "dash_boot")
        self.assertEqual(pattern["count"], 2)

    def test_app_open_dash_boot_is_not_startup(self):
        # CCC-751: a page loaded on an open app holds its sidebar list read
        # until the app closes. The client subtracts the covered time
        # (covered_ms) and that row still counts; a call made while the app
        # still covered the dashboard (app_open) had nobody waiting and must
        # not file or count, in the server or in perf_gate.
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
        import perf_gate
        calm = mock.patch.object(pe, "_machine_load", return_value=(0.5, 8))
        calm.start()
        self.addCleanup(calm.stop)
        for ms in (pe.DASH_BOOT_MS + 400, pe.DASH_BOOT_MS + 900):
            pe.record_event("dash_boot", ms, detail={"client": "desktop", "app_open": True,
                                                     "covered_ms": 3419000})
        rows = pe.read_events(0)
        for row in rows:
            self.assertEqual(pe._exclusion_reason(row), "app_open")
            self.assertEqual(perf_gate._steady_reason(row), "app_open")
        self.assertIsNone(pe.evaluate_breach_pattern(rows))
        # A boot timed from the click that left the app still counts, and
        # app_open only marks dash_boot.
        left = {"kind": "dash_boot", "ms": 9000, "detail": {"covered_ms": 3419000}}
        self.assertEqual(pe._exclusion_reason(left), "")
        self.assertEqual(perf_gate._steady_reason(left), "")
        self.assertEqual(perf_gate._steady_reason(
            {"kind": "conv_open", "ms": 9000, "detail": {"app_open": True}}), "")
        for ms in (pe.DASH_BOOT_MS + 400, pe.DASH_BOOT_MS + 900):
            pe.record_event("dash_boot", ms, detail={"client": "desktop", "covered_ms": 5000})
        pattern = pe.evaluate_breach_pattern(pe.read_events(0))
        self.assertEqual(pattern["kind"], "dash_boot")
        self.assertEqual(pattern["count"], 2)

    def test_hours_clamped(self):
        summary = pe.summarize(hours=99999)
        self.assertEqual(summary["hours"], 720)
        summary2 = pe.summarize(hours=0)
        self.assertEqual(summary2["hours"], 1)


class TestEvaluateBreachPattern(PerfEventsTestBase):
    def test_no_pattern_returns_none(self):
        now = time.time()
        events = [_row("conv_open", 100, now, pe.CONV_OPEN_MS)]
        self.assertIsNone(pe.evaluate_breach_pattern(events))

    def test_two_breaches_qualify(self):
        now = time.time()
        events = [
            _row("conv_open", 6000, now, pe.CONV_OPEN_MS),
            _row("conv_open", 5500, now, pe.CONV_OPEN_MS),
            _row("conv_open", 100, now, pe.CONV_OPEN_MS),
        ]
        pattern = pe.evaluate_breach_pattern(events)
        self.assertIsNotNone(pattern)
        self.assertEqual(pattern["kind"], "conv_open")
        self.assertEqual(pattern["count"], 3)

    def test_single_3x_sample_qualifies(self):
        now = time.time()
        events = [_row("archive_load", 16000, now, pe.ARCHIVE_COLD_MS)]
        pattern = pe.evaluate_breach_pattern(events)
        self.assertIsNotNone(pattern)
        self.assertEqual(pattern["kind"], "archive_load")

    def test_single_2x_sample_no_longer_qualifies(self):
        # The single-sample bar moved to 3x (CCC-1154): a lone 2x sample
        # still counts toward the >=2-breaches rule but does not file alone.
        now = time.time()
        events = [_row("archive_load", 11000, now, pe.ARCHIVE_COLD_MS)]
        self.assertIsNone(pe.evaluate_breach_pattern(events))

    def test_picks_worse_p95_between_qualifying_kinds(self):
        now = time.time()
        events = [
            _row("conv_open", 6000, now, pe.CONV_OPEN_MS),
            _row("conv_open", 6100, now, pe.CONV_OPEN_MS),
            _row("archive_load", 50000, now, pe.ARCHIVE_COLD_MS),
        ]
        pattern = pe.evaluate_breach_pattern(events)
        self.assertEqual(pattern["kind"], "archive_load")


class TestPerfTicketCheckOnce(PerfEventsTestBase):
    def _seed_breach(self, now, kind="archive_load"):
        path = self.events_path()
        threshold = pe.ARCHIVE_COLD_MS if kind == "archive_load" else pe.CONV_OPEN_MS
        _append_raw(path, _row(kind, threshold * 3, now - 60, threshold))
        _append_raw(path, _row(kind, threshold * 2, now - 30, threshold))

    def test_no_data_is_ok(self):
        result = pe.perf_ticket_check_once(now=time.time())
        self.assertEqual(result, "ok")

    def test_filing_disabled_returns_without_wt_call(self):
        now = time.time()
        self._seed_breach(now)
        fake = FakeWt()
        pe._WT_RUNNER = fake
        with mock.patch.object(pe, "_perf_tickets_enabled", lambda: False):
            result = pe.perf_ticket_check_once(now=now)
        self.assertEqual(result, "disabled")
        self.assertFalse(fake.calls)

    def test_stale_breach_does_not_file_a_new_ticket(self):
        now = time.time()
        threshold = pe.CONV_OPEN_MS
        path = self.events_path()
        _append_raw(path, _row("conv_open", threshold * 3, now - 7200, threshold))
        _append_raw(path, _row("conv_open", threshold * 2, now - 7100, threshold))
        fake = FakeWt()
        pe._WT_RUNNER = fake

        result = pe.perf_ticket_check_once(now=now)

        self.assertEqual(result, "ok")
        self.assertFalse(any(call[0] == "add" for call in fake.calls))

    def test_files_ticket_then_dedupes_same_day(self):
        now = time.time()
        self._seed_breach(now)
        fake = FakeWt()
        pe._WT_RUNNER = fake

        result = pe.perf_ticket_check_once(now=now)
        self.assertEqual(result, f"filed:{fake.add_ref}")
        state = pe._load_ticket_state()
        self.assertEqual(state["last_ref"], fake.add_ref)
        self.assertEqual(state["last_status"], "open")

        add_calls = [c for c in fake.calls if c[0] == "add"]
        self.assertEqual(len(add_calls), 1)

        # Second check later the same UTC day must not file again, even
        # though the breach pattern is still present.
        fake.find_status = "in_progress"
        result2 = pe.perf_ticket_check_once(now=now + 5)
        self.assertEqual(result2, "already-filed-today")
        add_calls_after = [c for c in fake.calls if c[0] == "add"]
        self.assertEqual(len(add_calls_after), 1, "must not file a second time same day")

    def test_open_ticket_suppresses_refiling_next_day(self):
        now = time.time()
        self._seed_breach(now)
        fake = FakeWt()
        pe._WT_RUNNER = fake
        first = pe.perf_ticket_check_once(now=now)
        self.assertTrue(first.startswith("filed:"))

        next_day = now + 86400
        self._seed_breach(next_day)
        fake.find_status = "in_progress"
        result = pe.perf_ticket_check_once(now=next_day)
        self.assertEqual(result, "open-ticket-exists")
        add_calls = [c for c in fake.calls if c[0] == "add"]
        self.assertEqual(len(add_calls), 1, "an open prior ticket must suppress refiling")

    def test_closed_ticket_regression_refiles_with_note(self):
        now = time.time()
        self._seed_breach(now)
        fake = FakeWt()
        pe._WT_RUNNER = fake
        first = pe.perf_ticket_check_once(now=now)
        self.assertTrue(first.startswith("filed:"))
        first_ref = first.split(":", 1)[1]

        next_day = now + 86400
        self._seed_breach(next_day)
        fake.find_status = "closed"
        fake.add_ref = "CCC-777"
        result = pe.perf_ticket_check_once(now=next_day)
        self.assertEqual(result, "filed:CCC-777")

        add_calls = [c for c in fake.calls if c[0] == "add"]
        self.assertEqual(len(add_calls), 2)
        note = add_calls[-1][add_calls[-1].index("--note") + 1]
        self.assertIn("Previous closed alert for this metric", note)
        self.assertIn(first_ref, note)

    def test_wt_unavailable(self):
        now = time.time()
        self._seed_breach(now)
        fake = FakeWt()
        fake.add_rc = 127
        pe._WT_RUNNER = fake
        result = pe.perf_ticket_check_once(now=now)
        self.assertEqual(result, "wt-unavailable")

    def test_waiting_and_review_tickets_suppress_next_day_alerts(self):
        for status in ("awaiting_answer", "in_review"):
            with self.subTest(status=status):
                now = time.time()
                pe._save_ticket_state({"last_ref": "CCC-500", "last_kind": "archive_load",
                                       "last_status": status,
                                       "last_filed_date": "2000-01-01"})
                self._seed_breach(now)
                fake = FakeWt()
                fake.find_status = status
                pe._WT_RUNNER = fake
                self.assertEqual(pe.perf_ticket_check_once(now), "open-ticket-exists")
                self.assertFalse(any(c[0] == "add" for c in fake.calls))

    def test_adopts_primary_sidebar_investigation_and_throttles_evidence(self):
        now = time.time()
        self._seed_breach(now)
        fake = FakeWt()
        fake.tickets = [
            {"ref": "CCC-502", "status": "awaiting_answer",
             "title": "[perf] slow list read: p95 4000ms", "created_at": "2000-01-01"},
            {"ref": "CCC-500", "status": "in_progress",
             "title": "[deep pilot] Session-list refresh: scale with recent sessions",
             "created_at": "2000-01-02"},
        ]
        pe._WT_RUNNER = fake
        self.assertEqual(pe.perf_ticket_check_once(now), "open-ticket-exists")
        self.assertEqual(pe._load_ticket_state()["topics"]["sidebar"]["last_ref"], "CCC-500")
        self.assertEqual(pe.perf_ticket_check_once(now + 1), "open-ticket-exists")
        comments = [c for c in fake.calls if c[0] == "comment"]
        self.assertEqual(len(comments), 1)
        self.assertEqual(comments[0][1], "CCC-500")
        self.assertIn("kind=archive_load", comments[0][2])
        later = now + pe._PERF_TICKET_UPDATE_S + 1
        self._seed_breach(later)
        self.assertEqual(pe.perf_ticket_check_once(later), "open-ticket-exists")
        self.assertEqual(len([c for c in fake.calls if c[0] == "comment"]), 2)
        self.assertFalse(any(c[0] == "add" for c in fake.calls))

    def test_state_loss_still_finds_other_sidebar_metric_in_queue(self):
        now = time.time()
        self._seed_breach(now)
        fake = FakeWt()
        fake.tickets = [{"ref": "CCC-500", "status": "in_review",
                         "title": "[perf] slow list read: p95 4000ms"}]
        pe._WT_RUNNER = fake
        self.assertEqual(pe.perf_ticket_check_once(now), "open-ticket-exists")
        self.assertFalse(any(c[0] == "add" for c in fake.calls))

    def test_release_wait_reuses_topic_until_it_closes(self):
        now = time.time()
        self._seed_breach(now)
        fake = FakeWt()
        owner = {"ref": "CCC-500", "status": "awaiting_release",
                 "title": "[perf] slow list read: p95 4000ms"}
        fake.tickets = [owner]
        pe._WT_RUNNER = fake

        self.assertEqual(pe.perf_ticket_check_once(now), "open-ticket-exists")
        comment = next(call for call in fake.calls if call[0] == "comment")
        self.assertEqual(comment[1], owner["ref"])
        self.assertIn("kind=archive_load", comment[2])
        self.assertFalse(any(call[0] == "add" for call in fake.calls))

        owner["status"] = fake.find_status = "closed"
        later = now + pe._PERF_TICKET_UPDATE_S
        self._seed_breach(later)
        self.assertEqual(pe.perf_ticket_check_once(later), "filed:CCC-501")

    def test_unrelated_topic_does_not_suppress_sidebar_alert(self):
        now = time.time()
        self._seed_breach(now)
        fake = FakeWt()
        fake.tickets = [{"ref": "CCC-500", "status": "open",
                         "title": "[deep pilot] Opening a session: under 1s"}]
        pe._WT_RUNNER = fake
        self.assertEqual(pe.perf_ticket_check_once(now), "filed:CCC-501")
        add = next(c for c in fake.calls if c[0] == "add")
        self.assertEqual(add[add.index("--depth") + 1], "deep")
        self.assertIn("ccc-perf:sidebar:", add[add.index("--dedupe-key") + 1])
        self.assertIn("Performance topic: sidebar", add[add.index("--note") + 1])

    def test_queue_lookup_failure_cannot_create_another_ticket(self):
        now = time.time()
        self._seed_breach(now)
        fake = FakeWt()
        fake.list_rc = 1
        pe._WT_RUNNER = fake
        self.assertEqual(pe.perf_ticket_check_once(now), "wt-unavailable")
        self.assertFalse(any(c[0] == "add" for c in fake.calls))

    def test_topics_can_file_independently_on_the_same_day(self):
        now = time.time()
        fake = FakeWt()
        pe._WT_RUNNER = fake
        self._seed_breach(now)
        self.assertEqual(pe.perf_ticket_check_once(now), "filed:CCC-501")
        self.events_path().unlink()
        self._seed_breach(now, "conv_open")
        fake.add_ref = "CCC-502"
        self.assertEqual(pe.perf_ticket_check_once(now), "filed:CCC-502")
        topics = pe._load_ticket_state()["topics"]
        self.assertEqual(topics["sidebar"]["last_ref"], "CCC-501")
        self.assertEqual(topics["conv_open"]["last_ref"], "CCC-502")

    def test_new_topic_marker_survives_a_ticket_rename(self):
        now = time.time()
        self._seed_breach(now)
        fake = FakeWt()
        fake.tickets = [{"ref": "CCC-500", "status": "awaiting_answer",
                         "title": "Investigate the startup delay",
                         "note": "Performance topic: sidebar\nEvidence follows."}]
        pe._WT_RUNNER = fake
        self.assertEqual(pe.perf_ticket_check_once(now), "open-ticket-exists")
        self.assertFalse(any(c[0] == "add" for c in fake.calls))

    def test_adopted_sidebar_owner_does_not_block_conversation_alert(self):
        now = time.time()
        self._seed_breach(now)
        fake = FakeWt()
        fake.tickets = [{"ref": "CCC-500", "status": "open",
                         "title": "[deep pilot] Session-list refresh: recent sessions"}]
        pe._WT_RUNNER = fake
        self.assertEqual(pe.perf_ticket_check_once(now), "open-ticket-exists")
        self.events_path().unlink()
        self._seed_breach(now, "conv_open")
        self.assertEqual(pe.perf_ticket_check_once(now), "filed:CCC-501")

    def test_bad_queue_json_cannot_create_another_ticket(self):
        now = time.time()
        self._seed_breach(now)
        calls = []

        def runner(args, timeout):
            calls.append(list(args))
            return (0, '{"error": "not a ticket list"}')

        pe._WT_RUNNER = runner
        self.assertEqual(pe.perf_ticket_check_once(now), "wt-unavailable")
        self.assertFalse(any(c[0] == "add" for c in calls))
        state = pe._load_ticket_state()
        self.assertNotIn("last_ref", state)


class TestWarmupSuppression(PerfEventsTestBase):
    """Samples recorded inside the post-boot warmup window are real data but
    archive stalls must still alert, using the cold-load budget."""

    def test_record_event_stamps_warmup_flag(self):
        with mock.patch.object(pe, "_PROCESS_STARTED_AT", time.time()):
            pe.record_event("archive_load", 300, detail={"since_nav_ms": 400})
        row = json.loads(self.events_path().read_text().strip())
        self.assertTrue(row["warmup"])

    def test_record_event_clears_warmup_after_window(self):
        with mock.patch.object(
            pe, "_PROCESS_STARTED_AT", time.time() - pe.WARMUP_S - 1
        ):
            pe.record_event("conv_open", 100)
        row = json.loads(self.events_path().read_text().strip())
        self.assertFalse(row["warmup"])

    def test_startup_archive_uses_cold_budget(self):
        with mock.patch.object(pe, "_PROCESS_STARTED_AT", time.time()), mock.patch.object(
            pe, "archive_is_warm", return_value=True
        ):
            result = pe.record_event("archive_load", 3200)
        self.assertTrue(result["warmup"])
        self.assertEqual(result["threshold_ms"], pe.ARCHIVE_COLD_MS)
        self.assertFalse(result["breach"])

    def test_historical_startup_rows_use_cold_budget(self):
        row = _row("archive_load", 3200, time.time(), pe.ARCHIVE_WARM_MS)
        row["warmup"] = True
        self.assertIsNone(pe.evaluate_breach_pattern([row, dict(row)]))
        row["ms"] = 6000
        self.assertIsNotNone(pe.evaluate_breach_pattern([row, dict(row)]))
        self.assertEqual(row["threshold_ms"], pe.ARCHIVE_WARM_MS)
        row["threshold_ms"] = 8000
        row["breach"] = False
        self.assertIsNotNone(pe.evaluate_breach_pattern([row, dict(row)]))

    def test_extreme_startup_archive_files_ticket(self):
        now = time.time()
        row = _row("archive_load", 99238, now - 60, pe.ARCHIVE_WARM_MS)
        row.update(warmup=True, up_s=109)
        _append_raw(self.events_path(), row)
        for i in range(9):
            _append_raw(self.events_path(), _row("archive_load", 461, now - 3601 - i, pe.ARCHIVE_COLD_MS))
        pe._save_ticket_state({"topics": {"sidebar": {
            "last_ref": "CCC-123", "last_kind": "list_poll", "last_filed_date": "2020-01-01",
        }}})
        fake = FakeWt()
        fake.find_status = "closed"
        pe._WT_RUNNER = fake
        self.assertEqual(pe.perf_ticket_check_once(now=now), "filed:CCC-501")
        add = next(call for call in fake.calls if call[0] == "add")
        title = add[add.index("--title") + 1]
        note = add[add.index("--note") + 1]
        trigger = f"99238ms against a {pe.ARCHIVE_COLD_MS}ms budget"
        self.assertIn(trigger, title)
        self.assertIn(trigger, note)
        self.assertIn("count=9 p50=461ms p95=461ms", note)
        self.assertIn("outside the steady-state statistics (warmup)", note)
        self.assertNotIn("CCC-123", note)

    def test_startup_conversation_still_suppressed(self):
        row = _row("conv_open", 30000, time.time(), pe.CONV_OPEN_MS)
        row["warmup"] = True
        self.assertIsNone(pe.evaluate_breach_pattern([row]))


class TestSteadyStateTicketStats(PerfEventsTestBase):
    """CCC-168: the filed p95 counts only warmup=false, load1<=ncpu samples
    taken >= BOOT_EXCLUDE_S after a dashboard boot; the rest are reported."""

    def _live(self, ms, ts, **extra):
        row = _row("live_build", ms, ts, pe.LIVE_BUILD_MS)
        row.update({"warmup": False, "load1": 4.0, "ncpu": 16, "up_s": 7200})
        row.update(extra)
        return row

    def test_record_event_stamps_uptime(self):
        pe.record_event("live_build", 100)
        row = json.loads(self.events_path().read_text().strip())
        self.assertGreaterEqual(row["up_s"], pe.WARMUP_S)

    def test_hot_and_near_boot_breaches_do_not_file(self):
        now = time.time()
        path = self.events_path()
        for i in range(20):
            _append_raw(path, self._live(1000, now - 300 - i))
        for i in range(10):
            _append_raw(path, self._live(7000, now - 60 - i, load1=20.0))
            _append_raw(path, self._live(7000, now - 30 - i, up_s=600))
        fake = FakeWt()
        pe._WT_RUNNER = fake
        result = pe.perf_ticket_check_once(now=now)
        self.assertFalse(result.startswith("filed:"), result)
        self.assertFalse(any(call[0] == "add" for call in fake.calls))

    def test_steady_breach_files_with_excluded_summary(self):
        now = time.time()
        path = self.events_path()
        for i in range(10):
            _append_raw(path, self._live(5000, now - 60 - i))
        for i in range(4):
            _append_raw(path, self._live(9000, now - 30 - i, load1=20.0))
        _append_raw(path, self._live(8000, now - 20, up_s=60))
        fake = FakeWt()
        pe._WT_RUNNER = fake
        self.assertEqual(pe.perf_ticket_check_once(now=now), "filed:CCC-501")
        add = [c for c in fake.calls if c[0] == "add"][0]
        title = add[add.index("--title") + 1]
        note = add[add.index("--note") + 1]
        self.assertIn("p95 5000ms over 10 samples", title)
        self.assertIn("Excluded: 5 samples, p95=9000ms", note)
        self.assertIn("load1>ncpu=4 near-boot=1", note)

    def test_extreme_sample_still_files(self):
        now = time.time()
        path = self.events_path()
        for i in range(20):
            _append_raw(path, self._live(500, now - 300 - i))
        _append_raw(path, self._live(pe.LIVE_BUILD_MS * 4, now - 30))
        fake = FakeWt()
        pe._WT_RUNNER = fake
        self.assertEqual(pe.perf_ticket_check_once(now=now), "filed:CCC-501")


if __name__ == "__main__":
    unittest.main()


class TestArchiveWarmLedger(PerfEventsTestBase):
    """Warm means: a build landed BEFORE the page started and within the
    warm window. A build the page itself triggered must not count."""

    def setUp(self):
        super().setUp()
        with pe._ARCHIVE_BUILD_LOCK:
            pe._ARCHIVE_BUILD_TS.clear()

    def test_no_builds_is_cold(self):
        self.assertFalse(pe.archive_is_warm(page_start_ts=1000.0, now=1010.0))

    def test_build_before_page_start_is_warm(self):
        pe.note_archive_build(900.0)
        self.assertTrue(pe.archive_is_warm(page_start_ts=1000.0, now=1010.0))

    def test_build_during_page_load_does_not_count(self):
        pe.note_archive_build(1005.0)  # the page's own cold scan finishing
        self.assertFalse(pe.archive_is_warm(page_start_ts=1000.0, now=1010.0))

    def test_build_older_than_window_is_cold(self):
        pe.note_archive_build(1000.0 - pe.WARM_WINDOW_S - 1)
        self.assertFalse(pe.archive_is_warm(page_start_ts=1000.0, now=1010.0))

    def test_record_event_derives_page_start_from_since_nav_ms(self):
        now = time.time()
        pe.note_archive_build(now - 30)  # 30s ago, i.e. before the page began
        # Page has been loading for 6s of archive time / 8s since navigation:
        # the build 30s ago predates it -> warm -> 1000ms threshold -> breach.
        res = pe.record_event("archive_load", 6000, detail={"since_nav_ms": 8000})
        self.assertTrue(res["warm"])
        self.assertTrue(res["breach"])
        # A build 2s ago happened during this page load -> must not flip warm
        # on a page that started 8s ago when no earlier build exists.
        with pe._ARCHIVE_BUILD_LOCK:
            pe._ARCHIVE_BUILD_TS.clear()
        pe.note_archive_build(now - 2)
        res = pe.record_event("archive_load", 6000, detail={"since_nav_ms": 8000})
        self.assertFalse(res["warm"])
        self.assertTrue(res["breach"])  # 6000 >= cold 5000


class TestTicketFilingRobustness(PerfEventsTestBase):
    """`wt add` prints FILED then dispatches a worker, which can outlive the
    subprocess timeout. The ticket exists either way; dedupe must arm."""

    def _seed_pattern(self):
        now = time.time()
        _append_raw(pe._events_path(), _row("archive_load", 112000, now - 60, 5000))

    def test_timeout_with_partial_output_still_records_ref(self):
        self._seed_pattern()
        calls = []
        def runner(args, timeout):
            calls.append(list(args))
            if args[0] == "ls":
                return (0, "[]")
            if args[0] == "add":
                return (pe._WT_TIMEOUT_RC, "FILED: CCC-77  [perf] slow archive load\n")
            return (1, "")
        with mock.patch.object(pe, "_WT_RUNNER", runner):
            self.assertEqual(pe.perf_ticket_check_once(), "filed:CCC-77")
            self.assertEqual(pe.perf_ticket_check_once(), "already-filed-today")
        self.assertEqual(pe._load_ticket_state()["last_ref"], "CCC-77")
        self.assertEqual(sum(1 for c in calls if c[0] == "add"), 1)

    def test_timeout_without_output_still_arms_same_day_dedupe(self):
        self._seed_pattern()
        def runner(args, timeout):
            if args[0] == "ls":
                return (0, "[]")
            return (pe._WT_TIMEOUT_RC, "") if args[0] == "add" else (1, "")
        with mock.patch.object(pe, "_WT_RUNNER", runner):
            self.assertEqual(pe.perf_ticket_check_once(), "filed:?")
            self.assertEqual(pe.perf_ticket_check_once(), "already-filed-today")

    def test_clean_failure_does_not_arm_dedupe(self):
        self._seed_pattern()
        def runner(args, timeout):
            if args[0] == "ls":
                return (0, "[]")
            return (1, "") if args[0] == "add" else (1, "")
        with mock.patch.object(pe, "_WT_RUNNER", runner):
            self.assertEqual(pe.perf_ticket_check_once(), "error")
            self.assertEqual(pe.perf_ticket_check_once(), "error")
        self.assertIsNone(pe._load_ticket_state().get("last_filed_date"))

    def test_add_uses_long_timeout(self):
        self._seed_pattern()
        seen = {}
        def runner(args, timeout):
            if args[0] == "ls":
                return (0, "[]")
            if args[0] == "add":
                seen["timeout"] = timeout
                return (0, "FILED: CCC-78  x")
            return (1, "")
        with mock.patch.object(pe, "_WT_RUNNER", runner):
            pe.perf_ticket_check_once()
        self.assertGreaterEqual(seen["timeout"], 120)


class TestSaturationDowngrade(PerfEventsTestBase):
    """CCC-1154 (B): breaches recorded while the machine was saturated are
    downgraded — they don't qualify a per-kind perf ticket, but roll up into
    ONE explicit 'machine saturated' alert so the overload stays visible."""

    def _saturated_row(self, kind, ms, ts, threshold_ms, load1=50.0, ncpu=8):
        row = _row(kind, ms, ts, threshold_ms)
        row["load1"] = load1
        row["ncpu"] = ncpu
        return row

    def test_record_event_stamps_load(self):
        with mock.patch.object(pe, "_machine_load", return_value=(42.0, 8)):
            result = pe.record_event("conv_open", 100)
        self.assertTrue(result["saturated"])
        row = json.loads(self.events_path().read_text().strip())
        self.assertEqual(row["load1"], 42.0)
        self.assertEqual(row["ncpu"], 8)

    def test_record_event_saturated_false_under_normal_load(self):
        with mock.patch.object(pe, "_machine_load", return_value=(3.0, 8)):
            result = pe.record_event("conv_open", 100)
        self.assertFalse(result["saturated"])

    def test_saturated_breaches_dont_qualify(self):
        now = time.time()
        events = [
            self._saturated_row("conv_open", 6000, now, pe.CONV_OPEN_MS),
            self._saturated_row("conv_open", 6500, now, pe.CONV_OPEN_MS),
            self._saturated_row("conv_open", 7000, now, pe.CONV_OPEN_MS),
        ]
        self.assertIsNone(pe.evaluate_breach_pattern(events))

    def test_saturated_single_3x_still_qualifies(self):
        # Condition (2): a single >=3x sample files even under saturation.
        now = time.time()
        events = [
            self._saturated_row(
                "archive_load", 16000, now, pe.ARCHIVE_COLD_MS, load1=20.0
            )
        ]
        pattern = pe.evaluate_breach_pattern(events)
        self.assertIsNotNone(pattern)
        self.assertEqual(pattern["kind"], "archive_load")

    def test_grossly_saturated_single_3x_does_not_qualify(self):
        # CCC-39: load1 ~173 on 8 cores stalled every endpoint; a lone 40s
        # conv_open then is machine contention, not a CCC regression.
        now = time.time()
        row = self._saturated_row(
            "conv_open", 40844, now, pe.CONV_OPEN_MS, load1=172.9
        )
        self.assertIsNone(pe.evaluate_breach_pattern([row]))
        sat = pe.evaluate_saturation([row])
        self.assertIsNotNone(sat)
        self.assertEqual(sat["count"], 1)

    def test_heavy_load_single_3x_does_not_qualify(self):
        # CCC-1263: load1 ~67 on 10 cores (6.7/core) is host overload; a
        # 9s warm archive_load then must not file a per-kind ticket.
        now = time.time()
        row = self._saturated_row(
            "archive_load", 9211, now, pe.ARCHIVE_WARM_MS, load1=67.0
        )
        self.assertIsNone(pe.evaluate_breach_pattern([row]))

    def test_one_clean_plus_saturated_does_not_qualify(self):
        now = time.time()
        events = [
            _row("conv_open", 6000, now, pe.CONV_OPEN_MS),  # clean breach
            self._saturated_row("conv_open", 6500, now, pe.CONV_OPEN_MS),
            self._saturated_row("conv_open", 7000, now, pe.CONV_OPEN_MS),
        ]
        self.assertIsNone(pe.evaluate_breach_pattern(events))

    def test_warmup_saturated_archive_files_saturation_alert(self):
        now = time.time()
        row = self._saturated_row("archive_load", 6000, now, pe.ARCHIVE_COLD_MS)
        row["warmup"] = True
        _append_raw(self.events_path(), row)
        _append_raw(self.events_path(), dict(row))
        fake = FakeWt()
        pe._WT_RUNNER = fake
        self.assertEqual(pe.perf_ticket_check_once(now=now), "saturated-filed:CCC-501")
        self.assertTrue(any(call[0] == "add" for call in fake.calls))

    def _seed_saturated_breaches(self, now):
        path = self.events_path()
        _append_raw(
            path,
            self._saturated_row("archive_load", 9000, now - 60, pe.ARCHIVE_COLD_MS),
        )
        _append_raw(
            path,
            self._saturated_row("conv_open", 8000, now - 30, pe.CONV_OPEN_MS),
        )

    def test_saturated_breaches_file_one_machine_ticket(self):
        now = time.time()
        self._seed_saturated_breaches(now)
        fake = FakeWt()
        pe._WT_RUNNER = fake

        result = pe.perf_ticket_check_once(now=now)

        self.assertEqual(result, f"saturated-filed:{fake.add_ref}")
        add_calls = [c for c in fake.calls if c[0] == "add"]
        self.assertEqual(len(add_calls), 1)
        add = add_calls[0]
        title = add[add.index("--title") + 1]
        self.assertIn("machine saturated", title)
        self.assertIn("load", title)
        self.assertEqual(add[add.index("--priority") + 1], "p2")
        note = add[add.index("--note") + 1]
        self.assertIn("downgraded", note)
        state = pe._load_ticket_state()
        self.assertEqual(state["sat_ref"], fake.add_ref)
        self.assertEqual(state["sat_status"], "open")

    def test_open_saturation_ticket_refreshes_via_throttled_comment(self):
        now = time.time()
        self._seed_saturated_breaches(now)
        fake = FakeWt()
        pe._WT_RUNNER = fake
        pe.perf_ticket_check_once(now=now)

        # Same ticket still open a moment later: no refile, no comment spam
        # (the filing itself armed the comment timestamp).
        self._seed_saturated_breaches(now + 5)
        result = pe.perf_ticket_check_once(now=now + 5)
        self.assertEqual(result, f"saturated-open:{fake.add_ref}")
        self.assertFalse(any(c[0] == "comment" for c in fake.calls))
        self.assertEqual(len([c for c in fake.calls if c[0] == "add"]), 1)

        # Past the comment interval the open ticket gets a 'still saturated'
        # refresh instead of a duplicate filing.
        later = now + pe.SAT_COMMENT_MIN_INTERVAL_S + 1
        self._seed_saturated_breaches(later)
        result = pe.perf_ticket_check_once(now=later)
        self.assertEqual(result, f"saturated-open:{fake.add_ref}")
        comments = [c for c in fake.calls if c[0] == "comment"]
        self.assertEqual(len(comments), 1)
        self.assertEqual(comments[0][1], fake.add_ref)
        self.assertIn("still saturated", comments[0][2])
        self.assertEqual(len([c for c in fake.calls if c[0] == "add"]), 1)

    def test_closed_saturation_ticket_dedupes_same_day_then_refiles(self):
        now = time.time()
        self._seed_saturated_breaches(now)
        fake = FakeWt()
        pe._WT_RUNNER = fake
        self.assertTrue(pe.perf_ticket_check_once(now=now).startswith("saturated-filed:"))

        # Closed, same day: still deduped by the calendar day.
        fake.find_status = "closed"
        self._seed_saturated_breaches(now + 60)
        self.assertEqual(
            pe.perf_ticket_check_once(now=now + 60), "saturated-filed-today"
        )
        self.assertEqual(len([c for c in fake.calls if c[0] == "add"]), 1)

        # Closed, next day, still saturated: a fresh alert files.
        next_day = now + 86400
        self._seed_saturated_breaches(next_day)
        fake.add_ref = "CCC-777"
        self.assertEqual(
            pe.perf_ticket_check_once(now=next_day), "saturated-filed:CCC-777"
        )
        self.assertEqual(len([c for c in fake.calls if c[0] == "add"]), 2)

    def test_saturation_does_not_suppress_real_perf_ticket(self):
        # A qualifying clean pattern files the normal p1; the saturation
        # path never runs — the two dedupe tracks are independent.
        now = time.time()
        path = self.events_path()
        _append_raw(path, _row("conv_open", 16000, now - 60, pe.CONV_OPEN_MS))
        _append_raw(
            path,
            self._saturated_row("archive_load", 9000, now - 30, pe.ARCHIVE_COLD_MS),
        )
        fake = FakeWt()
        pe._WT_RUNNER = fake
        self.assertEqual(
            pe.perf_ticket_check_once(now=now), f"filed:{fake.add_ref}"
        )
        state = pe._load_ticket_state()
        self.assertNotIn("sat_ref", state)
