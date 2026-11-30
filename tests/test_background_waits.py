import json
import os
import tempfile
import unittest

from ccc_server import background_waits as bw


def _use(tid, name, inp, ts):
    return {"type": "assistant", "timestamp": ts, "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": tid, "name": name, "input": inp}]}}


def _result(tid, text, ts):
    return {"type": "user", "timestamp": ts, "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": tid, "content": text}]}}


def _notif(task, ts, status="completed"):
    body = f"<task-notification>\n<task-id>{task}</task-id>\n<status>{status}</status>\n</task-notification>"
    return {"type": "user", "timestamp": ts, "message": {"role": "user", "content": body}}


class BackgroundWaitsTest(unittest.TestCase):
    def setUp(self):
        bw._STATES.clear()
        fd, self.path = tempfile.mkstemp(suffix=".jsonl")
        os.close(fd)

    def tearDown(self):
        os.unlink(self.path)

    def _append(self, *rows):
        with open(self.path, "a", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r) + "\n")

    def test_started_minus_finished_is_running(self):
        self._append(
            _use("t1", "Bash", {"command": "sleep 99", "description": "Wait for reply", "run_in_background": True}, "2026-11-30T10:00:00Z"),
            _result("t1", "Command running in background with ID: b1. Output is being written to: /x", "2026-11-30T10:00:01Z"),
            _use("t2", "Bash", {"command": "make test", "description": "Run suite"}, "2026-11-30T10:01:00Z"),
            _result("t2", "Command did not complete within its 600s timeout and was moved to the background (ID: b2). Output", "2026-11-30T10:11:00Z"),
            _use("t3", "Bash", {"command": "x", "description": "Done one", "run_in_background": True}, "2026-11-30T10:02:00Z"),
            _result("t3", "Command running in background with ID: b3.", "2026-11-30T10:02:01Z"),
            _notif("b3", "2026-11-30T10:03:00Z"),
        )
        got = bw.background_waits(self.path, now=1796040000)
        self.assertEqual([w["id"] for w in got], ["b1", "b2"])
        self.assertEqual(got[0]["label"], "Wait for reply")
        # Incremental: a later TaskStop ends b2.
        self._append(_use("t4", "TaskStop", {"task_id": "b2"}, "2026-11-30T10:12:00Z"))
        self.assertEqual([w["id"] for w in bw.background_waits(self.path, now=1796040000)], ["b1"])

    def test_monitor_expiry_and_expired_event(self):
        self._append(
            _use("m1", "Monitor", {"command": "tail -f log", "description": "Watch deploy"}, "2026-11-30T10:00:00Z"),
            _result("m1", "Monitor started (task k1, expires in 20m unless the source ends first)", "2026-11-30T10:00:01Z"),
        )
        start = bw._ts("2026-11-30T10:00:01Z")
        got = bw.background_waits(self.path, now=start + 60)
        self.assertEqual([(w["id"], w["kind"]) for w in got], [("k1", "monitor")])
        self.assertEqual(bw.background_waits(self.path, now=start + 21 * 60), [])
        self._append({"type": "user", "timestamp": "2026-11-30T10:05:00Z", "message": {"role": "user", "content":
            "<task-notification>\n<task-id>k1</task-id>\n<event>[Monitor expired after 20m]</event>\n</task-notification>"}})
        self.assertEqual(bw.background_waits(self.path, now=start + 60), [])

    def test_tasks_from_an_earlier_process_are_dropped(self):
        self._append(
            _use("t1", "Bash", {"description": "Old", "run_in_background": True}, "2026-11-30T10:00:00Z"),
            _result("t1", "Command running in background with ID: b1.", "2026-11-30T10:00:01Z"),
        )
        bw._PID_START[4242] = ("", bw._ts("2026-11-30T11:00:00Z"))
        orig = bw._pid_start_epoch
        bw._pid_start_epoch = lambda pid: bw._PID_START[pid][1]
        try:
            self.assertEqual(bw.background_waits(self.path, pid=4242, now=1796040000), [])
        finally:
            bw._pid_start_epoch = orig


if __name__ == "__main__":
    unittest.main()
