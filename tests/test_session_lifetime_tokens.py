"""Regression coverage for lifetime token totals on conversation rows."""

import json
from pathlib import Path

import server


def _write_jsonl(path, rows):
    path.write_text(
        "".join(json.dumps(row) + "\n" for row in rows),
        encoding="utf-8",
    )


def test_claude_tail_meta_sums_reported_usage_once_per_message(tmp_path):
    transcript = tmp_path / "claude.jsonl"
    first = {
        "type": "assistant",
        "timestamp": "2026-07-30T10:00:00Z",
        "message": {
            "id": "msg-1",
            "model": "claude-test",
            "usage": {
                "input_tokens": 100,
                "cache_creation_input_tokens": 20,
                "cache_read_input_tokens": 30,
                "output_tokens": 40,
            },
            "content": [{"type": "text", "text": "First reply"}],
        },
    }
    _write_jsonl(transcript, [
        first,
        first,  # Resumed transcripts can replay the same message id.
        {
            "type": "assistant",
            "timestamp": "2026-07-30T10:01:00Z",
            "message": {
                "id": "msg-2",
                "model": "claude-test",
                "usage": {"input_tokens": 50, "output_tokens": 5},
                "content": [{"type": "text", "text": "Second reply"}],
            },
        },
    ])

    meta = server._extract_tail_meta(transcript)

    assert meta["lifetime_tokens"] == 245


def _assistant(message_id, input_tokens):
    return {
        "type": "assistant",
        "timestamp": "2026-07-30T10:00:00Z",
        "message": {
            "id": message_id,
            "model": "claude-test",
            "usage": {"input_tokens": input_tokens},
            "content": [{"type": "text", "text": message_id}],
        },
    }


def test_tail_meta_resume_reads_only_the_appended_lines(tmp_path):
    """A grown transcript must fold the suffix onto the saved totals.

    Zeroing the cached total and forgetting the first message id makes a
    full reread disagree with a suffix fold: the reread would see 100 again.
    """
    transcript = tmp_path / "grow.jsonl"
    _write_jsonl(transcript, [_assistant("msg-1", 100)])
    first = server._extract_tail_meta(transcript)
    assert first["lifetime_tokens"] == 100
    assert isinstance(first.get("usage_message_ids"), list)
    assert "msg-1" in first["usage_message_ids"]

    cached = server._conv_meta_cache[str(transcript)]
    cached["lifetime_tokens"] = 0
    cached["total_input_tokens"] = 0
    cached["usage_message_ids"] = []
    with transcript.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(_assistant("msg-2", 7)) + "\n")

    second = server._extract_tail_meta(transcript)

    assert second["lifetime_tokens"] == 7
    assert "msg-2" in second["usage_message_ids"]


def test_tail_meta_resume_ignores_a_replayed_message_id(tmp_path):
    transcript = tmp_path / "replay.jsonl"
    _write_jsonl(transcript, [_assistant("msg-1", 100)])
    assert server._extract_tail_meta(transcript)["lifetime_tokens"] == 100
    with transcript.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(_assistant("msg-1", 100)) + "\n")
        handle.write(json.dumps(_assistant("msg-2", 5)) + "\n")

    assert server._extract_tail_meta(transcript)["lifetime_tokens"] == 105


def test_tail_meta_cache_hit_stamps_a_cursor_for_the_next_append(tmp_path):
    """An old cache entry has totals but no cursor. Stamp it without rereading.

    The following append must add only the new message. A full reread would
    also see the first message and total 107.
    """
    transcript = tmp_path / "stamp.jsonl"
    _write_jsonl(transcript, [_assistant("msg-1", 100)])
    first = server._extract_tail_meta(transcript)
    assert first["lifetime_tokens"] == 100
    cached = server._conv_meta_cache[str(transcript)]
    for key in ("scanned_bytes", "resume_prefix", "usage_message_ids", "scan_pos"):
        cached.pop(key, None)

    stamped = server._extract_tail_meta(transcript)

    assert stamped["lifetime_tokens"] == 100
    assert stamped["scanned_bytes"] == transcript.stat().st_size
    cached = server._conv_meta_cache[str(transcript)]
    cached["lifetime_tokens"] = 0
    cached["total_input_tokens"] = 0
    cached["usage_message_ids"] = []
    with transcript.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(_assistant("msg-2", 7)) + "\n")

    assert server._extract_tail_meta(transcript)["lifetime_tokens"] == 7


def test_tail_meta_partial_line_keeps_the_resume_cursor(tmp_path):
    """A mid-write tail must not throw away the cursor and reread the file."""
    transcript = tmp_path / "partial.jsonl"
    _write_jsonl(transcript, [_assistant("msg-1", 100)])
    first = server._extract_tail_meta(transcript)
    cursor = first["scanned_bytes"]
    cached = server._conv_meta_cache[str(transcript)]
    cached["lifetime_tokens"] = 0
    cached["total_input_tokens"] = 0
    cached["usage_message_ids"] = []
    partial = json.dumps(_assistant("msg-2", 7))
    with transcript.open("a", encoding="utf-8") as handle:
        handle.write(partial[:12])

    mid = server._extract_tail_meta(transcript)

    assert mid["lifetime_tokens"] == 0
    assert mid["scanned_bytes"] == cursor
    with transcript.open("a", encoding="utf-8") as handle:
        handle.write(partial[12:] + "\n")

    assert server._extract_tail_meta(transcript)["lifetime_tokens"] == 7


