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

    def test_output_quoting_a_start_is_not_a_start(self):
        self._append(
            _use("q1", "Bash", {"command": "rg 'in background' other.jsonl", "description": "Grep"}, "2026-11-30T10:00:00Z"),
            _result("q1", "x.jsonl:3\nCommand running in background with ID: b7\nMonitor started (task k7, expires in 9m", "2026-11-30T10:00:01Z"),
        )
        self.assertEqual(bw.background_waits(self.path, now=bw._ts("2026-11-30T10:01:00Z")), [])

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

    def test_output_tail_only_for_recorded_running_task(self):
        tasks = os.path.join(tempfile.mkdtemp(), "tasks")
        os.makedirs(tasks)
        out = os.path.join(tasks, "b9.output")
        with open(out, "w") as fh:
            fh.write("line1\nline2\n")
        self._append(
            _use("t9", "Bash", {"command": "tail -f x", "description": "Tail", "run_in_background": True}, "2026-11-30T10:00:00Z"),
            _result("t9", f"Command running in background with ID: b9. Output is being written to: {out}. You will be notified", "2026-11-30T10:00:01Z"),
        )
        got = bw.background_waits(self.path, now=1796040000)
        self.assertEqual((got[0]["tool_use_id"], got[0]["command"], got[0]["has_output"]), ("t9", "tail -f x", True))
        self.assertEqual(bw.output_tail(self.path, "b9")["text"], "line1\nline2\n")
        with open(out, "a") as fh:
            fh.write("Progress: 0%\rProgress: 42%\ncoverage: 99%\n")
        self.assertEqual(bw.background_waits(self.path)[0]["progress_percent"], 42)
        self.assertIsNone(bw.output_tail(self.path, "nope"))
        self._append(_notif("b9", "2026-11-30T10:05:00Z"))
        self.assertIsNone(bw.output_tail(self.path, "b9"))

    def test_output_path_must_be_named_after_task(self):
        self.assertEqual(bw._safe_output_path({"id": "b1", "output_path": "/etc/passwd"}), "")
        self.assertEqual(bw._safe_output_path({"id": "b1", "output_path": "/x/tasks/b2.output"}), "")
        self.assertEqual(bw._safe_output_path({"id": "b1", "output_path": "/x/tasks/b1.output"}), "/x/tasks/b1.output")

    def test_killed_watch_is_stopped_until_agent_answers(self):
        self._append(
            _use("t1", "Bash", {"command": "wait-reply", "description": "Wait for reply", "run_in_background": True}, "2026-11-30T10:00:00Z"),
            _result("t1", "Command running in background with ID: b1.", "2026-11-30T10:00:01Z"),
            _use("t2", "Bash", {"command": "ok", "description": "Finished", "run_in_background": True}, "2026-11-30T10:00:02Z"),
            _result("t2", "Command running in background with ID: b2.", "2026-11-30T10:00:03Z"),
            _notif("b2", "2026-11-30T10:01:00Z"),
            {"type": "queue-operation", "operation": "enqueue", "timestamp": "2026-11-30T10:05:00Z",
             "content": "<task-notification>\n<task-id>b1</task-id>\n<status>killed</status>\n</task-notification>"},
        )
        now = bw._ts("2026-11-30T10:06:00Z")
        self.assertEqual(bw.background_waits(self.path, now=now), [])
        got = bw.stopped_waits(self.path, now=now)
        self.assertEqual([(w["id"], w["label"]) for w in got], [("b1", "Wait for reply")])
        self.assertEqual(bw.stopped_waits(self.path, now=now + 2 * 86400), [])
        self._append({"type": "assistant", "timestamp": "2026-11-30T10:07:00Z",
                      "message": {"role": "assistant", "content": [{"type": "text", "text": "re-arming"}]}})
        self.assertEqual(bw.stopped_waits(self.path, now=now), [])

    def test_ticket_subscriptions_follow_this_sessions_subscribe_and_unsubscribe(self):
        me = os.path.splitext(os.path.basename(self.path))[0]
        self._append(
            _use("s1", "Bash", {"command": "wt subscribe OPS-1"}, "2026-11-30T10:00:00Z"),
            _result("s1", f"SUBSCRIBED: {me} -> OPS-1:fix-thing", "2026-11-30T10:00:01Z"),
            _use("s2", "Bash", {"command": "wt subscribe OPS-2 other"}, "2026-11-30T10:00:02Z"),
            _result("s2", "SUBSCRIBED: someone-else -> OPS-2", "2026-11-30T10:00:03Z"),
            _use("s3", "Bash", {"command": "wt add -q BYM-UX --subscribe"}, "2026-11-30T10:00:04Z"),
            _result("s3", "FILED: BYM-UX-97:shared-lab  Shared lab\n  you'll be notified", "2026-11-30T10:00:05Z"),
        )
        self.assertEqual([s["ref"] for s in bw.ticket_subscriptions(self.path)], ["OPS-1", "BYM-UX-97"])
        self._append(
            _use("s4", "Bash", {"command": "wt unsubscribe OPS-1"}, "2026-11-30T10:01:00Z"),
            _result("s4", f"UNSUBSCRIBED: {me} -> OPS-1", "2026-11-30T10:01:01Z"),
        )
        self.assertEqual([s["ref"] for s in bw.ticket_subscriptions(self.path)], ["BYM-UX-97"])

    def test_codex_rollout_waits(self):
        sid = "00000000-0000-0000-0000-000000000001"
        def record(kind, **fields):
            return {"type": "response_item", "payload": dict(type=kind, **fields)}

        with tempfile.TemporaryDirectory() as directory:
            rollout = os.path.join(directory, "rollout-2026-01-01T12-00-00-" + sid + ".jsonl")
            def append(*rows):
                with open(rollout, "a") as fh:
                    for row in rows:
                        fh.write(json.dumps(row) + "\n")

            append(record("custom_tool_call", name="exec", call_id="start",
                          input='text(await tools.exec_command({cmd:"make check"}))'),
                   record("custom_tool_call_output", call_id="start", output=[{"type": "input_text",
                          "text": json.dumps({"session_id": 42, "output": "FILED: TEST-1 detail\n  you'll be notified"})}]))
            self.assertEqual([(w["id"], w["label"]) for w in bw.background_waits(rollout)], [("42", "make check")])
            append({"type": "event_msg", "payload": {"type": "item_completed", "item": {
                "type": "CommandExecution", "process_id": "42"}}},
                   record("function_call", name="exec_command", call_id="subscribe", arguments="{}"),
                   record("function_call_output", call_id="subscribe",
                          output=f"Output:\nUNSUBSCRIBED: {sid} -> TEST-1\nSUBSCRIBED: other -> TEST-2\nSUBSCRIBED: {sid} -> TEST-3"))
            self.assertEqual(bw.background_waits(rollout), [])
            append(record("function_call", name="exec_command", call_id="launch", arguments='{"cmd":"make"}'),
                   record("function_call_output", call_id="launch", output="Process running with session ID 9\nOutput:\n"),
                   record("function_call", name="write_stdin", call_id="poll", arguments='{"session_id":9}'),
                   record("function_call_output", call_id="poll", output="Process exited with code 1\nOutput:\n"))
            self.assertEqual(bw.background_waits(rollout), [])
            self.assertEqual([s["ref"] for s in bw.ticket_subscriptions(rollout)], ["TEST-3"])

    def test_codex_completed_commands_do_not_return_as_waits(self):
        from pathlib import Path

        with tempfile.TemporaryDirectory() as directory:
            rollout = Path(directory) / "rollout-2026-01-01T12-00-00-00000000-0000-0000-0000-000000000001.jsonl"

            def append(second, row_type, kind, **fields):
                row = {"type": row_type, "timestamp": f"2026-01-01T12:00:{second:02}Z",
                       "payload": dict(type=kind, **fields)}
                with rollout.open("a") as fh:
                    fh.write(json.dumps(row) + "\n")

            def call(second, call_id, name="exec", **fields):
                append(second, "response_item", "custom_tool_call", call_id=call_id, name=name, **fields)

            def output(second, call_id, *parts):
                append(second, "response_item", "custom_tool_call_output", call_id=call_id,
                       output=[{"type": "input_text", "text": part} for part in parts])

            def receipt(session_id, exit_code=None):
                return json.dumps({"session_id": session_id, "exit_code": exit_code, "output": ""})

            call(1, "launch")
            output(2, "launch", receipt(42), receipt(43), receipt(44))
            self.assertEqual([w["id"] for w in bw.background_waits(rollout)], ["42", "43", "44"])
            append(3, "event_msg", "item_completed", item={"type": "CommandExecution", "process_id": "42"})
            call(4, "poll")
            output(5, "poll", receipt(42, 0), receipt(43, 1), receipt(45, 0), receipt(44))
            self.assertEqual([w["id"] for w in bw.background_waits(rollout)], ["44"])

            call(6, "wrapper")
            output(7, "wrapper", "Script running with cell ID g1:1")
            append(8, "event_msg", "item_completed", item={"type": "CommandExecution", "process_id": "46"})
            call(9, "wait", name="wait", arguments='{"cell_id":"g1:1"}')
            output(10, "wait", "Script completed\nOutput:\n", receipt(46), receipt(47))
            self.assertEqual([w["id"] for w in bw.background_waits(rollout)], ["44", "47"])
            self.assertEqual([w["id"] for w in bw.stopped_waits(
                rollout, now=bw._ts("2026-01-01T12:00:11Z"))], ["44", "47"])

            # Codex can reuse a numeric handle for a later command.
            call(11, "reuse")
            output(12, "reuse", receipt(46))
            self.assertEqual([w["id"] for w in bw.background_waits(rollout)], ["44", "47", "46"])

    def test_open_ticket_waits_drop_closed_and_unknown(self):
        import server
        items = [{"ref": "OPS-1", "status": "closed", "title": "done"},
                 {"ref": "OPS-2", "status": "awaiting_answer", "title": "asks", "slug": "asks"}]
        orig = server._wt_list_items_for_requests
        server._wt_list_items_for_requests = lambda: items
        try:
            got = server._open_ticket_waits([{"ref": "OPS-1"}, {"ref": "OPS-2", "started_at": 5}, {"ref": "OPS-9"}])
        finally:
            server._wt_list_items_for_requests = orig
        self.assertEqual([(t["ref"], t["status"], t["title"]) for t in got], [("OPS-2", "awaiting_answer", "asks")])


if __name__ == "__main__":
    unittest.main()
