"""Read-only eve session adapter: exported JSONL transcripts list and render."""

from __future__ import annotations

import importlib
import json
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

SID = "58f2ed54-f4b9-5833-8683-0d75a8af8e3c"


def _fresh_server():
    for name in ("server", "morning", "morning_store"):
        sys.modules.pop(name, None)
    return importlib.import_module("server")


def _write_session(folder: Path, sid=SID, cwd=None, send=None):
    meta = {"type": "eve_session_meta", "session_id": sid, "name": "Jimmy · Test Co",
            "model": "openai/gpt-test", "folder_label": "Jimmy chats"}
    if cwd:
        meta["cwd"] = cwd
    if send:
        meta["send"] = send
    records = [
        meta,
        {"type": "user", "timestamp": "2026-12-03T20:48:01Z",
         "message": {"role": "user", "content": [{"type": "text", "text": "Owner: is example.dev free?"}]}},
        {"type": "assistant", "timestamp": "2026-12-03T20:48:03Z",
         "message": {"role": "assistant", "model": "openai/gpt-test",
                     "content": [{"type": "tool_use", "id": "call_1", "name": "check_domains",
                                  "input": {"domains": ["example.dev"]}}]}},
        {"type": "user", "timestamp": "2026-12-03T20:48:04Z",
         "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "call_1",
                                                  "content": "[{\"status\": \"available\"}]"}]}},
        {"type": "assistant", "timestamp": "2026-12-03T20:48:05Z",
         "message": {"role": "assistant", "model": "openai/gpt-test",
                     "content": [{"type": "text", "text": "example.dev looks available."}]}},
    ]
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{sid}.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return path


def test_eve_session_lists_detects_and_parses(tmp_path, monkeypatch):
    server = _fresh_server()
    folder = tmp_path / "eve-sessions"
    monkeypatch.setattr(server, "EVE_SESSIONS_DIR", folder)
    monkeypatch.setattr(server, "resolve_repo_path", lambda p=None: p)
    _write_session(folder)

    assert server._is_eve_session(SID)
    assert server._detect_session_engine_uncached(SID) == "eve"

    rows = server.find_eve_conversations(repo_path=str(tmp_path), repo_only=True)
    assert len(rows) == 1, "a session without cwd lists in every repo"
    row = rows[0]
    assert row["engine"] == "eve" and row["source"] == "eve"
    assert row["display_name"] == "Jimmy · Test Co"
    assert row["model"] == "openai/gpt-test"
    assert row["last_assistant_text"] == "example.dev looks available."
    assert row["read_only"] is True

    events = server._parse_eve_conversation(SID)["events"]
    kinds = [e.get("type") for e in events]
    assert "user_text" in kinds and "assistant" in kinds
    assert any(b.get("kind") == "tool_use" or b.get("name") == "check_domains"
               for e in events for b in (e.get("blocks") or []))


def test_eve_session_with_cwd_is_repo_scoped(tmp_path, monkeypatch):
    server = _fresh_server()
    folder = tmp_path / "eve-sessions"
    monkeypatch.setattr(server, "EVE_SESSIONS_DIR", folder)
    monkeypatch.setattr(server, "resolve_repo_path", lambda p=None: p)
    repo = tmp_path / "repo"
    repo.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    _write_session(folder, cwd=str(repo))
    assert len(server.find_eve_conversations(repo_path=str(repo), repo_only=True)) == 1
    assert server.find_eve_conversations(repo_path=str(other), repo_only=True) == []


def test_eve_scan_rereads_only_changed_files(tmp_path, monkeypatch):
    """Perf gate: a scan stats every file but parses only files whose (mtime, size) changed."""
    server = _fresh_server()
    import ccc_server.eve as eve
    folder = tmp_path / "eve-sessions"
    monkeypatch.setattr(server, "EVE_SESSIONS_DIR", folder)
    path = _write_session(folder)
    calls = []
    real = eve._eve_build_row
    monkeypatch.setattr(eve, "_eve_build_row", lambda p, s: calls.append(p) or real(p, s))
    server.find_eve_conversations(repo_only=False)
    server.find_eve_conversations(repo_only=False)
    assert len(calls) == 1
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "more"}]}}) + "\n")
    rows = server.find_eve_conversations(repo_only=False)
    assert len(calls) == 2 and rows[0]["last_assistant_text"] == "more"


