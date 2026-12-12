"""Detect isolated thread timeouts and connection-wide Codex app-server stalls.

Counts only replies and timeouts observed on the current wire connection.
Publishes the diagnosis to the dashboard and leaves transport retirement to
the caller that owns the connection and can check its admission state.
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from pathlib import Path

from ccc_server.paths import _is_pid_alive

WEDGE_TIMEOUTS = 3
WEDGE_MIN_SPAN_S = 60.0
OVERLOAD_THREADS = 3
OVERLOAD_WINDOW_S = 120.0
OVERLOAD_PROBE_INTERVAL_S = 20.0
RESTART_COOLDOWN_S = 30 * 60.0
OTHER_ACTIVITY_WINDOW_S = 120.0
RESTART_TIMEOUT_S = 60.0
GRACEFUL_RESTART_TIMEOUT_S = 20.0
GRACEFUL_STOP_S = 10.0
# While wedged, requests naming the thread fail fast instead of hanging in the
# daemon; one real request per interval still goes through as a probe.
PROBE_INTERVAL_S = 300.0
SKIPPED_ERROR = "Codex app-server is not answering this thread; request skipped (wedged)"

_lock = threading.Lock()
_threads: dict = {}  # sid -> {"timeouts": int, "first_at": float, "last_at": float, "method": str}
_transport = None
_overload = None
_last_probe_at = 0.0
_recovery_lock = threading.Lock()
_last_restart_at = float("-inf")
_last_restart_result: dict | None = None


def _state_file() -> Path:
    base = os.environ.get("CCC_STATE_DIR") or (Path.home() / ".claude" / "command-center")
    return Path(base) / "codex-thread-wedge.json"


def _codex_sessions_dir() -> Path:
    return Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex")) / "sessions"


def thread_id_of(params) -> str:
    if isinstance(params, dict):
        return str(params.get("threadId") or params.get("thread_id") or "")
    return ""


def set_transport(transport) -> None:
    """Forget evidence from a connection when its owner replaces it."""
    global _transport, _overload, _last_probe_at
    with _lock:
        if _transport is transport:
            return
        _transport = transport
        had_evidence = bool(_threads or _overload)
        _threads.clear()
        _overload = None
        _last_probe_at = 0.0
    if had_evidence:
        _publish()


def note_result(method, params, *, timed_out, transport=None, now=None) -> None:
    """Record one on-wire reply or deadline for the thread it named."""
    global _overload
    sid = thread_id_of(params)
    if not sid:
        return
    now = time.time() if now is None else float(now)
    with _lock:
        if _transport is not transport or _overload:
            return
        entry = _threads.get(sid)
        was_wedged = _is_wedged(entry)
        if timed_out:
            entry = _threads.setdefault(sid, {"timeouts": 0, "first_at": now})
            entry["timeouts"] += 1
            entry["last_at"] = now
            entry["method"] = str(method or "")
            recent = sum(now - entry["last_at"] <= OVERLOAD_WINDOW_S
                         for entry in _threads.values())
            if recent >= OVERLOAD_THREADS:
                _overload = {"scope": "server", "since": now, "threads_timed_out": recent}
                _threads.clear()
        else:
            _threads.pop(sid, None)
        publish = _overload or was_wedged or (timed_out and _is_wedged(entry))
    if publish:
        _publish()


def _is_wedged(entry):
    return bool(isinstance(entry, dict) and entry.get("timeouts", 0) >= WEDGE_TIMEOUTS
                and entry.get("last_at", 0) - entry.get("first_at", 0) >= WEDGE_MIN_SPAN_S)


def diagnosis(sid, *, transport=None) -> dict | None:
    with _lock:
        if _transport is not transport:
            return None
        if _overload:
            return dict(_overload)
        entry = _threads.get(str(sid or ""))
        if _is_wedged(entry):
            return dict(entry, scope="thread")


def message(record) -> str:
    if record["scope"] == "server":
        return (f"Codex app-server is slow across multiple threads "
                f"(at least {record['threads_timed_out']} threads timed out)")
    return "Codex app-server is not answering this thread"


def short_circuit(method, params, *, transport=None, now=None) -> dict | None:
    """Fail fast on ordinary traffic, with periodic probes for a single thread."""
    if method in {"turn/interrupt", "thread/unsubscribe", "thread/loaded/list"}:
        return None
    sid = thread_id_of(params)
    now = time.time() if now is None else float(now)
    with _lock:
        if _transport is not transport:
            return None
        if _overload:
            return {"error": message(_overload), "code": "codex_app_server_slow",
                    "ok": False, "fallback": "queue", "wedged": True}
        entry = _threads.get(sid)
        if not _is_wedged(entry):
            return None
        if now - (entry.get("last_attempt_at") or entry["last_at"]) >= PROBE_INTERVAL_S:
            entry["last_attempt_at"] = now
            return None
    return {"error": SKIPPED_ERROR, "wedged": True}


def take_overload_probe(transport) -> bool:
    global _last_probe_at
    now = time.time()
    with _lock:
        if (_transport is not transport or not _overload
                or now - _last_probe_at < OVERLOAD_PROBE_INTERVAL_S):
            return False
        _last_probe_at = now
        return True


def clear_overload(transport) -> None:
    global _overload
    with _lock:
        if _transport is not transport or not _overload:
            return
        _overload = None
    _publish()


def _other_rollout_active(exclude_sid, now, sessions_dir=None) -> str | None:
    """A recently written rollout for any other thread means live Codex work."""
    root = Path(sessions_dir) if sessions_dir else _codex_sessions_dir()
    days = {time.strftime("%Y/%m/%d", time.localtime(now - d)) for d in (0, 86400)}
    for day in days:
        folder = root / day
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for entry in entries:
            if not entry.name.endswith(".jsonl") or (exclude_sid and exclude_sid in entry.name):
                continue
            try:
                if now - entry.stat().st_mtime < OTHER_ACTIVITY_WINDOW_S:
                    return entry.name
            except OSError:
                continue
    return None


def _run(cmd, timeout):
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return {"ok": proc.returncode == 0, "rc": proc.returncode,
                "output": (proc.stdout + proc.stderr)[-400:]}
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "error": str(exc)}


def _daemon_pid() -> int:
    """The managed app-server pid from Codex's daemon.pid, if it is that process."""
    home = Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex"))
    try:
        pid = int(json.loads((home / "app-server-daemon" / "daemon.pid").read_text())["pid"])
        cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ")
    except (OSError, ValueError, KeyError, TypeError):
        return 0
    return pid if b"app-server" in cmdline else 0


