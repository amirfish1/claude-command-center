import json

import pytest

from ccc_server import translate_llm as tl


def _response(translations, stop="end_turn"):
    return {
        "stop_reason": stop,
        "content": [{"type": "text", "text": json.dumps({"translations": translations})}],
        "usage": {"input_tokens": 1000, "output_tokens": 2000},
    }


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")


def test_translates_fragments_and_reports_cost(monkeypatch, key):
    sent = {}

    def fake_post(payload, api_key):
        sent.update(payload=payload, key=api_key)
        return _response(["<b>שלום</b>", "עולם"])

    monkeypatch.setattr(tl, "_post", fake_post)
    out, usage = tl.translate_fragments(["<b>Hello</b>", "world"], "he")
    assert out == ["<b>שלום</b>", "עולם"]
    assert usage == {"input_tokens": 1000, "output_tokens": 2000, "cost_usd": 0.0011}
    p = sent["payload"]
    assert sent["key"] == "sk-ant-test"
    assert p["model"] == "claude-haiku-5-5"
    assert p["thinking"] == {"type": "disabled"}
    assert p["output_config"]["effort"] == "low"
    assert "Hebrew" in p["system"]
    assert "temperature" not in p
    assert json.loads(p["messages"][0]["content"])["fragments"] == ["<b>Hello</b>", "world"]


def test_fragment_count_mismatch_is_an_error(monkeypatch, key):
    monkeypatch.setattr(tl, "_post", lambda payload, k: _response(["only one"]))
    with pytest.raises(tl.TranslateError, match="wrong number"):
        tl.translate_fragments(["a", "b"], "he")


@pytest.mark.parametrize("stop,code", [("refusal", "refusal"), ("max_tokens", "too_long")])
def test_stop_reasons(monkeypatch, key, stop, code):
    monkeypatch.setattr(tl, "_post", lambda payload, k: _response(["x"], stop))
    with pytest.raises(tl.TranslateError) as e:
        tl.translate_fragments(["a"], "he")
    assert e.value.code == code


def test_no_key(monkeypatch):
    monkeypatch.setattr(tl, "resolve_api_key", lambda: None)
    with pytest.raises(tl.TranslateError) as e:
        tl.translate_fragments(["a"], "he")
    assert e.value.code == "no_key" and e.value.status == 412


def test_rejects_bad_input(key):
    with pytest.raises(tl.TranslateError):
        tl.translate_fragments(["a"], "xx")
    with pytest.raises(tl.TranslateError):
        tl.translate_fragments([], "he")
    with pytest.raises(tl.TranslateError) as e:
        tl.translate_fragments(["a" * (tl.MAX_CHARS + 1)], "he")
    assert e.value.code == "too_long"


def test_env_key_must_look_like_anthropic(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "AIza-not-anthropic")
    # A non sk-ant value in the env is skipped (later stores may still supply one).
    assert tl.resolve_api_key() != "AIza-not-anthropic"


def test_vault_entry_from_secret_request(monkeypatch):
    import types, sys
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    fake = types.SimpleNamespace(
        vault_list_entries=lambda: [{"name": "openai-live-key", "env_var": "OPENAI_API_KEY"},
                                    {"name": "anthropic-api-key.token"}],
        vault_get_value=lambda n: {"anthropic-api-key.token": "sk-ant-vault"}.get(n),
    )
    import ccc_server
    monkeypatch.setattr(ccc_server, "vault", fake, raising=False)
    monkeypatch.setitem(sys.modules, "ccc_server.vault", fake)
    assert tl.resolve_api_key() == "sk-ant-vault"