def test_non_eve_ids_are_not_eve(tmp_path, monkeypatch):
    server = _fresh_server()
    monkeypatch.setattr(server, "EVE_SESSIONS_DIR", tmp_path / "missing")
    assert not server._is_eve_session("not-a-uuid")
    assert not server._is_eve_session(SID)
    assert server.find_eve_conversations(repo_only=False) == []


def test_eve_changes_refresh_only_eve_archive_rows(tmp_path, monkeypatch):
    """The sidebar list is an archive snapshot gated by a corpus signature.
    eve exports must move that signature (a new file and an in-place rewrite)
    and resolve to an eve-only refresh, never a full rebuild."""
    server = _fresh_server()
    monkeypatch.setattr(server, "EVE_SESSIONS_DIR", tmp_path)
    monkeypatch.setattr(server, "_ARCHIVE_SIG_TTL", 0)
    path = _write_session(tmp_path)
    first = server._archive_corpus_signature()
    assert str(path) in server._ARCHIVE_STATMAP_BY_SIG[first][1]

    stat = path.stat()
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"type": "assistant", "message": {"role": "assistant",
                 "content": [{"type": "text", "text": "One more reply."}]}}) + "\n")
    import os
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))
    second = server._archive_corpus_signature()
    assert second != first
    delta = server._archive_signature_delta(first, second)
    assert delta is not None, "an eve rewrite must not force a full rebuild"
    assert "eve" in delta[2]

    merged = server._archive_merge_engine_rows(
        [{"engine": "claude", "session_id": "keep"}, {"engine": "eve", "session_id": "gone"}],
        "eve", server.find_eve_conversations(include_old=True, repo_only=False),
    )
    assert [r["session_id"] for r in merged] == ["keep", SID]
    assert merged[1]["last_assistant_text"] == "One more reply."


def _serve(server):
    import threading
    httpd = server.http.server.ThreadingHTTPServer(("127.0.0.1", 0), server.CommandCenterHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, thread, f"http://127.0.0.1:{httpd.server_address[1]}"


def test_eve_write_endpoints_refuse_and_stream_tails(tmp_path, monkeypatch):
    """A send never reaches resume (no repo_required), and the SSE stream
    serves the transcript instead of a 404."""
    import urllib.error
    import urllib.request

    server = _fresh_server()
    folder = tmp_path / "eve-sessions"
    monkeypatch.setattr(server, "EVE_SESSIONS_DIR", folder)
    _write_session(folder)
    httpd, thread, base = _serve(server)
    try:
        for path, body in (
            ("/api/inject-input", {"session_id": SID, "text": "hi"}),
            ("/api/inject-esc", {"session_id": SID}),
            (f"/api/session/{SID}/force-restart", {}),
        ):
            req = urllib.request.Request(
                base + path, data=json.dumps(body).encode(), method="POST",
                headers={"Content-Type": "application/json"},
            )
            try:
                urllib.request.urlopen(req, timeout=5)
                raise AssertionError(f"{path} accepted a write to an eve session")
            except urllib.error.HTTPError as exc:
                assert exc.code == 400, path
                data = json.loads(exc.read().decode())
                assert data["read_only"] is True and "repo_required" not in json.dumps(data), path

        with urllib.request.urlopen(base + f"/api/conversations/{SID}/stream?after=0", timeout=5) as resp:
            assert resp.status == 200
            first = resp.readline().decode()
        assert first.startswith("data: ")
        assert "example.dev looks available." in first
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=2)


