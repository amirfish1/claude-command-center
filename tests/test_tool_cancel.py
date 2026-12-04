"""Cancel one running Bash command of a session (ccc_server/tool_cancel)."""

import signal
import unittest

from ccc_server import tool_cancel

NOW = 10_000.0
AGENT = {"pid": 100, "ppid": 1, "age_s": 3600,
         "command": "/home/u/.local/bin/claude -p --resume abc"}
CMD = "timeout 590 bash -c 'while pgrep -f job.sh >/dev/null; do sleep 5; done'; cat out"


def shell(pid, cmd, age_s, ppid=100):
    # Claude Code re-quotes the command inside eval '...'.
    quoted = cmd.replace("'", "'\"'\"'")
    return {"pid": pid, "ppid": ppid, "age_s": age_s,
            "command": "/bin/bash -c source snap.sh && eval '" + quoted + "' < /dev/null"}


def marker(**kw):
    m = {"tool": "Bash", "agent_pid": 100, "command": CMD, "started_at": NOW - 120}
    m.update(kw)
    return m


class ParseEtimeTest(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(tool_cancel.parse_etime("05"), 5)
        self.assertEqual(tool_cancel.parse_etime("01:05"), 65)
        self.assertEqual(tool_cancel.parse_etime("02:01:05"), 7265)
        self.assertEqual(tool_cancel.parse_etime("1-00:00:01"), 86401)
        self.assertIsNone(tool_cancel.parse_etime(""))


class FindToolShellTest(unittest.TestCase):
    def test_picks_the_foreground_shell_not_background_jobs(self):
        rows = [
            AGENT,
            shell(200, "python monitor.py", 3000),          # older monitor
            shell(201, CMD, 3000),                          # older look-alike
            shell(202, CMD, 119),                           # the running tool
            {"pid": 203, "ppid": 202, "age_s": 119, "command": "timeout 590 bash -c ..."},
        ]
        got = tool_cancel.find_tool_shell(marker(), rows, now=NOW)
        self.assertEqual(got["pid"], 202)

    def test_requires_a_live_claude_agent(self):
        rows = [dict(AGENT, command="vim"), shell(202, CMD, 119)]
        self.assertIsNone(tool_cancel.find_tool_shell(marker(), rows, now=NOW))
        self.assertIsNone(tool_cancel.find_tool_shell(marker(), [shell(202, CMD, 119)], now=NOW))

    def test_ignores_other_agents_children(self):
        rows = [AGENT, shell(202, CMD, 119, ppid=999)]
        self.assertIsNone(tool_cancel.find_tool_shell(marker(), rows, now=NOW))


class CancelRunningCommandTest(unittest.TestCase):
    def test_kills_tree_deepest_first(self):
        rows = [
            AGENT,
            shell(202, CMD, 119),
            {"pid": 203, "ppid": 202, "age_s": 119, "command": "timeout 590 bash -c x"},
            {"pid": 204, "ppid": 203, "age_s": 119, "command": "bash -c x"},
            {"pid": 300, "ppid": 100, "age_s": 50, "command": "bash -c other"},
        ]
        sent = []
        out = tool_cancel.cancel_running_command(
            marker(), rows=rows, kill=lambda p, s: sent.append((p, s)), now=NOW)
        self.assertTrue(out["ok"])
        self.assertEqual([p for p, _ in sent], [204, 203, 202])
        self.assertTrue(all(s == signal.SIGTERM for _, s in sent))

    def test_refusals(self):
        self.assertEqual(tool_cancel.cancel_running_command(None)["code"], "no_running_tool")
        self.assertEqual(tool_cancel.cancel_running_command(marker(tool="Read"))["code"], "not_bash")
        self.assertEqual(
            tool_cancel.cancel_running_command(marker(agent_pid=None))["code"], "untracked")
        self.assertEqual(
            tool_cancel.cancel_running_command(marker(), rows=[AGENT], now=NOW)["code"], "not_found")



class CancelBackgroundWaitTest(unittest.TestCase):
    def test_matches_by_recorded_command(self):
        rows = [AGENT, shell(202, CMD, 119), shell(300, "python watch.py", 119)]
        sent = []
        wait = {"id": "b1", "command": CMD, "started_at": NOW - 118}
        out = tool_cancel.cancel_background_wait(
            wait, 100, rows=rows, kill=lambda p, s: sent.append(p), now=NOW)
        self.assertTrue(out["ok"])
        self.assertEqual(sent, [202])

    def test_refusals(self):
        self.assertEqual(tool_cancel.cancel_background_wait(None, 100)["code"], "no_wait")
        self.assertEqual(tool_cancel.cancel_background_wait({"command": CMD}, None)["code"], "untracked")
        self.assertEqual(tool_cancel.cancel_background_wait({"command": ""}, 100)["code"], "untracked")


if __name__ == "__main__":
    unittest.main()
