"""Background work a Claude or Codex session is still waiting on.

A Claude Code turn can end while it waits on background shell commands
(`Bash run_in_background`, or a foreground command moved to the background
after its timeout) and `Monitor` watches. The transcript records each start
("Command running in background with ID: X", "Monitor started (task X, expires
in Nm ...)") and each end (a `<task-notification>` carrying `<status>`, a
"Monitor expired" event, or a `TaskStop`). Whatever started and has not ended
is still running, as long as the Claude process that started it is alive.

Cost: only the open session's transcript is read, incrementally. Each path
keeps its byte offset and parse state, so a poll reads just the bytes appended
since the last one; a shrink (rewrite) resets the state.
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
import threading
import time
from datetime import datetime

# Anchored to the start of the tool result: Claude Code's own notice opens
# the result, while a command whose output merely quotes these phrases (a grep
# over another transcript) must not count as a start.
_BG_START_RE = re.compile(r"\s*(?:Command running in background with ID: |Command[^\n]{0,200}?moved to the background \(ID: )([A-Za-z0-9_-]+)")
_MON_START_RE = re.compile(r"\s*Monitor started \(task ([A-Za-z0-9_-]+)(?:, expires in (\d+)m)?")
_NOTIF_RE = re.compile(r"<task-id>([A-Za-z0-9_-]+)</task-id>(.*?)</task-notification>", re.S)
_MARKERS = ("in background with ID", "moved to the background", "Monitor started",
            "<task-id>", '"TaskStop"', '"Bash"', '"Monitor"', "SUBSCRIBED: ", "FILED: ")
# WatchTower ticket subscriptions: `wt subscribe REF` prints
# "SUBSCRIBED: <target> -> REF[:slug]" (UNSUBSCRIBED undoes it) and
# `wt add --subscribe` prints "FILED: REF ..." then "you'll be notified".
_SUB_RE = re.compile(r"\b(UN)?SUBSCRIBED: (\S+) -> ([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*-\d+)")
_FILED_SUB_RE = re.compile(r"FILED: ([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*-\d+)[^\n]*\n\s*you'll be notified")
_OUTPUT_RE = re.compile(r"Output is being written to: (\S+?\.output)")
_MAX_LABEL = 80
_MAX_COMMAND = 1000
_TAIL_BYTES = 6000
_MAX_STATES = 32
_MAX_CODEX_HISTORY = 400

_LOCK = threading.Lock()
_STATES = {}  # path -> state dict
_PID_START = {}  # pid -> (proc_stamp, epoch)


def _new_state():
    return {"offset": 0, "size": 0, "mtime": 0.0, "labels": {}, "running": {}, "done": set(), "stopped": {},
            "subs": {}, "sid": "", "command_ends": {}}


def _ts(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for b in content:
            if isinstance(b, dict):
                if isinstance(b.get("text"), str):
                    parts.append(b["text"])
                elif "content" in b:
                    parts.append(_text_of(b.get("content")))
            elif isinstance(b, str):
                parts.append(b)
        return "\n".join(parts)
    return ""


def _label_for(name, inp):
    inp = inp if isinstance(inp, dict) else {}
    label = str(inp.get("description") or "").strip()
    if not label:
        label = str(inp.get("command") or "").strip().splitlines()[0] if inp.get("command") else name
    label = re.sub(r"\s+", " ", label)
    return label if len(label) <= _MAX_LABEL else label[:_MAX_LABEL - 1] + "…"


def _consume_line(state, line):
    # A killed watch stays "stopped" until the agent answers after the kill
    # (then it has seen the notice and chose whether to re-arm).
    if state["stopped"] and '"assistant"' in line:
        try:
            row = json.loads(line)
        except ValueError:
            row = None
        if isinstance(row, dict) and row.get("type") == "assistant":
            ts = _ts(row.get("timestamp"))
            if ts:
                for tid in [t for t, it in state["stopped"].items() if it["ended_at"] < ts]:
                    state["stopped"].pop(tid, None)
    if not any(m in line for m in _MARKERS):
        return
    try:
        row = json.loads(line)
    except ValueError:
        return
    if not isinstance(row, dict):
        return
    ts = _ts(row.get("timestamp")) or time.time()
    msg = row.get("message") if isinstance(row.get("message"), dict) else {}
    content = msg.get("content")
    # Notifications arrive as user text, queue-operation rows, or reminders;
    # scanning the raw line catches every shape.
    if "<task-id>" in line:
        for tid, body in _NOTIF_RE.findall(line):
            if "<status>" in body or "Monitor expired" in body or "Monitor stopped" in body:
                state["done"].add(tid)
                item = state["running"].pop(tid, None)
                if item and "<status>killed</status>" in body:
                    state["stopped"][tid] = dict(item, ended_at=ts)
    if not isinstance(content, list):
        return
    for b in content:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "tool_use":
            name = b.get("name")
            inp = b.get("input") if isinstance(b.get("input"), dict) else {}
            if name in ("Bash", "Monitor") and b.get("id"):
                labels = state["labels"]
                labels[b["id"]] = (name, _label_for(name, inp), str(inp.get("command") or "")[:_MAX_COMMAND])
                if len(labels) > 400:
                    for k in list(labels)[:200]:
                        labels.pop(k, None)
            elif name == "TaskStop":
                tid = str(inp.get("task_id") or inp.get("shell_id") or "")
                if tid:
                    state["done"].add(tid)
                    state["running"].pop(tid, None)
        elif b.get("type") == "tool_result":
            text = _text_of(b.get("content"))
            if not text:
                continue
            if "SUBSCRIBED: " in text or "you'll be notified" in text:
                _consume_subscriptions(state, text, ts, str(b.get("tool_use_id") or ""))
            _name, label, command = state["labels"].get(b.get("tool_use_id"), ("Bash", "Background command", ""))
            out_m = _OUTPUT_RE.search(text)
            extra = {"tool_use_id": str(b.get("tool_use_id") or ""), "command": command,
                     "output_path": out_m.group(1) if out_m else ""}
            m = _MON_START_RE.match(text)
            if m:
                tid = m.group(1)
                expires = ts + int(m.group(2)) * 60 if m.group(2) else 0.0
                if tid not in state["done"]:
                    state["running"][tid] = dict(extra, id=tid, kind="monitor", label=label,
                                                 started_at=ts, expires_at=expires)
                continue
            m = _BG_START_RE.match(text)
            if m:
                tid = m.group(1)
                if tid not in state["done"]:
                    state["running"][tid] = dict(extra, id=tid, kind="command", label=label,
                                                 started_at=ts, expires_at=0.0)


_PROGRESS_LINE = re.compile(r"^\s*progress\s*[:=]\s*(\d{1,3}(?:\.\d+)?)\s*%\s*$", re.I | re.M)


def _reported_progress(text):
    matches = _PROGRESS_LINE.findall(text[-_TAIL_BYTES:].replace("\r", "\n"))
    if matches and float(matches[-1]) <= 100:
        return float(matches[-1])
    return None


def _end_codex_command(state, tid, ts):
    state["running"].pop(tid, None)
    ends = state["command_ends"]
    ends.pop(tid, None)
    if len(ends) >= _MAX_CODEX_HISTORY:
        ends.pop(next(iter(ends)))
    ends[tid] = ts


def _consume_codex_line(state, line):
    if '"item_completed"' not in line and not any(marker in line for marker in
            ('"function_call"', '"custom_tool_call"', '"function_call_output"', '"custom_tool_call_output"')):
        return
    try:
        row = json.loads(line)
    except ValueError:
        return
    if not isinstance(row, dict):
        return
    item = row.get("payload")
    ts = _ts(row.get("timestamp")) or time.time()
    if row.get("type") == "event_msg" and isinstance(item, dict) and item.get("type") == "item_completed":
        # Unified exec reports completion even when nobody polls the handle.
        execution = item.get("item")
        if isinstance(execution, dict) and execution.get("type") == "CommandExecution" and execution.get("process_id"):
            _end_codex_command(state, str(execution["process_id"]), ts)
        return
    if row.get("type") != "response_item":
        return
    if not isinstance(item, dict) or not item.get("call_id"):
        return
    call_id = item["call_id"]
    kind = item.get("type")
    calls = state["labels"]
    if kind in ("function_call", "custom_tool_call"):
        name = item.get("name", "").split(".")[-1]
        if name not in ("exec", "exec_command", "write_stdin", "wait"):
            return
        args = item.get("arguments") or "{}"
        try:
            args = json.loads(args) if isinstance(args, str) else args
        except ValueError:
            return
        if not isinstance(args, dict):
            return
        command = str(args.get("cmd") or "")
        poll = args.get("session_id")
        source = item.get("input") or ""
        if name == "exec" and isinstance(source, str):
            # Code-mode wrappers may return several results. Associate a
            # completion only when a single literal poll is unambiguous.
            ids = re.findall(r"""write_stdin\s*\(\s*\{\s*["']?session_id["']?\s*:\s*(\d+)""", source)
            if len(ids) == 1 and "exec_command" not in source:
                poll = ids[0]
            match = re.search(r"""exec_command\s*\(\s*\{\s*["']?cmd["']?\s*:\s*(["'`])(.+?)\1""", source, re.S)
            if match:
                command = match[2]
        if len(calls) >= _MAX_CODEX_HISTORY:
            calls.pop(next(iter(calls)))
        calls[call_id] = (command[:_MAX_COMMAND], str(poll or ""), str(args.get("cell_id") or ""), ts)
        return
    if kind not in ("function_call_output", "custom_tool_call_output"):
        return
    call = calls.pop(call_id, None)
    if call is None:
        return
    command, poll, cell, call_started = call
    if cell:
        # A wait can reveal output recorded before the wait call itself.
        cell_wait = state["running"].get("cell-" + cell)
        if cell_wait:
            call_started = cell_wait["started_at"]
    output = item.get("output")
    parts = output if isinstance(output, list) else [output]
    for part in parts:
        text = _text_of([part])
        tid = ""
        finished = False
        started_at = ts
        if text.startswith("{"):
            try:
                result = json.loads(text)
            except ValueError:
                result = None
            if isinstance(result, dict) and isinstance(result.get("output"), str):
                tid = str(result.get("session_id") or "")
                finished = result.get("exit_code") is not None
                text = result["output"]
        else:
            header = re.split(r"^(?:Final output|Output):", text, maxsplit=1, flags=re.M)[0]
            running = re.search(r"^Process running with session ID (\d+)", header, re.M)
            if running:
                tid = running[1]
            finished = bool(re.search(r"^Process exited with code -?\d+", header, re.M))
            pending_cell = re.match(r"Script running with cell ID (\S+)", header)
            if pending_cell:
                tid = "cell-" + pending_cell[1]
                started_at = call_started
            elif cell and header.startswith("Script completed"):
                state["running"].pop("cell-" + cell, None)
        finished_id = (tid or poll) if finished else ""
        if finished_id:
            _end_codex_command(state, finished_id, ts)
        # Code-mode can buffer a running receipt until after item_completed.
        # Compare to the originating call because Codex can reuse handles.
        elif tid and state["command_ends"].get(tid, 0) < call_started and tid not in state["running"]:
            state["running"][tid] = dict(id=tid, kind="command",
                                         label=_label_for("Background command", {"command": command}),
                                         started_at=started_at, expires_at=0, tool_use_id=call_id, command=command)
        if tid in state["running"]:
            percent = _reported_progress(text)
            if percent is not None:
                state["running"][tid]["progress_percent"] = percent
        _consume_subscriptions(state, text, ts, call_id)


def _consume_subscriptions(state, text, ts, tool_use_id):
    for un, target, ref in _SUB_RE.findall(text):
        # Only this session's own subscriptions (the default target is the
        # caller's session id); subscribing someone else is not a wait.
        if state["sid"] and target.split(":")[-1] != state["sid"]:
            continue
        if un:
            state["subs"].pop(ref, None)
        else:
            state["subs"].setdefault(ref, {"ref": ref, "started_at": ts, "tool_use_id": tool_use_id})
    for ref in _FILED_SUB_RE.findall(text):
        state["subs"].setdefault(ref, {"ref": ref, "started_at": ts, "tool_use_id": tool_use_id})
    if len(state["subs"]) > 200:
        for k in list(state["subs"])[:100]:
            state["subs"].pop(k, None)


def _pid_start_epoch(pid):
    """Start time (unix seconds) of `pid`, memoized per pid; 0.0 if unknown."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return 0.0
    stamp = ""
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as fh:
            stamp = fh.read().rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError):
        stamp = ""
    cached = _PID_START.get(pid)
    if cached and (not stamp or cached[0] == stamp):
        return cached[1]
    epoch = 0.0
    if stamp:
        try:
            from ccc_server import restart_recovery
            boot = restart_recovery.boot_time()
            if boot:
                epoch = boot + int(stamp) / float(os.sysconf("SC_CLK_TCK"))
        except (ValueError, OSError, ImportError):
            epoch = 0.0
    elif sys.platform == "darwin":
        try:
            out = subprocess.run(["ps", "-p", str(pid), "-o", "lstart="], capture_output=True,
                                 text=True, timeout=2).stdout.strip()
            epoch = time.mktime(time.strptime(out, "%a %b %d %H:%M:%S %Y")) if out else 0.0
        except (OSError, ValueError, subprocess.SubprocessError):
            epoch = 0.0
    if len(_PID_START) > 256:
        _PID_START.clear()
    _PID_START[pid] = (stamp, epoch)
    return epoch


def _scan(path):
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = str(path)
    state = _STATES.get(key)
    if state is None or st.st_size < state["offset"]:
        state = _new_state()
        stem = os.path.splitext(os.path.basename(key))[0]
        state["codex"] = stem.startswith("rollout-")
        state["sid"] = stem[-36:] if state["codex"] else stem
    if st.st_size != state["size"] or st.st_mtime != state["mtime"]:
        try:
            with open(path, "rb") as fh:
                fh.seek(state["offset"])
                chunk = fh.read()
        except OSError:
            return None
        end = chunk.rfind(b"\n")
        if end >= 0:
            consume = _consume_codex_line if state["codex"] else _consume_line
            for raw in chunk[:end].split(b"\n"):
                if raw:
                    consume(state, raw.decode("utf-8", "replace"))
            state["offset"] += end + 1
        state["size"], state["mtime"] = st.st_size, st.st_mtime
    if key not in _STATES and len(_STATES) >= _MAX_STATES:
        _STATES.pop(next(iter(_STATES)), None)
    _STATES[key] = state
    return state


def background_waits(path, pid=None, now=None):
    """Background commands and monitors still running for this transcript.

    `pid` is the live Claude process; tasks started before it started belong
    to an earlier process and died with it.
    """
    if not path:
        return []
    now = time.time() if now is None else now
    with _LOCK:
        state = _scan(path)
        if not state:
            return []
        items = list(state["running"].values())
    since = _pid_start_epoch(pid) if pid else 0.0
    out = []
    for it in items:
        if since and it["started_at"] and it["started_at"] < since - 5:
            continue
        if it["expires_at"] and it["expires_at"] < now:
            continue
        percent = it.get("progress_percent")
        out_path = _safe_output_path(it)
        if out_path:
            tail = _read_output_tail(out_path, _TAIL_BYTES)
            if tail:
                percent = _reported_progress(tail["text"])
        out.append({"progress_percent": percent, "id": it["id"], "kind": it["kind"], "label": it["label"],
                    "started_at": it["started_at"], "tool_use_id": it.get("tool_use_id", ""),
                    "command": it.get("command", ""), "has_output": bool(_safe_output_path(it))})
    out.sort(key=lambda x: x["started_at"])
    return out


def _safe_output_path(item):
    """The task's own output file, only if it is named after the task id."""
    path = str(item.get("output_path") or "")
    tid = str(item.get("id") or "")
    if not path or not tid or os.path.basename(path) != tid + ".output":
        return ""
    if os.sep + "tasks" + os.sep not in path:
        return ""
    return path


def output_tail(path, task_id, max_bytes=_TAIL_BYTES):
    """Last bytes of a still-running background task's output.

    Only tasks the transcript itself recorded are readable, so the API never
    takes a file path from the client.
    """
    if not path or not task_id:
        return None
    with _LOCK:
        state = _scan(path)
        item = dict(state["running"].get(str(task_id)) or state["stopped"].get(str(task_id)) or {}) if state else {}
    out_path = _safe_output_path(item) if item else ""
    if not out_path:
        return None
    return _read_output_tail(out_path, max_bytes)


def _read_output_tail(out_path, max_bytes):
    try:
        fd = os.open(out_path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "rb") as fh:
            st = os.fstat(fh.fileno())
            if not stat.S_ISREG(st.st_mode):
                return None
            if st.st_size > max_bytes:
                fh.seek(st.st_size - max_bytes)
            data = fh.read(max_bytes)
    except OSError:
        return {"text": "", "size": 0, "mtime": 0.0, "truncated": False, "missing": True}
    text = data.decode("utf-8", "replace")
    truncated = st.st_size > max_bytes
    if truncated and "\n" in text:
        text = text.split("\n", 1)[1]
    return {"text": text, "size": st.st_size, "mtime": st.st_mtime, "truncated": truncated, "missing": False}


_STOPPED_MAX_AGE = 24 * 3600


def stopped_waits(path, now=None):
    """Watches that died with the session process and nobody re-armed.

    For a session with no live process: commands killed with it (a
    `killed` notice the agent has not answered yet) plus any still marked
    running, since those died with the process too. Only the last day counts.
    """
    if not path:
        return []
    now = time.time() if now is None else now
    with _LOCK:
        state = _scan(path)
        if not state:
            return []
        items = [dict(it) for it in state["stopped"].values()]
        items += [dict(it, ended_at=0.0) for it in state["running"].values()]
    out = []
    for it in items:
        when = it.get("ended_at") or it.get("started_at") or 0.0
        if not when or now - when > _STOPPED_MAX_AGE:
            continue
        out.append({"id": it["id"], "kind": it["kind"], "label": it["label"],
                    "started_at": it["started_at"], "ended_at": it.get("ended_at") or 0.0,
                    "tool_use_id": it.get("tool_use_id", ""), "command": it.get("command", ""),
                    "has_output": bool(_safe_output_path(it)) and os.path.exists(_safe_output_path(it))})
    out.sort(key=lambda x: x["started_at"])
    return out


def ticket_subscriptions(path):
    """WatchTower tickets this session subscribed to (newest last).

    The caller filters out closed tickets; a subscription to an open ticket
    is something the session will be woken for.
    """
    if not path:
        return []
    with _LOCK:
        state = _scan(path)
        if not state:
            return []
        subs = [dict(v) for v in state["subs"].values()]
    subs.sort(key=lambda x: x["started_at"])
    return subs
