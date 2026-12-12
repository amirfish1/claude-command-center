"""Codex timeout classification, safe transport retirement, and dashboard status."""
import importlib
import json
import sys
import os
import time

import pytest

from ccc_server import codex_thread_wedge as w

SID = "01a19a3e-1ebe-75d3-952d-aa500fef6dfc"


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("CCC_STATE_DIR", str(tmp_path))
    w.reset_for_tests()
    yield tmp_path
    w.reset_for_tests()


def _timeouts(n, start=1000.0, step=40.0, sid=SID, transport=None):
    for i in range(n):
        w.note_result("thread/resume", {"threadId": sid}, timed_out=True,
                      transport=transport, now=start + i * step)


def _overload(transport=None):
    for sid in ("slow-1", "slow-2", "slow-3"):
        _timeouts(1, sid=sid, transport=transport)


@pytest.fixture
def core(monkeypatch):
    c = importlib.import_module("server")
    monkeypatch.setattr(c, "_CODEX_APP_SERVER_THREAD_STATE", {})
    monkeypatch.setattr(c, "_CODEX_APP_SERVER_INFLIGHT", 0)
    monkeypatch.setattr(c, "_CODEX_APP_SERVER_TRANSPORT", None)
    monkeypatch.setattr(c, "_CODEX_APP_SERVER_PROC", None)
    monkeypatch.setattr(c, "_CODEX_APP_SERVER_INITIALIZED", False)
    monkeypatch.setattr(c, "_CODEX_APP_SERVER_INITIALIZING", False)
    monkeypatch.setattr(c, "_CODEX_APP_SERVER_LAST_LIVE_CHECK", 0.0)
    return c


def test_isolated_thread_needs_sustained_timeouts_and_a_reply_clears_it():
    _timeouts(5, step=1.0)
    assert w.diagnosis(SID) is None
    _timeouts(1, start=1100.0)
    assert w.diagnosis(SID)["scope"] == "thread"
    assert w.diagnosis("another-thread") is None
    w.note_result("thread/read", {"threadId": SID}, timed_out=False)
    assert w.diagnosis(SID) is None


def test_threads_that_replied_or_timed_out_in_different_windows_do_not_count():
    _timeouts(1, sid="old", start=10.0)
    _timeouts(1, sid="replied")
    w.note_result("thread/read", {"threadId": "replied"}, timed_out=False)
    _timeouts(1, sid="one")
    _timeouts(1, sid="two")
    assert w.diagnosis(None) is None


def test_shared_stall_replaces_per_thread_state_and_isolated_late_replies():
    _timeouts(3)
    _timeouts(1, sid="other-thread", start=1090.0)
    _timeouts(1, sid="yet-another-thread", start=1090.0)
    w.note_result("thread/read", {"threadId": SID}, timed_out=False)
    record = w.read_published("new-thread")
    assert record["scope"] == "server"
    assert record["threads_timed_out"] == 3
    assert w.read_published(SID) == record
    assert w.short_circuit("thread/read", {"threadId": "new-thread"})["code"] == "codex_app_server_slow"
    assert w.short_circuit("turn/interrupt", {"threadId": SID}) is None
    assert w.short_circuit("thread/unsubscribe", {"threadId": SID}) is None
    assert w.short_circuit("thread/loaded/list", {}) is None


def test_replacement_drops_timeout_history_and_late_results():
    old = object()
    new = object()
    w.set_transport(old)
    _overload(old)
    w.set_transport(new)
    _overload(old)
    w.clear_overload(old)
    assert w.read_published(SID) is None
    assert w.diagnosis(SID, transport=new) is None


def test_wedged_thread_requests_fail_fast_with_periodic_probe():
    _timeouts(3)  # last timeout at t=1080
    params = {"threadId": SID, "includeTurns": True}
    skipped = w.short_circuit("thread/read", params, now=1100.0)
    assert skipped and skipped["wedged"] and "timed out" not in skipped["error"]
    assert w.short_circuit("thread/read", {"threadId": "healthy"}, now=1100.0) is None
    assert w.short_circuit("thread/loaded/list", {}, now=1100.0) is None
    assert w.short_circuit("thread/read", params, now=1080.0 + w.PROBE_INTERVAL_S) is None
    assert w.short_circuit("thread/read", params, now=1090.0 + w.PROBE_INTERVAL_S) is not None


