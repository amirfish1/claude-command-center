"""Cancel one running Bash command of a Claude session without ending its turn.

Stop/Esc aborts the whole turn and parks queued input (CCC-237). Often the
user only wants a single stuck command gone, for example a wait loop that
can never finish, while the turn and the queued messages carry on. This
module ends exactly that command: the agent gets a failed tool result and
continues; nothing else in the session is touched.

The PreToolUse hook records, in the in-flight marker, the agent process id
(`agent_pid`), the full command (`command`) and `started_at`. Claude Code
runs each Bash call as a direct child `bash -c '<snapshot prelude> ...
eval '<command>'`, so the target is the direct child of `agent_pid` whose
command line contains the recorded command and that started after the tool
did. Background jobs and monitors are other children; the command-text and
start-time match keeps them out.

One `ps` call per click (not a per-row path).
"""

import os
import re
import signal
import subprocess
import time

_NORM_RE = re.compile(r"[\s'\"\\]+")
# Long enough to be distinctive, short enough to survive shell re-quoting.
_MATCH_CHARS = 160
# Clock slack between the hook writing started_at and bash starting.
_START_SLACK_S = 3.0


def _norm(text):
    return _NORM_RE.sub("", text or "")


def parse_etime(value):
    """ps etime `[[dd-]hh:]mm:ss` -> seconds, or None."""
    value = (value or "").strip()
    if not value:
        return None
    days = 0
    if "-" in value:
        d, value = value.split("-", 1)
        try:
            days = int(d)
        except ValueError:
            return None
    parts = value.split(":")
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return None
    secs = 0
    for n in nums:
        secs = secs * 60 + n
    return days * 86400 + secs


def process_table():
    """Return [{pid, ppid, age_s, command}] for this user's processes."""
    try:
        out = subprocess.run(
            ["ps", "-axww", "-o", "pid=,ppid=,etime=,command="],
            capture_output=True, text=True, timeout=5,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    rows = []
    for line in out.splitlines():
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        try:
            pid, ppid = int(parts[0]), int(parts[1])
        except ValueError:
            continue
        rows.append({"pid": pid, "ppid": ppid,
                     "age_s": parse_etime(parts[2]), "command": parts[3]})
    return rows


def find_tool_shell(marker, rows, now=None):
    """Pick the shell running the marker's Bash command, or None."""
    agent_pid = int(marker.get("agent_pid") or 0)
    command = marker.get("command") or ""
    started_at = float(marker.get("started_at") or 0)
    if not agent_pid or not command or not started_at:
        return None
    agent = next((r for r in rows if r["pid"] == agent_pid), None)
    if not agent or "claude" not in agent["command"].lower():
        return None  # agent gone or pid reused by something else
    now = time.time() if now is None else now
    needle = _norm(command)[:_MATCH_CHARS]
    if not needle:
        return None
    best = None
    for r in rows:
        if r["ppid"] != agent_pid or r["age_s"] is None:
            continue
        started = now - r["age_s"]
        # ps etime has 1 s resolution; anything that started clearly before
        # the tool is an older look-alike (e.g. a background job), not this.
        if started < started_at - _START_SLACK_S:
            continue
        if needle not in _norm(r["command"]):
            continue
        gap = abs(started - started_at)
        if best is None or gap < best[0]:
            best = (gap, r)
    best = best[1] if best else None
    return best


def descendants(pid, rows):
    """All descendant pids of `pid`, deepest first."""
    kids = {}
    for r in rows:
        kids.setdefault(r["ppid"], []).append(r["pid"])
    order = []

    def walk(p):
        for c in kids.get(p, []):
            walk(c)
            order.append(c)
    walk(pid)
    return order


def cancel_running_command(marker, rows=None, kill=os.kill, now=None):
    """End the marker's running Bash command. Returns a JSON-able dict."""
    if not marker:
        return {"ok": False, "code": "no_running_tool",
                "error": "No command is running in this session."}
    if marker.get("tool") != "Bash":
        return {"ok": False, "code": "not_bash",
                "error": "Only a running shell command can be cancelled."}
    if not marker.get("agent_pid") or not marker.get("command"):
        return {"ok": False, "code": "untracked",
                "error": "This command started before Cancel was available; use Stop."}
    rows = process_table() if rows is None else rows
    shell = find_tool_shell(marker, rows, now=now)
    if not shell:
        return {"ok": False, "code": "not_found",
                "error": "Could not find the running command; it may have just finished."}
    targets = descendants(shell["pid"], rows) + [shell["pid"]]
    killed = []
    for pid in targets:
        try:
            kill(pid, signal.SIGTERM)
            killed.append(pid)
        except ProcessLookupError:
            pass
        except PermissionError:
            pass
    if not killed:
        return {"ok": False, "code": "kill_failed",
                "error": "The command could not be stopped."}
    return {"ok": True, "killed": killed, "shell_pid": shell["pid"]}


def cancel_background_wait(wait, agent_pid, rows=None, kill=os.kill, now=None):
    """End a background command or Monitor watch the transcript recorded.

    `wait` comes from background_waits (server-side, by id), never from the
    client, so only commands the session itself started can be matched.
    """
    if not wait:
        return {"ok": False, "code": "no_wait",
                "error": "That background command is no longer running."}
    if not agent_pid:
        return {"ok": False, "code": "untracked",
                "error": "This session's process is not known yet; use Stop."}
    marker = {"tool": "Bash", "agent_pid": agent_pid,
              "command": wait.get("command") or "",
              "started_at": wait.get("started_at") or 0}
    if not marker["command"]:
        return {"ok": False, "code": "untracked",
                "error": "No command recorded for this wait."}
    # Transcript timestamps can trail the process start a little.
    marker["started_at"] = float(marker["started_at"]) - 5
    return cancel_running_command(marker, rows=rows, kill=kill, now=now)
