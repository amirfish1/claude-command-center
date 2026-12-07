"""Freehand: opt-in experimental engine over ACP."""

import json
import os
import shutil
import sys
import time
from pathlib import Path

import pytest

import server


@pytest.fixture
def freehand(monkeypatch, tmp_path):
    """Isolated state, a fake CLI, and the real ACP bridge."""
    state = tmp_path / "state"
    home = tmp_path / "freehand-home"
    project = tmp_path / "project"
    for folder in (state, home, project):
        folder.mkdir()
    binary = tmp_path / "freehand"
    shutil.copy(Path(__file__).with_name("fake_freehand.py"), binary)
    text = binary.read_text()
    binary.write_text("#!" + sys.executable + text[text.index("\n"):])
    binary.chmod(0o755)
    monkeypatch.setenv("CCC_FREEHAND_BIN", str(binary))
    monkeypatch.setenv("FREEHAND_HOME", str(home))
    monkeypatch.delenv("CCC_FREEHAND_MODEL", raising=False)
    monkeypatch.delenv("CCC_FREEHAND_ACP", raising=False)
    monkeypatch.delenv("CCC_BLOCKED_MODELS", raising=False)
    monkeypatch.setattr(server, "COMMAND_CENTER_STATE_DIR", state)
    monkeypatch.setattr(server, "SPAWN_DEFAULTS_FILE", state / "spawn-defaults.json")
    monkeypatch.setattr(server, "MODEL_POLICY_FILE", state / "model-policy.json")
    monkeypatch.setattr(server, "_ACP_TRANSCRIPT_DIR", state / "acp")
    monkeypatch.setattr(server, "_ACP_SESSION_STATE", {})
    monkeypatch.setattr(server, "_ACP_STATE_LOADED", set())
    monkeypatch.setattr(server, "_ACP_CONNS", {})
    monkeypatch.setattr(server, "_spawned_sessions", [])
    monkeypatch.setattr(server, "_control_plane_engine_call", lambda *a, **k: None)
    registry = {}
    monkeypatch.setattr(server, "_record_spawn_to_registry",
                        lambda **kw: registry.__setitem__(kw["session_id"], kw))
    monkeypatch.setattr(server, "_spawn_registry_entries_by_session",
                        lambda engine=None: dict(registry))
    (state / "model-policy.json").write_text('{"blocked_models": []}')

    class Env:
        pass

    env = Env()
    env.state, env.home, env.project, env.binary = state, home, project, binary
    yield env
    for conn in list(server._ACP_CONNS.values()):
        proc = (conn or {}).get("proc")
        if proc is not None:
            proc.kill()


