"""Router-side tests for the UDS peer transport (slice 2)."""

import json

import server


def _write_jsonl(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def test_peer_receipt_delivered_when_msg_id_lands(monkeypatch, tmp_path):
    p = tmp_path / "s.jsonl"
    _write_jsonl(p, [
        {"type": "user", "isMeta": True, "origin": {"kind": "peer", "msg_id": "m-1", "body": "hi"}},
    ])
    monkeypatch.setattr(server, "_resolve_conversation_path", lambda sid: str(p))
    assert server._transcript_peer_receipt("sid", "m-1", "hi", timeout_s=0.2) == "delivered"


def test_peer_receipt_delivered_for_absorbed_attachment(monkeypatch, tmp_path):
    p = tmp_path / "s.jsonl"
    _write_jsonl(p, [
        {"type": "attachment", "attachment": {"type": "queued_command", "origin": {"kind": "peer", "msg_id": "m-2"}}},
    ])
    monkeypatch.setattr(server, "_resolve_conversation_path", lambda sid: str(p))
    assert server._transcript_peer_receipt("sid", "m-2", "x", timeout_s=0.2) == "delivered"


def test_peer_receipt_held_when_preview_matches(monkeypatch, tmp_path):
    p = tmp_path / "s.jsonl"
    _write_jsonl(p, [
        {"type": "system", "subtype": "informational",
         "content": "Held peer message — from uds:/tmp/cc-socks/1.sock; preview: «please run tests now» — not delivered"},
    ])
    monkeypatch.setattr(server, "_resolve_conversation_path", lambda sid: str(p))
    assert server._transcript_peer_receipt("sid", "m-3", "please run tests now", timeout_s=0.2) == "held"


def test_peer_receipt_unknown_on_timeout(monkeypatch, tmp_path):
    p = tmp_path / "s.jsonl"
    _write_jsonl(p, [{"type": "user", "message": {"content": "unrelated"}}])
    monkeypatch.setattr(server, "_resolve_conversation_path", lambda sid: str(p))
    assert server._transcript_peer_receipt("sid", "m-4", "x", timeout_s=0.2) == "unknown"


def test_peer_receipt_held_matches_truncated_and_escaped_preview(monkeypatch, tmp_path):
    p = tmp_path / "s.jsonl"
    body = 'Please re-run "tests/test_ccc_peer_uds.py" with ünïcode and then report back to me'
    content = "Held peer message — from uds:/tmp/cc-socks/1.sock; preview: «" + body[:60] + "» — not delivered"
    _write_jsonl(p, [
        {"type": "system", "subtype": "informational", "content": content},
    ])
    monkeypatch.setattr(server, "_resolve_conversation_path", lambda sid: str(p))
    assert server._transcript_peer_receipt("sid", "m-5", body, timeout_s=0.2) == "held"


def test_peer_receipt_ignores_stale_held_row_before_start_offset(monkeypatch, tmp_path):
    """F2: a held row from an EARLIER message with the same preview must not
    be mistaken for this send's receipt: only bytes appended after
    start_offset count."""
    p = tmp_path / "s.jsonl"
    stale_held = {
        "type": "system", "subtype": "informational",
        "content": "Held peer message — from uds:/tmp/cc-socks/1.sock; preview: «please run tests now» — not delivered",
    }
    _write_jsonl(p, [stale_held])
    start_offset = p.stat().st_size
    with p.open("a") as fh:
        fh.write(json.dumps({
            "type": "user", "isMeta": True,
            "origin": {"kind": "peer", "msg_id": "m-6", "body": "please run tests now"},
        }) + "\n")
    monkeypatch.setattr(server, "_resolve_conversation_path", lambda sid: str(p))
    assert server._transcript_peer_receipt(
        "sid", "m-6", "please run tests now", start_offset=start_offset, timeout_s=0.3,
    ) == "delivered"


def test_peer_receipt_stale_held_row_alone_is_unknown(monkeypatch, tmp_path):
    """F2: the same stale held row, with nothing appended after
    start_offset, must NOT report "held" for a send that hasn't happened
    yet: it reports "unknown"."""
    p = tmp_path / "s.jsonl"
    stale_held = {
        "type": "system", "subtype": "informational",
        "content": "Held peer message — from uds:/tmp/cc-socks/1.sock; preview: «please run tests now» — not delivered",
    }
    _write_jsonl(p, [stale_held])
    start_offset = p.stat().st_size
    monkeypatch.setattr(server, "_resolve_conversation_path", lambda sid: str(p))
    assert server._transcript_peer_receipt(
        "sid", "m-7", "please run tests now", start_offset=start_offset, timeout_s=0.3,
    ) == "unknown"


def test_peer_receipt_queued_when_enqueue_row_lands_after_start_offset(monkeypatch, tmp_path):
    p = tmp_path / "s.jsonl"
    p.write_text("")
    start_offset = p.stat().st_size
    body = "please review the diff"
    enqueue_row = {
        "type": "queue-operation", "operation": "enqueue",
        "timestamp": "2026-08-28T00:00:00Z", "sessionId": "sid", "content": body,
    }
    with p.open("a") as fh:
        fh.write(json.dumps(enqueue_row) + "\n")
    monkeypatch.setattr(server, "_resolve_conversation_path", lambda sid: str(p))
    assert server._transcript_peer_receipt(
        "sid", "m-8", body, start_offset=start_offset, timeout_s=0.3,
    ) == "queued"


import ccc_peer_uds


def test_uds_gate_reads_backend_env(monkeypatch):
    monkeypatch.delenv("CCC_MESSAGING_BACKEND", raising=False)
    assert server._uds_messaging_enabled() is True  # default-on, unset env
    monkeypatch.setenv("CCC_MESSAGING_BACKEND", "uds")
    assert server._uds_messaging_enabled() is True
    monkeypatch.setenv("CCC_MESSAGING_BACKEND", "wt,uds")
    assert server._uds_messaging_enabled() is True
    assert server._wt_messaging_enabled() is False  # unchanged: exact "wt" only
    monkeypatch.setenv("CCC_MESSAGING_BACKEND", "legacy")
    assert server._uds_messaging_enabled() is False  # explicit opt-out


def test_uds_source_eligibility():
    for src in ("ask", "group-chat-coordinate", "group-chat-auto-nudge", "group-chat-manual-nudge", "announced_from", "wt", "api"):
        assert server._uds_source_eligible(src) is True
    # "report_to" is not a literal source any caller passes: report-back
    # footers arrive at /api/inject-input with an announced_from field, so
    # they are classified as "announced_from" instead (see
    # _inject_source_for_request below). The literal string stays ineligible.
    # "composer" is human input from the web UI and stays on legacy transports.
    for src in ("composer", "user", "manual", "ccc-spawn", "terminal-queue-watcher", "report_to", "", None):
        assert server._uds_source_eligible(src) is False


def test_inject_source_for_request_classifies_announced_from_wt_and_api():
    assert server._inject_source_for_request("dispatcher", False) == "announced_from"
    assert server._inject_source_for_request("dispatcher", True) == "announced_from"  # announced_from wins
    assert server._inject_source_for_request(None, True) == "wt"
    assert server._inject_source_for_request(None, False) == "api"
    assert server._inject_source_for_request("", False) == "api"


def _enable_uds(monkeypatch, tmp_path, registry_row, sent):
    monkeypatch.setenv("CCC_MESSAGING_BACKEND", "uds")
    monkeypatch.setattr(server, "_load_session_registry", lambda: {"target-sid": registry_row})
    monkeypatch.setattr(server, "SESSIONS_REGISTRY", tmp_path)
    monkeypatch.setattr(ccc_peer_uds, "load_peer_token", lambda d, pid, sp: "tok")

    def fake_send(socket_path, lines, timeout_s=3.0):
        sent.append((socket_path, [json.loads(l) for l in lines]))
        return {"ok": True, "error": ""}

    monkeypatch.setattr(ccc_peer_uds, "send_lines", fake_send)


def _dialable_row(tmp_path):
    sock = tmp_path / "t.sock"
    sock.touch()
    return {"pid": 4242, "messagingSocketPath": str(sock), "peerProtocol": 1, "version": "2.1.251"}


def test_try_uds_delivers_and_returns_receipt(monkeypatch, tmp_path):
    sent = []
    _enable_uds(monkeypatch, tmp_path, _dialable_row(tmp_path), sent)
    monkeypatch.setattr(server, "_transcript_peer_receipt", lambda sid, mid, body, start_offset=0, timeout_s=2.0: "delivered")
    monkeypatch.setattr(server, "_find_live_spawn_entry_for_session", lambda sid: None)
    result = server._try_uds_peer_delivery("target-sid", "please review", source="ask")
    assert result["ok"] is True and result["via"] == "uds" and result["receipt"] == "delivered"
    assert result["receipt_id"]
    assert len(sent) == 1
    socket_path, frames = sent[0]
    assert frames[0] == {"type": "auth", "token": "tok"}
    user = frames[1]
    assert user["msg_id"] == result["receipt_id"]
    assert user["priority"] == "next"
    assert "from" not in user  # no sender session known, no address claimed
    assert user["message"]["content"].startswith("<cross-session-message>")
    assert "please review" in user["message"]["content"]


def test_try_uds_steer_delivers_at_tool_boundary_without_aborting(monkeypatch, tmp_path):
    sent = []
    _enable_uds(monkeypatch, tmp_path, _dialable_row(tmp_path), sent)
    monkeypatch.setattr(server, "_transcript_peer_receipt", lambda *a, **k: "delivered")
    monkeypatch.setattr(server, "_find_live_spawn_entry_for_session", lambda sid: None)
    result = server._try_uds_peer_delivery("target-sid", "status update", source="ask", mode="steer")
    assert result["ok"] and result["receipt"] == "delivered"
    assert sent[0][1][-1]["priority"] == "next"
    assert not result.get("interrupted")


def test_try_uds_attests_bypass_only_for_ccc_spawned_sender(monkeypatch, tmp_path):
    sent = []
    sender_sock = tmp_path / "sender.sock"
    sender_sock.touch()
    rows = {
        "target-sid": _dialable_row(tmp_path),
        "sender-sid": {"pid": 77, "messagingSocketPath": str(sender_sock), "peerProtocol": 1, "version": "2.1.251", "name": "dispatcher"},
    }
    _enable_uds(monkeypatch, tmp_path, rows["target-sid"], sent)
    monkeypatch.setattr(server, "_load_session_registry", lambda: rows)
    monkeypatch.setattr(server, "_transcript_peer_receipt", lambda *a, **k: "delivered")
    monkeypatch.setattr(server, "_find_live_spawn_entry_for_session",
                        lambda sid: {"engine": "claude"} if sid == "sender-sid" else None)
    server._try_uds_peer_delivery("target-sid", "go", source="group-chat-coordinate", peer_sender_sid="sender-sid")
    user = sent[0][1][-1]
    assert user["from"] == "uds:" + str(sender_sock)
    content = user["message"]["content"]
    assert 'from="uds:' + str(sender_sock) + '"' in content
    assert 'from-name="dispatcher"' in content
    assert 'from-mode="bypass"' in content

    sent.clear()
    monkeypatch.setattr(server, "_find_live_spawn_entry_for_session", lambda sid: None)
    server._try_uds_peer_delivery("target-sid", "go", source="group-chat-coordinate", peer_sender_sid="sender-sid")
    assert "from-mode=" not in sent[0][1][-1]["message"]["content"]


def test_try_uds_falls_through_when_held_or_unknown(monkeypatch, tmp_path):
    sent = []
    _enable_uds(monkeypatch, tmp_path, _dialable_row(tmp_path), sent)
    monkeypatch.setattr(server, "_find_live_spawn_entry_for_session", lambda sid: None)
    for verdict in ("held", "unknown"):
        monkeypatch.setattr(server, "_transcript_peer_receipt", lambda *a, **k: verdict)
        assert server._try_uds_peer_delivery("target-sid", "x", source="ask") is None


def test_try_uds_returns_ok_for_queued_and_none_for_unknown(monkeypatch, tmp_path):
    """F2: "queued" is a confirmed-in-inbox receipt just like "delivered":
    the caller must not fall through to a legacy transport and duplicate the
    frame."""
    sent = []
    _enable_uds(monkeypatch, tmp_path, _dialable_row(tmp_path), sent)
    monkeypatch.setattr(server, "_find_live_spawn_entry_for_session", lambda sid: None)
    monkeypatch.setattr(server, "_transcript_peer_receipt", lambda *a, **k: "queued")
    result = server._try_uds_peer_delivery("target-sid", "x", source="ask")
    assert result["ok"] is True and result["via"] == "uds" and result["receipt"] == "queued"

    sent.clear()
    monkeypatch.setattr(server, "_transcript_peer_receipt", lambda *a, **k: "unknown")
    assert server._try_uds_peer_delivery("target-sid", "x", source="ask") is None


def test_try_uds_skips_ineligible_source_without_dialing(monkeypatch, tmp_path):
    sent = []
    _enable_uds(monkeypatch, tmp_path, _dialable_row(tmp_path), sent)
    assert server._try_uds_peer_delivery("target-sid", "x", source="user") is None
    assert server._try_uds_peer_delivery("target-sid", "x", source="composer") is None
    assert sent == []


def test_try_uds_delivers_for_api_source(monkeypatch, tmp_path):
    sent = []
    _enable_uds(monkeypatch, tmp_path, _dialable_row(tmp_path), sent)
    monkeypatch.setattr(server, "_transcript_peer_receipt", lambda sid, mid, body, start_offset=0, timeout_s=2.0: "delivered")
    monkeypatch.setattr(server, "_find_live_spawn_entry_for_session", lambda sid: None)
    result = server._try_uds_peer_delivery("target-sid", "curl text", source="api")
    assert result["ok"] is True and result["via"] == "uds" and result["receipt"] == "delivered"
    assert len(sent) == 1


def test_try_uds_skips_when_gate_off_or_target_not_dialable(monkeypatch, tmp_path):
    sent = []
    _enable_uds(monkeypatch, tmp_path, _dialable_row(tmp_path), sent)
    monkeypatch.setenv("CCC_MESSAGING_BACKEND", "legacy")
    assert server._try_uds_peer_delivery("target-sid", "x", source="ask") is None
    monkeypatch.setenv("CCC_MESSAGING_BACKEND", "uds")
    monkeypatch.setattr(server, "_load_session_registry", lambda: {})
    assert server._try_uds_peer_delivery("target-sid", "x", source="ask") is None
    assert sent == []


def test_try_uds_loads_registry_once_and_never_forks(monkeypatch, tmp_path):
    sent = []
    _enable_uds(monkeypatch, tmp_path, _dialable_row(tmp_path), sent)
    calls = {"registry": 0}
    row = _dialable_row(tmp_path)

    def counting_registry():
        calls["registry"] += 1
        return {"target-sid": row}

    monkeypatch.setattr(server, "_load_session_registry", counting_registry)
    monkeypatch.setattr(server, "_transcript_peer_receipt", lambda *a, **k: "delivered")
    monkeypatch.setattr(server, "_find_live_spawn_entry_for_session", lambda sid: None)
    monkeypatch.setattr(server.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("subprocess in uds path")))
    monkeypatch.setattr(server.subprocess, "Popen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("subprocess in uds path")))
    server._try_uds_peer_delivery("target-sid", "x", source="ask")
    assert calls["registry"] == 1


def _stub_inject_router_seams(monkeypatch, *, is_codex=False):
    """Stub the router seams _inject_text_into_session runs before the UDS
    hook, so a call against server._inject_text_into_session exercises the
    real wiring around the hook instead of a fully mocked-out function."""
    monkeypatch.setattr(server, "_federation_resolve_target", lambda sid: (sid, None))
    monkeypatch.setattr(server, "_claude_subagent_parent_session_id", lambda sid: None)
    monkeypatch.setattr(server, "_canonical_kimi_session_id", lambda sid: sid)
    monkeypatch.setattr(server, "_inject_budget_check", lambda *a, **k: None)
    monkeypatch.setattr(server, "_is_codex_session", lambda sid: is_codex)
    monkeypatch.setattr(server, "find_session_cwd", lambda sid: None)
    monkeypatch.setattr(server, "session_live_status", lambda sid, cwd: {})


def _stub_inject_router_engine_detectors(monkeypatch):
    """F1: after the move, the UDS hook sits AFTER the worker hand-off
    check, so a headless-target test now reaches the engine-detector calls
    the hand-off condition guards on. Stub every one so the test exercises
    only the ordering, not real filesystem/registry lookups."""
    monkeypatch.setattr(server, "_is_cursor_session", lambda sid: False)
    monkeypatch.setattr(server, "_is_hermes_session", lambda sid: False)
    monkeypatch.setattr(server, "_is_kimi_session", lambda sid: False)
    monkeypatch.setattr(server, "_session_acp_harness", lambda sid: None)
    monkeypatch.setattr(server, "_is_opencode_session", lambda sid: False)
    monkeypatch.setattr(server, "_is_gemini_session", lambda sid: False)
    monkeypatch.setattr(server, "_is_antigravity_session", lambda sid: False)
    monkeypatch.setattr(server, "_is_devin_cli_session", lambda sid: False)


def test_inject_router_returns_uds_result_for_eligible_source(monkeypatch):
    _stub_inject_router_seams(monkeypatch, is_codex=False)
    # session_live_status returns {} (no tty key) -> has_tty is False, so the
    # worker hand-off branch runs first (F1 order). Decline it here so the
    # call falls through to the UDS hook, same as "worker down".
    monkeypatch.setattr(server, "_control_plane_engine_call", lambda *a, **k: None)
    calls = []
    uds_reply = {"ok": True, "via": "uds", "source": "uds", "receipt_id": "m-9", "receipt": "delivered"}

    def fake_try_uds(session_id, text, *, source, mode="send", peer_sender_sid=None):
        calls.append({
            "session_id": session_id,
            "text": text,
            "source": source,
            "mode": mode,
            "peer_sender_sid": peer_sender_sid,
        })
        return uds_reply

    monkeypatch.setattr(server, "_try_uds_peer_delivery", fake_try_uds)
    result = server._inject_text_into_session(
        "target-sid", "please review", source="ask", mode="steer", peer_sender_sid="sender-sid",
    )
    assert result == uds_reply
    assert len(calls) == 1
    assert calls[0]["source"] == "ask"
    assert calls[0]["mode"] == "steer"
    assert calls[0]["peer_sender_sid"] == "sender-sid"


def test_inject_router_returns_uds_result_for_api_source(monkeypatch):
    _stub_inject_router_seams(monkeypatch, is_codex=False)
    monkeypatch.setattr(server, "_control_plane_engine_call", lambda *a, **k: None)
    calls = []
    uds_reply = {"ok": True, "via": "uds", "source": "uds", "receipt_id": "m-api", "receipt": "delivered"}

    def fake_try_uds(session_id, text, *, source, mode="send", peer_sender_sid=None):
        calls.append({
            "session_id": session_id,
            "text": text,
            "source": source,
            "mode": mode,
            "peer_sender_sid": peer_sender_sid,
        })
        return uds_reply

    monkeypatch.setattr(server, "_try_uds_peer_delivery", fake_try_uds)
    result = server._inject_text_into_session(
        "target-sid", "curl inject", source="api", peer_sender_sid="sender-sid",
    )
    assert result == uds_reply
    assert len(calls) == 1
    assert calls[0]["source"] == "api"
    assert calls[0]["peer_sender_sid"] == "sender-sid"


def test_inject_router_bypasses_uds_for_composer_source(monkeypatch):
    _stub_inject_router_seams(monkeypatch, is_codex=False)
    monkeypatch.setattr(server, "_control_plane_engine_call", lambda *a, **k: None)
    monkeypatch.setattr(server, "_find_live_spawn_entry_for_session", lambda sid: None)
    monkeypatch.setattr(server, "_is_real_tty", lambda tty: False)
    monkeypatch.setattr(server, "_try_wt_send_for_headless_delivery", lambda *a, **k: None)
    monkeypatch.setattr(server, "resume_session_headless", lambda sid, text, **kw: {"ok": True, "via": "resume"})
    result = server._inject_text_into_session("target-sid", "human text", source="composer")
    assert result.get("via") == "resume"


def test_inject_worker_handoff_sends_once_dashboard_side(monkeypatch, tmp_path):
    """F1: a headless target hands off to the worker (routed is not None).
    The dashboard-side router must NOT also dial the peer socket: the
    worker runs its own copy of this same hook, so a dashboard-side send
    here would be a second frame with a second msg_id."""
    sent = []
    _enable_uds(monkeypatch, tmp_path, _dialable_row(tmp_path), sent)
    _stub_inject_router_seams(monkeypatch, is_codex=False)
    _stub_inject_router_engine_detectors(monkeypatch)
    monkeypatch.setattr(server, "session_live_status", lambda sid, cwd: {"live": True, "tty": None})
    monkeypatch.setattr(server, "_control_plane_engine_call", lambda *a, **k: {"ok": True, "via": "worker"})
    result = server._inject_text_into_session("target-sid", "hi", source="ask")
    # Subset, not equality: inject results now also carry the CCC-1000 result
    # contract. The claim under test is that the worker transport is used once.
    assert result.items() >= {"ok": True, "via": "worker"}.items()
    assert len(sent) == 0


def test_inject_dashboard_sends_uds_when_worker_declines(monkeypatch, tmp_path):
    """F1: when the worker hand-off declines (worker down, or _control_plane_
    engine_call otherwise returns None), the dashboard is the only sender
    and must still deliver over uds."""
    sent = []
    _enable_uds(monkeypatch, tmp_path, _dialable_row(tmp_path), sent)
    _stub_inject_router_seams(monkeypatch, is_codex=False)
    _stub_inject_router_engine_detectors(monkeypatch)
    monkeypatch.setattr(server, "session_live_status", lambda sid, cwd: {"live": True, "tty": None})
    monkeypatch.setattr(server, "_control_plane_engine_call", lambda *a, **k: None)
    monkeypatch.setattr(server, "_transcript_peer_receipt", lambda *a, **k: "delivered")
    monkeypatch.setattr(server, "_find_live_spawn_entry_for_session", lambda sid: None)
    result = server._inject_text_into_session("target-sid", "hi", source="ask")
    assert result["ok"] is True and result["via"] == "uds"
    assert len(sent) == 1


def test_inject_router_skips_uds_hook_for_codex_sessions(monkeypatch):
    _stub_inject_router_seams(monkeypatch, is_codex=True)

    def fail_if_called(*a, **k):
        raise AssertionError("uds hook called for codex")

    monkeypatch.setattr(server, "_try_uds_peer_delivery", fail_if_called)
    codex_reply = {"ok": True, "via": "stub"}
    monkeypatch.setattr(server, "resume_session_codex", lambda sid, text: codex_reply)
    result = server._inject_text_into_session("target-sid", "please review", source="ask")
    assert result == codex_reply


def test_ask_live_tail_prefers_uds_and_skips_keystrokes(monkeypatch, tmp_path):
    sent = []
    _enable_uds(monkeypatch, tmp_path, _dialable_row(tmp_path), sent)
    monkeypatch.setattr(server, "_transcript_peer_receipt", lambda *a, **k: "delivered")
    monkeypatch.setattr(server, "_find_live_spawn_entry_for_session", lambda sid: None)
    monkeypatch.setattr(server, "inject_input_via_keystroke",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("keystroke used")))
    transcript = tmp_path / "t.jsonl"
    transcript.write_text("")
    monkeypatch.setattr(server, "_resolve_conversation_path", lambda sid: str(transcript))
    # ask_session_via_live_tail locates the transcript via _find_session_jsonl
    # (a real ~/.claude/projects scan), not _resolve_conversation_path above.
    # Stub it too so this test does not depend on the real filesystem.
    monkeypatch.setattr(server, "_find_session_jsonl", lambda sid: transcript)
    monkeypatch.setattr(server, "_is_real_tty", lambda tty: True)
    # Make the transcript "reply" as soon as the tail loop looks.
    monkeypatch.setattr(server, "_ask_live_tail_wait_for_reply",
                        lambda *a, **k: {"ok": True, "text": "PONG", "cost_usd": None, "duration_ms": 1, "num_turns": 1, "source": "live-tail"},
                        raising=False)
    status = {"live": True, "tty": "/dev/ttys004", "terminal_app": "Terminal"}
    result = server.ask_session_via_live_tail("target-sid", "ping?", 2000, status)
    assert result.get("ok") is True
    assert result.get("via") == "uds"
    assert len(sent) == 1


