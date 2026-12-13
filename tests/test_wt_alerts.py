"""WatchTower error alerts for the Queue panel (ccc_server/wt_alerts.py).

The strip exists so a worker that failed to launch (engine usage limit, auth,
API down), a stopped daemon, or a repeating backend ERROR is impossible to
miss above the queue — and so acking one never hides a NEWER failure.
"""

import importlib
import json
import pathlib
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]

wt_alerts = importlib.import_module("ccc_server.wt_alerts")

NOW = 1_788_450_000.0  # 2026-09-03T15:40:00Z


def _stamp(ts):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(ts))


class _Fixture(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = pathlib.Path(self._tmp.name) / "wt"
        self.home.mkdir()
        self.items_path = self.home / "wt_items_snapshot.json"
        self.acks = pathlib.Path(self._tmp.name) / "state" / "wt-alert-acks.json"
        wt_alerts._log_cache["key"] = None
        wt_alerts._log_cache["alerts"] = []
        wt_alerts._outbox_cache["key"] = None
        wt_alerts._outbox_cache["alerts"] = []
        wt_alerts._ticket_snapshot_cache.update(key=None, items={})
        wt_alerts._service_down_since = None

    def tearDown(self):
        wt_alerts._service_down_since = None
        self._tmp.cleanup()

    def _write_launch_failures(self, records):
        (self.home / "launch-failures.json").write_text(json.dumps(records))

    def _write_log(self, lines):
        (self.home / "activity.log").write_text("\n".join(lines) + "\n")

    def _write_outbox(self, messages):
        (self.home / "outbox.json").write_text(json.dumps({"messages": messages}))

    def collect(self, **kw):
        kw.setdefault("wt_home", self.home)
        kw.setdefault("acks_path", self.acks)
        kw.setdefault("items_path", self.items_path)
        kw.setdefault("service_status", {"ok": True, "installed": True, "state": "online"})
        kw.setdefault("now", NOW)
        kw.setdefault("investigations_path", self.home / "wt-alert-investigations.json")
        return wt_alerts.collect_wt_alerts(**kw)


class TestLaunchFailureAlerts(_Fixture):
    def test_usage_limit_record_becomes_an_error_alert(self):
        self._write_launch_failures({
            "THROUGHPUT:codex": {
                "queue": "THROUGHPUT", "engine": "codex", "model": "gpt-5.6-terra",
                "worker_id": "throughput-afeb77cf", "pid": 47951,
                "log": "/x/throughput-afeb77cf.log",
                "reason": "engine usage limit",
                "cooldown_until": NOW + 3600, "failed_at": NOW - 120,
                "consecutive": 2, "exit_code": 1,
            },
        })
        out = self.collect()
        self.assertEqual(out["total"], 1)
        a = out["alerts"][0]
        self.assertEqual(a["kind"], "launch_failure")
        self.assertEqual(a["severity"], "error")
        self.assertEqual(a["id"], "launch:THROUGHPUT:codex")
        self.assertEqual(a["queue"], "THROUGHPUT")
        self.assertEqual(a["title"], "engine usage limit")
        self.assertIn("throughput-afeb77cf", a["detail"])
        self.assertIn("codex:gpt-5.6-terra", a["detail"])
        self.assertIn("x2", a["detail"])
        self.assertTrue(a["cooldown_active"])
        self.assertEqual(a["age_seconds"], 120)
        self.assertFalse(a["acked"])

    def test_missing_or_corrupt_file_yields_nothing(self):
        self.assertEqual(self.collect()["alerts"], [])
        (self.home / "launch-failures.json").write_text("{not json")
        self.assertEqual(self.collect()["alerts"], [])


class TestActivityErrorAlerts(_Fixture):
    def test_stale_error_auto_clears_but_a_recent_recurrence_stays_visible(self):
        self._write_log([
            _stamp(NOW - 16 * 60) + " UTC  CCC-GH          ERROR    GitHub list failed: gh auth unavailable",
        ])
        self.assertEqual(self.collect()["alerts"], [])
        self._write_log([
            _stamp(NOW - 60) + " UTC  CCC-GH          ERROR    GitHub list failed: gh auth unavailable",
        ])
        self.assertEqual(self.collect()["total"], 1)

    def test_same_fresh_error_across_queues_collapses_to_one_alert(self):
        message = "GitHub list failed: gh issue list failed: gh auth unavailable"
        self._write_log([
            _stamp(NOW - 90) + " UTC  CCC-GH          ERROR    " + message,
            _stamp(NOW - 60) + " UTC  TODO            ERROR    " + message,
            _stamp(NOW - 30) + " UTC  PRODUCT          ERROR    " + message,
        ])
        out = self.collect()
        self.assertEqual(out["total"], 1)
        alert = out["alerts"][0]
        self.assertEqual(alert["count"], 3)
        self.assertEqual(alert["queues"], ["CCC-GH", "PRODUCT", "TODO"])

    def test_repeated_error_lines_group_per_queue_with_count(self):
        cmd = ("GitHub list failed: gh issue list --repo x/y --state open --json a,b "
               "failed: To get started with GitHub CLI, please run:  gh auth login")
        self._write_log([
            _stamp(NOW - 720) + " UTC  CCC-GH          ERROR    " + cmd,
            _stamp(NOW - 540) + " UTC  CCC-GH          ERROR    " + cmd.replace("--state open", "--state closed"),
            _stamp(NOW - 600) + " UTC  PRODUCT          ERROR    " + cmd,
            _stamp(NOW - 300) + " UTC  CCC-GH          CLAIM    CCC-1 by ccc-abc — fine",
            # Outside the 48h window: history, not an alert.
            _stamp(NOW - 3 * 86400) + " UTC  OLD             ERROR    something ancient failed: nope",
        ])
        out = self.collect()
        self.assertEqual(out["total"], 1)
        alert = out["alerts"][0]
        self.assertEqual(alert["kind"], "activity_error")
        self.assertEqual(alert["severity"], "warning")
        self.assertEqual(alert["count"], 3)  # open + closed + queue variants collapse
        self.assertEqual(alert["queues"], ["CCC-GH", "PRODUCT"])
        self.assertEqual(alert["title"], "GitHub list failed")
        self.assertIn("gh auth login", alert["detail"])
        self.assertEqual(alert["age_seconds"], 540)  # newest occurrence
        self.assertTrue(alert["id"].startswith("log:WATCHTOWER:"))

    def test_log_tail_parse_is_cached_by_mtime_and_size(self):
        self._write_log([_stamp(NOW - 60) + " UTC  Q               ERROR    boom failed: x"])
        self.collect()
        key = wt_alerts._log_cache["key"]
        self.assertIsNotNone(key)
        self.collect()
        self.assertEqual(wt_alerts._log_cache["key"], key)


class TestDeadNotifyAlerts(_Fixture):
    """Undelivered requests stay visible until acked or superseded by state."""

    def _dead_notify(self, ref, verb="needs input", ts=None, msg_id="msg-dead1",
                     status="dead", notify=True, text=None):
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts or NOW - 60))
        return {
            "id": msg_id,
            "to": "cf01808b-1c97-4dda-a060-a6447e6ea535",
            "text": text or "[watchtower] %s %s — approve the thing?" % (ref, verb),
            "mode": "send",
            "created_at": stamp,
            "attempts": 20,
            "next_attempt_at": stamp,
            "last_error": "fifo: no live worker fifo for target",
            "status": status,
            "notify": notify,
        }

    def test_dead_needs_input_notice_surfaces_with_ref_and_queue(self):
        self._write_outbox([self._dead_notify("WREN-DESIGN-1574")])
        out = self.collect()
        self.assertEqual(out["total"], 1)
        a = out["alerts"][0]
        self.assertEqual(a["kind"], "dead_notify")
        self.assertEqual(a["severity"], "error")
        self.assertEqual(a["id"], "dead-notify:WREN-DESIGN-1574")
        self.assertEqual(a["queue"], "WREN-DESIGN")
        self.assertEqual(a["title"], "Needs your input: WREN-DESIGN-1574")
        self.assertEqual(a["detail"], "ticket notification could not be delivered")

    def test_sender_header_is_stripped_before_parsing(self):
        hdr = "[sender: wt:notify (service) \u00b7 msg 0319be9f-f2e2-4a11-8c3d-123456789abc]\n"
        legacy = '[Message attribution v1: {"a": 1}]\n'
        for h in (hdr, legacy):
            self._write_outbox([self._dead_notify(
                "BECKY-3532", text=h + "[watchtower] BECKY-3532 needs input \u2014 ok?")])
            a = self.collect()["alerts"][0]
            self.assertEqual(a["id"], "dead-notify:BECKY-3532")
            self.assertEqual(a["queue"], "BECKY")
            self.assertEqual(a["severity"], "error")
            self.assertEqual(a["title"], "Needs your input: BECKY-3532")

    def test_named_notice_uses_stable_id_and_queue(self):
        self._write_outbox([self._dead_notify("WREN-DESIGN-1574:readable-name")])
        a = self.collect()["alerts"][0]
        self.assertEqual(a["id"], "dead-notify:WREN-DESIGN-1574")
        self.assertEqual(a["queue"], "WREN-DESIGN")
        self.assertEqual(a["title"], "Needs your input: WREN-DESIGN-1574:readable-name")

    def test_new_named_delivery_supersedes_bare_dead_notice(self):
        self._write_outbox([
            self._dead_notify("EXAMPLE-7", ts=NOW - 120),
            self._dead_notify("EXAMPLE-7:new-name", ts=NOW - 30,
                              msg_id="new-delivery", status="delivered"),
        ])
        self.assertEqual(self.collect()["total"], 0)

    def test_dead_notice_does_not_fade_with_the_error_freshness_window(self):
        # The ERROR-line window is 15min; a dead notice is a one-shot fact and
        # must stay pinned until acked no matter how old.
        self._write_outbox([self._dead_notify("OPS-9", ts=NOW - 3 * 86400)])
        out = self.collect()
        self.assertEqual(out["total"], 1)
        self.assertEqual(out["alerts"][0]["title"], "Needs your input: OPS-9")

    def test_non_notify_and_live_messages_raise_nothing(self):
        self._write_outbox([
            self._dead_notify("CCC-1", notify=False),           # dead but not a notice
            self._dead_notify("CCC-2", status="delivered"),     # notice that got through
            self._dead_notify("CCC-3", status="pending"),       # still retrying
        ])
        self.assertEqual(self.collect()["alerts"], [])

    def test_missing_or_corrupt_outbox_yields_nothing(self):
        self.assertEqual(self.collect()["alerts"], [])
        (self.home / "outbox.json").write_text("{not json")
        self.assertEqual(self.collect()["alerts"], [])

    def test_non_needs_input_verb_gets_generic_wording(self):
        self._write_outbox([self._dead_notify("CCC-7", verb="closed")])
        a = self.collect()["alerts"][0]
        self.assertEqual(a["title"], "Notice never delivered: CCC-7")
        self.assertEqual(a["severity"], "warning")

    def _write_ticket(self, status, needs_input, ts=NOW, ref="Q-1"):
        self.items_path.write_text(json.dumps({"items": [{
            "ref": ref, "status": status, "needs_input": needs_input,
            "updated_at": wt_alerts._iso(ts),
        }]}))

    def test_resolved_question_clears_without_changing_outbox(self):
        self._write_outbox([self._dead_notify("Q-1")])
        self._write_ticket("in_progress", True)
        self.assertEqual(self.collect()["total"], 1)
        outbox_key = wt_alerts._outbox_cache["key"]
        # Real transitions update the ticket without rewriting dead messages.
        for status in ("open", "in_progress", "in_review", "closed"):
            with self.subTest(status=status):
                self._write_ticket(status, False)
                self.assertEqual(self.collect()["alerts"], [])
                self.assertEqual(wt_alerts._outbox_cache["key"], outbox_key)

    def test_closed_ticket_wins_over_leftover_needs_input_flag(self):
        self._write_outbox([self._dead_notify("Q-1")])
        self._write_ticket("closed", True)
        self.assertEqual(self.collect()["alerts"], [])

    def test_late_retry_does_not_make_an_answered_question_current(self):
        notice = self._dead_notify("Q-1", ts=NOW - 3600)
        notice["next_attempt_at"] = wt_alerts._iso(NOW + 100)
        self._write_outbox([notice])
        self._write_ticket("in_progress", False, ts=NOW - 60)
        self.assertEqual(self.collect()["alerts"], [])

    def test_older_closed_snapshot_cannot_hide_reopened_question(self):
        self._write_outbox([self._dead_notify("Q-1", ts=NOW - 60)])
        self._write_ticket("closed", False, ts=NOW - 120)
        self.assertEqual(self.collect()["total"], 1)

    def test_unknown_or_unreadable_ticket_state_keeps_request_visible(self):
        self._write_outbox([self._dead_notify("Q-1")])
        for data in ("{broken", "[]", '{"items": [null, {}]}',
                     '{"items": [{"ref": "Q-1", "status": "open"}]}'):
            with self.subTest(data=data):
                self.items_path.write_text(data)
                self.assertEqual(self.collect()["total"], 1)
        self._write_ticket("closed", False, ref="Q-2")
        self.assertEqual(self.collect()["total"], 1)

    def test_newer_pending_or_delivered_notice_supersedes_dead_question(self):
        for status in ("pending", "delivered"):
            with self.subTest(status=status):
                self._write_outbox([
                    self._dead_notify("Q-1", ts=NOW - 300),
                    self._dead_notify("Q-1", "closed", ts=NOW - 30,
                                      status=status, msg_id="msg-new"),
                ])
                self.assertEqual(self.collect()["alerts"], [])

    def test_retry_time_does_not_override_newer_event(self):
        old = self._dead_notify("Q-1", ts=NOW - 300)
        old["next_attempt_at"] = wt_alerts._iso(NOW + 100)
        self._write_outbox([
            old,
            self._dead_notify("Q-1", "closed", ts=NOW - 30, msg_id="msg-new"),
        ])
        alert = self.collect()["alerts"][0]
        self.assertEqual(alert["title"], "Notice never delivered: Q-1")
        self.assertEqual(alert["count"], 1)
        self.assertFalse(any(k.startswith("_") for k in alert))

    def test_new_block_after_close_surfaces_again(self):
        self._write_ticket("closed", False, ts=NOW - 120)
        self._write_outbox([
            self._dead_notify("Q-1", "closed", ts=NOW - 120),
            self._dead_notify("Q-1", ts=NOW - 30, msg_id="msg-new"),
        ])
        alert = self.collect()["alerts"][0]
        self.assertEqual(alert["title"], "Needs your input: Q-1")
        self.assertEqual(alert["count"], 1)

    def test_unrelated_or_cancelled_messages_do_not_supersede(self):
        self._write_outbox([
            self._dead_notify("Q-1", ts=NOW - 300),
            self._dead_notify("Q-2", "closed", ts=NOW - 30, status="delivered"),
            self._dead_notify("Q-1", "closed", ts=NOW - 20, status="cancelled"),
            self._dead_notify("Q-1", "closed", ts=NOW - 10, notify=False),
        ])
        self.assertEqual(self.collect()["alerts"][0]["title"], "Needs your input: Q-1")

    def test_same_event_to_multiple_targets_is_counted(self):
        other = self._dead_notify("Q-1", msg_id="msg-other")
        other["to"] = "another-session"
        self._write_outbox([self._dead_notify("Q-1"), other])
        self.assertEqual(self.collect()["alerts"][0]["count"], 2)

    def test_warm_reads_reuse_file_parses_but_update_age(self):
        self._write_outbox([self._dead_notify("Q-1")])
        self._write_ticket("in_progress", True)
        self.collect()
        with patch.object(wt_alerts.json, "load", side_effect=AssertionError("reparsed")):
            alert = self.collect(now=NOW + 30)["alerts"][0]
        self.assertEqual(alert["age_seconds"], 90)

    def test_unreadable_snapshot_keeps_last_good_ticket_state(self):
        # A resolved question must not resurface because one snapshot read
        # failed (truncated or mid-write file): reuse the last good index.
        self._write_outbox([self._dead_notify("Q-1")])
        self._write_ticket("closed", False, ts=NOW + 10)
        self.assertEqual(self.collect()["alerts"], [])
        self.items_path.write_text('{"items": [')
        self.assertEqual(self.collect(now=NOW + 30)["alerts"], [])

    def test_snapshot_not_read_without_dead_notice_candidates(self):
        self._write_outbox([self._dead_notify("Q-1", status="pending")])
        with patch.object(wt_alerts, "_alert_ticket_snapshot",
                          side_effect=AssertionError("unnecessary snapshot read")):
            self.assertEqual(self.collect()["alerts"], [])
            self.assertEqual(self.collect()["alerts"], [])

    def test_ack_hides_until_a_newer_death_for_the_same_ref(self):
        self._write_outbox([self._dead_notify("CCC-9", ts=NOW - 100)])
        self.assertEqual(self.collect()["total"], 1)
        wt_alerts.ack_wt_alerts(["dead-notify:CCC-9"], path=self.acks, now=NOW)
        self.assertEqual(self.collect(now=NOW + 1)["alerts"], [])
        # Same ref dies again later: re-surfaces past the ack.
        wt_alerts._outbox_cache["key"] = None
        self._write_outbox([self._dead_notify("CCC-9", ts=NOW + 50, msg_id="msg-dead2")])
        out = self.collect(now=NOW + 60)
        self.assertEqual([a["id"] for a in out["alerts"]], ["dead-notify:CCC-9"])

    def test_retried_dead_message_clears_itself(self):
        self._write_outbox([self._dead_notify("CCC-11")])
        self.assertEqual(self.collect()["total"], 1)
        # `wt outbox retry` flips status back to pending: alert disappears.
        self._write_outbox([self._dead_notify("CCC-11", status="pending")])
        self.assertEqual(self.collect()["alerts"], [])


