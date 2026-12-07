#!/usr/bin/env python3
"""Stand-in for `freehand [--provider P] [--model M] [--effort E] acp`.

Mirrors the parts CCC relies on: launch flags shape new sessions only, each
session is saved under $FREEHAND_HOME, and session/load needs the saved folder.
"""

import json
import os
import sys
import uuid
from pathlib import Path


def send(payload):
    sys.stdout.write(json.dumps(payload) + "\n")
    sys.stdout.flush()


def main():
    args = sys.argv[1:]
    assert args and args[-1] == "acp", args
    flags = dict(zip(args[:-1:2], args[1:-1:2]))
    home = Path(os.environ["FREEHAND_HOME"])
    waiting = {}  # sid -> request id of a turn that runs until cancelled
    for raw in sys.stdin:
        try:
            msg = json.loads(raw)
        except ValueError:
            continue
        method, mid = msg.get("method"), msg.get("id")
        params = msg.get("params") or {}
        if method == "initialize":
            send({"jsonrpc": "2.0", "id": mid, "result": {
                "protocolVersion": 1, "agentCapabilities": {"loadSession": True},
                "authMethods": [], "agentInfo": {"name": "freehand", "version": "0.0.0"},
            }})
        elif method == "session/new":
            sid = "20260101-000000-" + uuid.uuid4().hex[:6]
            folder = home / "sessions" / sid
            folder.mkdir(parents=True)
            (folder / "config.json").write_text(json.dumps({
                "model": flags.get("--model", "gpt-test-default"),
                "reasoning_effort": flags.get("--effort", "medium"),
            }))
            (folder / "session.json").write_text(json.dumps({"id": sid, "cwd": params["cwd"]}))
            send({"jsonrpc": "2.0", "id": mid, "result": {"sessionId": sid}})
        elif method == "session/load":
            saved = home / "sessions" / str(params.get("sessionId")) / "session.json"
            if saved.is_file() and json.loads(saved.read_text())["cwd"] == params.get("cwd"):
                send({"jsonrpc": "2.0", "id": mid, "result": {}})
            else:
                send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "wrong folder"}})
        elif method == "session/prompt":
            text = "".join(b.get("text") or "" for b in params.get("prompt") or [])
            if text.startswith("slow"):
                waiting[params.get("sessionId")] = mid
                continue
            send({"jsonrpc": "2.0", "method": "session/update", "params": {
                "sessionId": params.get("sessionId"),
                "update": {"sessionUpdate": "agent_message_chunk",
                           "content": {"type": "text", "text": "echo: " + text.splitlines()[0]}},
            }})
            send({"jsonrpc": "2.0", "id": mid, "result": {"stopReason": "end_turn"}})
        elif method == "session/cancel":
            pending = waiting.pop(params.get("sessionId"), None)
            if pending is not None:
                send({"jsonrpc": "2.0", "id": pending, "result": {"stopReason": "cancelled"}})
        elif mid is not None:
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found"}})


if __name__ == "__main__":
    main()