def test_ask_and_wait_forwards_peer_sender_to_control_plane(monkeypatch):
    seen = {}

    def fake_route(engine, operation, args, **kw):
        seen["engine"], seen["op"], seen["args"] = engine, operation, args
        return {"ok": True, "text": "routed"}

    monkeypatch.setattr(server, "_control_plane_engine_call", fake_route)
    monkeypatch.setattr(server, "_resolve_local_spawn_session_prefix", lambda sid: sid)
    monkeypatch.setattr(server, "_detect_session_engine", lambda sid: "claude")
    result = server.ask_session_and_wait("target-sid", "ping?", timeout_ms=1500, peer_sender_sid="sender-sid")
    assert result == {"ok": True, "text": "routed"}
    assert (seen["engine"], seen["op"]) == ("claude", "ask")
    assert seen["args"]["peer_sender_sid"] == "sender-sid"
    assert seen["args"]["session_id"] == "target-sid"


def test_worker_ask_consumer_forwards_peer_sender():
    import inspect
    import worker_engines
    src = inspect.getsource(worker_engines)
    idx = src.index("legacy.ask_session_and_wait(")
    assert 'peer_sender_sid=args.get("peer_sender_sid")' in src[idx:idx + 400]


def test_spawn_command_accepts_peer_inbound():
    cmd = server._claude_spawn_command("/usr/local/bin/claude", "claude-sonnet-5", "worker-a", "", {}, effort="")
    idx = cmd.index("--settings")
    assert json.loads(cmd[idx + 1]) == {"crossSessionInbound": "accept"}