def _stop_pid(pid, grace_s=GRACEFUL_STOP_S) -> bool:
    import signal
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return True
    deadline = time.time() + grace_s
    while time.time() < deadline:
        if not _is_pid_alive(pid):
            return True
        time.sleep(0.5)
    try:
        os.kill(pid, signal.SIGKILL)
    except OSError:
        pass
    return True


def _restart_daemon(codex_bin, *, run=_run, daemon_pid=_daemon_pid, stop_pid=_stop_pid) -> dict:
    """Restart the managed daemon; force it when a graceful restart hangs.

    A graceful ``daemon restart`` puts the daemon into draining, and a daemon
    wedged on a thread never finishes draining -- it then refuses new turns
    for EVERY thread (observed 2026-11-02). So the graceful attempt is
    bounded, and on failure the daemon pid is stopped and started fresh.
    The caller has already established that no Codex turn is running.
    """
    graceful = run([codex_bin, "app-server", "daemon", "restart"], GRACEFUL_RESTART_TIMEOUT_S)
    if graceful.get("ok"):
        return dict(graceful, mode="graceful")
    pid = daemon_pid()
    if pid:
        stop_pid(pid)
    started = run([codex_bin, "app-server", "daemon", "start"], RESTART_TIMEOUT_S)
    return {"ok": bool(started.get("ok")), "mode": "forced", "killed_pid": pid,
            "graceful": graceful, "output": started.get("output") or started.get("error")}


def maybe_recover(sid, *, transport, restart, now=None) -> dict | None:
    """Serialize recovery and keep the diagnosis until the transport recovers."""
    global _last_restart_at, _last_restart_result
    now = time.time() if now is None else float(now)
    record = diagnosis(sid, transport=transport)
    if not record:
        return None

    def wait(reason):
        _publish(waiting=(sid, reason))
        return dict(record, waiting=reason)

    if not _recovery_lock.acquire(blocking=False):
        return dict(record, waiting="app-server recovery is already in progress")
    try:
        if now - _last_restart_at < RESTART_COOLDOWN_S:
            return wait("app-server recovery ran recently")
        result = restart(record)
        if result.get("attempted"):
            _last_restart_at = now
            _last_restart_result = dict(result, at=now)
            _publish()
        if not result.get("ok"):
            return wait(result["reason"])
        return None
    finally:
        _recovery_lock.release()


def _publish(waiting=None) -> None:
    with _lock:
        snapshot = {sid: dict(v) for sid, v in _threads.items()}
        overload = dict(_overload) if _overload else None
        if waiting:
            sid, reason = waiting
            entry = overload if overload else snapshot.get(str(sid))
            if entry is not None:
                entry["waiting"] = reason
        payload = {"updated_at": time.time(), "pid": os.getpid(), "threads": snapshot,
                   "overload": overload, "last_restart": _last_restart_result}
        path = _state_file()
        try:
            tmp = path.with_suffix(f".json.{os.getpid()}.tmp")
            tmp.write_text(json.dumps(payload))
            os.replace(tmp, path)
        except OSError:
            pass


def read_published(sid) -> dict | None:
    """Dashboard-side view of the diagnosis written by the transport owner."""
    try:
        data = json.loads(_state_file().read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    pid = data.get("pid")
    if not pid or not _is_pid_alive(pid):
        return None
    overload = data.get("overload")
    if overload:
        return overload
    entry = (data.get("threads") or {}).get(str(sid or ""))
    return dict(entry, scope="thread") if _is_wedged(entry) else None


def reset_for_tests() -> None:
    global _transport, _overload, _last_probe_at, _last_restart_at, _last_restart_result
    with _lock:
        _threads.clear()
        _transport = _overload = _last_restart_result = None
        _last_probe_at = 0.0
        _last_restart_at = float("-inf")