def test_tail_meta_recovers_a_complete_record_ignored_by_the_old_cache(tmp_path):
    transcript = tmp_path / "unterminated.jsonl"
    _write_jsonl(transcript, [_assistant("msg-1", 100)])
    old_cache = server._extract_tail_meta(transcript)
    with transcript.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(_assistant("msg-2", 7)))
    stat = transcript.stat()
    # The old parser cached the new file size but kept the preceding cursor.
    old_cache["cache_key"] = (stat.st_mtime_ns, stat.st_size)

    recovered = server._extract_tail_meta(transcript)

    assert recovered["lifetime_tokens"] == 107
    assert server._extract_tail_meta(transcript) is recovered
    with transcript.open("a", encoding="utf-8") as handle:
        handle.write("\n")
        handle.write(json.dumps(_assistant("msg-3", 3)) + "\n")
    assert server._extract_tail_meta(transcript)["lifetime_tokens"] == 110


def test_tail_meta_rewritten_prefix_scans_the_whole_file(tmp_path):
    transcript = tmp_path / "rewrite.jsonl"
    _write_jsonl(transcript, [_assistant("msg-1", 100)])
    first = server._extract_tail_meta(transcript)
    assert first["lifetime_tokens"] == 100
    cached = server._conv_meta_cache[str(transcript)]
    cached["lifetime_tokens"] = 0
    cached["total_input_tokens"] = 0
    cached["usage_message_ids"] = []
    # Longer than the original, but not an append: the opening bytes change.
    replacement = _assistant("msg-9", 40)
    replacement["timestamp"] = "2026-08-01T11:11:11Z"
    replacement["message"]["content"][0]["text"] = "x" * 80
    _write_jsonl(transcript, [replacement])
    assert transcript.stat().st_size > first["cache_key"][1]

    rescanned = server._extract_tail_meta(transcript)

    assert rescanned["lifetime_tokens"] == 40


def test_codex_tail_meta_uses_latest_cumulative_total(tmp_path):
    rollout = tmp_path / "rollout.jsonl"
    _write_jsonl(rollout, [
        {
            "type": "event_msg",
            "timestamp": "2026-07-30T10:00:00Z",
            "payload": {
                "type": "token_count",
                "info": {
                    "total_token_usage": {
                        "input_tokens": 100,
                        "output_tokens": 20,
                        "total_tokens": 120,
                    },
                },
            },
        },
        {
            "type": "event_msg",
            "timestamp": "2026-07-30T10:01:00Z",
            "payload": {
                "type": "token_count",
                "info": {
                    "total_token_usage": {
                        "input_tokens": 390,
                        "output_tokens": 66,
                        "total_tokens": 456,
                    },
                },
            },
        },
    ])

    meta = server._extract_codex_tail_meta(rollout)

    assert meta["lifetime_tokens"] == 456


def test_kimi_lifetime_tokens_increment_without_double_counting(tmp_path):
    session_dir = tmp_path / "session"
    wire = session_dir / "agents" / "main" / "wire.jsonl"
    wire.parent.mkdir(parents=True)
    _write_jsonl(wire, [
        {
            "type": "usage.record",
            "usageScope": "turn",
            "usage": {
                "inputOther": 100,
                "inputCacheRead": 20,
                "inputCacheCreation": 10,
                "output": 5,
            },
        },
        {
            "type": "usage.record",
            "usageScope": "session",
            "usage": {"inputOther": 999},
        },
    ])

    assert server._kimi_wire_lifetime_tokens(session_dir) == 135

    with wire.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({
            "type": "usage.record",
            "usageScope": "turn",
            "usage": {"inputOther": 50, "output": 15},
        }) + "\n")

    assert server._kimi_wire_lifetime_tokens(session_dir) == 200


def test_gemini_tail_meta_sums_message_totals(tmp_path, monkeypatch):
    chat = tmp_path / "chat.json"
    chat.write_text(json.dumps({
        "sessionId": "gemini-test",
        "messages": [
            {
                "type": "gemini",
                "timestamp": "2026-07-30T10:00:00Z",
                "model": "gemini-test",
                "tokens": {"input": 100, "output": 20, "total": 120},
            },
            {
                "type": "gemini",
                "timestamp": "2026-07-30T10:01:00Z",
                "model": "gemini-test",
                "tokens": {"input": 250, "output": 86, "total": 336},
            },
        ],
    }), encoding="utf-8")
    monkeypatch.setattr(server, "_gemini_project_root_for_chat", lambda _path: str(tmp_path))

    meta = server._extract_gemini_tail_meta(chat)

    assert meta["lifetime_tokens"] == 456


def test_sidebar_renders_lifetime_tokens_beside_context_percent():
    app_js = Path("static/app.js").read_text(encoding="utf-8")
    app_css = Path("static/app.css").read_text(encoding="utf-8")
    server_py = Path("server.py").read_text(encoding="utf-8")

    assert "conv-lifetime-tokens" in app_js
    assert "lifetimeTokensHtml" in app_js
    assert app_js.index("lifetimeTokensHtml || ''") < app_js.index("pctBadgeHtml || ''")
    assert ".conv-lifetime-tokens" in app_css
    assert '"lifetime_tokens"' in server_py