def test_headless_resume_command_accepts_peer_inbound(monkeypatch, tmp_path):
    seen = {}

    def fake_popen(cmd, *a, **k):
        seen["cmd"] = cmd
        raise RuntimeError("stop here")

    def fake_repo_from_session(sid):
        return {"cwd": str(tmp_path), "repo_path": str(tmp_path)}

    def fake_ensure_session_jsonl(sid, cwd):
        return {"ok": True}

    monkeypatch.setattr(server, "_control_plane_engine_call", lambda *a, **k: None)
    monkeypatch.setattr(server, "_resolve_claude_bin", lambda: {"available": True, "bin": "/usr/local/bin/claude"})
    monkeypatch.setattr(server, "repo_from_session", fake_repo_from_session)
    monkeypatch.setattr(server, "_ensure_session_jsonl_for_cwd", fake_ensure_session_jsonl)
    monkeypatch.setattr(server.subprocess, "Popen", fake_popen, raising=False)
    try:
        server.resume_session_headless("11111111-2222-4333-8444-555555555555", "hi")
    except RuntimeError:
        pass
    cmd = seen.get("cmd") or []
    assert "--settings" in cmd
    assert json.loads(cmd[cmd.index("--settings") + 1]) == {"crossSessionInbound": "accept"}


# ------------------------------------------------- CCC-1000 Phase 4: slash guard
def test_uds_refuses_slash_commands(monkeypatch):
    """A slash command must never take the UDS transport.

    Measured 2026-08-30: /compact was sent to a live session five times --
    wrapped in <cross-session-message> and raw, at priority now and next --
    and every send transported cleanly while none executed. Claude's peer
    listener hands the frame's content to the session as message *content* and
    never runs it through the slash-command parser. Sending one anyway returns
    a transcript-confirmed "delivered" receipt for text that lands inert.

    The tripwire proves the guard fires *before* the registry lookup; a bare
    "returns None" assertion would pass with the guard deleted.
    """
    monkeypatch.setattr(server, "_uds_messaging_enabled", lambda: True)
    monkeypatch.setattr(server, "_uds_source_eligible", lambda source: True)

    # Derives from BaseException on purpose: _try_uds_peer_delivery wraps the
    # registry load in `except Exception`, which would swallow a normal
    # AssertionError and make this test pass with the guard deleted.
    class _Reached(BaseException):
        pass

    def _tripwire():
        raise _Reached()

    monkeypatch.setattr(server, "_load_session_registry", _tripwire)

    for text in ("/compact", "/clear", "  /model sonnet", "/code-review ultra",
                 "/plugin:skill arg"):
        assert server._try_uds_peer_delivery(
            "sid", text, source="wt") is None

    for text in ("hello", "see http://x/y", "use /compact later"):
        try:
            server._try_uds_peer_delivery("sid", text, source="wt")
        except _Reached:
            pass
        else:
            raise AssertionError(f"ordinary text {text!r} skipped the UDS path")