class TestServiceAlerts(_Fixture):
    def test_stopped_daemon_is_critical_and_first(self):
        self._write_launch_failures({
            "CCC:claude": {"queue": "CCC", "engine": "claude", "reason": "engine authentication required",
                           "failed_at": NOW - 10, "cooldown_until": NOW + 300},
        })
        out = self.collect(service_status={"ok": True, "installed": True, "state": "stopped"})
        self.assertEqual(out["alerts"][0]["kind"], "service_down")
        self.assertEqual(out["alerts"][0]["severity"], "critical")
        self.assertEqual(out["alerts"][0]["id"], "service:watchtower")
        self.assertEqual(out["alerts"][1]["kind"], "launch_failure")

    def test_online_or_not_installed_raises_nothing(self):
        self.assertEqual(self.collect()["alerts"], [])
        out = self.collect(service_status={"ok": True, "installed": False, "state": "stopped"})
        self.assertEqual(out["alerts"], [])

    def test_outage_start_is_sticky_until_back_online(self):
        stopped = {"ok": True, "installed": True, "state": "stopped"}
        a1 = self.collect(service_status=stopped, now=NOW)["alerts"][0]
        a2 = self.collect(service_status=stopped, now=NOW + 600)["alerts"][0]
        self.assertEqual(a1["ts"], a2["ts"])
        self.collect(now=NOW + 700)  # online resets
        a3 = self.collect(service_status=stopped, now=NOW + 800)["alerts"][0]
        self.assertEqual(a3["ts"], NOW + 800)


