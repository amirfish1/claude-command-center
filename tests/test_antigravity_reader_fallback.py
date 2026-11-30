"""Reader coverage for CLI failures after a transcript is seeded."""
import json
import threading
import time
from unittest.mock import Mock

import pytest

import server
from ccc_server import engines


@pytest.fixture
def reader_files(tmp_path, monkeypatch):
    transcript = tmp_path / "transcript.jsonl"
    transcript.write_text(json.dumps({
        "type": "USER_INPUT", "source": "USER_EXPLICIT",
        "content": "Continue the previous task with its full context.",
    }) + "\n")
    stdout = tmp_path / "spawn-antigravity-example.log"
    debug = tmp_path / "spawn-antigravity-example.log.agy.log"
    debug.write_text("")
    db = tmp_path / "conversation.db"
    monkeypatch.setattr(server, "_antigravity_transcript_path", lambda sid: transcript)
    monkeypatch.setattr(engines, "_antigravity_step_usage_map", lambda sid: {})
    monkeypatch.setattr(engines, "_antigravity_db_live_step_events", lambda *a, **kw: [])
    monkeypatch.setattr(engines, "_antigravity_cli_log_meta_for_session",
                        lambda sid: {"log_path": str(debug)})
    monkeypatch.setattr(engines, "_antigravity_db_path", lambda sid: db)
    return transcript, stdout, debug, db


def test_prompt_only_transcript_shows_cli_failure_and_incremental_cursor(reader_files):
    transcript, stdout, debug, db = reader_files
    stdout.write_text("Error: Individual quota reached.")
    parsed = engines._parse_antigravity_conversation("example")
    users = [ev for ev in parsed["events"] if ev["type"] == "user_text"]
    assert [ev["text"] for ev in users] == [
        "Continue the previous task with its full context."]
    assert any("Individual quota reached" in block.get("text", "")
               for ev in parsed["events"] for block in ev.get("blocks", []))
    assert parsed["events"][-1]["diagnostic"] is True
    assert parsed["antigravity_provisional"] is True
    tail = engines._parse_antigravity_conversation("example", after_line=1)
    assert tail["events"] == [ev for ev in parsed["events"] if ev["line"] > 1]
    assert engines._parse_antigravity_conversation(
        "example", after_line=parsed["last_line"]) == {
            "events": [], "last_line": parsed["last_line"], "antigravity_provisional": True}


def test_completed_transcript_does_not_append_old_cli_output(reader_files):
    transcript, stdout, debug, db = reader_files
    stdout.write_text("Error: Old CLI output")
    preview = engines._parse_antigravity_conversation("example")
    with transcript.open("a") as f:
        f.write(json.dumps({"type": "PLANNER_RESPONSE", "content": "Completed."}) + "\n")
    parsed = engines._parse_antigravity_conversation("example", after_line=1)
    assert len(parsed["events"]) == 1
    assert parsed["events"][0]["blocks"] == [{"kind": "text", "text": "Completed."}]
    assert parsed["last_line"] == 2
    assert preview["last_line"] > parsed["last_line"]
    assert "antigravity_provisional" not in engines._parse_antigravity_conversation(
        "example", after_line=preview["last_line"])


def test_transcript_preserves_thinking_in_initial_and_incremental_reads(reader_files):
    transcript, _, _, _ = reader_files
    thought = "**Checking results**\n\n" + "Read another entry. " * 250 + "The final entry is ready."
    with transcript.open("a") as f:
        f.write(json.dumps({"type": "PLANNER_RESPONSE", "thinking": thought,
                            "content": "Completed."}) + "\n")
        f.write(json.dumps({"type": "PLANNER_RESPONSE", "signature": "fixture"}) + "\n")

    initial = engines._parse_antigravity_conversation("example")["events"]
    tail = engines._parse_antigravity_conversation("example", after_line=1)["events"]
    assert initial[1:] == tail
    assert tail[0]["blocks"] == [
        {"kind": "thinking", "text": thought, "signature_only": False},
        {"kind": "text", "text": "Completed."},
    ]
    assert tail[1]["blocks"] == [{"kind": "thinking", "text": "", "signature_only": True}]


def test_sidebar_skips_usage_without_replacing_conversation_cache(reader_files, monkeypatch):
    transcript, _, _, _ = reader_files
    with transcript.open("a") as f:
        f.write(json.dumps({
            "type": "PLANNER_RESPONSE", "content": "Completed.", "step_index": 7,
        }) + "\n")
    usage = Mock(return_value={7: {"in": 42}})
    monkeypatch.setattr(engines, "_antigravity_step_usage_map", usage)
    monkeypatch.setattr(server, "_detect_session_engine", lambda sid: "antigravity")
    monkeypatch.setattr(server, "_CONV_PARSE_CACHE", server.ByteBudgetCache(1 << 20, 4))

    sidebar = server.parse_conversation("example", tail=80, messages_only=True)
    usage.assert_not_called()
    assert not len(server._CONV_PARSE_CACHE)
    normal = server.parse_conversation("example")
    assert normal["events"][-1]["tokens_in"] == 42
    assert sidebar["events"][-1]["blocks"] == normal["events"][-1]["blocks"]
    assert sidebar["last_line"] == normal["last_line"] == 2
    server.parse_conversation("example", tail=80, messages_only=True)
    assert server.parse_conversation("example")["events"][-1]["tokens_in"] == 42
    usage.assert_called_once_with("example")