def test_recovery_attempt_cools_down_on_failure_and_keeps_diagnosis():
    _overload()
    calls = []

    def fail(record):
        calls.append(record)
        return {"ok": False, "attempted": True, "reason": "restart failed"}

    first = w.maybe_recover(SID, transport=None, restart=fail, now=2000.0)
    second = w.maybe_recover(SID, transport=None, restart=fail, now=2001.0)
    assert first["waiting"] == "restart failed"
    assert "recently" in second["waiting"]
    assert len(calls) == 1
    assert w.diagnosis(SID)["scope"] == "server"


@pytest.mark.parametrize("blocker", ["quiet_turn", "unanswered_write", "inflight_read"])
def test_overload_holds_before_touching_queue_and_preserves_live_work(core, monkeypatch, blocker):
    from ccc_server import codex, queue_events

    class Transport:
        kind = "stdio"

        def alive(self):
            return True

        def close(self):
            pytest.fail("recovery closed a busy transport")

    transport = Transport()
    monkeypatch.setattr(core, "_CODEX_APP_SERVER_TRANSPORT", transport)
    w.set_transport(transport)
    _overload(transport)
    if blocker == "quiet_turn":
        core._CODEX_APP_SERVER_THREAD_STATE[SID] = {
            "active_turn_id": "working", "last_activity_at": time.time() - 3600,
        }
    elif blocker == "unanswered_write":
        monkeypatch.setattr(codex, "_CODEX_APP_SERVER_MUTATING_PENDING", {1: ("turn/start", transport)})
    else:
        monkeypatch.setattr(core, "_CODEX_APP_SERVER_INFLIGHT", 1)
    monkeypatch.setattr(core, "_codex_app_server_request_to_transport", lambda *a, **kw: {})
    monkeypatch.setattr(core, "_apply_pending_input_operations",
                        lambda *a, **kw: pytest.fail("queue head was removed"))
    result = queue_events._codex_queued_delivery_transaction(SID)
    assert result["code"] == "codex_app_server_slow"
    assert "slow across multiple threads" in result["error"]
    assert w.read_published(SID)["waiting"].endswith("recovery deferred")


def test_busy_connection_can_recover_after_a_fresh_probe(core, monkeypatch):
    from ccc_server import codex

    transport = codex._CodexAppServerTransport("managed-unix", sock=object())
    monkeypatch.setattr(core, "_CODEX_APP_SERVER_TRANSPORT", transport)
    core._CODEX_APP_SERVER_THREAD_STATE[SID] = {"active_turn_id": "working"}
    w.set_transport(transport)
    _overload(transport)

    def probe(actual, method, params, **opts):
        assert actual is transport
        assert (method, params, opts["count_as_inflight"]) == ("thread/loaded/list", {"limit": 1}, False)
        return {"result": {"data": [SID]}}

    monkeypatch.setattr(core, "_codex_app_server_request_to_transport", probe)
    assert codex._codex_app_server_recover_wedge(SID) is None
    assert w.read_published(SID) is None
    assert core._CODEX_APP_SERVER_TRANSPORT is transport


@pytest.mark.parametrize("other_socket", [False, True])
def test_managed_recovery_restarts_only_the_configured_daemon(core, monkeypatch, tmp_path, other_socket):
    from ccc_server import codex

    class Socket:
        def close(self):
            pass

    transport = codex._CodexAppServerTransport("managed-unix", sock=Socket())
    socket_path = tmp_path / "app-server-control" / "app-server-control.sock"
    if other_socket:
        socket_path = tmp_path / "other.sock"
    monkeypatch.setattr(core, "_CODEX_APP_SERVER_TRANSPORT", transport)
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setattr(core, "_codex_managed_app_server_socket_path", lambda: socket_path)
    monkeypatch.setattr(core, "_resolve_codex_bin", lambda: {"available": True, "bin": "codex-test"})
    monkeypatch.setattr(core, "_codex_app_server_request_to_transport", lambda *a, **kw: {})
    w.set_transport(transport)
    _overload(transport)
    calls = []
    monkeypatch.setattr(w, "_restart_daemon", lambda cmd: calls.append(cmd) or {"ok": True})
    result = codex._codex_app_server_recover_wedge(SID)
    if other_socket:
        assert "outside the configured Codex home" in result["waiting"]
        assert not calls and transport.alive()
    else:
        assert result is None and calls == ["codex-test"]
        assert not transport.alive()
        assert core._CODEX_APP_SERVER_TRANSPORT is None
        assert w.read_published(SID) is None


