# Copyright (c) 2026 Amir Fish. All rights reserved.
# SPDX-License-Identifier: FSL-1.1-MIT
"""Per-message Translate through Claude Haiku 5.5 (double-click the 🌐
button; a single click stays on-device with Chrome Translator / Bergamot).

The browser sends the turn already split into HTML fragments (the same
blocks the Bergamot path translates); Haiku returns one translated fragment
per input, tags kept. CCC's server is stdlib-only, so this calls the Messages
API over urllib rather than pulling in the SDK.

Key lookup, first hit wins: ANTHROPIC_API_KEY in the environment, a Vault
entry for ANTHROPIC_API_KEY, a BYOK "anthropic" key, the Car Mode key. The
key never leaves the server; responses carry only text and usage."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

MODEL = "claude-haiku-5-5"
API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2026-10-21"
# Haiku 5.5 rate card for prompts <= 100K tokens (USD per 1M tokens).
COST_IN_PER_1M = 0.10
COST_OUT_PER_1M = 0.50
MAX_BODY_BYTES = 1024 * 1024
MAX_FRAGMENTS = 400
MAX_CHARS = 60000
TIMEOUT_S = 120

LANGUAGES = {
    "en": "English", "he": "Hebrew", "es": "Spanish", "fr": "French",
    "de": "German", "it": "Italian", "pt": "Portuguese", "ru": "Russian",
    "ar": "Arabic", "zh": "Simplified Chinese", "ja": "Japanese",
    "ko": "Korean", "hi": "Hindi", "nl": "Dutch", "pl": "Polish",
    "tr": "Turkish", "uk": "Ukrainian",
}

SYSTEM_PROMPT = (
    "You translate fragments of an AI coding assistant's chat message for a "
    "reader who prefers {lang}. Each fragment is an HTML snippet.\n"
    "- Translate only the human-readable prose into natural, fluent {lang}.\n"
    "- Keep every HTML tag and attribute exactly as given, in the same "
    "structure; move inline tags only when the target word order needs it.\n"
    "- Leave the contents of <code>, <kbd> and <samp> unchanged, and keep "
    "URLs, file paths, commands, flags, identifiers, numbers, version "
    "strings and product names as written.\n"
    "- A fragment already in {lang}, or with nothing to translate, comes "
    "back unchanged.\n"
    "Return exactly one translation per input fragment, in the same order."
)


class TranslateError(Exception):
    def __init__(self, message, status=502, code="translate_failed"):
        super().__init__(message)
        self.status = status
        self.code = code


def _looks_like_key(value):
    return isinstance(value, str) and value.strip().startswith("sk-ant-")


def resolve_api_key():
    """The first Anthropic API key CCC can see, or None."""
    env = os.environ.get("ANTHROPIC_API_KEY", "")
    if _looks_like_key(env):
        return env.strip()
    try:
        from ccc_server import vault
        entries = vault.vault_list_entries()
        # Env-var-tagged entries first, then any entry named like
        # "anthropic-api-key" / "anthropic-api-key.token" (ccc secret request).
        names = [e.get("name") for e in entries if e.get("env_var") == "ANTHROPIC_API_KEY"]
        names += [e.get("name") for e in entries
                  if "anthropic" in str(e.get("name") or "").lower() and e.get("name") not in names]
        for name in names:
            value = vault.vault_get_value(name) if name else None
            if _looks_like_key(value):
                return value.strip()
    except Exception:
        pass
    try:
        from ccc_server import byok
        for profile in byok.byok_list_profiles():
            if "anthropic" in profile.get("providers", []):
                value = byok.byok_get_key(profile["name"], "anthropic")
                if _looks_like_key(value):
                    return value.strip()
    except Exception:
        pass
    try:
        from ccc_server import core
        load = getattr(core, "_load_car_mode_config", None)
        value = (load() if load else {}).get("anthropic_api_key")
        if _looks_like_key(value):
            return value.strip()
    except Exception:
        pass
    return None


def has_api_key():
    return resolve_api_key() is not None


def _post(payload, key):
    req = urllib.request.Request(
        API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "content-type": "application/json",
            "x-api-key": key,
            "anthropic-version": API_VERSION,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read()).get("error", {}).get("message") or ""
        except Exception:
            detail = ""
        if e.code == 401:
            raise TranslateError("Anthropic rejected the API key", 502, "bad_key")
        if e.code == 429:
            raise TranslateError("Anthropic rate limit; try again in a moment", 503, "rate_limited")
        raise TranslateError(f"Anthropic API error {e.code}: {detail}".strip(": "), 502)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise TranslateError(f"Could not reach Anthropic: {getattr(e, 'reason', e)}", 502, "network")


def translate_fragments(fragments, target):
    """Translate HTML fragments into `target`. Returns (translations, usage)."""
    lang = LANGUAGES.get(target)
    if not lang:
        raise TranslateError(f"Unsupported language: {target}", 400, "bad_request")
    if not isinstance(fragments, list) or not fragments or not all(isinstance(f, str) for f in fragments):
        raise TranslateError("fragments must be a non-empty list of strings", 400, "bad_request")
    if len(fragments) > MAX_FRAGMENTS or sum(len(f) for f in fragments) > MAX_CHARS:
        raise TranslateError("This turn is too long to translate with Haiku", 413, "too_long")
    key = resolve_api_key()
    if not key:
        raise TranslateError(
            "No Anthropic API key. Add one in Settings → Keys (Anthropic) or the Vault as ANTHROPIC_API_KEY.",
            412, "no_key")
    payload = {
        "model": MODEL,
        "max_tokens": 32000,
        # Translation needs no reasoning: thinking off (allowed at effort <= high
        # on Haiku 5.5) keeps every output token billable text.
        "thinking": {"type": "disabled"},
        "system": SYSTEM_PROMPT.format(lang=lang),
        "output_config": {
            "effort": "low",
            "format": {
                "type": "json_schema",
                "schema": {
                    "type": "object",
                    "properties": {"translations": {"type": "array", "items": {"type": "string"}}},
                    "required": ["translations"],
                    "additionalProperties": False,
                },
            },
        },
        "messages": [{
            "role": "user",
            "content": json.dumps({"target_language": lang, "fragments": fragments}, ensure_ascii=False),
        }],
    }
    data = _post(payload, key)
    stop = data.get("stop_reason")
    if stop == "refusal":
        raise TranslateError("Haiku declined to translate this turn", 422, "refusal")
    if stop == "max_tokens":
        raise TranslateError("This turn is too long to translate with Haiku", 413, "too_long")
    text = next((b.get("text") for b in data.get("content") or [] if b.get("type") == "text"), None)
    try:
        translations = json.loads(text or "")["translations"]
    except (ValueError, KeyError, TypeError):
        raise TranslateError("Haiku returned an unreadable translation", 502)
    if len(translations) != len(fragments) or not all(isinstance(t, str) for t in translations):
        raise TranslateError("Haiku returned the wrong number of fragments", 502)
    raw = data.get("usage") or {}
    tokens_in = int(raw.get("input_tokens") or 0)
    tokens_out = int(raw.get("output_tokens") or 0)
    cost = round(tokens_in * COST_IN_PER_1M / 1e6 + tokens_out * COST_OUT_PER_1M / 1e6, 6)
    usage = {"input_tokens": tokens_in, "output_tokens": tokens_out, "cost_usd": cost}
    try:
        from ccc_server import byok
        byok.byok_record_usage(engine="translate", model=MODEL, provider="anthropic",
                               tokens_in=tokens_in, tokens_out=tokens_out, cost_usd=cost)
    except Exception:
        pass
    return translations, usage


def handle_api_get(handler):
    """GET /api/translate/llm -> {"available": bool, "model": ...}."""
    handler.send_json({"ok": True, "available": has_api_key(), "model": MODEL})


def handle_api_post(handler):
    """POST /api/translate/llm {"target": "he", "fragments": [html, ...]}."""
    try:
        length = int(handler.headers.get("Content-Length", "0"))
        if not 0 < length <= MAX_BODY_BYTES:
            handler.send_json({"ok": False, "error": "Body is missing or too large", "code": "too_long"}, 413)
            return
        body = json.loads(handler.rfile.read(length))
        if not isinstance(body, dict):
            raise ValueError("Expected object")
    except (ValueError, OSError):
        handler.send_json({"ok": False, "error": "Invalid request", "code": "bad_request"}, 400)
        return
    try:
        translations, usage = translate_fragments(body.get("fragments"), str(body.get("target") or ""))
    except TranslateError as e:
        handler.send_json({"ok": False, "error": str(e), "code": e.code}, e.status)
        return
    handler.send_json({"ok": True, "model": MODEL, "translations": translations, "usage": usage})
