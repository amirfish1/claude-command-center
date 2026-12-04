"""The PreToolUse hook rejects Bash wait loops on a `pgrep -f` pattern that
matches the loop's own `bash -c` command line (it never ends)."""

import importlib.util
import json
import os
import subprocess
import sys
import unittest

HOOK = os.path.join(os.path.dirname(__file__), "..", "hooks", "pre-tool-use.py")


def _load():
    spec = importlib.util.spec_from_file_location("pre_tool_use_hook", HOOK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class SelfMatchingPgrepLoopTest(unittest.TestCase):
    def setUp(self):
        self.f = _load().self_matching_pgrep_loop

    def test_flags_self_matching_loops(self):
        for cmd, pattern in [
            ("timeout 590 bash -c 'while pgrep -f job.sh >/dev/null; do sleep 5; done'", "job.sh"),
            ("until ! pgrep -f job.sh >/dev/null; do sleep 5; done; cat out", "job.sh"),
            ('until ! pgrep -af "worker.py" >/dev/null; do sleep 5; done', "worker.py"),
        ]:
            self.assertEqual(self.f(cmd), pattern, cmd)

    def test_allows_safe_forms(self):
        for cmd in [
            "while pgrep -f '[j]ob.sh' >/dev/null; do sleep 5; done",
            "pgrep -f job.sh",
            "while kill -0 123 2>/dev/null; do sleep 5; done",
            "while pgrep node >/dev/null; do sleep 1; done",
            "",
            None,
        ]:
            self.assertEqual(self.f(cmd), "", cmd)

    def test_hook_denies_with_fix(self):
        payload = {
            "session_id": "",
            "tool_name": "Bash",
            "tool_input": {"command": "until ! pgrep -f job.sh; do sleep 5; done"},
        }
        out = subprocess.run(
            [sys.executable, HOOK], input=json.dumps(payload),
            capture_output=True, text=True, timeout=10,
        ).stdout
        decision = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(decision["permissionDecision"], "deny")
        self.assertIn("run_in_background", decision["permissionDecisionReason"])
        self.assertIn("[j]ob.sh", decision["permissionDecisionReason"])


if __name__ == "__main__":
    unittest.main()
