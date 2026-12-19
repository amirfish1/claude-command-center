#!/usr/bin/env python3
"""UserPromptSubmit hook: enforce Hold and refresh reply-chip guidance.

The runaway card's Hold (ccc_server/runaway_hold.py) writes the session id to
~/.claude/command-center/runaway-holds.json. Timer fires (ScheduleWakeup,
CronCreate, /loop), peer messages and typed prompts all pass this hook, so a
held session wakes for nothing: the prompt is dropped before any model call.
Release on the card (or a dashboard composer send) removes the hold.

Allowed prompts also receive a short reply-chip reminder and the task-list
line (CCC-924). Hooks are read from
disk on each prompt, so this reaches already-running sessions without waking
them or restarting their agent process. Any error lets the prompt through.
"""

import json
import os
import sys
import time

STATE_DIR = os.path.expanduser("~/.claude/command-center")
HOLDS_FILE = os.path.join(STATE_DIR, "runaway-holds.json")
BLOCKS_LOG = os.path.join(STATE_DIR, "runaway-hold-blocks.log")


REPLY_CHIP_CONTEXT = """CCC reply-chip reminder: In your final <session-state> footer, supply
NEXT_ACTION as a single-line JSON array of {"label":"...","reply":"..."} for
2-4 explicit answer choices, including categorical questions such as which
notification type the user sees. Use one object for a genuinely required,
scoped go-ahead. Labels: 1-4 words, letters/spaces and optional commas between words,
at most 24 characters.
Replies: at most 400 characters; preserve the exact question tag and scope.
NEXT_STEP_USER must describe the actual pending question. Use NEXT_ACTION: null
when no reply choice or approval is needed. Do not invent choices, ask again
for authorized work, or create buttons claiming offline tasks were completed.
For each tagged choice in the answer body, put one question per line and
immediately below it a one-line <!-- Q_ACTION: [...] --> using the same
NEXT_ACTION JSON choices and limits. Begin each reply with that exact [Qn:slug]
and a space. For actions in another app, put its known /view/ app link on
the question line instead of an approval chip. Keep the footer separate.
Keep your existing completion-assessment and footer requirements.

If a tool is denied or cancelled, promptly report the tool, the rejection
and the blocked next step to the user instead of silently pausing. State
whether the source is known; runtime cancellation text alone does not prove
who requested it. Do not infer permission to retry, bypass a denial or lift
a hold. Honour explicit user stops and existing permission boundaries.

If you identify opportunities to improve the system or the software you are
working on, include them in the session-state summary block.
"""

TASKS_CONTEXT = """CCC task list: when one message gives you 3 or more separate asks, record
them with `ccc tasks add "ask one" "ask two" ...` (one argument per ask) and run
`ccc tasks done N` as each one is finished. CCC shows the list above this
session's composer."""


def _open_task_count(sid):
    """Open tasks on this session's CCC list (CCC-924); 0 when none."""
    if not sid.replace("-", "").replace("_", "").replace(".", "").isalnum():
        return 0
    try:
        with open(os.path.join(STATE_DIR, "session-tasks", sid + ".json"), "r", encoding="utf-8") as f:
            tasks = json.load(f).get("tasks") or []
    except (OSError, ValueError, AttributeError):
        return 0
    return sum(1 for t in tasks if isinstance(t, dict) and not t.get("done"))


def main():
    try:
        payload = json.load(sys.stdin)
        sid = str(payload.get("session_id") or "")
    except (ValueError, TypeError, AttributeError):
        return
    if not sid:
        return
    holds = {}
    try:
        with open(HOLDS_FILE, "r", encoding="utf-8") as f:
            holds = json.load(f)
    except (OSError, ValueError):
        pass
    if isinstance(holds, dict) and sid in holds:
        try:
            with open(BLOCKS_LOG, "a", encoding="utf-8") as f:
                f.write("%d %s\n" % (int(time.time()), sid))
        except OSError:
            pass
        print(json.dumps({
            "decision": "block",
            "reason": "This session is on Hold in Claude Command Center (runaway card). "
                      "Release it there, or send from the CCC composer, to let it run.",
        }))
        return
    open_tasks = _open_task_count(sid)
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "UserPromptSubmit",
        "additionalContext": REPLY_CHIP_CONTEXT + "\n" + TASKS_CONTEXT + (
            "\nThis session's list has %d open task(s): keep it current "
            "(`ccc tasks list`, `ccc tasks done N`)." % open_tasks if open_tasks else ""),
    }}))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
