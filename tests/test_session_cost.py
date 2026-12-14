"""Regression coverage for cache-aware Claude session cost estimates."""

import json
import time

import pytest

import server
from ccc_server import morning_launch


@pytest.fixture(autouse=True)
def _table_prices_only(tmp_path, monkeypatch):
    # The host's fetched OpenAI prices override the table; keep them out.
    monkeypatch.setattr(server, "_OPENAI_PRICING_CATALOG_FILE", tmp_path / "absent.json")
    monkeypatch.setattr(morning_launch, "_RATES_KNOWN_MEMO", {})


def test_claude_usage_cost_breakdown_prices_each_cache_bucket():
    cost = server._claude_usage_cost_breakdown(
        "claude-opus-5",
        {
            "input_tokens": 1_000_000,
            "cache_creation_input_tokens": 1_000_000,
            "cache_read_input_tokens": 1_000_000,
            "output_tokens": 1_000_000,
        },
    )

    assert cost["input"] == pytest.approx(5.0)
    assert cost["cache_creation"] == pytest.approx(6.25)
    assert cost["cache_read"] == pytest.approx(0.5)
    assert cost["output"] == pytest.approx(25.0)
    assert cost["total"] == pytest.approx(36.75)


def test_claude_usage_cost_breakdown_uses_one_hour_cache_write_rate():
    cost = server._claude_usage_cost_breakdown(
        "claude-opus-5",
        {
            "cache_creation_input_tokens": 1_000_000,
            "cache_creation": {"ephemeral_1h_input_tokens": 1_000_000},
        },
    )

    assert cost["cache_creation"] == pytest.approx(10.0)
    assert cost["total"] == pytest.approx(10.0)


def test_fable_5_1_uses_its_discounted_cache_read_rate():
    cost = server._claude_usage_cost_breakdown(
        "claude-fable-5-1",
        {"cache_read_input_tokens": 1_000_000},
    )

    assert cost["cache_read"] == pytest.approx(0.25)
    assert cost["total"] == pytest.approx(0.25)


def test_fable_5_2_uses_its_list_prices():
    cost = server._claude_usage_cost_breakdown(
        "claude-fable-5-2",
        {
            "input_tokens": 1_000_000,
            "cache_read_input_tokens": 1_000_000,
            "output_tokens": 1_000_000,
        },
    )

    assert cost["input"] == pytest.approx(8.0)
    assert cost["cache_read"] == pytest.approx(0.2)
    assert cost["output"] == pytest.approx(40.0)


def test_claude_tail_meta_exposes_cache_aware_session_cost(tmp_path):
    transcript = tmp_path / "claude.jsonl"
    transcript.write_text(json.dumps({
        "type": "assistant",
        "message": {
            "id": "msg-1",
            "model": "claude-opus-5",
            "usage": {
                "input_tokens": 1_000_000,
                "cache_creation_input_tokens": 1_000_000,
                "cache_read_input_tokens": 1_000_000,
                "output_tokens": 1_000_000,
            },
            "content": [],
        },
    }) + "\n", encoding="utf-8")

    meta = server._extract_tail_meta(transcript)

    assert meta["cost_usd"] == pytest.approx(36.75)
    assert meta["cost_breakdown_usd"]["cache_read"] == pytest.approx(0.5)
    assert meta["total_cache_creation_tokens"] == 1_000_000
    assert meta["total_cache_read_tokens"] == 1_000_000


def test_week_rankings_force_refresh_bypasses_cached_rows(monkeypatch):
    cached = [{"session_id": "stale", "week_tokens": 99}]
    monkeypatch.setattr(server, "_THROUGHPUT_RANKINGS_CACHE", {
        "week": {"ts": time.time(), "rankings": cached},
    })
    monkeypatch.setattr(server, "_live_weekly_usage", lambda: None)
    monkeypatch.setattr(server, "_throughput_recent_conversations", lambda *_: [])

    assert server._throughput_week_rankings() == cached
    assert server._throughput_week_rankings(force_refresh=True) == []


