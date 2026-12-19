"""CCC-943: an Antigravity turn cut off by a CCC restart resumes on its own.

Every agy process is a child of the CCC process that spawned it, so a
dashboard restart kills it mid-turn and the in-process lost-turn requeue never
runs. Each running turn is recorded on disk; the queue watcher turns a leftover
record into a continue note on the conversation's durable resume queue.
"""
import io
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import server  # noqa: F401  (wires ccc_server.core)
from ccc_server import antigravity_stream as agy
from ccc_server import core as _core


class _FakeProc:
    def __init__(self, pid):
        self.pid = pid
        self.stdin = io.BytesIO()

    def poll(self):
        return None


class AntigravityRestartResumeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patches = [
            mock.patch.object(_core, "COMMAND_CENTER_STATE_DIR", Path(self.tmp.name)),
            mock.patch.object(_core, "_apply_pending_input_operations", side_effect=self._queue),
            mock.patch.object(_core, "_log_activity"),
            mock.patch.dict(agy._PROCS, {}, clear=True),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.queued = []

    def _queue(self, sid, ops):
        self.queued.append((sid, ops))
        return {"ok": True}

    def test_turn_record_follows_the_turn(self):
        agy._record_turn_start("sid-a", 111, "do the thing")
        self.assertEqual(agy._read_turns()["sid-a"]["text"], "do the thing")
        agy._record_turn_end("sid-a", 222)  # another process's end: keep
        self.assertIn("sid-a", agy._read_turns())
        agy._record_turn_end("sid-a", 111)
        self.assertNotIn("sid-a", agy._read_turns())

    def test_stream_write_records_the_running_turn(self):
        sp = agy._StreamProc("sid-w", _FakeProc(4242), io.StringIO(), ("", ()), "/tmp", None)
        self.assertTrue(sp.write("hello"))
        self.assertEqual(agy._read_turns()["sid-w"]["pid"], 4242)

    def test_dead_process_turn_is_queued_as_a_continue_note(self):
        agy._record_turn_start("sid-dead", 999999, "fix the bug")
        recovered = agy.recover_interrupted_turns(pid_alive=lambda pid: False)
        self.assertEqual(recovered, ["sid-dead"])
        sid, ops = self.queued[0]
        self.assertEqual(sid, "sid-dead")
        self.assertEqual(ops[0]["field"], "resume")
        self.assertTrue(ops[0]["value"].startswith(agy.RECOVERY_NOTE_PREFIX))
        self.assertEqual(agy._read_turns(), {})
        # Recovering again does nothing: the record is gone.
        self.assertEqual(agy.recover_interrupted_turns(pid_alive=lambda pid: False), [])
        self.assertEqual(len(self.queued), 1)

    def test_live_process_turn_is_left_alone(self):
        agy._record_turn_start("sid-live", 123, "still running")
        self.assertEqual(agy.recover_interrupted_turns(pid_alive=lambda pid: True), [])
        self.assertIn("sid-live", agy._read_turns())
        self.assertEqual(self.queued, [])

    def test_turn_owned_by_this_process_is_left_alone(self):
        sp = agy._StreamProc("sid-own", _FakeProc(77), io.StringIO(), ("", ()), "/tmp", None)
        agy._PROCS["sid-own"] = sp
        sp.write("working")
        self.assertEqual(agy.recover_interrupted_turns(pid_alive=lambda pid: False), [])
        self.assertIn("sid-own", agy._read_turns())

    def test_stale_and_crash_looping_turns_are_dropped_without_a_note(self):
        agy._record_turn_start("sid-old", 1, "ancient")
        agy._record_turn_start("sid-loop", 2, agy.recovery_note())
        turns = agy._read_turns()
        turns["sid-old"]["at"] = time.time() - 7 * 3600
        agy._update_turns(lambda t: t.update(turns))
        self.assertEqual(agy.recover_interrupted_turns(pid_alive=lambda pid: False), [])
        self.assertEqual(self.queued, [])
        self.assertEqual(agy._read_turns(), {})

    def test_queue_watcher_runs_recovery_before_draining(self):
        src = Path(__file__).resolve().parents[1].joinpath("ccc_server", "pending_inputs.py").read_text()
        recover = src.index("_agy_stream.recover_interrupted_turns()")
        drain = src.index('"field": "resume", "action": "pop_head",')
        self.assertLess(recover, drain)


if __name__ == "__main__":
    unittest.main()