def test_eve_send_block_only_accepts_loopback(tmp_path):
    server = _fresh_server()
    secret = str(tmp_path / "secret")
    ok = {"url": "http://127.0.0.1:3211/ccc/send", "chat": "chat-1", "secret_file": secret}
    assert server._eve_send_block({"send": ok})["port"] == 3211
    for bad in (
        dict(ok, url="http://example.com/ccc/send"),
        dict(ok, url="https://127.0.0.1/ccc/send"),
        dict(ok, url="http://127.0.0.1.example.com/x"),
        dict(ok, secret_file="relative/secret"),
        dict(ok, chat=""),
    ):
        assert server._eve_send_block({"send": bad}) is None, bad
    assert server._eve_send_block({}) is None


def test_writable_eve_session_sends_note_to_its_gateway(tmp_path, monkeypatch):
    """With a send target the composer's message reaches the deployment as
    {chat, text} with the secret header; other write endpoints stay refused."""
    import http.server
    import threading
    import urllib.error
    import urllib.request

    received = []

    class Gateway(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            received.append((self.path, self.headers.get("x-pilot-gateway-secret"), json.loads(body)))
            out = json.dumps({"ok": True, "status": "completed", "private": True, "posted": False}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *args):
            pass

    gateway = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Gateway)
    gw_thread = threading.Thread(target=gateway.serve_forever, daemon=True)
    gw_thread.start()

    server = _fresh_server()
    folder = tmp_path / "eve-sessions"
    monkeypatch.setattr(server, "EVE_SESSIONS_DIR", folder)
    secret_file = tmp_path / "gateway-secret"
    secret_file.write_text("sk-ant-test-XXXX\n")
    _write_session(folder, send={
        "url": f"http://127.0.0.1:{gateway.server_address[1]}/ccc/send",
        "chat": "chat-1", "secret_file": str(secret_file),
    })
    row = server.find_eve_conversations(include_old=True, repo_only=False)[0]
    assert row["eve_writable"] is True and row["read_only"] is False
    assert "eve_writable" in server._ARCHIVE_LIST_FIELDS, "the sidebar list must carry the flag"

    httpd, thread, base = _serve(server)
    try:
        def post(path, body):
            req = urllib.request.Request(base + path, data=json.dumps(body).encode(), method="POST",
                                         headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    return resp.status, json.loads(resp.read().decode())
            except urllib.error.HTTPError as exc:
                return exc.code, json.loads(exc.read().decode())

        status, data = post("/api/inject-input", {"session_id": SID, "text": "What did they ask for?"})
        assert status == 200 and data["ok"] is True, data
        assert data.get("via") == "eve"
        assert received == [("/ccc/send", "sk-ant-test-XXXX", {"chat": "chat-1", "text": "What did they ask for?"})]

        for path, body in (("/api/inject-esc", {"session_id": SID}), (f"/api/session/{SID}/force-restart", {})):
            status, data = post(path, body)
            assert status == 400 and data["read_only"] is True, path
        assert len(received) == 1
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=2)
        gateway.shutdown()
        gateway.server_close()
        gw_thread.join(timeout=2)


def test_writable_eve_send_reports_gateway_refusal(tmp_path, monkeypatch):
    server = _fresh_server()
    folder = tmp_path / "eve-sessions"
    monkeypatch.setattr(server, "EVE_SESSIONS_DIR", folder)
    _write_session(folder, send={"url": "http://127.0.0.1:9/ccc/send", "chat": "chat-1",
                                 "secret_file": str(tmp_path / "missing-secret")})
    result = server._eve_send_message(SID, "hello")
    assert result["ok"] is False and "secret" in result["error"]


