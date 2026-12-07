# Copyright (c) 2026 Amir Fish. All rights reserved.
# SPDX-License-Identifier: FSL-1.1-MIT
"""Retire expired per-repo Claude launch captures off the request path."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import stat
import subprocess
import time

from ccc_server import core as _core
from ccc_server.paths import _SYS_LSOF, _is_pid_alive


_DAY_SECONDS = 86400
_RETENTION_DAYS = 30
_LSOF_BATCH_SIZE = 128
_CLAUDE_LOG_NAME = re.compile(
    r"(?:spawn-[a-z0-9-]+-[0-9]{8}T[0-9]{6}"
    r"|resume-[0-9a-f]{8}-[0-9]{8}T[0-9]{6}(?:-[0-9a-f]{32})?)\.log"
)
# Claude's spawn slug can also start with one of these names. In that
# ambiguous case require a Claude registry entry or stream-json init event.
_OTHER_SPAWN_PREFIXES = tuple(
    f"spawn-{engine}-" for engine in (
        "antigravity", "codex", "cursor", "devin", "droid", "gemini",
        "hermes", "kilo", "kimi", "opencode", "remote",
    )
)


def _open_inodes(paths):
    """Find open files in one bounded lsof call. None means defer the batch."""
    try:
        probe = subprocess.run(
            [_SYS_LSOF, "-nP", "-w", "-F0fi", "--", *paths],
            capture_output=True, timeout=15, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    # lsof can return 1 both for no holders and for a partial match.
    if probe.returncode not in (0, 1) or probe.stderr:
        return None
    fields = [field.lstrip(b"\n") for field in probe.stdout.split(b"\0")]
    inodes = {int(field[1:]) for field in fields if field.startswith(b"i") and field[1:].isdigit()}
    if sum(field.startswith(b"f") for field in fields) != sum(
        field.startswith(b"i") and field[1:].isdigit() for field in fields
    ):
        return None
    return inodes


def _file_version(info):
    return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns


def _has_claude_init(log, info):
    """Resolve an ambiguous slug by inspecting a bounded stream-json header."""
    try:
        fd = os.open(log, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            if _file_version(os.fstat(fd)) != _file_version(info):
                return False
            header = os.read(fd, 128 * 1024)
        finally:
            os.close(fd)
    except OSError:
        return False
    for line in header.splitlines():
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if (isinstance(event, dict) and event.get("type") == "system"
                and event.get("subtype") == "init"
                and _core._SESSION_UUID_RE.fullmatch(str(event.get("session_id") or ""))):
            return True
    return False


def sweep(*, now=None):
    """Remove inactive CCC Claude logs older than both retention windows."""
    now = time.time() if now is None else now
    days = max(_RETENTION_DAYS, _core._claude_desktop_backfill_window_days())
    cutoff = now - days * _DAY_SECONDS

    # The shared registry includes worker-owned sessions after a dashboard
    # restart. lsof also protects any open capture missing from either list.
    registry = _core._load_spawn_registry()
    repos = [Path.cwd(), *_core._known_repo_paths()]
    recorded_engines = {}
    claude_pids = {}
    for entry in (*registry, *tuple(_core._spawned_sessions)):
        if not isinstance(entry, dict):
            continue
        repos.extend(entry[key] for key in ("repo_path", "cwd") if entry.get(key))
        raw_log = entry.get("log")
        if not raw_log:
            continue
        try:
            log = Path(raw_log).expanduser().resolve()
        except (OSError, RuntimeError, ValueError, TypeError):
            continue
        engine = entry.get("engine") or "claude"
        recorded_engines[log] = engine
        pid = entry.get("pid")
        if engine == "claude" and isinstance(pid, int):
            claude_pids.setdefault(log, set()).add(pid)

    candidates = []
    seen = set()
    for repo in repos:
        try:
            log_dir = _core.repo_log_dir(repo)
            if log_dir in seen or log_dir.resolve() != log_dir:
                continue
            seen.add(log_dir)
            with os.scandir(log_dir) as entries:
                for entry in entries:
                    if not _CLAUDE_LOG_NAME.fullmatch(entry.name):
                        continue
                    log = log_dir / entry.name
                    engine = recorded_engines.get(log)
                    if engine is not None and engine != "claude":
                        continue
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if not stat.S_ISREG(info.st_mode) or info.st_mtime >= cutoff:
                        continue
                    if (engine is None and entry.name.startswith(_OTHER_SPAWN_PREFIXES)
                            and not _has_claude_init(log, info)):
                        continue
                    candidates.append((log, info))
        except (OSError, RuntimeError, ValueError, TypeError):
            continue

    removed = size = 0
    for offset in range(0, len(candidates), _LSOF_BATCH_SIZE):
        batch = candidates[offset:offset + _LSOF_BATCH_SIZE]
        open_inodes = _open_inodes([log for log, _ in batch])
        if open_inodes is None:
            print("  [spawn-log-retention] open-file check unavailable; retaining batch")
            continue
        for log, info in batch:
            if info.st_ino in open_inodes or any(
                _is_pid_alive(pid, perm_alive=True) and _core._pid_is_engine_process(pid, "claude")
                for pid in claude_pids.get(log, ())
            ):
                continue
            try:
                # A capture changed or replaced during the probe is left for
                # the next sweep. Don't follow a replacement directory link.
                if log.parent.resolve() != log.parent or _file_version(log.lstat()) != _file_version(info):
                    continue
                log.unlink()
            except (OSError, RuntimeError):
                continue
            removed += 1
            size += info.st_size
    return removed, size


def run():
    while True:
        try:
            removed, size = sweep()
            print(f"  [spawn-log-retention] removed {removed} expired Claude logs ({size} bytes)")
        except (OSError, RuntimeError) as exc:
            print(f"  [spawn-log-retention] sweep skipped ({type(exc).__name__})")
        time.sleep(_DAY_SECONDS)