def test_announced_from_never_wraps_a_slash_command():
    """Attribution prefixes push the leading slash off the start of the line,
    which turns a command into inert prose on every transport AND blinds the
    UDS guard above -- exactly the case it exists for. A command has no sender
    semantics to attribute anyway."""
    assert server._wrap_injected_text_with_announced_from(
        "/status", "peer-a") == "/status"
    assert server._wrap_injected_text_with_announced_from(
        "  /model sonnet", "peer-a") == "  /model sonnet"
    # Ordinary text is still attributed.
    assert server._wrap_injected_text_with_announced_from(
        "hello", "peer-a") == "Announced from: peer-a\n\nhello"
    assert server._wrap_injected_text_with_announced_from(
        "use /compact later", "peer-a").startswith("Announced from: peer-a")


def test_inject_endpoint_forwards_source_and_peer_sender(monkeypatch):
    import http.server
    import threading
    import urllib.request

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), server.CommandCenterHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}/api/inject-input"

    calls = []
    def fake_inject(sid, text, **kw):
        calls.append({"sid": sid, "text": text, "kw": kw})
        return {"ok": True, "via": "mock"}

    monkeypatch.setattr(server, "_inject_text_into_session", fake_inject)
    monkeypatch.setattr(server, "_record_interaction", lambda sid: None)

    def post(payload, origin=True):
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", **({"Origin": f"http://127.0.0.1:{httpd.server_address[1]}"} if origin else {})},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8"))

    try:
        # 1. Plain API call defaults to source="api"
        res = post({"session_id": "target-sid", "text": "hello from curl"})
        assert res["ok"] is True
        assert calls[-1]["kw"]["source"] == "api"
        assert calls[-1]["kw"]["peer_sender_sid"] is None

        assert calls[-1]["kw"]["mode"] == "send"

        # 2. Call with peer_sender_sid passes peer_sender_sid
        res = post({"session_id": "target-sid", "text": "peer message", "peer_sender_sid": "sender-sid-1"})
        assert res["ok"] is True
        assert calls[-1]["kw"]["source"] == "api"
        assert calls[-1]["kw"]["peer_sender_sid"] == "sender-sid-1"

        assert calls[-1]["kw"]["mode"] == "steer"
        for options, expected in [
            ({"mode": "queue"}, "send"),
            ({"mode": "send"}, "send"),
            ({"steer": False}, "send"),
            ({"force_queue": True}, "send"),
            ({"peer_sender_sid": "target-sid"}, "send"),
            ({"origin": "wt"}, "send"),
        ]:
            post({"session_id": "target-sid", "text": "update", "peer_sender_sid": "peer", **options})
            assert calls[-1]["kw"]["mode"] == expected, options
            assert calls[-1]["kw"]["force_queue"] == (options.get("mode") == "queue" or bool(options.get("force_queue")))

        # 3. Call with sender_session_id alias passes peer_sender_sid
        res = post({"session_id": "target-sid", "text": "alias message", "sender_session_id": "sender-sid-2"})
        assert res["ok"] is True
        assert calls[-1]["kw"]["source"] == "api"
        assert calls[-1]["kw"]["peer_sender_sid"] == "sender-sid-2"

        # 4. Web UI composer specifies source="composer"
        res = post({"session_id": "target-sid", "text": "human composer text", "source": "composer", "composer_form": "ccc-composer-v1"})
        assert res["ok"] is True
        assert calls[-1]["kw"]["source"] == "composer"
        assert calls[-1]['kw']['attr']['author']['kind']=='human'
        assert calls[-1]['kw']['attr']['basis']=='claimed'
        post({'session_id':'target-sid','text':'curl','source':'composer','composer_form':'ccc-composer-v1'}, origin=False)
        assert calls[-1]['kw']['attr']['author']['kind']=='unknown'
        post({'session_id':'target-sid','text':'API','source':'composer'})
        assert calls[-1]['kw']['source']=='api'
        assert calls[-1]['kw']['attr']['author']['kind']=='unknown'

    finally:
        httpd.shutdown()