@pytest.mark.parametrize(
    ("engine", "model", "expected"),
    [
        ("codex", "gpt-6-astra", 10.0 + 0.0 + 1.0 + 50.0),
        ("codex", "gpt-5.6-sol", 5.0 + 6.25 + 0.5 + 30.0),
        ("codex", "gpt-5.6-terra", 2.0 + 2.5 + 0.2 + 12.0),
        ("codex", "gpt-5.6-luna", 0.2 + 0.25 + 0.02 + 1.2),
        ("kimi", "kimi-code/k3", 3.0 + 3.0 + 0.3 + 15.0),
        ("kimi", "kimi-code/kimi-for-coding", 0.95 + 0.95 + 0.19 + 4.0),
        (
            "kimi",
            "kimi-code/kimi-for-coding-highspeed",
            1.9 + 1.9 + 0.38 + 8.0,
        ),
    ],
)
def test_session_usage_cost_prices_cross_engine_cache_buckets(
    engine, model, expected
):
    result = server._session_usage_cost(engine, model, {
        "total_input_tokens": 1_000_000,
        "total_cache_creation_tokens": 1_000_000,
        "total_cache_read_tokens": 1_000_000,
        "total_output_tokens": 1_000_000,
    })

    assert result["cost_usd"] == pytest.approx(expected)
    assert result["cost_basis"] == "api_list_price"
    assert result["cost_model"]


def test_session_usage_cost_marks_unknown_model_fallback(monkeypatch):
    monkeypatch.delenv("CCC_KIMI_MODEL", raising=False)
    result = server._session_usage_cost("kimi", "future-unknown", {
        "total_input_tokens": 1_000_000,
        "total_cache_creation_tokens": 0,
        "total_cache_read_tokens": 0,
        "total_output_tokens": 0,
    })

    assert result["cost_usd"] == pytest.approx(3.0)
    assert result["cost_basis"] == "engine_fallback"
    assert result["cost_model"] == "kimi-code/k3"


def test_session_usage_cost_normalizes_bad_and_empty_totals():
    result = server._session_usage_cost("codex", "gpt-5.6-sol", {
        "total_input_tokens": "bad",
        "total_cache_creation_tokens": None,
        "total_cache_read_tokens": -5,
        "total_output_tokens": 0,
    })

    assert result["cost_usd"] == 0
    assert all(value == 0 for value in result["cost_breakdown_usd"].values())


def test_astra_6_3_uses_its_own_list_price():
    cost = server._session_usage_cost("codex", "gpt-6.3-astra", {
        "total_input_tokens": 1_000_000,
        "total_cache_read_tokens": 1_000_000,
        "total_output_tokens": 1_000_000,
    })

    assert cost["cost_usd"] == pytest.approx(8.0 + 0.4 + 40.0)
    assert cost["cost_basis"] == "api_list_price"


def test_model_newer_than_the_table_uses_the_discovered_price(tmp_path, monkeypatch):
    catalog = tmp_path / "openai-pricing.json"
    catalog.write_text(json.dumps({"pricing": {
        "gpt-99.1-astra": {"input": 7.0, "cache_read": 0.7, "output": 70.0},
    }}), encoding="utf-8")
    monkeypatch.setattr(server, "_OPENAI_PRICING_CATALOG_FILE", catalog)
    monkeypatch.setattr(morning_launch, "_RATES_KNOWN_MEMO", {})

    rates, known = server._rates_for_model_known("gpt-99.1-astra")

    assert known
    assert rates == [7.0, 0.0, 0.7, 70.0]


def test_fetched_price_overrides_a_stale_table_row(tmp_path, monkeypatch):
    catalog = tmp_path / "openai-pricing.json"
    catalog.write_text(json.dumps({"pricing": {
        "gpt-5.6-terra": {"input": 1.5, "cache_read": 0.15, "output": 9.0},
    }}), encoding="utf-8")
    monkeypatch.setattr(server, "_OPENAI_PRICING_CATALOG_FILE", catalog)

    rates, known = server._rates_for_model_known("gpt-5.6-terra")

    assert known
    assert rates == [1.5, 2.5, 0.15, 9.0]
