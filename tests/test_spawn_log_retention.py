"""Retention protects the backfill window and logs still in use."""
import json
import os
import shutil
import subprocess
import sys
import time

import pytest

import server

from ccc_server import spawn_log_retention as retention


DAY = 86400
pytestmark = pytest.mark.skipif(not shutil.which("lsof"), reason="requires lsof")


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    log_dir = tmp_path / ".claude" / "logs"
    log_dir.mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(server, "_known_repo_paths", lambda: [tmp_path])
    monkeypatch.setattr(server, "_load_spawn_registry", lambda: [])
    monkeypatch.setattr(server, "_spawned_sessions", [])
    monkeypatch.setattr(server, "_claude_desktop_backfill_window_days", lambda: 7)
    return log_dir


def aged_log(directory, name, now, days):
    log = directory / name
    log.write_text("capture\n")
    stamp = now - days * DAY
    os.utime(log, (stamp, stamp))
    return log


def test_removes_only_inactive_claude_captures(workspace, monkeypatch):
    now = time.time()
    expired = aged_log(workspace, "spawn-finished-task-20260101T000000.log", now, 31)
    resume = aged_log(workspace, "resume-acde1234-20260101T000000.log", now, 31)
    boundary = aged_log(workspace, "spawn-boundary-20260101T000000.log", now, 30)
    held = aged_log(workspace, "spawn-held-20260101T000000.log", now, 31)
    registered = aged_log(workspace, "spawn-registered-20260101T000000.log", now, 31)
    stale_pid = aged_log(workspace, "spawn-old-pid-20260101T000000.log", now, 31)
    other_engine = aged_log(workspace, "spawn-codex-diagnostics-20260101T000000.log", now, 31)
    unrelated = aged_log(workspace, "spawn-diagnostics.log", now, 31)
    link = workspace / "spawn-symlink-20260101T000000.log"
    link.symlink_to(unrelated)
    monkeypatch.setattr(server, "_load_spawn_registry", lambda: [
        {"log": str(registered), "pid": os.getpid(), "engine": "claude"},
        {"log": str(stale_pid), "pid": os.getppid(), "engine": "claude"},
    ])
    monkeypatch.setattr(server, "_pid_is_engine_process", lambda pid, engine: pid == os.getpid())

    with held.open("ab") as handle, subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"], stdout=handle,
    ) as child:
        try:
            assert retention.sweep(now=now) == (3, 24)
            assert not expired.exists()
            assert not resume.exists()
            assert not stale_pid.exists()
            assert all(log.exists() for log in (boundary, held, registered, other_engine, unrelated, link))
        finally:
            child.terminate()


def test_claude_title_can_start_with_another_engine_name(workspace):
    now = time.time()
    log = workspace / "spawn-codex-comparison-20260101T000000.log"
    log.write_text(json.dumps({
        "type": "system", "subtype": "init",
        "session_id": "01234567-89ab-4cde-8f01-23456789abcd",
    }) + "\n")
    stamp = now - 31 * DAY
    os.utime(log, (stamp, stamp))

    assert retention.sweep(now=now)[0] == 1
    assert not log.exists()


def test_keeps_backfill_longer_than_thirty_days(workspace, monkeypatch):
    monkeypatch.setattr(server, "_claude_desktop_backfill_window_days", lambda: 60)
    now = time.time()
    in_window = aged_log(workspace, "spawn-in-window-20260101T000000.log", now, 45)
    expired = aged_log(workspace, "resume-acde1234-20260101T000000-0123456789abcdef0123456789abcdef.log", now, 61)

    assert retention.sweep(now=now) == (1, 8)
    assert in_window.exists()
    assert not expired.exists()


def test_refuses_symlinked_log_directory(workspace, tmp_path):
    workspace.rmdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    now = time.time()
    outside = aged_log(elsewhere, "spawn-outside-20260101T000000.log", now, 31)
    workspace.symlink_to(elsewhere, target_is_directory=True)

    assert retention.sweep(now=now) == (0, 0)
    assert outside.exists()


def test_unavailable_lsof_leaves_old_logs_in_place(workspace, monkeypatch):
    monkeypatch.setattr(retention, "_SYS_LSOF", "/nonexistent/lsof")
    now = time.time()
    expired = aged_log(workspace, "spawn-finished-task-20260101T000000.log", now, 31)

    assert retention.sweep(now=now) == (0, 0)
    assert expired.exists()