def test_eve_ticket_tools_become_watchtower_chip_labels(tmp_path, monkeypatch):
    server = _fresh_server()
    folder = tmp_path / "eve-sessions"
    monkeypatch.setattr(server, "EVE_SESSIONS_DIR", folder)

    def use(cid, name, inp):
        return {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": cid, "name": name, "input": inp}]}}

    def result(cid, text, error=False):
        return {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": cid, "content": text, "is_error": error}]}}

    def write(meta_extra):
        meta = {"type": "eve_session_meta", "session_id": SID, "name": "Jimmy · Test Co", **meta_extra}
        records = [
            meta,
            use("c1", "file_request", {"title": "Mentions REQ-999 in prose"}),
            result("c1", json.dumps({"filed": True, "id": "REQ-b06b26", "status": "open"})),
            use("c2", "add_to_request", {"requestId": "REQ-b06b26", "note": "more"}),
            result("c2", json.dumps({"added": True, "requestId": "REQ-b06b26", "ticketRef": "SITE-T-2"})),
            use("c3", "list_my_requests", {}),
            result("c3", json.dumps([{"id": "REQ-b06b26"}, {"id": "REQ-cbb940"}])),
            use("c4", "file_request", {"title": "failed"}),
            result("c4", "boom", error=True),
            use("c5", "check_domains", {"id": "REQ-1"}),
        ]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{SID}.jsonl").write_text("\n".join(json.dumps(r) for r in records) + "\n")

    def labels():
        out = {}
        for e in server._parse_eve_conversation(SID)["events"]:
            for b in e.get("blocks") or []:
                if b.get("kind") == "tool_use":
                    out[b["id"]] = b.get("cc_orch")
        return out

    write({"ticket_tools": {"file_request": "add", "add_to_request": "note",
                            "list_my_requests": "list", "check_domains": "Bad Verb!"}})
    assert labels() == {
        "c1": ["wt add · REQ-b06b26"],   # ref from the result, not the prose input
        "c2": ["wt note · SITE-T-2"],    # the tracker ref wins over the request id
        "c3": ["wt list"],               # a list result names no single ticket
        "c4": ["wt add"],                # failed call: no ref
        "c5": None,                      # invalid verb is ignored
    }

    write({})
    assert set(labels().values()) == {None}, "sessions without the mapping are unchanged"


def test_eve_tool_lines_carry_a_detail_and_an_input(tmp_path, monkeypatch):
    # eve tools have no Claude field names, so without a detail the transcript
    # preview fell back to the row's raw text (timestamps, line numbers, "Loading…").
    server = _fresh_server()
    folder = tmp_path / "eve-sessions"
    monkeypatch.setattr(server, "EVE_SESSIONS_DIR", folder)
    _write_session(folder)
    blocks = [b for e in server._parse_eve_conversation(SID)["events"]
              for b in e.get("blocks") or [] if b.get("kind") == "tool_use"]
    assert [b["detail"] for b in blocks] == ["example.dev"]
    assert json.loads(server._conversation_tool_input(SID, 3, "call_1")) == {"domains": ["example.dev"]}
    assert server._conversation_tool_input(SID, 3, "missing") is None
    assert server._eve_tool_detail({"title": "  Set up\n the domains "}) == "Set up the domains"
    assert server._eve_tool_detail({"count": 3}) == ""


def test_eve_visibility_preserves_source_and_incremental_replies(tmp_path, monkeypatch):
    server = _fresh_server()
    monkeypatch.setattr(server, "EVE_SESSIONS_DIR", tmp_path)
    records = [
        {"type": "eve_session_meta", "session_id": SID},
        {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": "[instructions] question"}]},
         "eve": {"kind": "received", "guidance": "instructions", "body": "question"}},
        {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "private\nTO_CHAT: answer"}]},
         "eve": {"kind": "sent", "guidance": "private", "body": "answer"}},
    ]
    (tmp_path / (SID + ".jsonl")).write_text("".join(json.dumps(r) + "\n" for r in records))
    events = server._parse_eve_conversation(SID)["events"]
    assert events[0]["text"] == "question"
    assert events[0]["eve"] == {"kind": "received", "guidance": "instructions"}
    assert events[1]["blocks"][0]["text"] == "answer"
    assert events[1]["eve"]["kind"] == "sent"
    assert server._parse_eve_conversation(SID, after_line=1)["events"] == events[1:]