def test_ccc_send_forwards_peer_sender_sid(monkeypatch):
    import importlib.machinery
    import importlib.util
    from pathlib import Path

    # Load root 'ccc' script
    ccc_path = Path(__file__).resolve().parent.parent / "ccc"
    loader = importlib.machinery.SourceFileLoader("ccc_cli", str(ccc_path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    ccc_cli = importlib.util.module_from_spec(spec)
    loader.exec_module(ccc_cli)

    posted = []
    monkeypatch.setattr(ccc_cli, "_resolve_server", lambda s: "http://127.0.0.1:8090")
    monkeypatch.setattr(ccc_cli, "_resolve_target", lambda b, t: (t, None))
    monkeypatch.setattr(ccc_cli, "_post_json", lambda b, p, payload, **kw: (200, {"ok": True, "effect": "delivered", "via": "uds"}))

    # Test explicit --from
    class Args:
        server = None
        target = "target-sid"
        text = ["hello", "peer"]
        steer = False
        queue = False
        sender = "sender-sid-cli"
        json = False
        new_if_large_and_stale = False
        large_threshold = 150_000
        stale_seconds = 3600
        dry_run = False
        model = None
        effort = None
        report_to = None

    def fake_post(base, endpoint, payload, **kw):
        posted.append(payload)
        return (200, {"ok": True, "effect": "delivered", "via": "uds"})

    monkeypatch.setattr(ccc_cli, "_post_json", fake_post)
    rc = ccc_cli.cmd_send(Args())
    assert rc == 0
    assert len(posted) == 1
    assert posted[0]["session_id"] == "target-sid"
    assert posted[0]["text"] == "hello peer"
    assert posted[0]["peer_sender_sid"] == "sender-sid-cli"

    # Test the Claude Code session variable fallback
    Args.sender = None
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "env-sender-sid")
    rc = ccc_cli.cmd_send(Args())
    assert rc == 0
    assert len(posted) == 2
    assert posted[1]["peer_sender_sid"] == "env-sender-sid"




def test_new_envelope_preserved_across_control_plane_and_reply_route(monkeypatch):
    import sender_envelope as attribution
    monkeypatch.setenv('CCC_ATTRIBUTION_EMIT','1')
    captured=[]
    monkeypatch.setattr(server,'_inject_text_into_session_router',lambda sid,text,**kw: captured.append((sid,text,kw)) or {'ok':True,'via':'worker'})
    a=attribution.make('recipient',who=attribution.author('session','sender','Original','codex'),basis='runtime')
    attribution.journal(a,app='wt')
    server._inject_text_into_session('recipient','review',source='wt',attr=a)
    sid,text,kw=captured[0]
    assert kw['idempotency_key']==a['message_id']
    assert kw['attr']['author']==a['author']
    assert kw['attr']['reply_to']['route_token'].startswith('rr_')
    route=kw['attr']['reply_to']['route_token']
    assert server._report_routes.resolve(route)=='sender'
    server._report_routes.rebind('successor', route_id=route)
    assert server._report_routes.resolve(route)=='successor'
    parsed=server._parse_conversation_event({'type':'user','timestamp':'2026-01-01T00:00:00Z','origin':{'kind':'peer','msg_id':a['message_id']},'message':{'role':'user','content':text}},1)
    assert parsed['attribution']['author']['name_at_send']=='Original'
    assert attribution.COMPACT not in parsed['text']
    assert parsed['attribution']['basis']=='runtime'


def test_envelope_fallback_uses_env_with_strict_old_wt(monkeypatch,tmp_path):
    import sender_envelope as attribution
    import os
    monkeypatch.setenv('CCC_ATTRIBUTION_EMIT','1')
    record=tmp_path/'received.json'
    old=tmp_path/'old-wt'
    old.write_text('#!/usr/bin/env python3\nimport argparse,json,os\np=argparse.ArgumentParser();p.add_argument("cmd");p.add_argument("sid");p.add_argument("text");p.add_argument("--no-queue",action="store_true");p.add_argument("--json",action="store_true");a=p.parse_args()\nopen('+repr(str(record))+',"w").write(os.environ.get("WT_MESSAGE_ENVELOPE",""))\nprint(json.dumps({"ok":True,"transport":"fifo"}))\n')
    old.chmod(0o700)
    import subprocess,sys
    run=subprocess.run
    monkeypatch.setattr(server,'_wt_messaging_enabled',lambda: True)
    monkeypatch.setattr(server,'_wt_cli_available',lambda: True)
    monkeypatch.setattr(server,'_wt_cli_path',lambda: str(old))
    monkeypatch.setattr(server.subprocess,'run',lambda args,**kw: run([sys.executable]+args,**kw))
    a=attribution.service('ccc:control-plane','recipient')
    result=server._try_wt_send_for_headless_delivery('recipient','/compact',attr=a)
    assert result['ok']
    assert 'legacy' in result['attribution_limitation']
    assert json.loads(record.read_text())['message_id']==a['message_id']
    assert attribution.ENV not in os.environ


def test_envelope_uds_header_and_ask_nonce_order(monkeypatch,tmp_path):
    import sender_envelope as attribution
    monkeypatch.setenv('CCC_ATTRIBUTION_EMIT','1')
    sent=[]
    _enable_uds(monkeypatch,tmp_path,_dialable_row(tmp_path),sent)
    monkeypatch.setattr(server,'_transcript_peer_receipt',lambda *a,**k: 'delivered')
    monkeypatch.setattr(server,'_find_live_spawn_entry_for_session',lambda sid: None)
    a=attribution.service('ccc:control-plane','target-sid')
    result=server._try_uds_peer_delivery('target-sid','body\n⟨wt:dlv-1234⟩',source='ask',attr=a)
    content=sent[0][1][1]['message']['content']
    assert result['receipt_id']==a['message_id']
    inner=content.split('\n')[1:-1]
    assert inner[0]=='orig_msg_id: '+a['message_id']
    assert inner[1].startswith(attribution.COMPACT)
    # The receipt nonce stays last even when ask instructions are added.
    assert inner[-1]=='⟨wt:dlv-1234⟩'


def test_envelope_reaches_execution_worker_unchanged(monkeypatch,tmp_path):
    import sender_envelope as attribution
    monkeypatch.setenv('CCC_ATTRIBUTION_EMIT','1')
    _stub_inject_router_seams(monkeypatch,is_codex=False)
    _stub_inject_router_engine_detectors(monkeypatch)
    monkeypatch.setattr(server,'session_live_status',lambda sid,cwd: {'live':True,'tty':None})
    calls=[]
    monkeypatch.setattr(server,'_control_plane_engine_call',lambda engine,operation,args,**kw: calls.append((engine,operation,args,kw)) or {'ok':True,'via':'worker'})
    a=attribution.service('wt:notify','recipient')
    result=server._inject_text_into_session('recipient','notice',source='wt',attr=a)
    assert result['message_id']==a['message_id']
    assert len(calls)==1
    assert calls[0][2]['attr']['author']==a['author']
    assert calls[0][2]['idempotency_key']==a['message_id']
    assert attribution.lookup(message_id=a['message_id'])['author']==a['author']
