"""Throughput must not count Claude Code's synthetic API-error turns.

When a headless or interactive call fails client-side (rate limit,
authentication), Claude Code appends an assistant message with model
`<synthetic>`, zero usage and an error text such as "You've hit your
5-hour limit". No model call ever happened, so the throughput window
must not count it as a turn — otherwise rate-limit error storms (e.g.
title-generation retries) crowd real sessions out of the burn drilldown.
"""

import collections
from types import SimpleNamespace

import pytest

from ccc_server import usage_stats


@pytest.fixture(autouse=True)
def stub_core(monkeypatch):
    """usage_stats delegates usage normalization to the server core; the
    synthetic-turn filter under test runs before any of that, so a zeroed
    normalize result is enough for the real-model control turn."""
    def normalize(usage, *, engine="", model=""):
        out = collections.defaultdict(lambda: 0)
        out["engine"] = engine
        out["model"] = model
        return out
    monkeypatch.setattr(usage_stats, "_core", SimpleNamespace(
        _throughput_normalize_usage=normalize,
    ))


def _events(model):
    return [
        {"type": "user_text", "ts": "2026-12-16T14:07:48.319Z"},
        {
            "type": "assistant",
            "model": model,
            "ts": "2026-12-16T14:07:48.712Z",
            "message_id": "m1",
        },
    ]


def test_synthetic_error_turn_is_not_counted():
    turns = usage_stats._throughput_turns_from_events(
        _events("<synthetic>"), session_id="s1", engine="claude"
    )
    assert turns == []


def test_real_model_turn_is_still_counted():
    turns = usage_stats._throughput_turns_from_events(
        _events("claude-haiku-4-5-20251001"), session_id="s1", engine="claude"
    )
    assert len(turns) == 1
    assert turns[0]["model"] == "claude-haiku-4-5-20251001"


def test_dedupe_drops_cached_synthetic_turns():
    """Turn caches written before the extraction filter still carry ghost
    turns; the dedupe funnel every consumer passes through must drop them."""
    cached = [
        {"message_id": "m1", "model": "<synthetic>", "engine": "claude",
         "t_start": "2026-12-16T14:07:48.319Z", "t_end": "2026-12-16T14:07:48.712Z"},
        {"message_id": "m2", "model": "claude-haiku-4-5-20251001", "engine": "claude",
         "t_start": "2026-12-16T14:08:00.000Z", "t_end": "2026-12-16T14:08:05.000Z"},
    ]
    deduped = usage_stats._throughput_dedupe_turns(cached)
    assert [t["model"] for t in deduped] == ["claude-haiku-4-5-20251001"]