def test_eve_directory_keeps_quiet_chats_without_listing_previous_runs(tmp_path, monkeypatch):
    server = _fresh_server()
    monkeypatch.setattr(server, "EVE_SESSIONS_DIR", tmp_path)
    _write_session(tmp_path)
    old = tmp_path / (SID + ".jsonl")
    lines = old.read_text().splitlines()
    lines[0] = json.dumps({**json.loads(lines[0]), "history_only": True})
    old.write_text("\n".join(lines) + "\n")
    current = "615dfb2b-3bdd-437d-806b-99fb69fa98c4"
    (tmp_path / (current + ".jsonl")).write_text(json.dumps({
        "type": "eve_session_meta", "session_id": current, "awaiting_first_turn": True,
        "name": "Studio group",
    }) + "\n")
    rows = server.find_eve_conversations(repo_only=False)
    assert [r["session_id"] for r in rows] == [current]
    assert "No EVE messages" in rows[0]["last_assistant_text"]
    assert server._parse_eve_conversation(SID)["events"]
    assert server._archive_list_window_allows_row({"engine": "eve", "modified": 1}, 500)
    assert not server._archive_list_window_allows_row({"engine": "codex", "modified": 1}, 500)


def test_eve_model_calls_open_the_saved_prompt(tmp_path, monkeypatch):
    server = _fresh_server()
    folder = tmp_path / "eve-sessions"
    monkeypatch.setattr(server, "EVE_SESSIONS_DIR", folder)
    path = _write_session(folder)
    calls = tmp_path / "calls"
    calls.mkdir()
    secret = "sk-ant-test-" + "X" * 20
    (calls / "run_0-0-aa.in.json").write_text(json.dumps({
        "sections": [{"role": "system", "text": "Be kind. " + secret}, {"role": "user", "text": "Hi"}],
        "tools": [{"name": "check_domains", "text": "Looks up a domain"}]}))
    (calls / "run_0-0-aa.out.json").write_text(json.dumps({"sections": [{"role": "assistant", "text": "Hello"}]}))
    (tmp_path / "outside.in.json").write_text(json.dumps({"sections": []}))
    records = [json.loads(line) for line in path.read_text().splitlines()]
    records[0]["model_calls_dir"] = str(calls)
    records.insert(2, {"type": "model_call", "timestamp": "2026-12-03T20:48:02Z",
                       "model_call": {"model": "gpt-test", "calls": [{"id": "run_0-0-aa", "input_tokens": 12}]}})
    records.append({"type": "model_call", "model_call": {"model": "gpt-test", "calls": []}})
    path.write_text("".join(json.dumps(r) + "\n" for r in records))

    parsed = server._parse_eve_conversation(SID)
    events = [e for e in parsed["events"] if e["type"] == "model_call"]
    assert [(e["line"], e["calls"][0]["id"]) for e in events] == [(2, "run_0-0-aa")]
    assert parsed["last_line"] == len(records) - 1, "a call with nothing saved still holds its line"

    call = server._eve_model_call(SID, "run_0-0-aa")
    assert call["prompt"] == [{"role": "system", "text": "Be kind. [redacted]"}, {"role": "user", "text": "Hi"}]
    assert call["tools"] == [{"name": "check_domains", "text": "Looks up a domain"}]
    assert call["response"] == [{"role": "assistant", "text": "Hello"}]
    assert server._eve_model_call(SID, "missing") is None
    assert server._eve_model_call(SID, "../outside") is None


def test_eve_attachments_reach_the_view(tmp_path, monkeypatch):
    server = _fresh_server()
    monkeypatch.setattr(server, "EVE_SESSIONS_DIR", tmp_path)
    records = [
        {"type": "eve_session_meta", "session_id": SID},
        {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "Here's the link"}]},
         "eve": {"kind": "sent", "guidance": "", "body": "Here's the link",
                 "attachments": [{"name": "homepage-v19.jpg", "kind": "image"}, {"kind": "weird"}, "junk"]}},
    ]
    (tmp_path / (SID + ".jsonl")).write_text("".join(json.dumps(r) + "\n" for r in records))
    events = server._parse_eve_conversation(SID)["events"]
    assert events[0]["eve"]["attachments"] == [{"name": "homepage-v19.jpg", "kind": "image"}, {"name": "file", "kind": "file"}]
