"""The PreToolUse hook refuses recursive searches over a whole home tree
(every checkout, every transcript): one saturated the VM disk for minutes
(OPS-1955). Scoped searches stay allowed."""

import importlib.util
import json
import os
import subprocess
import sys
import unittest

HOOK = os.path.join(os.path.dirname(__file__), "..", "hooks", "pre-tool-use.py")
HOME = "/home/agent"


def _load():
    spec = importlib.util.spec_from_file_location("pre_tool_use_hook_broad", HOOK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class BroadRecursiveScanTest(unittest.TestCase):
    def setUp(self):
        self.mod = _load()

    def test_whole_tree_scans_are_refused(self):
        for cmd, root in [
            # The OPS-1955 incident command.
            ('grep -rn "Could not complete the ticket notice check" /home/agent/Apps '
             '~/.hermes/scripts --include=*.py 2>/dev/null | head -5', "/home/agent/Apps"),
            ("timeout 60 rg -l needle ~/.claude/projects", "~/.claude/projects"),
            ("cd /tmp && ugrep -r foo $HOME", "$HOME"),
            ("find ~/Apps -name '*.py'", "~/Apps"),
            ("du -sh ~/Apps/* | sort -h", "~/Apps/*"),
            ("du -sh --max-depth=1 ~/Apps", "~/Apps"),  # du walks everything regardless
            ("find ~ -maxdepth 6 -name db-ro.sh", "~"),
            ("rg -l needle ~/.claude/projects -g '*.jsonl'", "~/.claude/projects"),
            ("x=$(grep -R TODO /) ; echo $x", "/"),
        ]:
            self.assertEqual(self.mod.broad_recursive_scan(cmd, HOME), root, cmd)

    def test_scoped_searches_are_allowed(self):
        for cmd in [
            "grep -rn needle ~/Apps/client-comms/eve",
            "rg needle /home/agent/Apps/watchtower/watchtower",
            "grep -n needle ~/.watchtower/learnings/OPS.md",
            "grep needle ~/Apps",  # not recursive
            "git -C ~/Apps/watchtower grep -n needle",
            "find ~/Apps -maxdepth 2 -name .git",
            "find ~/Apps ~/dev -maxdepth 3 -type d -name studio-assistant",
            "rg -l needle ~/Apps --max-depth 2",
            "cd ~; rg -il -e 'convai|getUserMedia' Apps/BYM/apps",  # | inside quotes
            "python3 - <<'E'\nimport re\nre.findall(r'x', '/')\nE\necho ok",
            "ls ~/Apps | grep -i comms",
            "find ~/.claude/projects -name 'ea634c59*.jsonl'",  # name lookup, no content
            "grep -rn needle ~/Apps  # broad-scan-ok",
            "",
            None,
        ]:
            self.assertEqual(self.mod.broad_recursive_scan(cmd, HOME), "", cmd)

    def test_grep_and_glob_tools_at_a_root_are_refused(self):
        f = self.mod.broad_tool_scan
        self.assertEqual(f("Grep", {"pattern": "x", "path": "/home/agent/Apps"}, HOME), "/home/agent/Apps")
        self.assertEqual(f("Glob", {"pattern": "**/*.py", "path": "/home/agent"}, HOME), "/home/agent")
        self.assertEqual(f("Grep", {"pattern": "x", "path": "/home/agent/Apps/ccc"}, HOME), "")
        self.assertEqual(f("Glob", {"pattern": "*.md", "path": "/home/agent/Apps"}, HOME), "")
        self.assertEqual(f("Grep", {"pattern": "x"}, HOME), "")

    def test_hook_denies_with_guidance(self):
        payload = {"tool_name": "Bash", "session_id": "",
                   "tool_input": {"command": "grep -rn needle ~/Apps"}}
        out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                             capture_output=True, text=True, timeout=20).stdout
        decision = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(decision["permissionDecision"], "deny")
        self.assertIn("broad-scan-ok", decision["permissionDecisionReason"])


if __name__ == "__main__":
    unittest.main()