def wait_idle(sid, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        snap = server._acp_session_snapshot("freehand", sid) or {}
        if snap.get("status") != "active":
            return
        time.sleep(0.05)
    raise AssertionError("turn did not finish")


def transcript_text(sid):
    return server._acp_transcript_path("freehand", sid).read_text()


def test_off_by_default_refuses_to_run(freehand):
    assert server._freehand_enabled() is False
    refused = server.spawn_session_freehand("hello", cwd=str(freehand.project))
    assert refused["ok"] is False and refused["code"] == "engine_off"
    sent = server._acp_prompt("freehand", "20260101-000000-abcdef", "hi")
    assert sent["ok"] is False
    assert not (freehand.home / "sessions").exists()
    assert server._resolve_freehand_bin()["available"] is False
    assert server._locate_freehand_bin()["available"] is True


def test_opt_in_state(freehand):
    assert server._freehand_set_enabled("yes")["ok"] is False
    assert server._freehand_enabled() is False
    assert server._freehand_set_enabled(True)["ok"] is True
    assert server._freehand_enabled() is True
    (freehand.state / "experimental-engines.json").write_text("not json")
    assert server._freehand_enabled() is False


def test_never_a_default_engine_and_not_in_the_disabled_list(freehand):
    server._freehand_set_enabled(True)
    for field in ("engine", "worker_engine"):
        rejected = server._save_spawn_defaults({field: "freehand"})
        assert rejected["ok"] is False and "experimental" in rejected["error"]
    saved = server._save_spawn_defaults({"disabled_engines": ["freehand", "kilo"]})
    assert saved["disabled_engines"] == ["kilo"]


def test_start_follow_up_list_and_switch_off(freehand):
    server._freehand_set_enabled(True)
    started = server.spawn_session_freehand(
        "first task", name="demo", cwd=str(freehand.project),
        model="gpt-test-small", effort="high",
    )
    assert started["ok"] is True, started
    sid = started["session_id"]
    wait_idle(sid)
    config = json.loads((freehand.home / "sessions" / sid / "config.json").read_text())
    assert config == {"model": "gpt-test-small", "reasoning_effort": "high"}
    assert "echo: first task" in transcript_text(sid)
    assert server._session_acp_harness(sid) == "freehand"
    assert server._detect_session_engine_uncached(sid) == "freehand"

    follow = server._acp_prompt("freehand", sid, "second task")
    assert follow["ok"] is True, follow
    wait_idle(sid)
    assert "echo: second task" in transcript_text(sid)

    rows = server.find_freehand_conversations(repo_only=False)
    assert [r["id"] for r in rows] == [sid]
    row = rows[0]
    assert row["engine"] == "freehand" and row["model"] == "gpt-test-small"
    assert row["display_name"] == "demo"
    assert row["session_cwd"] == os.path.realpath(freehand.project)
    assert row["last_prompt"] == "second task"

    # `ccc spawn --wait` polls this to see the turn end and read the reply.
    detail, code = server.compute_session_detail(sid)
    assert code == 200 and detail["state"] == "idle"
    assert detail["last_assistant_text"] == "echo: second task"

    server._freehand_set_enabled(False)
    refused = server._acp_prompt("freehand", sid, "third task")
    assert refused["ok"] is False and refused["code"] == "engine_off"
    # History stays readable while off.
    assert [r["id"] for r in server.find_freehand_conversations(repo_only=False)] == [sid]


def test_stop_ends_a_running_turn(freehand):
    server._freehand_set_enabled(True)
    started = server.spawn_session_freehand("slow task", cwd=str(freehand.project))
    assert started["ok"] is True, started
    sid = started["session_id"]
    assert server._acp_session_snapshot("freehand", sid)["status"] == "active"
    busy = server._acp_prompt("freehand", sid, "too soon")
    assert busy["code"] == "busy"
    detail, _ = server.compute_session_detail(sid)
    assert detail["state"] == "working" and detail["last_assistant_text"] == ""

    assert server._interrupt_session(sid)["ok"] is True
    wait_idle(sid)


def test_model_policy_covers_picked_and_default_models(freehand):
    server._freehand_set_enabled(True)
    (freehand.state / "model-policy.json").write_text(
        '{"blocked_models": ["gpt-test-default", "gpt-test-blocked"]}'
    )
    for model in ("gpt-test-blocked", None):
        refused = server.spawn_session_freehand("go", cwd=str(freehand.project), model=model)
        assert refused["ok"] is False and refused["code"] == "model_blocked", refused
    assert server.find_freehand_conversations(repo_only=False) == []


@pytest.mark.parametrize(("settings", "model", "expected"), [
    ({}, "claude-x", ["--provider", "anthropic", "--model", "claude-x"]),
    ({"provider": "anthropic"}, "gpt-x", ["--provider", "openai-responses", "--model", "gpt-x"]),
    ({"provider": "openai-chat"}, "claude-x", ["--model", "claude-x"]),
    ({"gateway": {"api_base": "http://127.0.0.1:1"}}, "claude-x", ["--model", "claude-x"]),
    ({}, "", []),
])
def test_launch_flags(freehand, settings, model, expected):
    (freehand.home / "config.json").write_text(json.dumps(settings))
    assert server._freehand_launch_flags(model, "") == expected


def test_engine_list_reports_opt_in_state(freehand):
    def row():
        return next(r for r in server._engines_installed(fresh=True)["engines"]
                    if r["engine"] == "freehand")

    assert row()["experimental"] is True and row()["enabled"] is False
    server._freehand_set_enabled(True)
    assert row()["enabled"] is True


def test_health_row_reports_sign_in(freehand, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    def signed_in():
        return server._doctor_auth_present("freehand", {})[0]

    config, store = freehand.home / "config.json", freehand.home / "auth.json"
    assert signed_in() is False
    store.write_text('{"active": "a", "accounts": {"a": {"refresh_token": "t", "plan_usage": true}}}')
    assert signed_in() is True
    store.write_text('{"api_keys": {"ANTHROPIC_API_KEY": "sk-ant-test-XXXX"}}')
    assert signed_in() is False  # a key for another provider than the configured one
    config.write_text('{"provider": "anthropic"}')
    assert signed_in() is True
    # An endpoint of the user's own may need no key: unknown, not signed out.
    config.write_text('{"provider": "openai-chat", "api_base": "http://127.0.0.1:1/v1"}')
    assert signed_in() is None
    config.write_text("not json")
    assert signed_in() is None
