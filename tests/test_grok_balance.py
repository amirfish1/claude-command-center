import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ccc_server import grok_balance


def _start(ts, sid):
    return {"ts": ts, "lvl": "info", "sid": sid, "msg": "shell.turn.inference_start", "ctx": {}}


def _fail(ts, sid, code=402, message="API error (status 402 Payment Required): "
          "Grok Build usage balance exhausted"):
    return {"ts": ts, "lvl": "warn", "sid": sid, "msg": "turn.terminal_failure",
            "ctx": {"error_type": "api", "status_code": code, "message": message}}


class GrokBalanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"GROK_HOME": self.tmp.name})
        patcher.start()
        os.environ.pop("CCC_GROK_UNIFIED_LOG", None)
        self.addCleanup(patcher.stop)
        (Path(self.tmp.name) / "logs").mkdir()
        grok_balance._cache.update(signature=None, records=[])

    def _write(self, *events):
        path = grok_balance.log_path()
        with open(path, "w") as fh:
            fh.write('{"msg":"marketplace noise"}\nnot json\n')
            for event in events:
                fh.write(json.dumps(event) + "\n")
        st = path.stat()
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + len(events) + 1))

    def test_no_log_means_no_outage(self):
        self.assertIsNone(grok_balance.balance_outage())
        self.assertEqual(grok_balance.turn_failure_message("a"), "")

    def test_consecutive_402s_are_an_outage(self):
        self._write(_start("2026-12-18T18:00:00Z", "a"), _fail("2026-12-18T18:00:01Z", "a"),
                    _start("2026-12-18T19:00:00Z", "b"), _fail("2026-12-18T19:00:01Z", "b"))
        outage = grok_balance.balance_outage()
        self.assertEqual(outage["since"], "2026-12-18T18:00:01Z")
        self.assertEqual(outage["last_failed_at"], "2026-12-18T19:00:01Z")
        self.assertIn("402", grok_balance.describe(outage))

    def test_newer_turn_without_failure_clears_outage(self):
        self._write(_start("2026-12-18T18:00:00Z", "a"), _fail("2026-12-18T18:00:01Z", "a"),
                    _start("2026-12-18T20:00:00Z", "b"))
        self.assertIsNone(grok_balance.balance_outage())

    def test_run_stops_at_a_successful_turn(self):
        self._write(_start("2026-12-18T17:00:00Z", "a"), _fail("2026-12-18T17:00:01Z", "a"),
                    _start("2026-12-18T17:30:00Z", "ok"),
                    _start("2026-12-18T18:00:00Z", "b"), _fail("2026-12-18T18:00:01Z", "b"))
        self.assertEqual(grok_balance.balance_outage()["since"], "2026-12-18T18:00:01Z")

    def test_other_failures_are_not_a_balance_outage(self):
        self._write(_start("2026-12-18T18:00:00Z", "a"), _fail("2026-12-18T18:00:01Z", "a"),
                    _start("2026-12-18T19:00:00Z", "b"),
                    _fail("2026-12-18T19:00:01Z", "b", code=500, message="upstream timeout"))
        self.assertIsNone(grok_balance.balance_outage())
        self.assertEqual(grok_balance.turn_failure_message("b"), "upstream timeout")

    def test_turn_failure_message_respects_window(self):
        self._write(_start("2026-12-18T18:00:00Z", "a"), _fail("2026-12-18T18:00:01Z", "a"))
        self.assertIn("balance exhausted", grok_balance.turn_failure_message("a"))
        self.assertEqual(grok_balance.turn_failure_message("a", after_ts="2026-12-18T19:00"), "")
        self.assertEqual(grok_balance.turn_failure_message("other"), "")

    def test_tail_read_is_cached_by_signature(self):
        self._write(_start("2026-12-18T18:00:00Z", "a"), _fail("2026-12-18T18:00:01Z", "a"))
        grok_balance.balance_outage()
        with mock.patch("builtins.open", side_effect=AssertionError("reread")):
            self.assertIsNotNone(grok_balance.balance_outage())

    def test_large_log_reads_only_the_tail(self):
        path = grok_balance.log_path()
        with open(path, "w") as fh:
            fh.write(json.dumps(_fail("2026-12-01T00:00:00Z", "old")) + "\n")
            fh.write(("x" * 200 + "\n") * (grok_balance.TAIL_BYTES // 200 + 10))
            fh.write(json.dumps(_start("2026-12-18T18:00:00Z", "a")) + "\n")
        self.assertIsNone(grok_balance.balance_outage())
        self.assertEqual(grok_balance.turn_failure_message("old"), "")


if __name__ == "__main__":
    unittest.main()
