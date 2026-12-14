"""CCC-883: owner-wait rows name the engine that worked them, from evidence."""
from unittest import mock

import server
from ccc_server import fleet, queue_events


def test_recorded_attempt_wins_and_unknown_stays_blank():
    with mock.patch.object(server, "_detect_session_engine", return_value="claude"), \
            mock.patch.object(server, "_find_session_jsonl", return_value=None):
        rows = queue_events.with_session_engine([
            {"ref": "A-1", "token_usage": {"attempts": [{"engine": "grok"}, {"engine": "codex"}]}},
            {"ref": "A-2", "claimed_session_id": "gone"},
            {"ref": "A-3"},
        ])
    assert rows[0]["session_engine"] == "codex"
    assert "session_engine" not in rows[1] and "session_engine" not in rows[2]
    assert "session_engine" in fleet._OWNER_WAIT_PEER_FIELDS


def test_history_session_resolves_when_claim_was_released():
    item = {"ref": "A-4", "history": [{"event": "claim", "by": {"session_id": "s1"}}]}
    with mock.patch.object(server, "_detect_session_engine", return_value="claude"), \
            mock.patch.object(server, "_find_session_jsonl", return_value="/x/s1.jsonl"):
        assert queue_events.with_session_engine([item])[0]["session_engine"] == "claude"
    assert "session_engine" not in item
