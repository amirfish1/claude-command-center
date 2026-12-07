"""One-click Claude Code re-authentication (ccc_server/claude_auth.py).

The login flow runs for real: a real tmux session, driving a stand-in
`claude` script (CCC_CLAUDE_BIN) that behaves like `claude auth login`:
prints the authorize URL, reads the pasted code, writes its logged-in state.
"""

import json
import time
import uuid

import pytest

import server
from ccc_server import claude_auth as ca
from ccc_server import fleet


def _write_jsonl(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def _assistant(text, **extra):
    ev = {
        "type": "assistant",
        "timestamp": "2026-09-26T10:00:00Z",
        "message": {"id": "m-" + uuid.uuid4().hex[:6], "model": "<synthetic>",
                    "content": [{"type": "text", "text": text}]},
    }
    ev.update(extra)
    return ev


# -- detection ---------------------------------------------------------------


def test_synthetic_auth_error_turn_flags_the_row(tmp_path):
    t = tmp_path / "s.jsonl"
    _write_jsonl(t, [_assistant("Not logged in · Please run /login",
                                error="authentication_failed", isApiErrorMessage=True)])
    meta = server._extract_tail_meta(t)
    assert meta["last_api_error"] == "authentication_failed"
    assert ca.claude_auth_failed_from_meta(meta) is True


def test_later_real_turn_clears_the_flag(tmp_path):
    t = tmp_path / "s.jsonl"
    _write_jsonl(t, [
        _assistant("Failed to authenticate. OAuth session expired and could not be refreshed",
                   error="authentication_failed", isApiErrorMessage=True),
        _assistant("All good now, continuing."),
    ])
    meta = server._extract_tail_meta(t)
    assert meta["last_api_error"] is None
    assert ca.claude_auth_failed_from_meta(meta) is False


def test_text_fallback_only_for_short_messages():
    short = {"last_assistant_text": "Failed to authenticate: OAuth session expired and could not be refreshed"}
    assert ca.claude_auth_failed_from_meta(short) is True
    long_answer = {"last_assistant_text": "Here is how to handle 'Failed to authenticate' errors. " * 30}
    assert ca.claude_auth_failed_from_meta(long_answer) is False
    assert ca.claude_auth_failed_from_meta({"last_assistant_text": "claude is not authenticated"}) is True
    assert ca.claude_auth_failed_from_meta({"last_api_error": "rate_limit",
                                            "last_assistant_text": "Not logged in · Please run /login"}) is False


# -- gating + routing --------------------------------------------------------


def test_endpoints_are_preview_gated(monkeypatch, tmp_path):
    from ccc_server import log_parse
    # Saved developer flags must not turn this disabled-feature test into
    # a real login attempt on the host.
    monkeypatch.setenv("CCC_FF_CLAUDE_REAUTH", "0")
    monkeypatch.setattr(log_parse, "FEATURE_FLAGS_FILE", tmp_path / "feature-flags.json")
    monkeypatch.setattr(ca, "claude_auth_start", lambda **kw: pytest.fail("started disabled login"))
    payload, status = ca.claude_auth_handle("start", {})
    assert status == 403 and payload["error"] == "feature_disabled"
    assert ca.claude_auth_handle("bogus", {"via_route": True})[1] == 404


def test_route_table_dedupes_submit_and_stamps_via_route(monkeypatch):
    spec = fleet._FEDERATION_ROUTE_ACTIONS
    assert spec["claude_auth_submit"] == ("POST", "/api/claude-auth/submit", True)
    assert spec["claude_auth_start"][2] is False
    seen = {}

    def fake_self_api(method, api_path, body=None, query=None, timeout=60.0):
        seen.update(method=method, path=api_path, body=body, timeout=timeout)
        return {"ok": True}

    monkeypatch.setattr(fleet, "_federation_self_api", fake_self_api)
    payload, status = fleet._federation_execute_route(
        {"action": "claude_auth_start", "args": {}, "hops": 2, "req_id": ""})
    assert status == 200 and payload["result"] == {"ok": True}
    assert seen["path"] == "/api/claude-auth/start"
    assert seen["body"]["via_route"] is True


def test_nudge_dedupes_and_skips_bad_ids():
    calls = []

    def inject(sid, text):
        calls.append((sid, text))
        return {"ok": True}

    out = ca.claude_auth_nudge(["abcd-1234", "abcd-1234", "bad id; rm", "", "efgh-5678"], inject)
    assert [c[0] for c in calls] == ["abcd-1234", "efgh-5678"]
    assert out["nudged"] == 2
    assert "wt claim" in calls[0][1]


# -- the real tmux flow ------------------------------------------------------

GOOD_CODE = "goodcode1234567890#stateabc"


@pytest.fixture
def fake_claude(tmp_path, monkeypatch):
    if not ca._claude_auth_tmux_bin():
        pytest.skip("tmux not installed")
    state = tmp_path / "logged-in"
    script = tmp_path / "claude"
    # The tmux server may predate this test, so state paths are baked into
    # the script rather than passed through the environment.
    script.write_text(f"""#!/bin/sh
if [ "$1 $2" = "auth login" ]; then
  echo "Opening browser to sign in..."
  echo "If the browser didn't open, visit: https://claude.com/cai/oauth/authorize?code=true&state=stateabc"
  printf "Paste code here if prompted > "
  read code
  if [ "$code" = "{GOOD_CODE}" ]; then touch "{state}"; echo "Login successful."; else echo "OAuth error: Invalid code"; fi
elif [ "$1 $2" = "auth status" ]; then
  if [ -f "{state}" ]; then echo '{{"loggedIn": true, "email": "t@example.com", "authMethod": "claude.ai"}}'
  else echo '{{"loggedIn": false}}'; fi
elif [ "$1" = "-p" ]; then
  echo ok
fi
""")
    script.chmod(0o755)
    monkeypatch.setenv("CCC_CLAUDE_BIN", str(script))
    monkeypatch.delenv("CCC_CLAUDE_AUTH_USER", raising=False)
    monkeypatch.setattr(ca, "CLAUDE_AUTH_TMUX_SESSION", "ccc-claude-auth-test-" + uuid.uuid4().hex[:6])
    monkeypatch.setattr(ca, "_CLAUDE_AUTH_SUBMIT_WAIT_S", 10.0)
    monkeypatch.setattr(ca, "_CLAUDE_AUTH_RECOVERY_FILE", tmp_path / "auth-recovery.json")
    ca._claude_auth_state.update(state="idle", attempt_id=None, url=None)
    yield state
    ca.claude_auth_cancel()


def test_full_login_flow(fake_claude):
    assert ca.claude_auth_status()["logged_in"] is False

    first = ca.claude_auth_start()
    assert first["ok"], first
    assert first["url"].startswith("https://claude.com/cai/oauth/authorize?")
    # Re-clicking Start must not mint new PKCE state under the user.
    again = ca.claude_auth_start()
    assert again["reused"] and again["attempt_id"] == first["attempt_id"]

    bad = ca.claude_auth_submit(first["attempt_id"], "not a code!")
    assert bad["error"] == "bad_code"
    assert ca.claude_auth_public_state()["state"] == "awaiting_code"
    assert ca.claude_auth_submit("wrong-attempt", GOOD_CODE)["error"] == "stale_attempt"

    done = ca.claude_auth_submit(first["attempt_id"], GOOD_CODE)
    assert done["ok"] and done["logged_in"], done
    assert done["email"] == "t@example.com"
    assert done["smoke"]["ok"] is True
    assert GOOD_CODE not in json.dumps(done)
    assert GOOD_CODE not in json.dumps(ca.claude_auth_public_state())
    assert not ca._claude_auth_session_alive()
    assert ca.claude_auth_recovered_at() > 0
    failed_at = (ca.claude_auth_public_state()["finished_at"] - 1) * 1000
    assert ca.claude_auth_start(failed_at_ms=failed_at)["state"] == "succeeded"


def test_historical_transcript_rechecks_current_login(fake_claude):
    fake_claude.touch()
    assert ca.claude_auth_start(failed_at_ms=1)["state"] == "succeeded"
    assert not ca._claude_auth_session_alive()


def test_hot_cached_auth_chip_clears_when_transcript_recovers(tmp_path, monkeypatch):
    t = tmp_path / "cached.jsonl"
    failure = _assistant("Not logged in", isApiErrorMessage=True, error="authentication_failed")
    t.write_text(json.dumps(failure, separators=(",", ":")) + "\n")
    row = {
        "session_id": "cached", "engine": "claude", "claude_auth_failed": True,
        "jsonl_path": str(t), "mtime": time.time(), "size": t.stat().st_size,
    }
    monkeypatch.setattr(ca, "_CLAUDE_AUTH_RECOVERY_FILE", tmp_path / "auth-recovery.json")
    monkeypatch.setattr(server, "_archive_session_is_live", lambda sid: True)
    assert server._rehydrate_archive_hot_rows([row])[0]["claude_auth_failed"]

    reply = _assistant("Continuing after sign-in")
    reply["message"]["model"] = "claude-sonnet"
    with t.open("a") as f:
        f.write(json.dumps(reply, separators=(",", ":")) + "\n")
    assert not server._rehydrate_archive_hot_rows([row])[0]["claude_auth_failed"]
    assert row["claude_auth_failed"]


def test_a_recovered_transcript_clears_older_failed_rows(tmp_path, monkeypatch):
    # A login repaired outside CCC writes no recovery time. One failed session
    # answering again is the proof; rows that failed before it lose the chip.
    monkeypatch.setattr(ca, "_CLAUDE_AUTH_RECOVERY_FILE", tmp_path / "auth-recovery.json")
    monkeypatch.setattr(server, "_archive_session_is_live", lambda sid: False)
    failure = _assistant("Not logged in", isApiErrorMessage=True, error="authentication_failed")
    rows = []
    for name in ("retried", "untouched"):
        t = tmp_path / (name + ".jsonl")
        t.write_text(json.dumps(failure) + "\n")
        rows.append({"session_id": name, "engine": "claude", "claude_auth_failed": True,
                     "jsonl_path": str(t), "mtime": 1790000000.0, "size": t.stat().st_size})
    later = dict(rows[1], session_id="later", mtime=time.time())
    reply = _assistant("Continuing", timestamp="2026-09-26T11:00:00Z")
    reply["message"]["model"] = "claude-sonnet"
    with open(rows[0]["jsonl_path"], "a") as f:
        f.write(json.dumps(reply) + "\n")

    server._rehydrate_archive_hot_rows(rows)
    assert ca.claude_auth_recovered_at() == 1790420400.0
    flags = {r["session_id"]: r["claude_auth_failed"]
             for r in server._rehydrate_archive_hot_rows(rows + [later])}
    assert flags == {"retried": False, "untouched": False, "later": True}


def test_wrong_code_fails_without_echoing_it(fake_claude):
    first = ca.claude_auth_start()
    wrong = "wrongcode9999999999#stateabc"
    out = ca.claude_auth_submit(first["attempt_id"], wrong)
    assert out["ok"] is False and out["error"] == "login_failed"
    assert wrong not in json.dumps(out)
    assert "wrongcode9999999999" not in json.dumps(ca.claude_auth_public_state())
    # The attempt is spent: its code cannot be retried against it.
    assert ca.claude_auth_submit(first["attempt_id"], GOOD_CODE)["error"] == "stale_attempt"


def test_missing_tmux_is_a_typed_error(monkeypatch):
    monkeypatch.setattr(ca, "_claude_auth_tmux_bin", lambda: None)
    ca._claude_auth_state.update(state="idle", attempt_id=None, url=None)
    out = ca.claude_auth_start()
    assert out == {"ok": False, "error": "tmux_missing", "detail": out["detail"]}



# -- static wiring -----------------------------------------------------------

def _read(rel):
    from pathlib import Path
    return (Path(__file__).resolve().parent.parent / rel).read_text(encoding="utf-8")


def test_ui_is_wired_and_never_persists_the_code():
    js = _read("static/claude-reauth.js")
    assert "claude_reauth" in js and "/api/claude-auth/" in js
    assert "localStorage" not in js and "sessionStorage" not in js
    assert "console.log" not in js
    assert "claude_auth_failed: !!c.claude_auth_failed" in _read("static/app.js")
    assert "cccClaudeReauth.rowChipHtml(c)" in _read("static/app.js")
    assert '/static/claude-reauth.js' in _read("static/index.html")
    assert '/static/claude-reauth.js' in _read("static/fleet.html")
    assert "decorateFleetNodes" in _read("static/fleet.js")


def test_sidebar_list_projection_keeps_the_flag():
    # /api/conversations/list serializes only _ARCHIVE_LIST_FIELDS; a field
    # missing here silently never reaches the row chip.
    assert "claude_auth_failed" in server._ARCHIVE_LIST_FIELDS


def test_conversation_event_labels_only_provider_auth_errors():
    message = "Failed to authenticate: this login reached its time limit and cannot be renewed."
    parsed = server._parse_conversation_event(
        _assistant(message, isApiErrorMessage=True, error="authentication_failed"), 3)
    assert parsed["auth_required"] == "claude"
    assert "auth_required" not in server._parse_conversation_event(_assistant(message), 3)
    assert "auth_required" not in server._parse_conversation_event(
        _assistant(message, isApiErrorMessage=True, error="rate_limit"), 3)


@pytest.mark.parametrize(("engine", "code", "error", "expected"), [
    ("codex", "codex_app_spawn_failed", "unexpected status 401 Unauthorized", True),
    ("cursor", "cursor_launch_failed", "Not authenticated. Run cursor-agent login.", True),
    ("kimi", -32000, "Authentication required", True),
    ("devin", -32000, "Internal server error", False),
    ("cursor", "cursor_launch_failed", "You've hit your usage limit", False),
    ("gemini", "gemini_launch_failed", "Not authenticated", False),
])
def test_spawn_auth_recovery_requires_specific_evidence(engine, code, error, expected):
    result = {"ok": False, "engine": engine, "code": code, "error": error}
    assert server._annotate_engine_auth_required(result).get("auth_recovery_engine") == (
        engine if expected else None
    )