class TestAcks(_Fixture):
    def test_ack_hides_alert_until_a_newer_occurrence(self):
        self._write_launch_failures({
            "OPS:kimi": {"queue": "OPS", "engine": "kimi", "reason": "engine api unavailable",
                         "failed_at": NOW - 100, "cooldown_until": NOW + 200},
        })
        self.assertEqual(self.collect()["total"], 1)
        wt_alerts.ack_wt_alerts(["launch:OPS:kimi"], path=self.acks, now=NOW)
        out = self.collect(now=NOW + 1)
        self.assertEqual(out["alerts"], [])
        self.assertEqual(out["acked"], 1)
        self.assertEqual(out["total"], 0)
        # Same key fails again, later than the ack: it must re-surface.
        self._write_launch_failures({
            "OPS:kimi": {"queue": "OPS", "engine": "kimi", "reason": "engine api unavailable",
                         "failed_at": NOW + 50, "cooldown_until": NOW + 900},
        })
        out = self.collect(now=NOW + 60)
        self.assertEqual([a["id"] for a in out["alerts"]], ["launch:OPS:kimi"])

    def test_include_acked_marks_rows_and_orders_them_last(self):
        self._write_launch_failures({
            "A:claude": {"queue": "A", "engine": "claude", "reason": "r", "failed_at": NOW - 5},
            "B:claude": {"queue": "B", "engine": "claude", "reason": "r", "failed_at": NOW - 5},
        })
        wt_alerts.ack_wt_alerts(["launch:A:claude"], path=self.acks, now=NOW)
        out = self.collect(include_acked=True, now=NOW + 1)
        self.assertEqual([a["id"] for a in out["alerts"]], ["launch:B:claude", "launch:A:claude"])
        self.assertEqual([a["acked"] for a in out["alerts"]], [False, True])

    def test_ack_file_is_pruned_and_written_atomically(self):
        wt_alerts.ack_wt_alerts(["old"], path=self.acks, now=NOW - 40 * 86400)
        acks = wt_alerts.ack_wt_alerts(["new"], path=self.acks, now=NOW)
        self.assertEqual(set(acks), {"new"})
        self.assertEqual(set(json.loads(self.acks.read_text())), {"new"})
        self.assertFalse((self.acks.parent / (self.acks.name + ".tmp")).exists())

    def test_dead_notice_acks_outlive_retention(self):
        # A dead notice never ages out, so neither may its ack.
        wt_alerts.ack_wt_alerts(["dead-notify:OPS-1"], path=self.acks, now=NOW - 40 * 86400)
        acks = wt_alerts.ack_wt_alerts(["new"], path=self.acks, now=NOW)
        self.assertEqual(set(acks), {"dead-notify:OPS-1", "new"})