@pytest.mark.parametrize("source", ["stdout", "debug", "db", "wal"])
def test_cache_key_tracks_sources_even_with_cached_transcript(reader_files, monkeypatch, source):
    transcript, stdout, debug, db = reader_files
    monkeypatch.setattr(server, "_detect_session_engine", lambda sid: "antigravity")
    monkeypatch.setitem(server._CONV_PATH_CACHE, "example", str(transcript))
    before = server._conv_parse_jsonl_mtime("example")
    target = {"stdout": stdout, "debug": debug, "db": db,
              "wal": db.with_name(db.name + "-wal")}[source]
    target.write_text("New CLI activity")
    assert server._conv_parse_jsonl_mtime("example") != before


def test_stream_stops_probing_cli_logs_after_native_transcript(reader_files, monkeypatch):
    transcript, *_ = reader_files
    with transcript.open("a") as f:
        f.write(json.dumps({"type": "PLANNER_RESPONSE", "content": "Completed."}) + "\n")
    for source in ("hermes", "devin", "devin_cli", "grok", "gemini"):
        monkeypatch.setattr(server, f"_is_{source}_session", lambda sid: False)
    monkeypatch.setattr(server, "_session_acp_harness", lambda sid: None)
    monkeypatch.setattr(server, "_is_antigravity_session", lambda sid: True)
    reader_key = Mock(return_value=(1, ()))
    monkeypatch.setattr(server, "_antigravity_reader_cache_key", reader_key)
    # server.time is the process-wide time module, so background threads
    # left by earlier tests (e.g. agy-auth-relay) would consume this test's
    # scripted sleeps (ONCALL-21). Script only this thread's sleeps.
    real_sleep = time.sleep
    test_thread = threading.current_thread()
    stream_sleep = Mock(side_effect=[None, None, OSError()])

    def sleep(seconds):
        if threading.current_thread() is test_thread:
            return stream_sleep(seconds)
        return real_sleep(seconds)

    monkeypatch.setattr(server.time, "sleep", sleep)

    handler = Mock()
    server.CommandCenterHandler._stream_conversation(handler, "example", 1)

    reader_key.assert_called_once_with("example")
    handler.wfile.write.assert_called_once()
    assert b"Completed." in handler.wfile.write.call_args.args[0]
    assert stream_sleep.call_count == 3


def test_sidebar_tracks_native_transcript_and_reenables_cli_fallback(reader_files, monkeypatch):
    from ccc_server.ultra_fresh import FreshSession

    transcript, stdout, debug, _ = reader_files
    sid = "example"
    stdout.write_text("Error: Before native output.")
    log_lookup = Mock(return_value={"log_path": str(debug)})
    monkeypatch.setattr(engines, "_antigravity_cli_log_meta_for_session", log_lookup)
    monkeypatch.setattr(server, "_detect_session_engine", lambda sid: "antigravity")
    monkeypatch.setattr(server, "_resolve_spawn_log_for_session", lambda sid: (None, False))
    monkeypatch.setattr(server, "_get_queued_events_for_session", lambda sid: [])
    monkeypatch.setattr("ccc_server.ultra_fresh.TRANSCRIPT_CHECK_S", 0)

    reader = FreshSession(sid)
    assert "Before native output" in reader.read()[-1]["text"]
    provisional_line = reader.last_line
    with transcript.open("a") as handle:
        handle.write("\n" + json.dumps({
            "type": "PLANNER_RESPONSE", "content": "First native reply.",
        }) + "\n")
    assert reader.read()[-1]["text"] == "First native reply."
    # The fallback and native transcript can have the same last line.
    assert reader.last_line == provisional_line
    log_lookup.reset_mock()

    stdout.write_text("Error: Ignore this old fallback once native output exists.")
    assert reader.read() == []
    with transcript.open("a") as handle:
        handle.write(json.dumps({"type": "PLANNER_RESPONSE", "content": "Next native reply."}) + "\n")
    frame = reader.read()[-1]
    assert frame["text"] == "Next native reply."
    assert frame["source_mtime"] == transcript.stat().st_mtime_ns / 1e9
    log_lookup.assert_not_called()

    replacement = transcript.with_suffix(".next")
    last_native_line = reader.last_line
    replacement.write_text("\n" * (last_native_line - 1) + json.dumps({
        "type": "PLANNER_RESPONSE", "content": "Replacement native reply.",
    }) + "\n")
    replacement.replace(transcript)
    assert reader.read()[-1]["text"] == "Replacement native reply."
    assert reader.last_line == last_native_line
    log_lookup.assert_not_called()

    replacement.write_text(json.dumps({
        "type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "Retry the task.",
    }) + "\n")
    replacement.replace(transcript)
    stdout.write_text("Error: Fresh provisional diagnostic.")
    assert "Fresh provisional diagnostic" in reader.read()[-1]["text"]
    assert log_lookup.call_count

    log_lookup.reset_mock()
    stdout.write_text("Error: Another provisional update.")
    reader.read()
    assert log_lookup.call_count

    transcript.unlink()
    stdout.write_text("Error: Native file disappeared.")
    assert "Native file disappeared" in reader.read()[-1]["text"]