def test_wake_status_explains_a_shared_slowdown_over_an_earlier_error(core, monkeypatch):
    from ccc_server import queue_events

    _overload()
    monkeypatch.setattr(queue_events, "_codex_wake_events", lambda sid: [
        {"event": "codex_wake_attempt", "epoch": 1100},
        {"event": "codex_wake_queued", "reason": w.SKIPPED_ERROR, "epoch": 1110},
    ])
    monkeypatch.setattr(queue_events, "_codex_wake_rollout_snapshot", lambda sid: {})
    monkeypatch.setattr(core, "_codex_thread_state_resolved", lambda sid: {})
    status = queue_events.build_codex_wake_status(SID)
    assert status["outcome"] == "error"
    assert "slow across multiple threads" in status["outcome_detail"]
    assert "this thread" not in status["outcome_detail"]


def test_three_wire_timeouts_recycle_the_stdio_child_and_resume_requests(core, monkeypatch, tmp_path):
    from ccc_server import codex

    # Use the production spawn, JSON-RPC reader, timeout and retirement paths.
    # The first child stops answering after initialize. Its replacement works.
    started = tmp_path / "started"
    executable = tmp_path / "app-server"
    executable.write_text(f"""#!{sys.executable}
import json
import pathlib
import sys

marker = pathlib.Path({str(started)!r})
first = not marker.exists()
marker.touch()
for line in sys.stdin:
    req = json.loads(line)
    if "id" in req and (not first or req["method"] == "initialize"):
        print(json.dumps({{"id": req["id"], "result": {{"data": []}}}}), flush=True)
""")
    executable.chmod(0o700)
    monkeypatch.setattr(core, "_control_plane_engine_call", lambda *a, **kw: None)
    monkeypatch.setattr(core, "_resolve_codex_bin", lambda: {"available": True, "bin": str(executable)})
    monkeypatch.setattr(core, "_codex_managed_app_server_enabled", lambda: False)
    monkeypatch.setattr(core, "_codex_app_server_reap_stray_children", lambda: None)
    monkeypatch.setattr(w, "_restart_daemon", lambda *a: pytest.fail("managed daemon was restarted"))
    old = codex._ensure_codex_app_server()
    assert old is not None
    old_reader = codex._CODEX_APP_SERVER_READER
    try:
        for i in range(3):
            out = codex._codex_app_server_request("thread/read", {"threadId": str(i)}, timeout=0.01)
            assert "timed out" in out["error"]
        assert w.read_published(SID)["scope"] == "server"
        out = codex._codex_app_server_request("thread/read", {"threadId": SID}, timeout=2)
        assert out["result"] == {"data": []}
        assert old.proc.poll() is not None
        new = core._CODEX_APP_SERVER_TRANSPORT
        assert new is not old and new.alive()
        assert w.read_published(SID) is None
    finally:
        old.close()
        old_reader.join(timeout=5)
        codex._codex_app_server_shutdown()
        codex._CODEX_APP_SERVER_READER.join(timeout=5)


def test_restart_is_graceful_when_the_daemon_cooperates():
    calls = []
    out = w._restart_daemon("codex", run=lambda c, t: calls.append(c[-1]) or {"ok": True},
                            daemon_pid=lambda: 1234, stop_pid=lambda p: calls.append(p))
    assert out["mode"] == "graceful" and calls == ["restart"]


def test_hung_graceful_restart_forces_stop_and_start():
    # A wedged daemon never finishes draining: the restart times out and the
    # daemon refuses every thread until it is stopped and started fresh.
    calls = []

    def run(cmd, timeout):
        calls.append(cmd[-1])
        return {"ok": False, "error": "timed out"} if cmd[-1] == "restart" else {"ok": True}

    out = w._restart_daemon("codex", run=run, daemon_pid=lambda: 1234,
                            stop_pid=lambda p: calls.append(p))
    assert calls == ["restart", 1234, "start"]
    assert out["ok"] and out["mode"] == "forced" and out["killed_pid"] == 1234


def test_daemon_pid_requires_an_app_server_process(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    d = tmp_path / "app-server-daemon"
    d.mkdir()
    (d / "daemon.pid").write_text(json.dumps({"pid": os.getpid()}))
    assert w._daemon_pid() == 0  # pytest is not an app-server: never kill it