class TestStaticWiring(unittest.TestCase):
    def test_alert_strip_sits_above_the_queue_health_list(self):
        html = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
        strip = html.index('id="queueAlertStrip"')
        health = html.index('id="queueHealthStrip"')
        self.assertLess(strip, health)
        self.assertIn('id="queueAlertStrip" role="region" aria-label="WatchTower errors" aria-live="polite" hidden', html)

    def test_frontend_polls_and_acks_the_alert_api(self):
        js = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn("backgroundApiFetch('/api/watchtower/alerts'", js)
        self.assertIn("fetch('/api/watchtower/alerts/ack'", js)
        self.assertIn("function _renderQueueAlertStrip(", js)
        self.assertIn("_fetchWtAlerts(force).then(_renderQueueAlertStrip)", js)
        self.assertIn("class=\"fq-alerts-ack-all\"", js)
        # A queue redraw replaces the strip. The filed ticket has to live
        # outside that HTML or the button snaps back to Investigate.
        self.assertIn("function _rememberWtAlertFiled(", js)
        self.assertIn("ccc-wt-alert-filed", js)
        self.assertIn("investigation_ref", js)
        self.assertIn("fq-alert-investigate is-filed", js)
        filed = js.index("function _rememberWtAlertFiled(")
        render = js.index("function _renderQueueAlertStrip(")
        row = js.index("function _wtAlertRowHtml(")
        self.assertLess(filed, row)
        self.assertLess(row, render)
        css = (PROJECT_ROOT / "static" / "app.css").read_text(encoding="utf-8")
        self.assertIn(".fq-alerts[hidden] { display: none; }", css)
        self.assertIn(".fq-alert-ack", css)
        self.assertIn(".fq-alert-investigate.is-filed:disabled", css)

    def test_server_routes_are_registered(self):
        src = (PROJECT_ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn('_adopt_ccc_module("wt_alerts")', src)
        self.assertIn('elif path == "/api/watchtower/alerts":', src)
        self.assertIn('if path == "/api/watchtower/alerts/ack":', src)


class InvestigateTests(_Fixture):
    def test_unknown_alert_is_rejected_without_filing(self):
        res = wt_alerts.investigate_wt_alert(
            "no-such-alert-id", wt_home=self.home, acks_path=self.acks,
            investigations_path=self.home / "wt-alert-investigations.json")
        self.assertFalse(res["ok"])
        self.assertIn("not found", res["error"])
        self.assertFalse((self.home / "wt-alert-investigations.json").exists())

    def test_filing_is_remembered_and_survives_the_next_read(self):
        self._write_launch_failures({
            "OPS:grok": {
                "queue": "OPS", "engine": "grok", "model": "grok-4.7",
                "worker_id": "ops-a6235864",
                "reason": "engine binary broken",
                "failed_at": NOW - 3600,
            },
        })
        inv = self.home / "wt-alert-investigations.json"

        class _Run:
            returncode = 0
            stdout = "FILED: WATCHTOWER-9  Investigate WatchTower alert: engine binary broken\n"
            stderr = ""

        stub = types.ModuleType("ccc_server._test_wt_cli")
        stub._wt_cli_path = lambda: "/usr/bin/wt"
        sys.modules["ccc_server._test_wt_cli"] = stub
        try:
            with patch("subprocess.run", return_value=_Run()):
                res = wt_alerts.investigate_wt_alert(
                    "launch:OPS:grok", wt_home=self.home, acks_path=self.acks,
                    investigations_path=inv)
        finally:
            sys.modules.pop("ccc_server._test_wt_cli", None)
        self.assertTrue(res["ok"])
        self.assertEqual(res["ref"], "WATCHTOWER-9")
        out = self.collect(investigations_path=inv)
        self.assertEqual(out["alerts"][0]["investigation_ref"], "WATCHTOWER-9")
        self.assertEqual(out["alerts"][0]["investigation_queue"], "WATCHTOWER")
        again = self.collect(investigations_path=inv)
        self.assertEqual(again["alerts"][0]["investigation_ref"], "WATCHTOWER-9")


if __name__ == "__main__":
    unittest.main()
