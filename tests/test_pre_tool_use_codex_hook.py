"""Codex sessions get the same whole-tree scan refusal as Claude ones (OPS-1959,
after OPS-1955): the Codex PreToolUse hook refuses with exit 2 + stderr, lets a
scoped command through, and writes none of the Claude hook's live-state files."""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HOOK = os.path.join(os.path.dirname(__file__), "..", "hooks", "pre-tool-use-codex.py")


def _run(command, home):
    payload = {"hook_event_name": "PreToolUse", "session_id": "s-1", "tool_name": "Bash",
               "tool_use_id": "t-1", "tool_input": {"command": command}}
    env = dict(os.environ, HOME=home)
    return subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                          capture_output=True, text=True, env=env, timeout=30)


class CodexPreToolUseHookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_broad_scan_refused_scoped_allowed_no_live_state(self):
        refused = _run("grep -rn needle ~/Apps", self.home)
        self.assertEqual(refused.returncode, 2)
        self.assertIn("~/Apps", refused.stderr)
        self.assertIn("Blocked by CCC", refused.stderr)

        allowed = _run("grep -rn needle ~/Apps/one-repo/src", self.home)
        self.assertEqual((allowed.returncode, allowed.stdout, allowed.stderr), (0, "", ""))

        self.assertEqual(os.listdir(self.home), [])

    def test_argv_command_and_bad_input_never_block_wrongly(self):
        # An argv-style command is judged by the script it runs.
        payload = {"tool_name": "Bash", "tool_input": {"command": ["bash", "-lc", "rg needle ~"]}}
        out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                             capture_output=True, text=True, env=dict(os.environ, HOME=self.home))
        self.assertEqual(out.returncode, 2)
        for raw in ("not json", "[]", "{}"):
            out = subprocess.run([sys.executable, HOOK], input=raw, capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, raw)


class GrokShellNameTest(unittest.TestCase):
    """Grok runs the Claude hook from ~/.claude/settings.json and names its shell
    tool run_terminal_command; the guard must still refuse."""

    def test_grok_shell_call_is_refused(self):
        claude_hook = os.path.join(os.path.dirname(HOOK), "pre-tool-use.py")
        with tempfile.TemporaryDirectory() as home:
            payload = {"tool_name": "run_terminal_command",
                       "tool_input": {"command": "grep -rn needle ~/Apps"}}
            out = subprocess.run([sys.executable, claude_hook], input=json.dumps(payload),
                                 capture_output=True, text=True, env=dict(os.environ, HOME=home))
        decision = json.loads(out.stdout)["hookSpecificOutput"]
        self.assertEqual(decision["permissionDecision"], "deny")
        self.assertIn("~/Apps", decision["permissionDecisionReason"])


if __name__ == "__main__":
    unittest.main()
