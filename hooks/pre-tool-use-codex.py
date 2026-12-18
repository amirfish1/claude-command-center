#!/usr/bin/env python3
"""Codex (and Kimi) PreToolUse hook: the command guards of pre-tool-use.py, nothing else.

Codex and Kimi Code run a PreToolUse hook before their shell tool with Claude
Code's payload spelling (`tool_name: "Bash"`, `tool_input.command`), and both
refuse a call on exit status 2 with the reason on stderr. This refuses the same
commands pre-tool-use.py refuses for Claude: whole-tree recursive scans of ~,
~/Apps, ~/projects or the transcript roots (OPS-1955/OPS-1959) and `pgrep -f`
wait loops that match their own shell.

It deliberately writes no live-state markers and does no question relay: those
belong to Claude sessions the dashboard tracks, so the checks are imported
rather than the hook being reused. Refusal is exit status 2 with the reason on
stderr, which Codex reports as "Command blocked by PreToolUse hook: <reason>".
Anything unexpected lets the command run.
"""

import importlib.util
import json
import os
import sys

_GUARDS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pre-tool-use.py")


def _load_guards():
    spec = importlib.util.spec_from_file_location("ccc_pre_tool_use_guards", _GUARDS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def shell_command(tool_input):
    """The shell text of a Codex tool call; an argv list runs its last word."""
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if isinstance(command, list):
        if len(command) >= 3 and os.path.basename(str(command[0])) in {"bash", "sh", "zsh", "dash"}:
            return str(command[-1])
        return " ".join(str(word) for word in command)
    return command if isinstance(command, str) else ""


def refusal(payload, guards):
    """The reason to refuse this tool call, else ""."""
    command = shell_command(payload.get("tool_input"))
    if not command:
        return ""
    pattern = guards.self_matching_pgrep_loop(command)
    if pattern:
        return guards.pgrep_loop_reason(pattern)
    root = guards.broad_recursive_scan(command)
    return guards.broad_scan_reason(root) if root else ""


def main():
    try:
        payload = json.loads(sys.stdin.read() or "{}")
        reason = refusal(payload, _load_guards()) if isinstance(payload, dict) else ""
    except Exception:
        return 0
    if reason:
        print(reason, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
