"""Performance-regression guards.

Every slow-CCC incident has been the same bug class: a user-facing path doing
O(all conversations/sessions) work — a subprocess fork, a full-file parse, or a
list rebuild — per item, uncached. Correctness tests miss these because tiny
fixtures stay fast while production (1000+ transcripts, cold caches) is seconds.

These tests assert *how much work* happens, not just that the output is right:
  - call-count invariants  (machine-independent; catch a removed gate/cache)
  - a lenient latency budget on a synthetic scale fixture

If one fails, a hot path lost its gating or caching — don't relax the bound,
restore the gate. See CLAUDE.md "Performance gates".
"""
import inspect
import importlib
import importlib.util
import concurrent.futures
import gzip
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
import warnings
from pathlib import Path

import pytest

from ccc_server import sandbox_harvest

server = importlib.import_module("server")


def test_shared_clone_guard_reads_only_live_candidates_and_caches(tmp_path, monkeypatch):
    """The opt-in hook must not walk session archives or reparse warm rows."""
    spec = importlib.util.spec_from_file_location(
        "perf_shared_clone_guard",
        Path(__file__).resolve().parents[1] / "hooks" / "shared-clone-guard.py",
    )
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    config_dir = tmp_path / "config"
    sessions = config_dir / "sessions"
    sessions.mkdir(parents=True)
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
    for pid, sid in [(11, "current"), (22, "peer")]:
        (sessions / (str(pid) + ".json")).write_text(json.dumps({
            "pid": pid, "sessionId": sid, "cwd": str(repo)}))
    # Archived/dead entries cannot become candidates, whatever their count.
    for pid in range(100, 200):
        (sessions / (str(pid) + ".json")).write_text("{}")
    monkeypatch.setattr(guard, "_live_claude_pids", lambda: [11, 22])
    def forbidden(*args, **kwargs):
        raise AssertionError("hook walked a session directory or forked per row")
    monkeypatch.setattr(Path, "iterdir", forbidden)
    monkeypatch.setattr(Path, "glob", forbidden)
    monkeypatch.setattr(Path, "rglob", forbidden)
    monkeypatch.setattr(guard.subprocess, "run", forbidden)
    reads = []
    original = guard._read_json
    def read_json(file, limit):
        reads.append(file.name)
        return original(file, limit)
    monkeypatch.setattr(guard, "_read_json", read_json)
    assert guard.peer_roots("current", config_dir, float("inf")) == {str(repo)}
    assert reads == ["git-guard-cache.json", "11.json", "22.json"]
    reads.clear()
    assert guard.peer_roots("current", config_dir, float("inf")) == {str(repo)}
    assert reads == ["git-guard-cache.json"], "warm hook re-parsed unchanged session rows"
    reads.clear()
    (sessions / "22.json").write_text("{}")
    assert guard.peer_roots("current", config_dir, float("inf")) == set()
    assert reads == ["git-guard-cache.json", "22.json"]


def test_healthcheck_cold_cache_build_is_singleflight(monkeypatch):
    """Concurrent page loads share one expensive healthcheck rebuild."""
    server._HEALTHCHECK_CACHE = {"ts": 0.0, "data": None}
    calls = 0
    calls_lock = threading.Lock()
    start = threading.Barrier(8)

    def build():
        nonlocal calls
        with calls_lock:
            calls += 1
        time.sleep(0.05)
        return {"checks": [], "overall": "ok"}

    monkeypatch.setattr(server, "_build_healthcheck", build)

    def run():
        start.wait(timeout=2)
        return server._run_healthcheck()

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: run(), range(8)))

    assert calls == 1, f"cold healthcheck rebuilt {calls}x for one page-load burst"
    assert results == [{"checks": [], "overall": "ok"}] * 8


def test_healthcheck_session_probe_stops_after_first_file(monkeypatch, tmp_path):
    """The readiness check must not enumerate the whole transcript archive."""
    projects = tmp_path / "projects"
    project = projects / "repo"
    project.mkdir(parents=True)
    for i in range(20):
        (project / f"{i}.jsonl").write_text("{}\n")

    seen = 0
    original_rglob = Path.rglob

    def rglob_once(path, pattern):
        nonlocal seen
        for item in original_rglob(path, pattern):
            seen += 1
            if seen > 1:
                raise AssertionError("healthcheck enumerated more than one session file")
            yield item

    monkeypatch.setattr(Path, "rglob", rglob_once)

    assert server._has_claude_session_file(projects) is True
    assert seen == 1


def test_archive_list_projection_keeps_renderer_and_lifecycle_contract(monkeypatch):
    """The slim sidebar response must retain every current row-critical field."""
    now = 2_000_000.0
    transcript = " ".join(
        f"assistant-debug-{index:04d}-{(index * 2654435761) % (2 ** 32):08x}"
        for index in range(600)
    )
    row = {
        "id": "row-1",
        "session_id": "session-1",
        "source": "interactive",
        "engine": "codex",
        "source_platform": "cli",
        "folder_label": "demo",
        "folder_path": "/tmp/demo",
        "slug": "demo",
        "session_cwd": "/tmp/demo",
        "session_cwd_exists": True,
        "session_cwd_is_worktree": True,
        "mtime": now - 10,
        "modified": now - 10,
        "last_interacted": now - 10,
        "size": 123,
        "first_message": "Keep lifecycle metadata",
        "ai_title": "Lifecycle title",
        "display_name": "Lifecycle title",
        "name_overridden": True,
        "spawn_pid": 4242,
        "branch": "main",
        "git_branch": "main",
        "effective_branch": "feature/list",
        "effective_kind": "worktree",
        "worktree_label": "list",
        "archived": True,
        "trashed": True,
        "pinned": True,
        "pin_rank": 2,
        "all_lane_override": "workers",
        "state": "ended",
        "ended_blocked": True,
        "session_state": {"did": "preserved"},
        "goal": "ship this",
        "goal_status": "active",
        "parent_session_id": "parent-1",
        "hermes_lineage_session_ids": ["parent-1"],
        "model": "gpt-5.5",
        "is_live": True,
        "sidecar_status": "working",
        "pending_tool": "Bash",
        "question_waiting": True,
        "question_text": "Approve?",
        "latest_input_tokens": 99,
        "live_context_percent": 25,
        "quality_score": 95,
        "quality_summary": "healthy",
        "codex_state": "working",
        "codex_fresh": True,
        "jsonl_path": "/private/transcript.jsonl",
        "last_assistant_text": transcript,
        "debug": {"transcript": transcript},
    }
    monkeypatch.setattr(server, "_codex_goals_snapshot", lambda: {
        row["session_id"]: {"objective": row["goal"], "status": row["goal_status"]},
    })

    payload = server._archive_list_payload([row], window="1d", now=now)

    projected = payload["conversations"]
    assert projected == [dict(
        {key: row[key] for key in server._ARCHIVE_LIST_FIELDS if key in row},
        # The full reply never ships; only a capped one-line preview does.
        last_assistant_preview=server._archive_list_preview(transcript),
        turn_driver={"kind": "session", "id": "parent-1", "name": "parent-1",
                     "basis": "subagent", "at": 0},
        last_owner_input_at=0,
    )]
    assert payload["window"] == "1d"
    assert payload["count"] == 1
    assert payload["total_count"] == 1
    assert {"archived", "trashed", "pinned", "all_lane_override", "session_state", "goal", "codex_state", "spawn_pid"} <= set(projected[0])
    assert "jsonl_path" not in projected[0]
    assert "last_assistant_text" not in projected[0]
    assert "debug" not in projected[0]
    full = json.dumps({"conversations": [row]}).encode()
    slim = json.dumps(payload).encode()
    assert len(slim) < len(full) * 0.45
    assert len(gzip.compress(slim)) < len(gzip.compress(full)) * 0.75


def test_archive_list_window_filters_old_rows_but_keeps_pinned_and_hermes():
    now = 2_000_000.0
    rows = [
        {"session_id": "recent", "engine": "claude", "mtime": now - 60},
        {"session_id": "week-old", "engine": "claude", "mtime": now - 2 * 86400},
        {"session_id": "old", "engine": "claude", "mtime": now - 8 * 86400},
        {"session_id": "pinned-old", "engine": "claude", "pinned": True, "mtime": now - 8 * 86400},
        {"session_id": "hermes-old", "engine": "hermes", "mtime": now - 8 * 86400},
    ]

    assert [row["session_id"] for row in server._archive_list_project_rows(rows, window="1d", now=now)] == ["recent", "pinned-old", "hermes-old"]
    assert [row["session_id"] for row in server._archive_list_project_rows(rows, window="7d", now=now)] == ["recent", "week-old", "pinned-old", "hermes-old"]
    assert [row["session_id"] for row in server._archive_list_project_rows(rows, window="all", now=now)] == ["recent", "week-old", "old", "pinned-old", "hermes-old"]


def test_archive_list_window_filters_open_idea_ticket_rows(monkeypatch):
    now = 2_000_000.0
    ages = {"now": 60, "day": 12 * 3600, "week": 2 * 86400, "old": 8 * 86400}
    for queue in ("IDEAS", "SMALL-BUGS"):
        tickets = {sid: {"ref": f"EXAMPLE-{i}", "queue": queue, "sessions": 1, "closed": False}
                   for i, sid in enumerate(ages, 1)}
        monkeypatch.setattr(server._idea_tickets, "idea_ticket_rows_map", lambda: tickets)
        monkeypatch.setattr(server._idea_tickets, "sweep_rows", lambda rows: None)
        rows = [{"session_id": sid, "engine": "claude", "mtime": now - age}
                for sid, age in ages.items()]
        for window, expected in (("8h", ["now"]), ("1d", ["now", "day"]),
                                 ("7d", ["now", "day", "week"]), ("all", list(ages))):
            out = server._archive_list_project_rows(rows, window=window, now=now)
            assert [row["session_id"] for row in out] == expected
            assert all(row["idea_ticket"] == tickets[row["session_id"]] for row in out)


def test_archive_list_rows_reuse_warm_archive_cache(monkeypatch):
    calls = []

    def cached(options):
        calls.append(options)
        return ([{"session_id": "warm", "mtime": 2_000_000}], True)

    monkeypatch.setattr(server, "_archive_all_rows_cached", cached)

    rows, from_cache = server._archive_list_rows_cached({"include_prs": False}, window="all")

    assert [row["session_id"] for row in rows] == ["warm"]
    assert from_cache is True
    assert calls == [{"include_prs": False}]


def test_archive_list_sidebar_payload_budget_at_corpus_scale(monkeypatch):
    """A 1,543-row archive must project only the 234 visible-window rows.

    Guard allocation/call counts and uncompressed bytes, not host-dependent
    wall time or just the gzip ratio of repetitive synthetic transcripts.
    """
    now = 2_000_000.0
    rows = [{
        "id": f"session-{i:04d}", "session_id": f"session-{i:04d}",
        "engine": "claude", "source": "interactive",
        "folder_path": "/tmp/example", "folder_label": "example",
        "mtime": now - (60 if i < 234 else 30 * 86400),
        "first_message": "Review the example feature. " * 4,
        "ai_title": f"Example task {i}", "state": "ended",
        "archived": False, "trashed": False, "pinned": False,
        "last_assistant_text": "Transcript-only detail. " * 120,
        "debug": {"parser_notes": "not sidebar metadata " * 12},
    } for i in range(1543)]
    calls = []
    project = server._archive_list_project_row

    def counted(row, **kw):
        calls.append(row["id"])
        return project(row, **kw)

    def forbidden(*args, **kwargs):
        raise AssertionError("sidebar projection performed transcript or process work")

    monkeypatch.setattr(server, "_archive_list_project_row", counted)
    monkeypatch.setattr(server._session_graph, "parent_of", lambda sid: None)
    monkeypatch.setattr(server, "usage_limit_resume_at_for_session", lambda sid, **kw: None)
    monkeypatch.setattr(server, "find_all_conversations", forbidden)
    monkeypatch.setattr(server, "_tail_read_lines", forbidden)
    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    full = json.dumps({"conversations": rows}).encode()

    payload = server._archive_list_payload(rows, window="7d", now=now)
    slim = json.dumps(payload).encode()

    assert payload["count"] == 234
    assert payload["total_count"] == 1543
    assert calls == [row["id"] for row in rows[:234]]
    assert len(slim) < 160_000
    assert len(slim) < len(full) * 0.04
    # The opt-in projection must never strip the shared /all source rows.
    assert json.dumps({"conversations": rows}).encode() == full


def test_archive_list_source_avoids_copying_full_snapshot(monkeypatch):
    """A short sidebar window must not copy/refresh every historical row."""
    expected = [{"session_id": "recent"}, {"session_id": "old"}]
    calls = []

    def serve(
        key,
        options,
        *,
        copy_rows=True,
        force_refresh=False,
        window="all",
        defer_cold=False,
        reuse_sidebar_history=False,
    ):
        assert defer_cold
        calls.append((key, options, copy_rows, force_refresh))
        return expected, True, 7

    monkeypatch.setattr(server, "_archive_serve_rows_versioned", serve)
    monkeypatch.setattr(server, "_archive_list_body_ver", lambda key, rows, extra: 7)
    monkeypatch.setattr(server, "_archive_overlay_codex_sessions", lambda rows, **kw: [])
    from ccc_server import antigravity
    monkeypatch.setattr(antigravity, "archive_terminal_overlay", lambda rows, **kw: [])
    # The in-memory overlays (ACP, Devin CLI) legitimately append rows when
    # this machine has live sessions; keep the copy assertion about the
    # snapshot itself, not about the host's session state.
    monkeypatch.setattr(server, "_archive_overlay_acp_sessions", lambda rows, **kw: [])
    monkeypatch.setattr(server, "_archive_overlay_devin_cli_sessions", lambda rows, now=None, **kw: [])
    monkeypatch.setattr(server, "_archive_overlay_wt_worker_sessions", lambda rows, **kw: [])
    monkeypatch.setattr(server, "_archive_overlay_headless_claude_sessions", lambda ids: [])
    monkeypatch.setattr(server, "_archive_overlay_claude_registry_sessions", lambda rows, **kw: [], raising=False)
    options = {"include_prs": False}

    rows, from_cache, body_ver = server._archive_list_source_rows_cached(options)

    assert rows is expected
    assert from_cache is True
    assert body_ver == 7
    fresh_rows, fresh_from_cache, fresh_body_ver = server._archive_list_source_rows_cached(
        options,
        force_refresh=True,
    )

    assert fresh_rows is expected
    assert fresh_from_cache is True
    assert fresh_body_ver == 7
    assert calls == [(
        server._archive_response_cache_key(**options),
        options,
        False,
        False,
    ), (
        server._archive_response_cache_key(**options),
        options,
        False,
        True,
    )]


def test_archive_list_http_route_projects_cached_rows(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "_ARCHIVE_LIST_DISK_DIR", tmp_path)
    monkeypatch.setattr(server, "_ARCHIVE_LIST_BODY_CACHE", server.ByteBudgetCache(1 << 26, 96))
    monkeypatch.setattr(
        server,
        "_archive_list_source_rows_cached",
        lambda _options, **_kwargs: ([{
            "session_id": "trashed-row", "engine": "claude", "mtime": 2_000_000,
            "archived": True, "trashed": True, "all_lane_override": "messages",
            "last_assistant_text": "not returned",
        }], True, 7),
    )
    httpd = server.http.server.ThreadingHTTPServer(("127.0.0.1", 0), server.CommandCenterHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{httpd.server_address[1]}/api/conversations/list?window=all",
            timeout=5,
        ) as response:
            body = json.loads(response.read().decode("utf-8"))
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)

    assert body["window"] == "all"
    assert body["cached"] is True
    assert body["conversations"] == [{
        "session_id": "trashed-row", "engine": "claude", "mtime": 2_000_000,
        "archived": True, "trashed": True, "all_lane_override": "messages",
        "last_assistant_preview": "not returned",
        "turn_driver": None, "last_owner_input_at": 0,
    }]


def test_productivity_refresh_reads_shared_sources_once(monkeypatch):
    """One refresh may scan globally, but never once per project/turn."""
    calls = {"conversations": 0, "tickets": 0}

    def conversations(**kwargs):
        calls["conversations"] += 1
        return []

    def tickets():
        calls["tickets"] += 1
        return []

    class Store:
        def load_presence(self, start_date, end_date, tzinfo=None):
            return []

    monkeypatch.setattr(server, "find_all_conversations", conversations)
    monkeypatch.setattr(server._q, "list_items", tickets)
    monkeypatch.setattr(server, "_productivity_known_repos", lambda rows: ([], []))
    monkeypatch.setattr(server, "_PRODUCTIVITY_STORE", Store())

    snapshot = server._productivity_build_snapshot(
        now=server.datetime(2026, 7, 14, tzinfo=server.timezone.utc)
    )

    assert calls == {"conversations": 1, "tickets": 1}
    assert set(snapshot["datasets"]) == {"6", "8", "12", "16"}


def _write_transcript(path, sid, *, old_ts):
    """Minimal valid transcript: one user + one assistant turn."""
    lines = [
        {"type": "user", "sessionId": sid, "timestamp": "2026-01-01T00:00:00.000Z",
         "cwd": str(path.parent), "gitBranch": "main",
         "message": {"role": "user", "content": "hello"}},
        {"type": "assistant", "sessionId": sid, "timestamp": "2026-01-01T00:00:01.000Z",
         "message": {"role": "assistant", "id": f"msg_{sid[:8]}",
                     "model": "claude-opus-4-8",
                     "usage": {"input_tokens": 10, "output_tokens": 5},
                     "content": [{"type": "text", "text": "hi"}]}},
    ]
    path.write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    os.utime(path, (old_ts, old_ts))  # old mtime → outside any liveness window


@pytest.fixture
def big_projects(tmp_path, monkeypatch):
    """Synthetic ~/.claude/projects with N old transcripts.

    Returns (n, sids). Redirects both HOME (find_all_conversations recomputes
    Path.home() per call) and server.PROJECTS_ROOT (compute_global_stats reads
    the module global) so both hot paths see the synthetic tree.
    """
    n = 200
    root = tmp_path / ".claude" / "projects"
    slug = "-tmp-perf-repo"
    (root / slug).mkdir(parents=True)
    old_ts = time.time() - 30 * 86400
    sids = []
    for _ in range(n):
        sid = str(uuid.uuid4())
        sids.append(sid)
        _write_transcript(root / slug / f"{sid}.jsonl", sid, old_ts=old_ts)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(server, "PROJECTS_ROOT", root)
    # find_all_conversations now merges every supported engine into the archive.
    # This fixture is a synthetic Claude corpus; keep import-time engine globals
    # pointed at tmp_path so local Codex/Gemini/Cursor/Hermes state cannot dirty
    # the shared meta cache and make the perf gate depend on the developer's box.
    codex_home = tmp_path / ".codex"
    monkeypatch.setattr(server, "CODEX_STATE_DB", codex_home / "state_5.sqlite")
    monkeypatch.setattr(server, "CODEX_SESSIONS_ROOT", codex_home / "sessions")
    monkeypatch.setattr(server, "CODEX_GOALS_DB_CANDIDATES", (
        codex_home / "goals_1.sqlite",
        codex_home / "sqlite" / "goals_1.sqlite",
    ))
    monkeypatch.setattr(server, "CODEX_PARENT_LINKS_FILE", tmp_path / ".claude" / "command-center" / "codex-parent-links.json")
    gemini_home = tmp_path / ".gemini"
    monkeypatch.setattr(server, "GEMINI_HOME", gemini_home)
    monkeypatch.setattr(server, "ANTIGRAVITY_HOME", gemini_home / "antigravity")
    monkeypatch.setattr(server, "ANTIGRAVITY_BRAIN", gemini_home / "antigravity" / "brain")
    monkeypatch.setattr(server, "ANTIGRAVITY_CONVERSATIONS", gemini_home / "antigravity" / "conversations")
    monkeypatch.setattr(server, "ANTIGRAVITY_CLI_HOME", gemini_home / "antigravity-cli")
    monkeypatch.setattr(server, "ANTIGRAVITY_CLI_SETTINGS", gemini_home / "antigravity-cli" / "settings.json")
    monkeypatch.setattr(server, "ANTIGRAVITY_CLI_BRAIN", gemini_home / "antigravity-cli" / "brain")
    monkeypatch.setattr(server, "ANTIGRAVITY_CLI_CONVERSATIONS", gemini_home / "antigravity-cli" / "conversations")
    monkeypatch.setattr(server, "ANTIGRAVITY_MAIN_LOG", tmp_path / "Library" / "Logs" / "Antigravity" / "main.log")
    monkeypatch.setattr(server, "ANTIGRAVITY_SUMMARIES_PROTO", gemini_home / "antigravity" / "agyhub_summaries_proto.pb")
    cursor_home = tmp_path / ".cursor"
    monkeypatch.setattr(server, "CURSOR_HOME", cursor_home)
    monkeypatch.setattr(server, "CURSOR_PROJECTS_ROOT", cursor_home / "projects")
    hermes_home = tmp_path / ".hermes"
    monkeypatch.setattr(server, "HERMES_HOME", hermes_home)
    monkeypatch.setattr(server, "HERMES_STATE_DB", hermes_home / "state.db")
    monkeypatch.setattr(server, "HERMES_GATEWAY_SESSIONS", hermes_home / "sessions" / "sessions.json")
    monkeypatch.setattr(server, "HERMES_WHATSAPP_DIR", hermes_home / "whatsapp")
    monkeypatch.setattr(server, "HERMES_WHATSAPP_BRIDGE_LOG", hermes_home / "whatsapp" / "bridge.log")
    monkeypatch.setattr(server, "HERMES_PENDING_DIR", hermes_home / "whatsapp" / "pending")
    monkeypatch.setattr(server, "HERMES_PROFILES_DIR", hermes_home / "profiles")
    # Devin CLI reads its sessions DB via CCC_DEVIN_DB (env override, checked
    # fresh per call) rather than a server-module global, so it isn't covered
    # by the monkeypatch.setattr overrides above. Without this, find_all_
    # conversations hits the developer's REAL ~/.local/share/devin/cli/
    # sessions.db (can be multi-GB with a large WAL) on every call, which is
    # slow and makes this perf gate depend on the developer's box. Point it at
    # a path with no file so _devin_cli_connect() short-circuits to None.
    monkeypatch.setenv("CCC_DEVIN_DB", str(tmp_path / ".local" / "share" / "devin" / "cli" / "sessions.db"))
    return n, sids


def _count_calls(monkeypatch, attr, passthrough_return=None):
    calls = []
    orig = getattr(server, attr)

    def spy(*a, **k):
        calls.append((a, k))
        if passthrough_return is not None:
            return passthrough_return
        return orig(*a, **k)

    monkeypatch.setattr(server, attr, spy)
    return calls


# ── Liveness-gate invariants ────────────────────────────────────────────────
# Old, untouched sessions must NOT get the per-row liveness probe (which scans
# every Gemini/Codex file). These guard the cold-build and warm-serve gates.


def test_process_comm_native_path_does_not_touch_filesystem(monkeypatch):
    """Classifying every ps row must be string work, not thousands of lstats."""
    native = Path.home() / ".local" / "share" / "claude" / "versions" / "2.1.144"
    resolve_calls = []
    real_resolve = Path.resolve

    def counting_resolve(path, *args, **kwargs):
        resolve_calls.append(path)
        return real_resolve(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", counting_resolve)

    assert server._process_comm_is_claude(str(native))
    assert resolve_calls == [], "process-name classification performed filesystem resolution"


def test_session_registry_reuses_shared_process_snapshot(monkeypatch, tmp_path):
    """Validate only registered PIDs using the shared ps snapshot."""
    sid = "00000000-0000-4000-8000-000000000001"
    (tmp_path / "legacy.json").write_text(
        json.dumps({"pid": 123, "sessionId": sid}),
        encoding="utf-8",
    )
    native = Path.home() / ".local" / "share" / "claude" / "versions" / "2.1.144"
    subprocess_calls = []
    checked_names = []
    classify = server._process_comm_is_claude

    monkeypatch.setattr(server, "SESSIONS_REGISTRY", tmp_path)
    monkeypatch.setattr(
        server,
        "_scan_engine_processes",
        lambda: [
            ("123", "??", str(native), str(native)),
            ("456", "??", "other", "/bin/other"),
        ],
    )

    def track_classification(name):
        checked_names.append(name)
        return classify(name)

    def fake_run(args, **kwargs):
        subprocess_calls.append(args)
        return subprocess.CompletedProcess(
            args,
            0,
            stdout=f"123 {native}\n",
            stderr="",
        )

    monkeypatch.setattr(server, "_process_comm_is_claude", track_classification)
    monkeypatch.setattr(server.subprocess, "run", fake_run)
    server._load_session_registry.cache_clear()

    assert sid in server._load_session_registry()
    assert checked_names == [str(native)]
    assert subprocess_calls == [], "registry forked a second ps instead of sharing the snapshot"


def test_live_engine_ids_use_raw_process_snapshot_without_metadata_probes(monkeypatch):
    """The idle liveness poll must not fork cwd/terminal probes per engine PID."""
    sid = "00000000-0000-4000-8000-000000000002"
    monkeypatch.setattr(server, "_spawned_sessions", [])
    monkeypatch.setattr(
        server,
        "_scan_engine_processes",
        lambda: [("123", "??", "/usr/local/bin/codex", f"codex resume {sid}")],
    )
    for name in (
        "find_live_codex_processes",
        "find_live_gemini_processes",
        "find_live_cursor_processes",
    ):
        monkeypatch.setattr(
            server,
            name,
            lambda name=name: pytest.fail(f"idle liveness called metadata scanner {name}"),
        )
    server._engine_live_sids_cache.update(ts=0.0, sids=frozenset())

    assert server._live_engine_session_ids() == frozenset({sid})


def test_codex_pool_probe_uses_raw_process_snapshot_without_metadata(monkeypatch):
    """Checking for app-server must not resolve cwd or terminal ancestry."""
    monkeypatch.setattr(
        server,
        "_scan_engine_processes",
        lambda: [("123", "??", "/usr/local/bin/codex", "codex app-server")],
    )
    monkeypatch.setattr(
        server,
        "find_live_codex_processes",
        lambda: pytest.fail("pool probe called the full Codex process scanner"),
    )
    server._codex_pool_alive_cache.update(ts=0.0, alive=False)

    assert server._codex_pool_alive()


def test_codex_desktop_probe_uses_raw_process_snapshot_without_metadata(monkeypatch):
    """Desktop attachment discovery needs PID/command only, never terminal data."""
    desktop_cmd = "/Applications/Codex.app/Contents/MacOS/codex app-server"
    monkeypatch.setattr(
        server,
        "_raw_engine_process_commands",
        lambda engine: iter([("123", desktop_cmd), ("124", "codex app-server")]),
    )
    monkeypatch.setattr(
        server,
        "find_live_codex_processes",
        lambda: pytest.fail("desktop probe called the full Codex process scanner"),
    )
    monkeypatch.setattr(server, "_CODEX_APP_SERVER_PROC", None)

    assert server._codex_desktop_app_server_procs() == [
        {"pid": 123, "command": desktop_cmd},
    ]


def test_liveness_uses_memoized_engine_classifier(monkeypatch):
    """One candidate gets one cached engine classification, not every probe."""
    sid = "gemini-session"
    probe_calls = []
    monkeypatch.setattr(server, "_detect_session_engine", lambda value: "gemini")
    for name in (
        "_is_kimi_session",
        "_is_codex_session",
        "_is_cursor_session",
        "_is_gemini_session",
        "_is_antigravity_session",
        "_is_kilo_session",
        "_is_opencode_session",
    ):
        monkeypatch.setattr(
            server,
            name,
            lambda value, name=name: probe_calls.append(name) or False,
        )
    monkeypatch.setattr(server, "_live_engine_session_ids", lambda: frozenset({sid}))

    assert server._archive_session_is_live_uncached(sid)
    assert probe_calls == [], "liveness bypassed the memoized engine classifier"


def test_cursor_transcript_lookup_shares_one_index_for_many_candidates(monkeypatch, tmp_path):
    """Cold engine detection must not repeat Cursor's global glob per sid."""
    from ccc_server import cursor

    root = tmp_path / "cursor-projects"
    for sid in ("cursor-a", "cursor-b"):
        path = root / "project" / "agent-transcripts" / sid / f"{sid}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}\n")
    monkeypatch.setattr(cursor._core, "CURSOR_PROJECTS_ROOT", root)
    calls = []

    original_glob = Path.glob

    def count_glob(path, pattern):
        if path == root:
            calls.append(pattern)
        return original_glob(path, pattern)

    monkeypatch.setattr(Path, "glob", count_glob)

    assert cursor._cursor_transcript_path("cursor-a").name == "cursor-a.jsonl"
    assert cursor._cursor_transcript_path("cursor-b").name == "cursor-b.jsonl"
    assert len(calls) == 1


def test_reattached_zombie_checks_share_one_process_state_scan(monkeypatch):
    """N reattached children require one bulk `ps`, never one fork per PID."""
    calls = []

    class Result:
        returncode = 0
        stderr = ""
        stdout = "11111 S\n22222 Z\n33333 S\n"

    def fake_run(args, **kwargs):
        calls.append(args)
        return Result()

    server._reset_ttl_memo_caches()
    monkeypatch.setattr(server.subprocess, "run", fake_run)

    assert server._pid_is_zombie(11111) is False
    assert server._pid_is_zombie(22222) is True
    assert server._pid_is_zombie(33333) is False
    assert calls == [["ps", "-A", "-o", "pid=,stat="]]

def test_archive_holder_sample_skips_only_the_fresh_status_probe(monkeypatch):
    from ccc_server import codex

    now = time.time()
    holders = [{"pid": 24, "command": "codex", "file": "state.sqlite"}]
    monkeypatch.setattr(codex, "_CODEX_SHARED_STATE_HOLDER_CACHE",
                        {"ts": now, "sampled_at": now, "holders": holders})
    sample = codex._codex_archive_holder_sample()
    assert sample == {"sampled_at": now, "holders": holders}

    monkeypatch.setattr(codex, "_CODEX_SHARED_STATE_HOLDER_CACHE",
                        {"ts": 0.0, "sampled_at": 0.0, "holders": None})
    monkeypatch.setattr(codex, "_CODEX_ARCHIVE_HOLDER_SAMPLE", None)
    assert codex._seed_codex_archive_holders(sample)
    probes = _count_calls(monkeypatch, "_codex_shared_state_db_holders", passthrough_return=[])
    assert codex._codex_shared_state_db_holders_stale_ok(now + 1) == holders
    assert not probes
    assert codex._CODEX_SHARED_STATE_HOLDER_CACHE["holders"] is None
    assert codex._codex_shared_state_db_holders_stale_ok(now + 6) == []
    assert len(probes) == 1


def test_archive_rehydrate_skips_liveness_for_old_rows(monkeypatch):
    """Warm cached-serve path: ungated probing here was the ~10s/load bug."""
    old_mtime = time.time() - 30 * 86400
    rows = [{"session_id": str(uuid.uuid4()), "mtime": old_mtime} for _ in range(300)]
    calls = _count_calls(monkeypatch, "_archive_session_is_live", passthrough_return=False)
    marker_reads = _count_calls(monkeypatch, "_load_spawn_markers", passthrough_return={})
    server._rehydrate_archive_cached_rows(rows)
    assert len(marker_reads) == 1
    assert len(calls) <= 10, (
        f"_archive_session_is_live called {len(calls)}x for 300 old rows — "
        "the rehydrate liveness gate regressed"
    )



def test_archive_rehydrate_scopes_spawn_metadata_to_selected_sessions(monkeypatch):
    registry = _count_calls(monkeypatch, "_spawn_registry_entries_by_session", passthrough_return={})
    markers = _count_calls(monkeypatch, "_load_spawn_markers", passthrough_return={})
    server._rehydrate_archive_hot_rows([
        {"session_id": "current", "mtime": 1},
        {"id": "legacy", "mtime": 2},
        {"session_id": "current", "mtime": 3},
        {"mtime": 4},
    ])

    wanted = {"current", "legacy"}
    assert registry == [((), {"session_ids": wanted})]
    assert markers == [((wanted,), {})]


def test_archive_build_skips_liveness_for_old_sessions(big_projects, monkeypatch):
    """Cold-build path: same gate, in find_all_conversations."""
    n, _ = big_projects
    calls = _count_calls(monkeypatch, "_archive_session_is_live", passthrough_return=False)
    server._build_archive_conversations()
    assert len(calls) <= 20, (
        f"_archive_session_is_live called {len(calls)}x for {n} old sessions — "
        "the archive-build liveness gate regressed"
    )


def test_repo_sessions_gate_liveness_by_candidates(monkeypatch, tmp_path):
    """Repo-scoped /api/sessions must not probe liveness once per row."""
    now = time.time()
    candidate_sid = str(uuid.uuid4())
    rows = [
        {
            "id": sid,
            "session_id": sid,
            "source": "interactive",
            "modified": now - 3600,
            "mtime": now - 3600,
            "branch": "main",
            "display_name": "session",
            "first_message": "work",
        }
        for sid in [candidate_sid, *(str(uuid.uuid4()) for _ in range(199))]
    ]

    monkeypatch.setattr(server, "resolve_repo_path", lambda path: str(tmp_path))
    monkeypatch.setattr(server, "_load_session_issues", lambda: {})
    monkeypatch.setattr(server, "_load_session_registry", lambda: {})
    monkeypatch.setattr(server, "find_conversations", lambda *a, **k: [dict(r) for r in rows])
    monkeypatch.setattr(server, "_spawned_sessions", [])
    codex_row = {
        "id": "codex-row",
        "session_id": "codex-row",
        "source": "codex",
        "modified": now - 1800,
    }
    monkeypatch.setattr(server, "find_codex_conversations", lambda *a, **k: [codex_row])
    for name in (
        "find_gemini_conversations",
        "find_cursor_conversations",
        "find_antigravity_conversations",
        "find_kilo_conversations",
        "find_hermes_conversations",
        "find_eve_conversations",
    ):
        monkeypatch.setattr(server, name, lambda *a, **k: [])
    monkeypatch.setattr(server, "_find_remote_sessions", lambda *a, **k: [])
    monkeypatch.setattr(server, "find_pkood_agents", lambda: [])
    monkeypatch.setattr(server, "_apply_watchtower_worker_display_names", lambda rows: None)
    monkeypatch.setattr(server, "find_backlog_items", lambda *a, **k: [])
    monkeypatch.setattr(server, "_cleanup_stale_sidecars", lambda *a, **k: None)
    monkeypatch.setattr(server, "_fetch_issue_states", lambda *a, **k: {})
    monkeypatch.setattr(server, "_load_desktop_app_metadata", lambda: {})
    monkeypatch.setattr(server, "_add_sidecar_fields", lambda row: None)
    monkeypatch.setattr(server, "_detect_issue_number_for_session", lambda row: None)
    monkeypatch.setattr(server, "_load_conversation_order", lambda: [])
    monkeypatch.setattr(server, "_load_pinned_conversations", lambda: [])
    monkeypatch.setattr(server, "_apply_pinned_conversation_fields", lambda *a, **k: None)
    monkeypatch.setattr(server, "_sort_pinned_conversations_first", lambda *a, **k: None)
    monkeypatch.setattr(server, "_apply_session_lane_overrides", lambda rows: None)
    verified_rows = []

    def capture_auto_verify(path, conversations=None):
        verified_rows.extend(conversations or [])

    monkeypatch.setattr(server, "auto_verify_closed_issues", capture_auto_verify)
    monkeypatch.setattr(server, "_discover_live_session_ids", lambda: {candidate_sid})
    calls = _count_calls(monkeypatch, "_archive_session_is_live", passthrough_return=True)

    result = server.find_all_sessions(str(tmp_path), include_old=False)

    assert len(result) == len(rows) + 1
    assert [args[0][0] for args in calls] == [candidate_sid], (
        f"repo session list made {len(calls)} precise liveness probes for "
        f"{len(rows)} old rows instead of probing only live candidates"
    )
    assert [row["session_id"] for row in verified_rows] == [
        row["session_id"] for row in rows
    ], "auto-verification must inspect only the original Claude conversation rows"


# ── Workflow-run discovery (candidacy gate) ──────────────────────────────────
# find_conversations attaches Workflow-tool runs from
# <project>/<sid>/subagents/workflows/<run>/. The scan must stay gated: with
# no session subdirs (the common case) it does ZERO filesystem work, and with
# subdirs it touches journals only for sessions that actually own them.

def _mk_workflow_repo(tmp_path, monkeypatch, n_plain=20):
    """Synthetic repo + projects root. Returns (repo, project_dir, parent_sid)."""
    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(server, "resolve_repo_path", lambda path: str(repo))
    root = tmp_path / ".claude" / "projects"
    monkeypatch.setattr(server, "PROJECTS_ROOT", root)
    project_dir = root / server._encode_project_slug(repo)
    project_dir.mkdir(parents=True)
    old_ts = time.time() - 30 * 86400
    for _ in range(n_plain):
        sid = str(uuid.uuid4())
        _write_transcript(project_dir / f"{sid}.jsonl", sid, old_ts=old_ts)
    parent_sid = str(uuid.uuid4())
    _write_transcript(project_dir / f"{parent_sid}.jsonl", parent_sid, old_ts=old_ts)
    return repo, project_dir, parent_sid


def _mk_run_dir(project_dir, parent_sid, run_id, agents, now=None):
    """One synthetic workflow run. ``agents``: {agent_id: status} where status
    is 'done' (started+result), 'running' (started, fresh mtime), or
    'interrupted' (started, stale mtime)."""
    now = now if now is not None else time.time()
    run_dir = project_dir / parent_sid / "subagents" / "workflows" / run_id
    run_dir.mkdir(parents=True)
    journal = []
    for agent_id, status in agents.items():
        journal.append({"type": "started", "key": "v2:" + agent_id, "agentId": agent_id})
        if status == "done":
            journal.append({"type": "result", "key": "v2:" + agent_id,
                            "agentId": agent_id, "result": "ok"})
        agent_file = run_dir / f"agent-{agent_id}.jsonl"
        agent_file.write_text(json.dumps({
            "type": "user", "message": {"role": "user", "content": f"task {agent_id}"},
        }) + "\n")
        mtime = now if status == "running" else now - 3600
        os.utime(agent_file, (mtime, mtime))
    (run_dir / "journal.jsonl").write_text("\n".join(json.dumps(e) for e in journal) + "\n")
    return run_dir


def test_workflow_scan_no_subdirs_does_no_journal_work(monkeypatch, tmp_path):
    """N plain transcripts, zero session subdirs → zero journal probes."""
    repo, _project_dir, _parent = _mk_workflow_repo(tmp_path, monkeypatch)
    calls = _count_calls(monkeypatch, "_parse_workflow_journal", passthrough_return=None)
    server.find_conversations(str(repo))
    assert calls == [], (
        f"_parse_workflow_journal called {len(calls)}x with no session subdirs — "
        "the workflow discovery candidacy gate regressed"
    )


def test_workflow_scan_gated_to_subdir_owning_sessions(monkeypatch, tmp_path):
    """Only the session owning a subagents/workflows dir gets its journal read,
    and the row carries run + per-agent status."""
    repo, project_dir, parent_sid = _mk_workflow_repo(tmp_path, monkeypatch)
    _mk_run_dir(project_dir, parent_sid, "wf_test-001", {
        "aaa111": "done",
        "bbb222": "running",
        "ccc333": "interrupted",
    })
    calls = _count_calls(monkeypatch, "_parse_workflow_journal")
    rows = server.find_conversations(str(repo))
    assert len(calls) == 1, (
        f"_parse_workflow_journal called {len(calls)}x for one run dir — "
        "must be one read per run, never per row"
    )
    row = next(r for r in rows if r["session_id"] == parent_sid)
    assert len(row["workflows"]) == 1
    run = row["workflows"][0]
    assert run["run_id"] == "wf_test-001"
    assert run["status"] == "running", "one running agent makes the run running"
    by_id = {a["id"]: a for a in run["agents"]}
    assert by_id["aaa111"]["status"] == "done"
    assert by_id["bbb222"]["status"] == "running"
    assert by_id["ccc333"]["status"] == "interrupted"
    assert by_id["aaa111"]["conv_id"] == f"{parent_sid}:agent-aaa111"
    assert by_id["aaa111"]["description"] == "task aaa111"
    plain = next(r for r in rows if r["session_id"] != parent_sid)
    assert plain["workflows"] == []


def test_workflow_run_died_midflight_marks_interrupted(monkeypatch, tmp_path):
    """Started lines with no results and stale transcripts = interrupted, not
    running (the workflow runtime writes no tombstone)."""
    repo, project_dir, parent_sid = _mk_workflow_repo(tmp_path, monkeypatch, n_plain=0)
    _mk_run_dir(project_dir, parent_sid, "wf_dead-002", {
        "ddd444": "interrupted",
        "eee555": "interrupted",
    })
    rows = server.find_conversations(str(repo))
    run = next(r for r in rows if r["session_id"] == parent_sid)["workflows"][0]
    assert run["status"] == "interrupted"
    assert {a["status"] for a in run["agents"]} == {"interrupted"}


def test_archive_build_workflow_scan_gated(big_projects, monkeypatch):
    """The archive build must not probe journals when no session owns a
    subagents/workflows dir (the common case on a 200-transcript corpus)."""
    server._ARCHIVE_WORKFLOW_SESSION_DIRS.clear()
    calls = _count_calls(monkeypatch, "_parse_workflow_journal", passthrough_return=None)
    server._build_archive_conversations()
    assert calls == [], (
        f"_parse_workflow_journal called {len(calls)}x in an archive build with "
        "no workflow subdirs — the candidacy gate regressed"
    )
    assert server._ARCHIVE_WORKFLOW_SESSION_DIRS == {}


def test_archive_rehydrate_recomputes_workflow_status(big_projects, monkeypatch, tmp_path):
    """A workflow journal flips without any top-level transcript changing, so
    the cached-serve path (rehydrate) must recompute runs for owner rows."""
    n, sids = big_projects
    parent_sid = sids[0]
    project_dir = tmp_path / ".claude" / "projects" / "-tmp-perf-repo"
    run_dir = project_dir / parent_sid / "subagents" / "workflows" / "wf_rehy-003"
    run_dir.mkdir(parents=True)
    agent_file = run_dir / "agent-abc123.jsonl"
    agent_file.write_text(json.dumps(
        {"type": "user", "message": {"role": "user", "content": "do things"}}) + "\n")
    (run_dir / "journal.jsonl").write_text(
        json.dumps({"type": "started", "key": "v2:x", "agentId": "abc123"}) + "\n")
    fresh = time.time()
    os.utime(agent_file, (fresh, fresh))

    server._ARCHIVE_WORKFLOW_SESSION_DIRS.clear()
    server._ARCHIVE_WORKFLOW_SESSION_DIRS[parent_sid] = project_dir / parent_sid
    server._WORKFLOW_JOURNAL_CACHE.clear()
    row = {"session_id": parent_sid, "engine": "claude", "mtime": time.time() - 30 * 86400}
    journal_calls = _count_calls(monkeypatch, "_parse_workflow_journal")
    out = server._rehydrate_archive_cached_rows([row])
    assert len(journal_calls) == 1, (
        f"rehydrate probed {len(journal_calls)} journals for one owner row — "
        "must be one parse attempt per owner row per serve, never per all rows"
    )
    run = out[0]["workflows"][0]
    assert run["status"] == "running"
    # (mtime,size) cache: an unchanged journal re-parses nothing.
    parsed1 = server._parse_workflow_journal(run_dir / "journal.jsonl")
    parsed2 = server._parse_workflow_journal(run_dir / "journal.jsonl")
    assert parsed1 is parsed2, "journal parse cache did not hit on unchanged file"
    # A non-owner row costs nothing.
    plain = {"session_id": sids[1], "engine": "claude", "mtime": time.time() - 30 * 86400}
    out3 = server._rehydrate_archive_cached_rows([plain])
    assert len(journal_calls) == 3  # 1 rehydrate + 2 direct probes above
    assert "workflows" not in out3[0]


def test_live_engine_scan_skips_claude_spawn_polling(monkeypatch):
    """The non-Claude live-id scan must not poll unrelated Claude workers."""
    claude_spawn = {"engine": "claude", "session_id": "claude-session"}
    codex_spawn = {"engine": "codex", "session_id": "codex-session"}
    monkeypatch.setattr(server, "_spawned_sessions", [claude_spawn, codex_spawn])
    monkeypatch.setattr(server, "find_live_codex_processes", lambda: [])
    monkeypatch.setattr(server, "find_live_gemini_processes", lambda: [])
    monkeypatch.setattr(server, "find_live_cursor_processes", lambda: [])
    # _live_engine_session_ids scans ps via _raw_engine_process_commands, not
    # the find_live_* helpers above; stub it or real local engine processes leak in.
    monkeypatch.setattr(server, "_raw_engine_process_commands", lambda engine: [])
    monkeypatch.setattr(server, "_scan_engine_processes", lambda: [])
    monkeypatch.setattr(server, "_engine_live_sids_cache", {"ts": 0.0, "sids": frozenset()})
    polled = []

    def poll(entry):
        polled.append(entry)
        return None

    monkeypatch.setattr(server, "_poll_spawn_entry", poll)

    live = server._live_engine_session_ids()

    assert live == frozenset({"codex-session"})
    assert polled == [codex_spawn], (
        "_live_engine_session_ids polled Claude spawns even though they cannot "
        "contribute a non-Claude live session id"
    )


def test_codex_sidebar_backfill_is_opt_in(monkeypatch):
    """A non-critical sidebar helper must not delay CCC startup by default."""
    monkeypatch.delenv("CCC_CODEX_SIDEBAR_BACKFILL", raising=False)
    assert server._codex_sidebar_backfill_enabled() is False

    monkeypatch.setenv("CCC_CODEX_SIDEBAR_BACKFILL", "1")
    assert server._codex_sidebar_backfill_enabled() is True


def test_auto_verify_reuses_supplied_session_rows(monkeypatch, tmp_path):
    """find_all_sessions must not trigger a second conversation scan."""
    monkeypatch.setattr(server, "resolve_repo_path", lambda path: str(tmp_path))
    monkeypatch.setattr(server, "_load_verified_conversations", lambda: [])
    monkeypatch.setattr(server, "_fetch_issue_states", lambda path: {})
    monkeypatch.setattr(
        server,
        "find_conversations",
        lambda *a, **k: pytest.fail("auto-verify rebuilt all conversations"),
    )

    result = server.auto_verify_closed_issues(str(tmp_path), conversations=[])

    assert result == {"ok": True, "newly_verified": [], "count": 0}


# ── Auto-unarchive sweep candidacy gate (CCC-435 follow-up) ──────────────────
# _auto_unarchive_live_sessions used to gate the (heavy, engine-classifying)
# _archive_session_is_live probe by `sid in _discover_live_session_ids()`.
# CCC-435 swapped that for an ungated per-sid probe so pool-model Codex.app
# threads (invisible to the resume-arg scan) could still be caught — but that
# turned the sweep into O(all archived) heavy probes every 30s. The fix
# restores a candidacy gate that unions the cheap discovery set with a
# cached, bulk Codex-pool candidate set, so the probe count stays bounded by
# candidates, not by archive size.

def test_auto_unarchive_sweep_gates_by_candidacy(monkeypatch):
    """N old archived sids with zero liveness candidates → zero probes."""
    monkeypatch.setattr(server, "_archive_auto_sweep_last", 0.0)
    monkeypatch.setattr(server, "_archive_grace", {})
    monkeypatch.setattr(server, "_discover_live_session_ids", lambda: set())
    monkeypatch.setattr(server, "_codex_pool_candidate_sids", lambda now=None: frozenset())
    calls = _count_calls(monkeypatch, "_archive_session_is_live", passthrough_return=False)

    archived = [str(uuid.uuid4()) for _ in range(300)]
    kept = server._auto_unarchive_live_sessions(list(archived))

    assert kept == archived, "no candidates were live — nothing should be dropped"
    assert len(calls) == 0, (
        f"_archive_session_is_live called {len(calls)}x for 300 archived sids with "
        "zero liveness candidates — the auto-unarchive sweep's candidacy gate regressed"
    )


def test_auto_unarchive_sweep_reaches_pool_codex_candidate(monkeypatch, tmp_path):
    """A pool-model Codex thread with a fresh rollout is still auto-unarchived.

    CCC-435: Codex.app's `codex app-server` puts no session id on any command
    line, so the resume-arg scan (_discover_live_session_ids) never sees it.
    The candidacy gate must still reach it via _codex_pool_candidate_sids —
    a single cached bulk query, gated behind _codex_pool_alive() — not by
    ungating the probe for every archived sid.
    """
    monkeypatch.setattr(server, "_archive_auto_sweep_last", 0.0)
    monkeypatch.setattr(server, "_archive_grace", {})
    monkeypatch.setattr(server, "_session_live_cache", {})
    monkeypatch.setattr(server, "_codex_pool_candidates_cache", {"ts": 0.0, "sids": frozenset()})

    sid = str(uuid.uuid4())
    other_sid = str(uuid.uuid4())  # not a codex thread — must stay archived
    now = time.time()

    # Mock the codex index: pool is alive, and the bulk fetch returns one
    # thread row for `sid`, updated seconds ago (candidacy signal).
    monkeypatch.setattr(server, "_codex_pool_alive", lambda now=None: True)
    monkeypatch.setattr(
        server, "_codex_fetch_threads",
        lambda where="", params=(), limit=None, columns=None: (
            [{"id": sid, "updated_at_ms": int(now * 1000) - 5000}] if not where else []
        ),
    )
    monkeypatch.setattr(server, "_discover_live_session_ids", lambda: set())

    # Mock the actual-liveness resolution path so it doesn't touch real
    # filesystem/sqlite state: fresh rollout for `sid`, nothing for the other.
    rollout = tmp_path / f"{sid}.jsonl"
    rollout.write_text("{}\n")

    def _fake_state_fields(target_sid, now=None):
        if target_sid == sid:
            return {"codex_state": "working", "codex_fresh": True}
        return {"codex_state": None, "codex_fresh": False}

    monkeypatch.setattr(server, "_codex_state_fields", _fake_state_fields)
    monkeypatch.setattr(server, "_is_codex_session", lambda s: s == sid)

    def _fake_reader(target_sid, repo_path=None):
        if target_sid == sid:
            return rollout, None
        return None, None

    monkeypatch.setattr(server, "_resolve_conversation_reader", _fake_reader)

    calls = _count_calls(monkeypatch, "_archive_session_is_live")
    kept = server._auto_unarchive_live_sessions([sid, other_sid])

    assert sid not in kept, "fresh pool-codex candidate was not auto-unarchived"
    assert other_sid in kept, "non-candidate sid must stay archived"
    # Probed the true candidate (sid); may or may not probe other_sid depending
    # on _discover_live_session_ids/_codex_pool_candidate_sids overlap, but must
    # not blow past a tiny bound (never O(all archived)).
    assert len(calls) <= 2, (
        f"_archive_session_is_live called {len(calls)}x for 2 archived sids — "
        "candidacy gate did not bound the probe count"
    )


# ── UX-fixes queue health (candidacy gate) ───────────────────────────────────
# compute_ux_fixes_health must read the queue ONCE and probe liveness only for
# the single candidate fixer of a project that has open tickets — never an
# O(all sessions/transcripts) scan and never a per-project/row subprocess fork.

def test_ux_fixes_health_no_all_sessions_or_subprocess(monkeypatch):
    """Health must not scan all sessions or fork per project/row.

    Two projects, each with open tickets and a distinct fixer claimer, plus a
    pile of unrelated closed tickets. The candidacy gate means liveness is
    resolved at most once per project-with-open-tickets, and the full archive
    build is never touched.
    """
    def _item(number, project, status, claimed_by=None, seq=None):
        return {
            "number": number, "project": project, "seq": seq or number,
            "ref": f"{project}-{seq or number}", "status": status,
            "claimed_by": claimed_by, "closed_by": claimed_by,
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-06-01T00:00:00Z",
            "claimed_at": "2026-06-01T00:00:00Z",
            "closed_at": "2026-06-01T00:00:00Z" if status == "closed" else None,
        }

    sid_a = str(uuid.uuid4())
    sid_b = str(uuid.uuid4())
    items = (
        [_item(i, "CCC", "open") for i in range(1, 15)]
        + [_item(100, "CCC", "in_progress", claimed_by=sid_a)]
        + [_item(i, "HARBOR", "closed", claimed_by=sid_b) for i in range(200, 260)]
        + [_item(300, "HARBOR", "open")]
    )
    monkeypatch.setattr(server._q, "list_items", lambda *a, **k: list(items))

    live_calls = _count_calls(monkeypatch, "_archive_session_is_live", passthrough_return=False)
    # The full archive build is the O(all sessions) path; it must never run.
    build_calls = _count_calls(monkeypatch, "find_all_conversations")
    archive_calls = _count_calls(monkeypatch, "_build_archive_conversations")

    health = server.compute_ux_fixes_health()

    projects = {p["project"] for p in health}
    assert {"CCC", "HARBOR"} <= projects, f"expected CCC+HARBOR in health, got {projects}"
    # One liveness probe per project-with-open-tickets (2), not per ticket (~75).
    assert len(live_calls) <= 4, (
        f"_archive_session_is_live called {len(live_calls)}x — health is probing "
        "liveness per ticket instead of per candidate fixer (candidacy gate lost)"
    )
    assert build_calls == [] and archive_calls == [], (
        "compute_ux_fixes_health triggered the O(all sessions) archive build — "
        "it must work off the queue file + cheap liveness primitive only"
    )


# ── Label-claimed fixer is reachable (the nudge-reach bug) ────────────────────
# A fixer that claims with a human LABEL (e.g. "codex-ccc-drain-20260625")
# instead of a UUID used to resolve to fixer_session_id=None, so a detected-
# stuck queue had no session to nudge. The fix makes the watcher reach such a
# fixer via (a) the additive claimed_session_id field and (b) a spawn-registry
# name → session_id fallback — both candidacy-gated and registry-read-once.

def test_ux_fixes_health_resolves_label_claimed_fixer(monkeypatch):
    """A label-claimed fixer must yield a reachable (non-null) session id.

    Three projects, each with open tickets and a fixer that claimed with a
    NON-UUID label. The id is recoverable three ways:
      - LBLA: additive `claimed_session_id` field (preferred)
      - LBLB: spawn-registry `name` match
      - LBLC: a UUID embedded in an engine-prefixed label
    All three must resolve to a real UUID in fixer_session_id (the old code
    returned None and the queue looked unreachable / always stuck).
    """
    sid_a = str(uuid.uuid4())
    sid_b = str(uuid.uuid4())
    sid_c = str(uuid.uuid4())

    # Recent timestamp so the claim is inside the watcher's lookback window
    # (a claim older than _UXQ_NUDGE_LOOKBACK_S is intentionally ignored).
    from datetime import datetime, timezone, timedelta
    recent = (datetime.now(timezone.utc) - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def _item(number, project, status, *, claimed_by=None,
              claimed_session_id=None, seq=None):
        return {
            "number": number, "project": project, "seq": seq or number,
            "ref": f"{project}-{seq or number}", "status": status,
            "claimed_by": claimed_by, "closed_by": claimed_by,
            "claimed_session_id": claimed_session_id,
            "created_at": recent,
            "updated_at": recent,
            "claimed_at": recent,
            "closed_at": recent if status == "closed" else None,
        }

    items = (
        # LBLA: label claim, but the real session id is in claimed_session_id.
        [_item(i, "LBLA", "open") for i in range(1, 4)]
        + [_item(50, "LBLA", "in_progress",
                 claimed_by="codex-ccc-drain-20260625", claimed_session_id=sid_a)]
        # LBLB: pure label claim, resolvable only via the spawn registry name.
        + [_item(i, "LBLB", "open") for i in range(60, 63)]
        + [_item(80, "LBLB", "in_progress", claimed_by="codex-fix-lblb")]
        # LBLC: engine-prefixed label carrying an embedded UUID.
        + [_item(i, "LBLC", "open") for i in range(90, 93)]
        + [_item(120, "LBLC", "in_progress", claimed_by=f"codex:{sid_c}")]
    )
    monkeypatch.setattr(server._q, "list_items", lambda *a, **k: list(items))
    # Spawn registry: only LBLB's label maps to a session id (the (b) path).
    monkeypatch.setattr(
        server, "_load_spawn_registry",
        lambda: [{"name": "codex-fix-lblb", "session_id": sid_b, "engine": "codex"}],
    )

    # Perf guards: registry read is one call (not per row), liveness stays
    # candidacy-gated (one probe per project-with-open-tickets), no all-sessions.
    reg_calls = _count_calls(monkeypatch, "_load_spawn_registry")
    live_calls = _count_calls(monkeypatch, "_archive_session_is_live", passthrough_return=True)
    build_calls = _count_calls(monkeypatch, "find_all_conversations")
    archive_calls = _count_calls(monkeypatch, "_build_archive_conversations")

    health = {p["project"]: p for p in server.compute_ux_fixes_health()}

    assert health["LBLA"]["fixer_session_id"] == sid_a, (
        "claimed_session_id (additive field) was not honored — label-claimed "
        "fixer still resolves to None"
    )
    assert health["LBLB"]["fixer_session_id"] == sid_b, (
        "spawn-registry name fallback did not resolve a pure label claim"
    )
    assert health["LBLC"]["fixer_session_id"] == sid_c, (
        "embedded UUID in an engine-prefixed label was not recovered"
    )
    # The registry is read at most once per pass (candidacy-gated), never per row.
    assert len(reg_calls) <= 1, (
        f"_load_spawn_registry called {len(reg_calls)}x — must be read once per "
        "health pass, not per ticket"
    )
    # One liveness probe per project-with-open-tickets (3), not per ticket.
    assert len(live_calls) <= 6, (
        f"_archive_session_is_live called {len(live_calls)}x — liveness probing "
        "regressed past the candidacy gate"
    )
    assert build_calls == [] and archive_calls == [], (
        "label resolution must not trigger the O(all sessions) archive build"
    )


def test_ux_fixes_claim_stores_real_session_id(monkeypatch, tmp_path):
    """claim_next stores a real session UUID in claimed_session_id, additively.

    A worker may claim with a label; passing session_uuid (or embedding a UUID
    in the label) records the reachable id without touching claimed_by — so old
    label-only behavior is preserved and the new field is purely additive.
    """
    wq = importlib.import_module("watchtower.queue")
    import watchtower.config as wt_config
    import watchtower.workers as wt_workers
    # queue._resolve_store_path() reads $WATCHTOWER_STORE fresh per call, but
    # config.CONFIG_FILE / workers.WORKERS_FILE / workers.WORKER_IDS_FILE are
    # bound once at import time -- enqueue()/claim_next() touch all three
    # (queue-config auto-registration, the spawn-registry liveness check), so
    # each must be isolated or this test would read/write the real production
    # files under ~/.watchtower.
    monkeypatch.setenv("WATCHTOWER_STORE", str(tmp_path / "queues.json"))
    monkeypatch.setattr(wt_config, "CONFIG_FILE", tmp_path / "queue-config.json")
    monkeypatch.setattr(wt_workers, "WORKERS_FILE", tmp_path / "workers.json")
    monkeypatch.setattr(wt_workers, "WORKER_IDS_FILE", tmp_path / "worker-ids.json")

    real_sid = str(uuid.uuid4())
    wq.enqueue(project="ZZ", note="first")
    wq.enqueue(project="ZZ", note="second")

    # (a) explicit session_uuid alongside a human label.
    claimed = wq.claim_next("codex-ccc-drain", project="ZZ", session_uuid=real_sid)
    assert claimed["claimed_by"] == "codex-ccc-drain", "label attribution lost"
    assert claimed["claimed_session_id"] == real_sid, "real session id not stored"

    # (b) label-only claim leaves the additive field empty (non-breaking).
    claimed2 = wq.claim_next("just-a-label", project="ZZ")
    assert claimed2["claimed_by"] == "just-a-label"
    assert claimed2.get("claimed_session_id") in (None, ""), (
        "a label-only claim must not fabricate a claimed_session_id"
    )


# ── Stats persistence ─────────────────────────────────────────────────────────
# The per-transcript stats cache must survive a reload, or the first Stats open
# after a restart re-parses every transcript (~40s, GIL-blocking).

def test_stats_cache_roundtrip_avoids_reparse(big_projects, monkeypatch, tmp_path):
    cache_file = tmp_path / "stats_file_cache.json"
    monkeypatch.setattr(server, "_STATS_FILE_CACHE_FILE", cache_file)
    server._STATS_FILE_CACHE.clear()

    server.compute_global_stats()      # cold build populates the cache
    server._save_stats_file_cache()    # persist
    assert cache_file.is_file(), "stats cache was not persisted"

    server._STATS_FILE_CACHE.clear()   # simulate a restart
    server._load_stats_file_cache()    # reload from disk

    reparses = _count_calls(monkeypatch, "_stats_aggregate_file", passthrough_return={"session_id": None, "by_date": {}})
    server.compute_global_stats()
    assert reparses == [], (
        f"{len(reparses)} transcripts re-parsed after reload — "
        "stats cache persistence regressed (every restart will cold-scan)"
    )


def test_conv_meta_cache_roundtrip_avoids_reparse(big_projects, monkeypatch, tmp_path):
    """The disk tail-meta cache must actually hit after a restart.

    Regression guard for the JSON list-vs-tuple bug: cache_key is built as a
    tuple (st_mtime_ns, st_size) but JSON has no tuple type, so it reloads as
    a list — and [a, b] == (a, b) is always False. The freshness check then
    never matched, so every server restart re-parsed all ~1k+ transcripts
    (tens of seconds at 100% CPU, GIL-starving every other request thread and
    wedging the dashboard). _load_conv_meta_cache must coerce the key back to
    a tuple so warm calls hit.
    """
    cache_file = tmp_path / "conv_meta_cache.json"
    monkeypatch.setattr(server, "_CONV_META_CACHE_FILE", cache_file)
    server._conv_meta_cache.clear()

    flags = dict(resolve_pr_states=False, resolve_effective=False,
                 resolve_worktree_dirty=False)
    server.find_all_conversations(**flags)   # cold build populates the cache
    server._save_conv_meta_cache()           # persist
    from ccc_server import conv_meta_store
    assert conv_meta_store.database_path(cache_file).is_file(), "conv-meta cache was not persisted"

    server._conv_meta_cache.clear()          # simulate a restart
    server._load_conv_meta_cache()           # reload from disk
    assert server._conv_meta_cache, "conv-meta cache reloaded empty"
    keyed = [e for e in server._conv_meta_cache.values() if e.get("cache_key") is not None]
    assert keyed, "no cache_key'd entries reloaded — cannot verify the round-trip"
    for entry in keyed:
        # The bug: JSON deserializes the (mtime_ns, size) tuple as a list, and
        # the freshness check ([a, b] == (a, b)) is then always False. A tuple
        # here proves _load_conv_meta_cache coerced it back so warm calls hit.
        assert not isinstance(entry["cache_key"], list), (
            "cache_key reloaded as a list — _extract_tail_meta will never hit "
            "the disk cache and every restart cold-scans all transcripts"
        )
        assert isinstance(entry["cache_key"], tuple)

    # Behavioural: a warm rebuild must not re-parse Claude transcripts. Other
    # engine tail caches share _conv_meta_cache_dirty, so spy on the Claude
    # extraction path directly instead of using the global dirty flag as a
    # proxy.
    orig_extract = server._extract_tail_meta
    tail_misses = []

    def spy_extract(path):
        try:
            st = path.stat()
            cache_key = (st.st_mtime_ns, st.st_size)
        except OSError:
            cache_key = None
        cached = server._conv_meta_cache.get(str(path))
        if not (cached and cached.get("cache_key") == cache_key):
            tail_misses.append(str(path))
        return orig_extract(path)

    monkeypatch.setattr(server, "_extract_tail_meta", spy_extract)
    server.find_all_conversations(**flags)
    assert not tail_misses, (
        "warm find_all_conversations re-parsed transcripts after a cache "
        "reload — the disk tail-meta cache regressed (every restart cold-scans)"
    )


# ── Archive ?all=1 response cache ─────────────────────────────────────────────
# /api/sessions?all=1 and /api/conversations?all=1 are polled by the dashboard
# AND the COO board. They used to call _build_archive_conversations (O(all
# sessions)) on EVERY request with no response cache and no single-flight — a
# 14s request once wedged the live server. _archive_all_rows_cached now has two
# cache layers: a durable signature-gated *build* cache (unchanged transcript
# corpus → no O(all) rebuild; a real change → exactly one rebuild reusing the
# per-(mtime,size) parse cache) and a short time-based *serve* cache that
# coalesces concurrent polls. These guard the build cache; serve coalescing is
# exercised separately below.

@pytest.fixture
def isolated_archive_cache(monkeypatch, tmp_path, drain_server_workers):
    """Point the archive response cache at a temp file, empty, no disk load."""
    cache_file = tmp_path / "archive_resp_cache.json"
    monkeypatch.setattr(server, "_ARCHIVE_RESPONSE_CACHE_FILE", cache_file)
    monkeypatch.setattr(server, "_archive_refresh_canonical_receipt", ({}, None))
    server._ARCHIVE_RESPONSE_CACHE.clear()
    server._ARCHIVE_RESPONSE_CACHE_LOADED = True  # skip loading the real cache
    server._ARCHIVE_BUILD_LOCKS.clear()
    server._archive_serve_cache.clear()
    server._archive_serve_refreshing.clear()
    server._archive_refresh_last_start.clear()  # CCC-142 min-gap state
    # The detached-refresh spawn is load-gated (CCC-1154 option C) on the
    # host's real 1-minute loadavg. Pin it to "not saturated" so these tests
    # assert CCC's scheduling, not the CI box's load: on a busy VM (load 30 on
    # 8 cores) the gate suppressed every spawn and 4 tests failed there only.
    # Tests of the gate itself override this with their own setattr.
    monkeypatch.setattr(server, "_machine_load", lambda: (0.0, 8))
    # Short-TTL memos (corpus signature + per-session liveness) are module
    # globals; reset them so a leaked sig/liveness entry from a prior test can't
    # make a signature-gated assertion order-dependent.
    _reset_short_ttl_memos()
    yield
    drain_server_workers()
    server._ARCHIVE_RESPONSE_CACHE.clear()
    server._ARCHIVE_RESPONSE_CACHE_LOADED = False
    server._archive_serve_cache.clear()
    server._archive_serve_refreshing.clear()
    server._archive_refresh_last_start.clear()  # CCC-142 min-gap state
    _reset_short_ttl_memos()


def _reset_short_ttl_memos():
    """Clear the corpus-signature and per-session-liveness memos (added for the
    under-polling perf work) between tests. Tolerant of their absence so the
    suite still runs if the memos are removed."""
    sig = getattr(server, "_archive_sig_cache", None)
    if isinstance(sig, dict):
        sig["ts"] = 0.0
        sig["sig"] = None
    live = getattr(server, "_session_live_cache", None)
    if isinstance(live, dict):
        live.clear()


def test_archive_fixture_drains_worker_before_restoring_state(tmp_path, drain_server_workers):
    """A detached refresh must finish before fixture caches/env disappear."""
    ready = threading.Event()
    drain_started = threading.Event()
    observed = {}
    with pytest.MonkeyPatch.context() as patch:
        fixture = isolated_archive_cache.__wrapped__(patch, tmp_path, drain_server_workers)
        next(fixture)
        patch.setenv("CCC_STATE_DIR", str(tmp_path / "worker-state"))
        server._archive_serve_cache["fixture-marker"] = {"rows": []}

        def detached(*_args):
            ready.set()
            assert drain_started.wait(5)
            child = subprocess.run(
                [sys.executable, "-c",
                 "import os; print(os.environ['CCC_STATE_DIR'])"],
                capture_output=True, text=True, check=True, timeout=5,
            )
            observed["state"] = child.stdout.strip()
            observed["cache_alive"] = "fixture-marker" in server._archive_serve_cache
            return [], False

        patch.setattr(server, "_archive_compute_rows_detached", detached)
        worker = threading.Thread(
            target=server._archive_serve_refresh,
            args=("fixture-worker", {}, server._archive_serve_generation, time.time()),
        )
        join = worker.join

        def begin_drain(timeout=None):
            drain_started.set()
            join(timeout)

        patch.setattr(worker, "join", begin_drain)
        worker.start()
        try:
            assert ready.wait(5)
            with pytest.raises(StopIteration):
                next(fixture)
            assert not worker.is_alive(), "fixture reset while detached refresh was alive"
            assert observed == {"state": str(tmp_path / "worker-state"), "cache_alive": True}
            assert "fixture-marker" not in server._archive_serve_cache
        finally:
            drain_started.set()
            join(5)


_ALL_OPTS = dict(include_prs=False, resolve_pr_states=False,
                 resolve_effective=False, resolve_worktree_dirty=False)


_ALL_KEY = server._archive_response_cache_key(**_ALL_OPTS)


def test_archive_build_variants_share_one_global_singleflight_lock():
    """Different option keys must not parse the same corpus concurrently."""
    assert server._archive_build_lock("default") is server._archive_build_lock("with-prs")


def test_archive_serve_default_throttles_large_corpus_refreshes():
    """Live activity has its own overlay; full history needs at most 1/5min."""
    assert server._ARCHIVE_SERVE_TTL >= 300.0


def test_archive_spawned_cold_cache_does_not_block_request(monkeypatch):
    """A cold request must return while spawned-session discovery is blocked."""
    release = threading.Event()
    refreshed = threading.Event()
    returned = threading.Event()
    result = {}

    def slow_list():
        release.wait(timeout=10)
        refreshed.set()
        return [{"spawn_id": "late"}]

    def request():
        try:
            result["rows"] = server._archive_spawned_coalesced()
        finally:
            returned.set()

    monkeypatch.setattr(server, "list_spawned_sessions", slow_list)
    monkeypatch.setattr(server, "_ARCHIVE_SERVE_TTL", 2.0)
    monkeypatch.setattr(server, "_archive_spawned_cache", {"ts": 0.0, "data": None})
    monkeypatch.setattr(server, "_archive_spawned_refreshing", False)
    caller = threading.Thread(target=request, daemon=True)
    caller.start()
    try:
        # Check ordering against an explicitly blocked discovery, rather than
        # a 200ms wall-clock budget that includes unrelated host scheduling.
        assert returned.wait(timeout=2), "cold request waited for discovery"
        assert not refreshed.is_set(), "discovery must still be blocked"
        assert result["rows"] == [], "cold request should serve an empty stale snapshot"
    finally:
        release.set()
        caller.join(timeout=2)
        refreshed.wait(timeout=2)
        deadline = time.time() + 2
        while server._archive_spawned_refreshing and time.time() < deadline:
            time.sleep(0.01)
        assert server._archive_spawned_refreshing is False
        assert server._archive_spawned_cache["data"] == [{"spawn_id": "late"}]


def test_conversations_all_stale_ok_uses_coalesced_serve_cache(monkeypatch):
    """Dashboard archive polls must share the serve cache instead of each
    rehydrating the full archive response independently."""
    calls = []
    expected = [{"session_id": "sid-cached", "mtime": 1}]

    def serve_rows(key, options, *, force_refresh=False, defer_cold=False):
        assert defer_cold and not force_refresh
        calls.append((key, options))
        return expected, True, 0  # snap_ver 0: bypass the body cache in this test

    monkeypatch.setattr(server, "_archive_serve_rows_versioned", serve_rows)
    monkeypatch.setattr(
        server,
        "_build_archive_conversations",
        lambda **kwargs: pytest.fail("stale_ok bypassed the coalesced serve cache"),
    )

    httpd = server.http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), server.CommandCenterHandler,
    )
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        url = (
            f"http://127.0.0.1:{httpd.server_address[1]}"
            "/api/conversations/all?stale_ok=1"
        )
        with urllib.request.urlopen(url, timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)

    assert payload["conversations"] == expected
    assert payload["count"] == 1
    assert len(calls) == 1
    assert calls[0] == (_ALL_KEY, _ALL_OPTS)


def test_archive_cache_clear_rejects_inflight_stale_write(isolated_archive_cache):
    """A refresh started before Archive must not restore its old row afterward."""
    generation = server._archive_serve_generation

    server._clear_archive_serve_cache()

    assert server._archive_serve_generation == generation + 1
    assert server._archive_serve_cache_store(
        _ALL_KEY,
        [{"session_id": "sid-a", "archived": False}],
        generation,
    ) is False
    assert _ALL_KEY not in server._archive_serve_cache
    assert server._archive_serve_cache_store(
        _ALL_KEY,
        [{"session_id": "sid-a", "archived": True}],
        server._archive_serve_generation,
    ) is True
    assert server._archive_serve_cache[_ALL_KEY]["rows"][0]["archived"] is True


def test_archive_mutation_restamps_warm_snapshot_and_refreshes_async(
    isolated_archive_cache, monkeypatch,
):
    """Archive/lane writes keep first paint current while refresh stays detached."""
    old_generation = server._archive_serve_generation
    cached_rows = [{
        "session_id": "sid-a", "archived": False, "trashed": False,
        "all_lane_override": "", "mtime": 1,
    }]
    assert server._archive_serve_cache_store(_ALL_KEY, cached_rows, old_generation)
    monkeypatch.setattr(
        server, "_load_conversation_lifecycle_sets", lambda: ({"sid-a"}, {"sid-a"}),
    )
    monkeypatch.setattr(server, "_load_session_lane_overrides", lambda: {"sid-a": "review"})

    server._restamp_archive_serve_cache_after_mutation()

    assert server._archive_serve_generation == old_generation + 1
    with server._archive_serve_lock:
        snapshot = server._archive_serve_cache[_ALL_KEY]
        assert snapshot["rows"] == [{
            "session_id": "sid-a", "archived": True, "trashed": True,
            "all_lane_override": "review", "mtime": 1,
        }]
        assert snapshot["ts"] == 0.0
    assert server._archive_serve_cache_store(
        _ALL_KEY, [{"session_id": "sid-a", "archived": False}], old_generation,
    ) is False

    spawned = []

    class FakeThread:
        def __init__(self, *, target, args=(), daemon=None, **_kwargs):
            self.target = target
            self.args = args
            self.daemon = daemon

        def start(self):
            spawned.append(self)

    monkeypatch.setattr(server.threading, "Thread", FakeThread)
    rows, from_cache, _ver = server._archive_serve_rows_versioned(_ALL_KEY, _ALL_OPTS)

    assert rows[0]["archived"] is True
    assert rows[0]["trashed"] is True
    assert rows[0]["all_lane_override"] == "review"
    assert from_cache is True
    assert len(spawned) == 1
    assert spawned[0].target is server._archive_serve_refresh


class _FakeThreadFactory:
    """Records spawned threads without starting them."""

    def __init__(self, spawned):
        self._spawned = spawned

    def __call__(self, *, target, args=(), daemon=None, **_kwargs):
        factory = self

        class _Thread:
            def __init__(self):
                self.target = target
                self.args = args
                self.daemon = daemon

            def start(self):
                factory._spawned.append(self)

        return _Thread()


def test_archive_refresh_spawn_gated_when_machine_saturated(
    isolated_archive_cache, monkeypatch,
):
    """CCC-1154 (C): a saturated box serves the stale snapshot instead of
    spawning an archive-refresh worker it cannot afford; when load drops the
    next stale poll spawns again."""
    generation = server._archive_serve_generation
    assert server._archive_serve_cache_store(
        _ALL_KEY,
        [{"session_id": "sid-a", "mtime": 1}],
        generation,
    )
    with server._archive_serve_lock:
        server._archive_serve_cache[_ALL_KEY]["ts"] = 0.0  # force stale

    spawned = []
    monkeypatch.setattr(server.threading, "Thread", _FakeThreadFactory(spawned))
    monkeypatch.setattr(server, "_machine_load", lambda: (13.0, 8))  # >= 1.5/core

    rows, from_cache, _ver = server._archive_serve_rows_versioned(_ALL_KEY, _ALL_OPTS)

    assert from_cache is True
    assert [r["session_id"] for r in rows] == ["sid-a"]
    assert spawned == [], "no refresh worker may spawn under saturation"
    with server._archive_serve_lock:
        assert _ALL_KEY not in server._archive_serve_refreshing

    monkeypatch.setattr(server, "_machine_load", lambda: (11.0, 8))
    server._archive_serve_rows_versioned(_ALL_KEY, _ALL_OPTS)
    assert len(spawned) == 1
    assert spawned[0].target is server._archive_serve_refresh


def test_archive_refresh_load_blocked_fails_open(monkeypatch):
    """A broken load probe must never freeze refresh spawning."""
    def boom():
        raise RuntimeError("boom")

    monkeypatch.setattr(server, "_machine_load", boom)
    assert server._archive_refresh_load_blocked(time.time()) is False


def test_archive_mutation_restamps_are_serialized_by_publish_order(
    isolated_archive_cache, monkeypatch,
):
    """A slower older mutation must not overwrite a newer restamped snapshot."""
    generation = server._archive_serve_generation
    assert server._archive_serve_cache_store(
        _ALL_KEY,
        [{"session_id": "sid-a", "archived": False, "trashed": False,
          "all_lane_override": "", "mtime": 1}],
        generation,
    )
    with server._archive_serve_lock:
        initial_version = server._archive_serve_cache[_ALL_KEY]["ver"]

    older_loaded = threading.Event()
    newer_loaded = threading.Event()
    release_older = threading.Event()

    def lifecycle_state():
        if threading.current_thread().name == "older-mutation":
            older_loaded.set()
            assert release_older.wait(timeout=2)
            return {"sid-a"}, {"sid-a"}
        newer_loaded.set()
        return set(), set()

    def lane_overrides():
        return {"sid-a": "review"} if threading.current_thread().name == "older-mutation" else {"sid-a": "queued"}

    monkeypatch.setattr(server, "_load_conversation_lifecycle_sets", lifecycle_state)
    monkeypatch.setattr(server, "_load_session_lane_overrides", lane_overrides)
    older = threading.Thread(
        name="older-mutation", target=server._restamp_archive_serve_cache_after_mutation,
    )
    newer = threading.Thread(
        name="newer-mutation", target=server._restamp_archive_serve_cache_after_mutation,
    )
    older.start()
    assert older_loaded.wait(timeout=1)
    newer.start()

    # Before the fix, the newer mutation reads and publishes while the older
    # mutation waits, then the older pre-lock sidecar snapshot overwrites it.
    if newer_loaded.wait(timeout=1):
        deadline = time.time() + 1
        while time.time() < deadline:
            with server._archive_serve_lock:
                entry = server._archive_serve_cache[_ALL_KEY]
                if entry["ver"] > initial_version:
                    break
            time.sleep(0.01)

    release_older.set()
    older.join(timeout=2)
    newer.join(timeout=2)
    assert not older.is_alive() and not newer.is_alive()
    with server._archive_serve_lock:
        row = server._archive_serve_cache[_ALL_KEY]["rows"][0]
    assert row["archived"] is False
    assert row["trashed"] is False
    assert row["all_lane_override"] == "queued"


def test_archive_build_cache_skips_rebuild_when_unchanged(big_projects, isolated_archive_cache, monkeypatch):
    """The signature-gated build cache must NOT re-scan all sessions when the
    transcript corpus is unchanged.

    This is the regression guard for the wedge: a second pass over an unchanged
    corpus must NOT call find_all_conversations (the full per-session scan). We
    drive _archive_compute_rows (the synchronous build layer) directly — the SWR
    serve layer is exercised separately — so the assertion is deterministic and
    no background refresh threads leak into other tests.
    """
    n, _ = big_projects
    rows1, from_cache1 = server._archive_compute_rows(_ALL_KEY, _ALL_OPTS)
    assert from_cache1 is False, "cold pass should have built"
    assert len(rows1) >= n, "cold build should include the synthetic corpus"

    builds = _count_calls(monkeypatch, "find_all_conversations")
    rows2, from_cache2 = server._archive_compute_rows(_ALL_KEY, _ALL_OPTS)
    assert from_cache2 is True, "unchanged corpus should rehydrate, not rebuild"
    assert builds == [], (
        f"find_all_conversations called {len(builds)}x on an unchanged corpus — "
        "the ?all=1 build cache regressed (every poll re-scans all sessions)"
    )
    assert len(rows2) == len(rows1), "rehydrate must return the same rows as the build"


def test_archive_response_cache_restores_signature_stat_map(
    isolated_archive_cache,
):
    """A detached worker/restart must retain enough state for delta refreshes."""
    old_sig = "persisted-old-stat-map"
    new_sig = "current-new-stat-map"
    old_files = {"/repo/a.jsonl": (1, 10)}
    old_extras = {"/engine/store": 4}
    new_files = {
        "/repo/a.jsonl": (2, 12),
        "/repo/b.jsonl": (1, 8),
    }

    with server._archive_sig_lock:
        server._ARCHIVE_STATMAP_BY_SIG[old_sig] = (old_files, old_extras)
    try:
        server._archive_response_cache_put(
            _ALL_KEY,
            [{"session_id": "cached"}],
            signature=old_sig,
        )
        server._save_archive_response_cache(force=True)

        server._ARCHIVE_RESPONSE_CACHE.clear()
        server._ARCHIVE_RESPONSE_CACHE_LOADED = False
        with server._archive_sig_lock:
            server._ARCHIVE_STATMAP_BY_SIG.pop(old_sig, None)

        server._load_archive_response_cache()

        with server._archive_sig_lock:
            restored = server._ARCHIVE_STATMAP_BY_SIG.get(old_sig)
            server._ARCHIVE_STATMAP_BY_SIG[new_sig] = (new_files, old_extras)
        assert restored == (old_files, old_extras)
        changed, removed, engines = server._archive_signature_delta(old_sig, new_sig)
        assert changed == ["/repo/a.jsonl", "/repo/b.jsonl"]
        assert removed == []
        assert engines == set()
    finally:
        with server._archive_sig_lock:
            server._ARCHIVE_STATMAP_BY_SIG.pop(old_sig, None)
            server._ARCHIVE_STATMAP_BY_SIG.pop(new_sig, None)


def test_large_archive_signature_map_is_only_read_for_the_delta_basis(tmp_path, monkeypatch):
    import sqlite3

    from ccc_server import archive_store

    archive = tmp_path / "archive.json"
    stamp = time.time()
    rows = [{"session_id": "a", "mtime": stamp}]
    maps = {"sig": {"files": {f"/project/{i:05}.jsonl": [i, 100] for i in range(4000)}}}
    archive_store.save(archive, {
        "entries": {"key": {"cached_at": stamp, "signature": "sig", "conversations": rows}},
        "signature_maps": maps,
    })
    database = archive_store.database_path(archive)
    with sqlite3.connect(database) as con:
        metadata, = con.execute("SELECT metadata FROM variants WHERE key='key'").fetchone()
        assert len(metadata) < 512
        assert "signature_maps" not in json.loads(metadata)
    assert archive_store.load(archive, metadata_only=True)["signature_maps"] == maps

    def unexpected_map_read(*args):
        pytest.fail("a hot row read decoded the transcript signature map")

    with monkeypatch.context() as context:
        context.setattr(archive_store, "_read_variant_signature_maps", unexpected_map_read)
        hot = archive_store.load(archive, hot=True, include_signature_maps=False)
        assert hot["entries"]["key"]["conversations"] == rows

    # An older writer updates the variant without touching the side table.
    with sqlite3.connect(database) as con:
        con.execute("UPDATE variants SET cached_at=? WHERE key='key'", (stamp + 1,))
    assert archive_store.load(archive, metadata_only=True)["signature_maps"] == {}


def test_archive_cache_load_is_single_flight(isolated_archive_cache, monkeypatch):
    """CCC-1244: a caller racing the boot-time load must wait for it, not see
    an empty cache and fall through to a synchronous full archive rebuild."""
    import threading
    server._archive_response_cache_put(_ALL_KEY, [{"session_id": "persisted"}])
    server._save_archive_response_cache(force=True)
    server._ARCHIVE_RESPONSE_CACHE.clear()
    server._ARCHIVE_RESPONSE_CACHE_LOADED = False

    real_read = server._read_archive_response_cache_file
    reading = threading.Event()
    release = threading.Event()

    def slow_read():
        reading.set()
        release.wait(5)
        real_read()

    monkeypatch.setattr(server, "_read_archive_response_cache_file", slow_read)
    first = threading.Thread(target=server._load_archive_response_cache)
    first.start()
    assert reading.wait(5)
    seen = {}
    second = threading.Thread(target=lambda: seen.update(entry=server._archive_response_cache_get(_ALL_KEY)))
    second.start()
    second.join(0.2)
    assert second.is_alive(), "second caller returned before the persisted cache was loaded"
    release.set()
    first.join(5)
    second.join(5)
    assert [r.get("session_id") for r in seen["entry"]["conversations"]] == ["persisted"]


def test_headless_overlay_reuses_transcript_until_archive_catches_up(monkeypatch, tmp_path):
    from ccc_server import headless_transcripts

    state = tmp_path / "state"
    projects = tmp_path / "projects"
    cwd = tmp_path / "repo"
    sid = "new-headless"
    transcript = projects / server._encode_project_slug(cwd) / f"{sid}.jsonl"
    calls = []
    archived = set()

    def parse(*, only_jsonl_paths, **options):
        calls.append(only_jsonl_paths)
        return [{"session_id": sid, "engine": "claude", "archived": False, "trashed": False}]

    monkeypatch.setattr(server, "COMMAND_CENTER_STATE_DIR", state)
    monkeypatch.setattr(server, "PROJECTS_ROOT", projects)
    monkeypatch.setattr(server, "_ARCHIVE_HEADLESS_ROWS", {})
    monkeypatch.setattr(server, "find_all_conversations", parse)
    monkeypatch.setattr(server, "_load_conversation_lifecycle_sets", lambda: (archived, set()))
    headless_transcripts.record(state, sid, cwd)

    assert server._archive_overlay_headless_claude_sessions(set()) == []
    transcript.parent.mkdir(parents=True)
    transcript.write_text("{}\n")
    assert [row["session_id"] for row in server._archive_overlay_headless_claude_sessions(set())] == [sid]
    archived.add(sid)
    assert server._archive_overlay_headless_claude_sessions(set())[0]["archived"] is True
    assert server._archive_overlay_headless_claude_sessions({sid}) == []
    assert calls == [[transcript]]


def test_headless_overlay_gets_worker_title_without_waiting_for_ticket_refresh(monkeypatch, tmp_path):
    from ccc_server import headless_transcripts, wt_snapshot

    state = tmp_path / "state"
    # The scan also checks ~/.claude/projects exists; CI has no real one.
    projects = tmp_path / ".claude" / "projects"
    monkeypatch.setenv("HOME", str(tmp_path))
    cwd = tmp_path / "repo"
    cwd.mkdir()
    sid = "new-headless"
    transcript = projects / server._encode_project_slug(cwd) / f"{sid}.jsonl"
    transcript.parent.mkdir(parents=True)
    transcript.write_text(json.dumps({
        "type": "user", "cwd": str(cwd), "sessionId": sid,
        "message": {"role": "user", "content": "Inspect this example."},
    }) + "\n")
    headless_transcripts.record(state, sid, cwd)

    snapshot = tmp_path / "tickets.json"
    wt_snapshot._persist([{
        "ref": "TEST-1", "project": "TEST", "status": "in_progress",
        "claimed_session_id": sid, "title": "Example ticket",
        "history": [{"event": "claim", "by": {"session_id": sid}}],
    }], snapshot)
    monkeypatch.setattr(server, "COMMAND_CENTER_STATE_DIR", state)
    monkeypatch.setattr(server, "PROJECTS_ROOT", projects)
    monkeypatch.setattr(server, "_ARCHIVE_HEADLESS_ROWS", {})
    monkeypatch.setattr(server, "_WT_DISPLAY_SNAPSHOT_ONLY", False)
    monkeypatch.setattr(server, "_WT_ITEMS_SNAPSHOT_FILE", snapshot)
    monkeypatch.setattr(server, "_wt_detached_title_memo", {"key": None, "items": []})
    monkeypatch.setattr(server, "_wt_read_worker_session_ids", lambda: {sid})
    monkeypatch.setattr(server, "_wt_read_workers", lambda **kwargs: [])
    monkeypatch.setattr(server, "_wt_read_session_origins", lambda: {})
    monkeypatch.setattr(server, "_wt_list_items_display_cached",
                        lambda: pytest.fail("headless overlay entered the synchronous ticket refresh"))

    row, = server._archive_overlay_headless_claude_sessions(set())
    assert row["session_id"] == sid
    assert row["first_message"] == "Inspect this example."
    assert row["is_watchtower_worker"] is True
    assert row["display_name"] == server._wt_display_name("TEST", "TEST-1", "Example ticket")


def test_claude_registry_overlay_reads_registry_only_on_dir_change(monkeypatch, tmp_path):
    """CCC-153: the /list overlay for terminal-started Claude sessions runs on
    every poll; an unchanged ~/.claude/sessions dir must not re-read it."""
    reg = tmp_path / "sessions"
    reg.mkdir()
    loads = []
    monkeypatch.setattr(server, "SESSIONS_REGISTRY", reg)
    monkeypatch.setattr(server, "_ARCHIVE_CLAUDE_REG_CACHE",
                        {"sig": None, "rows": [], "changed_at": 0.0, "built_at": 0.0})
    monkeypatch.setattr(server, "_load_session_registry",
                        lambda: loads.append(1) or {"s1": {"pid": 1}})
    monkeypatch.setattr(server, "_load_conversation_lifecycle_sets", lambda: (set(), set()))
    monkeypatch.setattr(server, "_live_registry_conversation_row",
                        lambda sid, meta, **kw: {"session_id": sid})
    server._archive_claude_registry_rows()
    server._ARCHIVE_CLAUDE_REG_CACHE["changed_at"] -= 60
    for _ in range(200):
        server._archive_overlay_claude_registry_sessions([])
    assert len(loads) == 1


def test_devin_overlay_cold_miss_does_not_block_list(monkeypatch):
    """CCC-1244: with nothing cached (fresh process) the /list overlay must not
    run the multi-second sessions.db scan inline; it builds in the background."""
    import threading
    from ccc_server import devin
    started = threading.Event()
    release = threading.Event()

    def slow_build(**kwargs):
        started.set()
        release.wait(5)
        return [{"session_id": "devincli-x"}]

    monkeypatch.setattr(devin, "_devin_cli_cached_rows", lambda key, ttl_only=True: None)
    monkeypatch.setattr(devin, "_find_devin_cli_conversations_locked", slow_build)
    t0 = time.monotonic()
    rows = devin.find_devin_cli_conversations(include_old=True, stale_ok=True)
    assert rows == []
    assert time.monotonic() - t0 < 1.0
    assert started.wait(5), "cold miss should start a background rebuild"
    # A second poll while it runs does not start another build.
    assert devin.find_devin_cli_conversations(include_old=True, stale_ok=True) == []
    release.set()
    deadline = time.monotonic() + 5
    while devin._DEVIN_CLI_LIST_REBUILD_LOCK.locked() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not devin._DEVIN_CLI_LIST_REBUILD_LOCK.locked()


def test_devin_overlay_stale_rows_trigger_background_refresh(monkeypatch):
    """CCC-137: an expired cache served to a stale-ok poll must also start a
    background rebuild; otherwise Devin rows kept a stale ``modified`` forever
    and sorted below a fake time gap."""
    import threading
    from ccc_server import devin
    started = threading.Event()
    release = threading.Event()
    calls = []

    def slow_build(**kwargs):
        calls.append(kwargs)
        started.set()
        release.wait(5)
        return [{"session_id": "devincli-fresh"}]

    def cached(key, ttl_only=True):
        return None if ttl_only else [{"session_id": "devincli-stale"}]

    monkeypatch.setattr(devin, "_devin_cli_cached_rows", cached)
    monkeypatch.setattr(devin, "_find_devin_cli_conversations_locked", slow_build)
    t0 = time.monotonic()
    rows = devin.find_devin_cli_conversations(include_old=True, stale_ok=True)
    assert [r["session_id"] for r in rows] == ["devincli-stale"]
    assert time.monotonic() - t0 < 1.0
    assert started.wait(5), "stale serve should start a background rebuild"
    # A second poll while it runs serves stale rows without a second build.
    rows = devin.find_devin_cli_conversations(include_old=True, stale_ok=True)
    assert [r["session_id"] for r in rows] == ["devincli-stale"]
    release.set()
    deadline = time.monotonic() + 5
    while devin._DEVIN_CLI_LIST_REBUILD_LOCK.locked() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not devin._DEVIN_CLI_LIST_REBUILD_LOCK.locked()
    assert len(calls) == 1


def test_archive_build_cache_invalidates_on_change(big_projects, isolated_archive_cache, monkeypatch, tmp_path):
    """Touching a transcript must bust the signature and force exactly one rebuild
    (the build cache must never serve a stale payload after a real change)."""
    n, sids = big_projects
    cold_rows, _ = server._archive_compute_rows(_ALL_KEY, _ALL_OPTS)  # warm the cache

    # Sanity: an unchanged pass rehydrates without rebuilding (proves the bust
    # below is the signature reacting to the edit, not a cold cache).
    _, warm_from_cache = server._archive_compute_rows(_ALL_KEY, _ALL_OPTS)
    assert warm_from_cache is True

    # Mutate one transcript's mtime → corpus signature changes.
    p = tmp_path / ".claude" / "projects" / "-tmp-perf-repo" / f"{sids[0]}.jsonl"
    newer = time.time() - 29 * 86400  # still old enough to stay out of liveness windows
    os.utime(p, (newer, newer))

    # The corpus signature is memoized for _ARCHIVE_SIG_TTL (default 2s) so
    # concurrent per-key refreshes share one full-corpus walk. That means a real
    # edit is picked up on the NEXT signature computation once the tiny TTL
    # lapses — not necessarily within the same 2s window. Expire the memo here to
    # simulate that lapse deterministically; the invariant under test is
    # "a real change forces exactly ONE rebuild (never an infinite stale
    # rehydrate)", which holds regardless of the memo window.
    sig_cache = getattr(server, "_archive_sig_cache", None)
    if isinstance(sig_cache, dict):
        sig_cache["ts"] = 0.0
        sig_cache["sig"] = None

    builds = _count_calls(monkeypatch, "find_all_conversations")
    rows, from_cache = server._archive_compute_rows(_ALL_KEY, _ALL_OPTS)
    assert len(builds) == 1, (
        f"expected exactly one scan after a real change, got {len(builds)}"
    )
    # W84: a changed corpus must be RE-READ, never served stale — but the
    # re-read should be the incremental delta path (one scan scoped to the
    # touched transcript), not a full O(all-rows) rebuild. A full rebuild
    # (from_cache=False, unscoped scan) is the acceptable fallback when the
    # delta is unknowable (restart, engine-source change, bulk delta).
    only = builds[0][1].get("only_jsonl_paths")
    if from_cache:
        assert only is not None and str(p) in {str(x) for x in only}, (
            "incremental refresh did not re-parse the changed transcript"
        )
        assert len(only) == 1, (
            f"1-file change re-parsed {len(only)} files — delta is not scoped"
        )
    else:
        assert only is None, "full rebuild must scan the whole corpus"
    assert any(r.get("session_id") == sids[0] for r in rows)
    assert len(rows) == len(cold_rows)


def test_archive_all_serve_cache_coalesces_concurrent_polls(big_projects, isolated_archive_cache, monkeypatch):
    """Within the serve TTL, repeated polls must NOT rebuild OR rehydrate — even
    if the corpus changed — so a burst of dashboard+COO polls collapses to one
    computation. This is the per-request CPU-drain fix; staleness is ≤ the TTL.
    """
    monkeypatch.setattr(server, "_ARCHIVE_SERVE_TTL", 60.0)  # wide window for the test
    server._archive_all_rows_cached(_ALL_OPTS)  # populate the serve cache

    builds = _count_calls(monkeypatch, "find_all_conversations")
    rehydrates = _count_calls(monkeypatch, "_rehydrate_archive_cached_rows")
    for _ in range(5):
        _, from_cache = server._archive_all_rows_cached(_ALL_OPTS)
        assert from_cache is True
    assert builds == [], "serve-cache window must not rebuild"
    assert rehydrates == [], (
        "serve-cache window must not even rehydrate — concurrent polls within "
        "the TTL must share one snapshot (the per-request liveness-probe drain)"
    )


def test_archive_warm_force_refresh_never_computes_on_request_thread(
    isolated_archive_cache, monkeypatch,
):
    """A warm freshness request must stale-serve and refresh off-thread.

    Real archive rehydrates repeatedly exceeded the one-second prediction
    budget (up to 32s), monopolizing the GIL and delaying unrelated session
    opens. Structural "cheapness" must never put archive work back onto an
    HTTP request thread once a serve snapshot exists.
    """
    cached_rows = [{"session_id": "cached", "mtime": 1}]
    assert server._archive_serve_cache_store(
        _ALL_KEY, cached_rows, server._archive_serve_generation,
    )
    with server._archive_serve_lock:
        server._archive_serve_cache[_ALL_KEY]["ts"] = 0.0

    spawned = []

    class FakeThread:
        def __init__(self, *, target, args=(), daemon=None, **_kwargs):
            self.target = target
            self.args = args
            spawned.append(self)

        def start(self):
            pass

    compute_calls = []

    def compute(*args, **kwargs):
        compute_calls.append((args, kwargs))
        return [{"session_id": "fresh"}], True

    monkeypatch.setattr(server.threading, "Thread", FakeThread)
    monkeypatch.setattr(server, "_archive_compute_rows", compute)

    rows, from_cache, _ver = server._archive_serve_rows_versioned(
        _ALL_KEY,
        _ALL_OPTS,
        force_refresh=True,
    )

    assert rows == cached_rows
    assert from_cache is True
    assert compute_calls == [], "archive refresh ran synchronously on the request thread"
    assert len(spawned) == 1, "warm freshness request did not schedule one refresh"
    assert spawned[0].target is server._archive_serve_refresh


def test_archive_background_refresh_uses_detached_process(
    isolated_archive_cache, monkeypatch,
):
    """Archive parsing must not share the dashboard server's Python GIL."""
    detached_calls = []

    def detached(key, options, generation):
        detached_calls.append((key, options, generation))
        return [], True

    monkeypatch.setattr(
        server, "_archive_compute_rows_detached", detached, raising=False,
    )
    monkeypatch.setattr(
        server,
        "_archive_compute_rows",
        lambda *_args, **_kwargs: pytest.fail(
            "background archive refresh ran inside the dashboard process"
        ),
    )

    generation = server._archive_serve_generation
    server._archive_serve_refresh(_ALL_KEY, _ALL_OPTS, generation, time.time())

    assert detached_calls == [(_ALL_KEY, _ALL_OPTS, generation)]


@pytest.mark.parametrize("restamp_during_refresh", [False, True])
def test_archive_worker_receipt_survives_serve_restamp(
    isolated_archive_cache, monkeypatch, tmp_path, restamp_during_refresh,
):
    from ccc_server import codex

    monkeypatch.setattr(codex, "_codex_archive_holder_sample", lambda: None)
    monkeypatch.setattr(server, "_wt_list_items_for_requests", lambda: [])
    monkeypatch.setattr(server, "_archive_refresh_result_dir", lambda: tmp_path)
    monkeypatch.setattr(server, "_load_conversation_lifecycle_sets", lambda: ({"visible"}, set()))
    monkeypatch.setattr(server, "_load_session_lane_overrides", lambda: {})
    existing = {"session_id": "visible", "mtime": 1, "archived": False}
    worker_row = {"session_id": "dormant", "engine": "claude", "mtime": time.time() - 86400}
    generation = server._archive_serve_generation
    assert server._archive_serve_cache_store(_ALL_KEY, [existing], generation)
    inputs = []

    def run_worker(command, **kwargs):
        output = Path(command[-1])
        basis = json.loads(output.with_suffix(".json.basis").read_text())
        inputs.append(basis)
        receipt = server._ArchiveHotReuse(basis["hot_reuse"], set(basis["rows"]))
        receipt.stamp = len(inputs)
        if len(inputs) == 1:
            receipt.eligible["dormant"] = worker_row["mtime"]
            row = worker_row
            if restamp_during_refresh:
                server._restamp_archive_serve_cache_local()
        else:
            token, = basis["rows"]
            prior_proof = basis["hot_reuse"]["rows"]["dormant"]
            assert prior_proof[-1] == token
            assert basis["hot_reuse"]["stamp"] == 1
            row = server._ArchiveReusedRow("dormant", prior_proof)
        server._write_archive_refresh_result(
            output, {"ok": True, "key": _ALL_KEY, "rows": [row]},
            basis=set(basis["rows"]), reuse=receipt,
        )
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(server.subprocess, "run", run_worker)
    server._archive_compute_rows_detached(_ALL_KEY, _ALL_OPTS, generation)
    if restamp_during_refresh:
        # The first exchange was valid, but its older snapshot must not serve.
        assert server._archive_serve_cache[_ALL_KEY]["rows"][0]["session_id"] == "visible"
        assert server._archive_serve_cache[_ALL_KEY]["rows"][0]["archived"] is True
    else:
        assert server._archive_serve_cache[_ALL_KEY]["rows"] == [worker_row]
        server._restamp_archive_serve_cache_local()
    rows, _ = server._archive_compute_rows_detached(
        _ALL_KEY, _ALL_OPTS, server._archive_serve_generation,
    )
    assert rows == [worker_row]
    assert inputs[0]["rows"] == []


def test_cold_persisted_snapshot_does_not_eagerly_rebuild(isolated_archive_cache, monkeypatch):
    """Opening CCC trusts its persisted rows; explicit freshness can rebuild."""
    entry = {
        "cached_at": time.time(),
        "conversations": [{"session_id": "persisted", "mtime": 1}],
        "signature": "old-sig",
    }
    spawned = []

    class FakeThread:
        def __init__(self, *, target, args=(), daemon=None, **_kwargs):
            self.target = target
            self.args = args
            spawned.append(self)

        def start(self):
            pass

    monkeypatch.setattr(server, "_archive_response_cache_get", lambda _key: entry)
    monkeypatch.setattr(server, "_rehydrate_archive_cached_rows", lambda rows: [dict(r) for r in rows])
    monkeypatch.setattr(server.threading, "Thread", FakeThread)

    rows, from_cache, _ver = server._archive_serve_rows_versioned(
        _ALL_KEY,
        _ALL_OPTS,
        force_refresh=False,
    )
    assert rows[0]["session_id"] == "persisted"
    assert from_cache is True
    assert spawned == [], "cold startup rebuilt despite having a persisted snapshot"

    server._archive_serve_cache.clear()
    server._archive_serve_refreshing.clear()
    server._archive_refresh_last_start.clear()  # CCC-142 min-gap state
    server._archive_serve_rows_versioned(
        _ALL_KEY,
        _ALL_OPTS,
        force_refresh=True,
    )
    assert len(spawned) == 1, "explicit freshness did not schedule a refresh"


def test_cold_persisted_snapshot_does_not_rehydrate_on_request(
    isolated_archive_cache, monkeypatch,
):
    """First paint after a restart must not process every archived row."""
    entry = {
        "cached_at": time.time(),
        "conversations": [{"session_id": "persisted", "state": "ended"}],
        "signature": "persisted-sig",
    }
    monkeypatch.setattr(server, "_archive_response_cache_get", lambda _key: entry)
    monkeypatch.setattr(
        server,
        "_rehydrate_archive_cached_rows",
        lambda _rows: pytest.fail("cold request synchronously rehydrated the archive"),
    )
    # The cold-serve path re-stamps archived/trashed from lifecycle sidecars
    # (the trash-resurrect fix). Pin empty sets so the overlay is deterministic.
    monkeypatch.setattr(server, "_load_conversation_lifecycle_sets", lambda: (set(), set()))

    rows, from_cache, _ver = server._archive_serve_rows_versioned(
        _ALL_KEY,
        _ALL_OPTS,
        force_refresh=False,
    )

    assert rows == [
        {"session_id": "persisted", "state": "ended", "archived": False, "trashed": False, "all_lane_override": ""}
    ]
    assert from_cache is True


def test_cold_archive_variant_borrows_base_snapshot_and_refreshes_detached(
    isolated_archive_cache, monkeypatch,
):
    """A missing enriched cache key must not full-build on an HTTP thread."""
    variant_options = dict(_ALL_OPTS, include_prs=True)
    variant_key = server._archive_response_cache_key(**variant_options)
    base_entry = {
        "cached_at": time.time(),
        "conversations": [{"session_id": "base-snapshot"}],
        "signature": "base-sig",
    }
    spawned = []

    class FakeThread:
        def __init__(self, *, target, args=(), daemon=None, **_kwargs):
            self.target = target
            self.args = args
            spawned.append(self)

        def start(self):
            pass

    monkeypatch.setattr(
        server,
        "_archive_response_cache_get",
        lambda key: base_entry if key == _ALL_KEY else None,
    )
    monkeypatch.setattr(server.threading, "Thread", FakeThread)
    monkeypatch.setattr(
        server,
        "_archive_compute_rows",
        lambda *_args, **_kwargs: pytest.fail(
            "missing archive variant full-built on the request thread"
        ),
    )
    # The cold-serve path re-stamps archived/trashed from lifecycle sidecars
    # (the trash-resurrect fix). Pin empty sets so the overlay is deterministic.
    monkeypatch.setattr(server, "_load_conversation_lifecycle_sets", lambda: (set(), set()))

    rows, from_cache, _ver = server._archive_serve_rows_versioned(
        variant_key,
        variant_options,
    )

    assert rows == [
        {"session_id": "base-snapshot", "archived": False, "trashed": False, "all_lane_override": ""}
    ]
    assert from_cache is True
    assert len(spawned) == 1
    assert spawned[0].target is server._archive_serve_refresh
    assert spawned[0].args[:2] == (variant_key, variant_options)


def test_archive_signature_delta_engine_churn_is_engine_scoped_refresh():
    """Dir-granular engine churn must NOT force a full O(all-rows) rebuild.

    Hermes state.db mtime flips per internal event (the measured 60-95s-per-poll
    burn while hermes ran). Codex has the same shape: a newly spawned thread
    only ever appears as a rollout day-dir mtime bump, and routing that to the
    full-rebuild path meant a new session could not show up until a background
    rebuild finished and a later poll picked it up (measured 49.6s from spawn to
    the row existing in a built list). Both convert to an engine-scoped refresh.

    An engine WITHOUT an isolated rebuild path must still force the full
    rebuild — that is the part of this gate that must not erode.
    """
    hermes_key = server._ARCHIVE_HERMES_EXTRA_KEY
    codex_key = str(Path.home() / ".codex" / "sessions")
    other_key = str(Path.home() / ".cursor" / "projects")
    files = {"/p/a.jsonl": (1, 100)}
    old_extras = {hermes_key: 100, codex_key: 200, other_key: 300}
    with server._archive_sig_lock:
        server._ARCHIVE_STATMAP_BY_SIG["sig_old"] = (dict(files), dict(old_extras))
        server._ARCHIVE_STATMAP_BY_SIG["sig_hermes"] = (
            dict(files), {hermes_key: 300, codex_key: 200, other_key: 300})
        server._ARCHIVE_STATMAP_BY_SIG["sig_codex"] = (
            dict(files), {hermes_key: 100, codex_key: 999, other_key: 300})
        server._ARCHIVE_STATMAP_BY_SIG["sig_other"] = (
            dict(files), {hermes_key: 100, codex_key: 200, other_key: 999})
        server._ARCHIVE_STATMAP_BY_SIG["sig_both"] = (
            {"/p/a.jsonl": (2, 100), "/p/b.jsonl": (1, 10)},
            {hermes_key: 300, codex_key: 200, other_key: 300})
    try:
        changed, removed, engines = server._archive_signature_delta("sig_old", "sig_hermes")
        assert changed == [] and removed == []
        assert engines == {"hermes"}
        # A new Codex thread is a day-dir bump, and rebuilds codex rows only.
        changed, removed, engines = server._archive_signature_delta("sig_old", "sig_codex")
        assert changed == [] and removed == []
        assert engines == {"codex"}
        # An engine source with no isolated path still forces the full rebuild.
        assert server._archive_signature_delta("sig_old", "sig_other") is None
        # Claude transcript churn + hermes churn ride the same delta.
        changed, removed, engines = server._archive_signature_delta("sig_old", "sig_both")
        assert changed == ["/p/a.jsonl", "/p/b.jsonl"] and removed == []
        assert engines == {"hermes"}
    finally:
        with server._archive_sig_lock:
            for k in ("sig_old", "sig_hermes", "sig_codex", "sig_other", "sig_both"):
                server._ARCHIVE_STATMAP_BY_SIG.pop(k, None)


def test_archive_serve_snapshot_body_cache_replays_per_version(big_projects, isolated_archive_cache, monkeypatch):
    """The /api/conversations/all snapshot sender must serialize+etag+gzip ONCE
    per serve-snapshot version, not per poll (the ~8.5MB json.dumps churn on
    every parallel dashboard/COO poll)."""
    monkeypatch.setattr(server, "_ARCHIVE_SERVE_TTL", 60.0)
    _, _, ver = server._archive_serve_rows_versioned(_ALL_KEY, _ALL_OPTS)
    assert ver > 0, "cold build stores the snapshot with a version"
    # Same version across repeat polls within the TTL.
    _, _, ver2 = server._archive_serve_rows_versioned(_ALL_KEY, _ALL_OPTS)
    assert ver2 == ver
    # Simulate the sender's prebuilt body, then store a NEW snapshot: the new
    # entry must NOT inherit the old body (a body is only ever served against
    # the exact rows it was serialized from).
    with server._archive_serve_lock:
        server._archive_serve_cache[_ALL_KEY]["body_raw"] = b"{}"
    new_rows = [{"session_id": "s"}]
    gen = server._archive_serve_generation
    assert server._archive_serve_cache_store(_ALL_KEY, new_rows, gen) is True
    with server._archive_serve_lock:
        sc = server._archive_serve_cache[_ALL_KEY]
        assert "body_raw" not in sc
        assert sc["ver"] != ver
    # ver_for_rows is identity-based, never equality-based.
    assert server._archive_serve_ver_for_rows(_ALL_KEY, new_rows) == sc["ver"]
    assert server._archive_serve_ver_for_rows(_ALL_KEY, [{"session_id": "s"}]) == 0


def test_archive_snapshot_sender_replays_body_and_304s(isolated_archive_cache):
    """End-to-end on a fake handler: first serve serializes once and caches the
    body on the snapshot; an If-None-Match poll gets a 304 with no body; the
    same payload is replayed verbatim for repeat polls of that version."""
    import io

    key = "sender-test"
    rows = [{"session_id": "abc"}]
    assert server._archive_serve_cache_store(key, rows, server._archive_serve_generation)
    with server._archive_serve_lock:
        ver = server._archive_serve_cache[key]["ver"]

    class FakeHandler:
        _GZIP_MIN_BYTES = 1024

        def __init__(self, headers):
            self.headers = headers
            self.status = None
            self.out_headers = {}
            self.wfile = io.BytesIO()

        def send_response(self, status):
            self.status = status

        def send_header(self, k, v):
            self.out_headers[k] = v

        def end_headers(self):
            pass

    send = server.CommandCenterHandler._send_archive_snapshot_json
    data = {"conversations": rows, "count": 1, "cached": True}

    h1 = FakeHandler({"Accept-Encoding": "identity"})
    send(h1, key, data, ver)
    assert h1.status == 200
    assert h1.wfile.getvalue() == json.dumps(data).encode()
    etag = h1.out_headers["ETag"]
    with server._archive_serve_lock:
        assert server._archive_serve_cache[key].get("body_raw") is not None

    h2 = FakeHandler({"If-None-Match": etag})
    send(h2, key, data, ver)
    assert h2.status == 304
    assert h2.wfile.getvalue() == b""

    # Tamper with the data but keep the version: replay serves the CACHED body
    # (version == rows identity, guaranteed by the store/ver contract).
    h3 = FakeHandler({"Accept-Encoding": "identity"})
    send(h3, key, {"conversations": [{"session_id": "DIFFERENT"}], "count": 1}, ver)
    assert h3.wfile.getvalue() == json.dumps(data).encode()


def test_ux_fixes_health_payload_coalesces_concurrent_polls(monkeypatch):
    """Queue health is a dashboard poll target; concurrent clients must share
    one expensive queue/log scan instead of each request rebuilding it."""
    assert hasattr(server, "build_ux_fixes_health_payload")

    server._ux_fixes_health_snapshot["ts"] = 0.0
    server._ux_fixes_health_snapshot["data"] = None
    monkeypatch.setattr(server, "_UX_FIXES_HEALTH_TTL", 60.0)

    calls = []
    lock = threading.Lock()

    def slow_health(*args, **kwargs):
        with lock:
            calls.append(time.time())
        time.sleep(0.05)
        return [{"project": "CCC", "depth": 1, "stuck": False}]

    monkeypatch.setattr(server, "compute_ux_fixes_health", slow_health)
    monkeypatch.setattr(server, "_wt_read_workers", lambda: [])
    monkeypatch.setattr(server, "compute_queues_health", lambda *args, **kwargs: [{"queue": "CCC"}])
    monkeypatch.setattr(server, "_wt_read_worker_session_ids", lambda: [])
    monkeypatch.setattr(server, "_wt_past_workers", lambda hours=24: [])
    monkeypatch.setattr(server._q, "list_items", lambda *args, **kwargs: [])

    barrier = threading.Barrier(4)

    def call_payload():
        barrier.wait()
        return server.build_ux_fixes_health_payload()

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: call_payload(), range(4)))

    assert len(calls) == 1, "concurrent /api/ux-fixes/health polls rebuilt independently"
    assert all(r["count"] == 1 for r in results)
    assert all(r["queues"] == [{"queue": "CCC"}] for r in results)


def _stub_repo_ship_status_deps(monkeypatch, *, ttl=60.0):
    """Isolate repo_ship_status from disk/git so the only measurable work left
    is the `git status --porcelain` subprocess (the CCC-614 fan-out cost)."""
    server._repo_ship_status_cache.clear()
    server._repo_ship_status_build_locks.clear()
    monkeypatch.setattr(server, "_REPO_SHIP_STATUS_TTL", ttl)
    monkeypatch.setattr(server, "resolve_repo_path", lambda p: p)
    monkeypatch.setattr(server, "_load_repo_ship_state", lambda: {})
    monkeypatch.setattr(server, "_load_ship_job", lambda repo_path: None)
    monkeypatch.setattr(server, "_resolve_vercel_project", lambda repo_path=None: "")


def test_repo_ship_status_coalesces_concurrent_polls(monkeypatch):
    """The conv-list folder burst fires one /api/repo/ship/status per repo
    header at once; concurrent requests for the same repo must share ONE
    `git status` subprocess, not each spawn their own (CCC-614)."""
    _stub_repo_ship_status_deps(monkeypatch)

    calls = []
    lock = threading.Lock()

    def slow_git(args, cwd, timeout=10):
        with lock:
            calls.append((args, cwd))
        time.sleep(0.05)
        return 0, "", ""

    monkeypatch.setattr(server, "_git", slow_git)

    barrier = threading.Barrier(8)

    def call_status():
        barrier.wait(timeout=2)
        return server.repo_ship_status("/repo/a")

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: call_status(), range(8)))

    assert len(calls) == 1, "concurrent ship/status polls each ran git status"
    assert all(r == results[0] for r in results)
    assert results[0]["dirty"] is False


def test_repo_ship_status_ttl_covers_render_burst(monkeypatch):
    """Every conversation-list re-render re-hydrates every folder header; within
    the TTL those repeat polls must reuse the snapshot instead of re-running
    `git status` per render."""
    _stub_repo_ship_status_deps(monkeypatch)

    calls = _count_calls(monkeypatch, "_git", (0, "x", ""))
    for _ in range(10):
        server.repo_ship_status("/repo/a")
    assert len(calls) == 1, "render burst within TTL re-ran git status"

    # A second repo builds its own snapshot once (per-repo keying).
    server.repo_ship_status("/repo/b")
    assert len(calls) == 2

    # Past the TTL the live dirty check refreshes.
    monkeypatch.setattr(server, "_REPO_SHIP_STATUS_TTL", 0.0)
    server.repo_ship_status("/repo/a")
    assert len(calls) == 3


def test_repo_ship_status_live_job_overrides_cached_disk_job(monkeypatch):
    """The in-memory job (live phase ticks for the 3s ship poll) must never be
    flattened by the TTL cache — only the disk fallback is cached."""
    _stub_repo_ship_status_deps(monkeypatch)
    monkeypatch.setattr(server, "_load_ship_job", lambda repo_path: {"running": False, "phase": "pushed"})
    monkeypatch.setattr(server, "_git", lambda *a, **k: (0, "", ""))

    live_job = {"running": True, "phase": "pushing"}
    with server._ship_jobs_lock:
        server._ship_jobs["/repo/a"] = dict(live_job)
    try:
        first = server.repo_ship_status("/repo/a")
        second = server.repo_ship_status("/repo/a")  # served from the TTL cache
    finally:
        with server._ship_jobs_lock:
            server._ship_jobs.pop("/repo/a", None)

    assert first["job"] == live_job
    assert second["job"] == live_job, "cached poll must still see the live in-memory job"

    # With no in-memory job the cached disk copy is the fallback.
    third = server.repo_ship_status("/repo/a")
    assert third["job"] == {"running": False, "phase": "pushed"}


def test_live_activity_cache_covers_dashboard_poll_interval(monkeypatch):
    """The live sidebar polls every 5s; that steady-state poll must not force
    a real live-activity rebuild every time when a recent snapshot exists."""
    server._live_activity_snapshot["ts"] = 0.0
    server._live_activity_snapshot["data"] = None

    now = [1000.0]
    calls = []

    def fake_time():
        return now[0]

    def build_uncached(detail=None):
        calls.append(now[0])
        return {"sid-1": {"state": "working"}}

    monkeypatch.setattr(server.time, "time", fake_time)
    monkeypatch.setattr(server, "_record_live_build_ms", lambda ms: None)
    monkeypatch.setattr(server, "_build_live_sessions_activity_uncached", build_uncached)

    first = server.build_live_sessions_activity()
    now[0] += 5.0
    second = server.build_live_sessions_activity()

    assert first == second == {"sid-1": {"state": "working"}}
    assert calls == [1000.0], "5s dashboard polls should reuse the live snapshot"


def test_live_status_reads_share_one_background_build(monkeypatch):
    """CCC-319: however many polls arrive during a stalled build, they share
    one all-sessions build and none of them waits it out."""
    release = threading.Event()
    calls = []

    def build_uncached(detail=None):
        calls.append(1)
        release.wait(5)
        return {"sid-1": {"state": "working"}}

    monkeypatch.setattr(server, "_live_activity_snapshot", {
        "ts": time.time() - 60.0, "data": {"sid-0": {"state": "idle"}}})
    monkeypatch.setattr(server, "_live_activity_refresh", {"done": None})
    monkeypatch.setattr(server, "_LIVE_ACTIVITY_VIEW_WAIT_S", 0.01)
    monkeypatch.setattr(server, "_record_live_build_ms", lambda ms: None)
    monkeypatch.setattr(server, "record_event", lambda *a, **k: None)
    monkeypatch.setattr(server, "_build_live_sessions_activity_uncached", build_uncached)

    try:
        for _ in range(20):
            data, status = server.live_sessions_activity_for_view()
            assert "sid-0" in data and status["refreshing"] is True
    finally:
        release.set()
    assert server._live_activity_refresh["done"].wait(5)
    assert len(calls) == 1


def test_throughput_startup_prewarm_defaults_off(monkeypatch):
    """Throughput prewarm parses a large history cache; it must not run during
    normal daemon startup unless the user explicitly opts in."""
    monkeypatch.delenv("CCC_PREWARM_THROUGHPUT_ON_STARTUP", raising=False)
    assert server._should_prewarm_throughput_on_startup() is False

    monkeypatch.setenv("CCC_PREWARM_THROUGHPUT_ON_STARTUP", "1")
    assert server._should_prewarm_throughput_on_startup() is True


def test_throughput_aggregate_cache_covers_footer_poll_interval(monkeypatch):
    """The dashboard throughput pill polls /api/throughput/history every 90s;
    the aggregate cache must span that cadence or idle dashboards rebuild 56d
    history on every refresh."""
    server._THROUGHPUT_AGG_CACHE.clear()
    now = [1000.0]
    calls = []

    monkeypatch.setattr(server.time, "time", lambda: now[0])

    def fake_archive_conversations(*args, **kwargs):
        calls.append(now[0])
        return []

    monkeypatch.setattr(server, "find_all_conversations", fake_archive_conversations)

    first, first_status = server._throughput_payload("all_56_days")
    now[0] += 90.0
    second, second_status = server._throughput_payload("all_56_days")

    assert first_status == second_status == 200
    assert first == second
    assert calls == [1000.0], "90s footer poll should reuse aggregate throughput history"


def test_throughput_history_cache_only_does_not_compute(monkeypatch):
    """The main dashboard footer may ask for today's throughput badge, but it
    must not compute the expensive 56-day history when no cache exists."""
    server._THROUGHPUT_AGG_CACHE.clear()

    def fail_compute(*args, **kwargs):
        raise AssertionError("cache-only history must not compute throughput")

    monkeypatch.setattr(server, "_throughput_payload", fail_compute)

    payload, status = server._throughput_history_payload(cache_only=True)

    assert status == 200
    assert payload == {"ok": True, "daily": [], "cached": False}


def test_throughput_history_cache_only_reads_engine_scoped_cache(monkeypatch):
    server._THROUGHPUT_AGG_CACHE.clear()
    key = server._throughput_aggregate_cache_key("all_56_days", "claude")
    server._THROUGHPUT_AGG_CACHE[key] = {
        "ts": time.time(),
        "status": 200,
        "payload": {"summary": {"daily": [{"date": "2026-07-12"}]}},
    }

    def fail_compute(*_args, **_kwargs):
        raise AssertionError("cache-only history must not compute")

    monkeypatch.setattr(server, "_throughput_payload", fail_compute)
    payload, status = server._throughput_history_payload(cache_only=True)

    assert status == 200
    assert payload == {
        "ok": True,
        "daily": [{"date": "2026-07-12"}],
        "cached": True,
    }


def test_throughput_initial_payload_never_computes(monkeypatch, tmp_path):
    """The throughput page's first paint must use only cheap snapshot data."""
    server._THROUGHPUT_AGG_CACHE.clear()
    monkeypatch.setattr(server, "_THROUGHPUT_DISK_CACHE_DIR", tmp_path)

    def fail_find(*args, **kwargs):
        raise AssertionError("initial throughput payload must not discover conversations")

    monkeypatch.setattr(server, "find_all_conversations", fail_find)

    payload, status = server._throughput_initial_payload("all_7_days")

    assert status == 200
    assert payload["ok"] is True
    assert payload["session_id"] == "all_7_days"
    assert payload["scope"]["aggregate"] is True
    assert payload["summary"]["total_turns"] == 0
    assert payload["summary"]["hourly"] == []
    assert payload["turns"] == []
    assert payload["snapshot"]["state"] == "empty"
    assert payload["snapshot"]["cached"] is False


def test_throughput_full_aggregate_persists_initial_snapshot(monkeypatch, tmp_path):
    """A completed aggregate refresh should seed the next cold initial paint."""
    server._THROUGHPUT_AGG_CACHE.clear()
    monkeypatch.setattr(server, "_THROUGHPUT_DISK_CACHE_DIR", tmp_path)
    # Seven-day refreshes use bounded discovery rather than the archive
    # scanner. Keep this persistence test independent of the host transcripts.
    monkeypatch.setattr(server, "_throughput_recent_conversations", lambda *a, **k: [])
    monkeypatch.setattr(server, "_weekly_usage_block", lambda: {})
    monkeypatch.setattr(server, "usage_reset_events_payload", lambda **_: {"events": []})

    full_payload, full_status = server._throughput_payload("all_7_days")
    server._THROUGHPUT_AGG_CACHE.clear()
    initial_payload, initial_status = server._throughput_initial_payload("all_7_days")

    assert full_status == initial_status == 200
    assert initial_payload["ok"] is True
    assert initial_payload["session_id"] == "all_7_days"
    assert initial_payload["snapshot"]["state"] == "cached"
    assert initial_payload["snapshot"]["cached"] is True
    assert initial_payload["summary"] == full_payload["summary"]


def test_throughput_bootstrap_round_trips_complete_context(monkeypatch, tmp_path):
    """The fast snapshot must contain every input needed by the final graph."""
    monkeypatch.setattr(server, "_THROUGHPUT_DISK_CACHE_DIR", tmp_path)
    monkeypatch.setattr(
        server,
        "_weekly_usage_block",
        lambda: {"available": True, "pct_per_token": 0.01},
    )
    monkeypatch.setattr(
        server,
        "usage_reset_events_payload",
        lambda **_kwargs: {"events": [{"id": "reset-1"}]},
    )
    payload = {
        "ok": True,
        "session_id": "all_7_days",
        "scope": {"aggregate": True, "engine": "claude"},
        "summary": {},
        "turns": [],
    }

    model = server._throughput_build_bootstrap(
        "all_7_days",
        "claude",
        payload,
        generated_at=123.0,
        refresh={"sessions_read": 9},
    )
    assert server._throughput_write_bootstrap("all_7_days", "claude", model)

    loaded = server._throughput_read_bootstrap("all_7_days", "claude")

    assert loaded["schema"] == server._THROUGHPUT_BOOTSTRAP_SCHEMA
    assert loaded["throughput"] == payload
    assert loaded["weekly"]["pct_per_token"] == 0.01
    assert loaded["reset_events"] == [{"id": "reset-1"}]
    assert loaded["generated_at"] == 123.0
    assert loaded["refresh"]["sessions_read"] == 9


def test_throughput_bootstrap_preserves_zero_generation_time(monkeypatch):
    monkeypatch.setattr(server, "_weekly_usage_block", lambda: {})
    monkeypatch.setattr(server, "usage_reset_events_payload", lambda **_: {"events": []})
    payload = {
        "ok": True,
        "session_id": "all_7_days",
        "scope": {"aggregate": True, "engine": "claude"},
        "summary": {},
        "turns": [],
    }

    model = server._throughput_build_bootstrap(
        "all_7_days", "claude", payload, generated_at=0
    )

    assert model["generated_at"] == 0


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema", 999),
        ("session_id", "all_today"),
        ("engine", "codex"),
        ("weekly", None),
        ("reset_events", {}),
    ],
)
def test_throughput_bootstrap_rejects_incompatible_models(
    monkeypatch, tmp_path, field, value
):
    monkeypatch.setattr(server, "_THROUGHPUT_DISK_CACHE_DIR", tmp_path)
    model = {
        "schema": 1,
        "session_id": "all_7_days",
        "engine": "claude",
        "generated_at": 123.0,
        "throughput": {
            "ok": True,
            "session_id": "all_7_days",
            "scope": {"aggregate": True, "engine": "claude"},
            "summary": {},
            "turns": [],
        },
        "weekly": {"available": True},
        "reset_events": [],
        "refresh": {},
    }
    model[field] = value
    path = tmp_path / "bootstrap-all_7_days.json"
    path.write_text(json.dumps(model), encoding="utf-8")

    assert server._throughput_read_bootstrap("all_7_days", "claude") is None


def test_throughput_initial_payload_includes_only_cached_complete_bootstrap(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(server, "_THROUGHPUT_DISK_CACHE_DIR", tmp_path)

    def fail_compute(*_args, **_kwargs):
        raise AssertionError("cache-only bootstrap must not compute context")

    monkeypatch.setattr(server, "_weekly_usage_block", fail_compute)
    monkeypatch.setattr(server, "usage_reset_events_payload", fail_compute)
    monkeypatch.setattr(server, "find_all_conversations", fail_compute)

    payload, status = server._throughput_initial_payload("all_7_days")

    assert status == 200
    assert payload["ok"] is True
    assert payload["bootstrap"] is None


def test_throughput_refresh_is_single_flight(monkeypatch):
    entered = threading.Event()
    release = threading.Event()
    calls = []

    def fake_payload(*_args, progress=None, **_kwargs):
        calls.append(1)
        entered.set()
        release.wait(2)
        return {
            "ok": True,
            "session_id": "all_7_days",
            "scope": {"aggregate": True, "engine": "claude"},
            "summary": {},
            "turns": [],
        }, 200

    monkeypatch.setattr(server, "_throughput_payload", fake_payload)
    monkeypatch.setattr(server, "_throughput_build_bootstrap", lambda *a, **k: {})
    monkeypatch.setattr(server, "_throughput_write_bootstrap", lambda *a, **k: True)
    # The worker's real weekly block reads this host's usage for ~60s (CCC-274).
    monkeypatch.setattr(server, "_weekly_usage_block", lambda *a, **k: {})
    with server._THROUGHPUT_REFRESH_LOCK:
        server._THROUGHPUT_REFRESH_JOBS.clear()

    first = server._throughput_refresh_start("all_7_days", "claude")
    assert entered.wait(1)
    second = server._throughput_refresh_start("all_7_days", "claude")

    assert first["job_id"] == second["job_id"]
    assert len(calls) == 1
    release.set()
    # Let the job finish while the fakes are still patched, or it runs the
    # real helpers after monkeypatch unwinds, into later tests (CCC-274).
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        with server._THROUGHPUT_REFRESH_LOCK:
            busy = any(job.get("state") == "refreshing"
                       for job in server._THROUGHPUT_REFRESH_JOBS.values())
        if not busy:
            break
        time.sleep(0.01)


def test_throughput_refresh_reports_live_session_progress(monkeypatch):
    finished = threading.Event()

    def fake_payload(*_args, progress=None, **_kwargs):
        progress("sessions_discovered", 12)
        progress("cache_hit")
        progress("parsed")
        progress("session_read")
        finished.set()
        return {
            "ok": True,
            "session_id": "all_7_days",
            "scope": {"aggregate": True, "engine": "claude"},
            "summary": {},
            "turns": [],
        }, 200

    monkeypatch.setattr(server, "_throughput_payload", fake_payload)
    monkeypatch.setattr(server, "_throughput_build_bootstrap", lambda *a, **k: {})
    monkeypatch.setattr(server, "_throughput_write_bootstrap", lambda *a, **k: True)
    # Unpatched, the real weekly scan can outlast the wait below on a cold
    # cache (same flake as the metadata test further down).
    monkeypatch.setattr(server, "_weekly_usage_block", lambda *a, **k: {})
    with server._THROUGHPUT_REFRESH_LOCK:
        server._THROUGHPUT_REFRESH_JOBS.clear()

    started = server._throughput_refresh_start("all_7_days", "claude")
    assert finished.wait(5)
    # Up to 5s: the job's completion bookkeeping lags on a loaded host.
    for _ in range(500):
        status = server._throughput_refresh_status("all_7_days", "claude")
        if status["state"] == "complete":
            break
        time.sleep(0.01)

    assert status["job_id"] == started["job_id"]
    assert status["sessions_discovered"] == 12
    assert status["sessions_read"] == 1
    assert status["cache_hits"] == 1
    assert status["parsed"] == 1
    assert status["last_refreshed_at"] is not None
    assert status["expected_ms"] > 0
    assert status["elapsed_ms"] >= 0


def test_throughput_refresh_failure_preserves_previous_completion(monkeypatch):
    def fail_payload(*_args, **_kwargs):
        return {"error": "boom"}, 500

    monkeypatch.setattr(server, "_throughput_payload", fail_payload)
    with server._THROUGHPUT_REFRESH_LOCK:
        server._THROUGHPUT_REFRESH_JOBS.clear()
        server._THROUGHPUT_REFRESH_LAST_SUCCESS["all_7_days:claude"] = {
            "completed_at": 456.0,
            "duration_ms": 1200,
        }

    server._throughput_refresh_start("all_7_days", "claude")
    for _ in range(100):
        status = server._throughput_refresh_status("all_7_days", "claude")
        if status["state"] == "failed":
            break
        time.sleep(0.01)

    assert status["state"] == "failed"
    assert status["error"] == "boom"
    assert status["last_refreshed_at"] == 456.0
    assert status["expected_ms"] == 1200


def test_throughput_refresh_uses_persisted_duration_after_restart(monkeypatch):
    entered = threading.Event()
    release = threading.Event()

    def fake_payload(*_args, **_kwargs):
        entered.set()
        release.wait(2)
        return {"error": "stopped"}, 500

    monkeypatch.setattr(server, "_throughput_payload", fake_payload)
    monkeypatch.setattr(
        server,
        "_throughput_read_bootstrap",
        lambda *_args, **_kwargs: {
            "generated_at": 789.0,
            "refresh": {"elapsed_ms": 4200},
        },
    )
    with server._THROUGHPUT_REFRESH_LOCK:
        server._THROUGHPUT_REFRESH_JOBS.clear()
        server._THROUGHPUT_REFRESH_LAST_SUCCESS.clear()

    status = server._throughput_refresh_start("all_7_days", "claude")
    assert entered.wait(1)

    assert status["expected_ms"] == 4200
    assert status["last_refreshed_at"] == 789.0
    release.set()


def test_throughput_refresh_persists_completed_metadata(monkeypatch):
    captured = {}

    def fake_payload(*_args, **_kwargs):
        return {
            "ok": True,
            "session_id": "all_7_days",
            "scope": {"aggregate": True, "engine": "claude"},
            "summary": {},
            "turns": [],
        }, 200

    def fake_build(*_args, **kwargs):
        captured["refresh"] = kwargs["refresh"]
        return {"valid": True}

    monkeypatch.setattr(server, "_throughput_payload", fake_payload)
    monkeypatch.setattr(server, "_throughput_build_bootstrap", fake_build)
    monkeypatch.setattr(server, "_throughput_write_bootstrap", lambda *_: True)
    # The refresh thread also calls _weekly_usage_block() for real. That is
    # several seconds of filesystem work on a cold cache — longer than the
    # wait below — and it has nothing to do with the metadata this test
    # asserts. Left unpatched, the test passes or fails on whether some other
    # process happened to warm the cache first.
    monkeypatch.setattr(server, "_weekly_usage_block", lambda *a, **k: {})
    with server._THROUGHPUT_REFRESH_LOCK:
        server._THROUGHPUT_REFRESH_JOBS.clear()
        server._THROUGHPUT_REFRESH_LAST_SUCCESS.clear()

    server._throughput_refresh_start("all_7_days", "claude")
    for _ in range(100):
        status = server._throughput_refresh_status("all_7_days", "claude")
        if status["state"] == "complete":
            break
        time.sleep(0.01)

    persisted = captured["refresh"]
    assert persisted["state"] == "complete"
    assert persisted["completed_at"] == persisted["last_refreshed_at"]
    assert persisted["elapsed_ms"] == persisted["expected_ms"]
    assert persisted["elapsed_ms"] > 0


@pytest.mark.parametrize("session_id", ["", "single-session", "all_today"])
def test_throughput_refresh_rejects_unsupported_scopes(session_id):
    assert server._throughput_refresh_scope_supported(session_id) is False


def test_throughput_refresh_accepts_default_aggregate_scope():
    assert server._throughput_refresh_scope_supported("all_7_days") is True


def test_throughput_refresh_projects_remaining_time_from_live_progress():
    job = {
        "state": "refreshing",
        "started_at": 100.0,
        "completed_at": None,
        "expected_ms": 35000,
        "sessions_discovered": 100,
        "sessions_read": 50,
    }

    status = server._throughput_refresh_public(job, now=101.0)

    assert 3000 <= status["expected_ms"] <= 4000


def test_throughput_recent_conversations_filters_before_opening(monkeypatch, tmp_path):
    projects = tmp_path / "projects"
    folder = projects / "-tmp-repo"
    folder.mkdir(parents=True)
    old = folder / "old-session.jsonl"
    recent = folder / "recent-session.jsonl"
    old.write_text("not-json\n", encoding="utf-8")
    recent.write_text("not-json\n", encoding="utf-8")
    now = 1_800_000_000.0
    os.utime(old, (now - 15 * 86400, now - 15 * 86400))
    os.utime(recent, (now - 2 * 86400, now - 2 * 86400))
    events = []

    rows = server._throughput_recent_conversations(
        "claude",
        now - 14 * 86400,
        projects_root=projects,
        progress=lambda event, value=None: events.append((event, value)),
    )

    assert [row["session_id"] for row in rows] == ["recent-session"]
    assert rows[0]["jsonl_path"] == str(recent)
    assert ("phase", "discovering") in events
    assert ("folders_scanned", 1) in events
    assert ("sessions_discovered", 1) in events


def test_throughput_recent_conversations_isolates_codex_and_applies_cutoff(
    monkeypatch, tmp_path
):
    old = tmp_path / "old.jsonl"
    recent = tmp_path / "recent.jsonl"
    old.write_text("{}\n", encoding="utf-8")
    recent.write_text("{}\n", encoding="utf-8")
    now = 1_800_000_000.0
    os.utime(old, (now - 20 * 86400, now - 20 * 86400))
    os.utime(recent, (now - 2 * 86400, now - 2 * 86400))
    monkeypatch.setattr(
        server,
        "_codex_fetch_threads",
        lambda limit=None: [
            {"id": "old", "path": str(old), "title": "Old"},
            {"id": "recent", "path": str(recent), "title": "Recent"},
        ],
    )
    resolved = []

    def rollout_path(row):
        resolved.append(row["id"])
        return Path(row["path"])

    monkeypatch.setattr(server, "_codex_rollout_path_from_row", rollout_path)
    monkeypatch.setattr(
        server,
        "_codex_ts_seconds",
        lambda row, *_args: now - (20 if row["id"] == "old" else 2) * 86400,
    )

    rows = server._throughput_recent_conversations("codex", now - 14 * 86400)

    assert [row["session_id"] for row in rows] == ["recent"]
    assert rows[0]["engine"] == "codex"
    assert resolved == ["recent"]


def test_throughput_long_scopes_keep_archive_semantics(monkeypatch):
    server._THROUGHPUT_AGG_CACHE.clear()
    monkeypatch.setattr(
        server,
        "_throughput_recent_conversations",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("bounded indexer is only for the live seven-day view")
        ),
    )
    monkeypatch.setattr(server, "find_all_conversations", lambda **_kwargs: [])

    payload, status = server._throughput_payload("all_56_days", force_refresh=True)

    assert status == 200
    assert payload["scope"]["range"] == "Last 56 days"


def test_throughput_aggregate_uses_bounded_indexer_not_archive(monkeypatch, tmp_path):
    server._THROUGHPUT_AGG_CACHE.clear()
    monkeypatch.setattr(server, "_THROUGHPUT_DISK_CACHE_DIR", tmp_path)
    seen = {}

    def recent(engine, cutoff, **_kwargs):
        seen.update(engine=engine, cutoff=cutoff)
        return []

    def fail_archive(*_args, **_kwargs):
        raise AssertionError("throughput must not scan the global archive")

    monkeypatch.setattr(server, "_throughput_recent_conversations", recent)
    monkeypatch.setattr(server, "find_all_conversations", fail_archive)
    now = time.time()

    payload, status = server._throughput_payload(
        "all_7_days", engine_filter="claude", force_refresh=True
    )

    assert status == 200
    assert payload["ok"] is True
    assert seen["engine"] == "claude"
    assert 13.9 * 86400 <= now - seen["cutoff"] <= 14.1 * 86400


def test_weekly_usage_uses_recent_throughput_indexer(monkeypatch):
    calls = []
    monkeypatch.setattr(server, "_live_weekly_usage", lambda **_: None)
    monkeypatch.setattr(server, "_weekly_pct_calibration", lambda: None)
    monkeypatch.setattr(
        server,
        "_throughput_recent_conversations",
        lambda engine, cutoff, **kwargs: calls.append((engine, cutoff)) or [],
    )
    monkeypatch.setattr(
        server,
        "find_all_conversations",
        lambda *_a, **_k: (_ for _ in ()).throw(
            AssertionError("weekly context must not scan the global archive")
        ),
    )

    result = server._weekly_usage_block()

    assert result["available"] is False
    assert calls and calls[0][0] == "claude"
    assert time.time() - 8 * 86400 < calls[0][1] < time.time() - 6 * 86400


def test_wt_past_workers_uses_warning_free_utc_timestamp(monkeypatch, tmp_path):
    """The queue-health poll scans past WT worker logs; timestamp formatting
    must not emit Python 3.14 deprecation warnings on every row."""
    logs = tmp_path / "logs"
    logs.mkdir()
    worker_log = logs / "CCC-abcdef12.log"
    worker_log.write_text(json.dumps({"session_id": "sid-1"}) + "\n")
    os.utime(worker_log, (time.time(), time.time()))

    monkeypatch.setattr(server, "_WT_HOME", tmp_path)
    monkeypatch.setattr(server, "_wt_read_workers", lambda: [])

    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        rows = server._wt_past_workers(hours=1)

    assert rows and rows[0]["ended_at_iso"].endswith("Z")


def test_shorten_display_name_warning_free_on_python_314():
    """A hot group-chat label path must not flood stderr with deprecations."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        value = server._shorten_display_name(
            "alpha beta gamma delta: trailing detail that is definitely long"
        )

    assert value == "alpha beta gamma delta"


def test_pending_resume_retry_backoff_prevents_hot_loop():
    """A stuck durable resume item must not fork a retry every watcher tick."""
    sid = "019f1eb0-e057-7481-a9a2-2ea59a858a24"
    server._pending_resume_retry_after.clear()

    assert server._pending_resume_retry_due(sid, now=100.0)
    server._mark_pending_resume_retry(sid, now=100.0, delay=60.0)

    assert not server._pending_resume_retry_due(sid, now=159.0)
    assert server._pending_resume_retry_due(sid, now=160.1)


def test_archive_rows_carry_state_stamp_cache_safe(big_projects, isolated_archive_cache, monkeypatch):
    """state + ended_blocked must be stamped INTO the cached snapshot, so a warm
    serve (no rebuild, no rehydrate) still carries them.

    /api/conversations?all=1 has no post-serve projection pass, so a stamp applied
    only at response time would be absent on warm hits. Guard that the stamp lives
    in the serve cache: a Tier-1 warm serve carries state+ended_blocked on every
    row without re-running the build.
    """
    monkeypatch.setattr(server, "_ARCHIVE_SERVE_TTL", 60.0)
    cold_rows, _ = server._archive_compute_rows(_ALL_KEY, _ALL_OPTS)  # detached builder populates the snapshot
    for r in cold_rows:
        assert r.get("state") is not None, "cold build row missing state"
        assert "ended_blocked" in r, "cold build row missing ended_blocked"

    # Warm Tier-1 serve: no rebuild, no rehydrate — must still carry the stamp.
    builds = _count_calls(monkeypatch, "find_all_conversations")
    rehydrates = _count_calls(monkeypatch, "_rehydrate_archive_cached_rows")
    warm_rows, from_cache = server._archive_all_rows_cached(_ALL_OPTS)
    assert from_cache is True and builds == [] and rehydrates == [], "warm serve should not recompute"
    assert warm_rows, "warm serve returned no rows"
    for r in warm_rows:
        assert r.get("state") is not None, "warm-served row missing state (stamp not cache-safe)"
        assert "ended_blocked" in r, "warm-served row missing ended_blocked (stamp not cache-safe)"


def test_import_doc_does_no_all_sessions_work(monkeypatch, tmp_path):
    """The plan-to-fleet import shell-out (W51) touches one file and one `wt`
    subprocess — never a scan of every conversation/session. Guard the call
    counts so a future edit can't quietly add an O(all sessions) lookup."""
    conv_calls = _count_calls(monkeypatch, "find_all_conversations", passthrough_return=[])

    # _q is a module, not a plain function, so spy on its list_items directly.
    list_calls = []
    orig_list = server._q.list_items
    def list_spy(*a, **k):
        list_calls.append((a, k))
        return orig_list(*a, **k)
    monkeypatch.setattr(server._q, "list_items", list_spy)

    class _FakeProc:
        returncode = 0
        stdout = (
            "WOULD FILE: [feature] Add a thing (L1-L4)\n"
            "EXISTS: [bug] Old thing (L9)\n"
            "IMPORT dry-run: candidates=2 new=1 existing=1; pass --apply to file\n"
        )
        stderr = ""

    monkeypatch.setattr(server.subprocess, "run", lambda *a, **k: _FakeProc())

    doc = tmp_path / "plan.md"
    doc.write_text("# Plan\n- do a thing\n")
    result = server._run_wt_import(doc, "PRODUCT", apply=False)

    assert result["ok"] is True
    assert result["counts"] == {"candidates": 2, "new": 1, "existing": 1}
    assert conv_calls == [], "import-doc must not scan all conversations"
    assert list_calls == [], "import-doc dry-run must not list queue items"


# ── Latency budget (lenient smoke on the scale fixture) ───────────────────────

def test_stats_build_under_budget(big_projects):
    t = time.perf_counter()
    server.compute_global_stats()
    dt = time.perf_counter() - t
    assert dt < 6.0, f"compute_global_stats took {dt:.1f}s on {big_projects[0]} files"


def test_archive_build_under_budget(big_projects):
    t = time.perf_counter()
    server._build_archive_conversations()
    dt = time.perf_counter() - t
    assert dt < 6.0, f"_build_archive_conversations took {dt:.1f}s on {big_projects[0]} files"


# ── Archive incremental refresh (W84) ───────────────────────────────────────
# "Every session on disk" is the product premise: a transcript that appears in
# ~/.claude/projects must reach the ?all=1 snapshot (dashboard list + search)
# on the next refresh, and that refresh must re-parse ONLY the touched files.
# Before this gate, ANY corpus change re-ran the full O(all-rows) build
# (~12s warm, 60-95s under live GIL contention), so list/search freshness
# equaled the rebuild duration.

def test_archive_snapshot_publication_reads_only_cached_metadata(tmp_path, monkeypatch):
    """Persisting a large snapshot must not reopen any transcript or rediscover rows."""
    cache_file = tmp_path / "archive.json"
    monkeypatch.setattr(server, "_ARCHIVE_RESPONSE_CACHE_FILE", cache_file)
    monkeypatch.setattr(server, "_ARCHIVE_RESPONSE_CACHE_LAST_SAVE_AT", 0.0)
    monkeypatch.setattr(server, "_ARCHIVE_RESPONSE_CACHE", {
        "base": {"cached_at": time.time(), "signature": "sig", "conversations": [
            {"session_id": str(i), "jsonl_path": str(tmp_path / f"{i}.jsonl")}
            for i in range(300)
        ]},
    })
    monkeypatch.setattr(server, "_ARCHIVE_STATMAP_BY_SIG", {"sig": ({}, {})})
    for name in ("find_all_conversations", "_archive_corpus_signature", "_build_archive_conversations"):
        monkeypatch.setattr(server, name, lambda *a, **k: pytest.fail("persistence scanned sessions"))

    reads = []
    original_open = Path.open
    test_thread = threading.get_ident()

    def tracked_open(candidate, *args, **kwargs):
        # Path.open is patched process-wide; a background writer's atomic
        # .tmp write from an earlier test must not count (CCC-259).
        if threading.get_ident() == test_thread:
            reads.append(candidate)
        return original_open(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "open", tracked_open)
    server._save_archive_response_cache(force=True)
    assert reads == [cache_file], "publication must read just the previous metadata snapshot"
    server._save_archive_response_cache()
    assert reads == [cache_file], "debounced publications must do no disk reads"
    assert len(json.loads(cache_file.read_text())["entries"]["base"]["conversations"]) == 300


def test_detached_archive_reuses_scores_and_ticket_projection(tmp_path, monkeypatch):
    from ccc_server import wt_snapshot

    scores = tmp_path / "scores.json"
    monkeypatch.setattr(server, "_SOFT_BLOCK_SCORE_MEMO", {})
    texts = [f"Which approach would you like for item {index}?" for index in range(200)]
    before = [server._score_soft_block(text) for text in texts]
    server._save_archive_question_scores(scores)

    # A new worker loads the memo. Changed prose is the only scoring miss.
    monkeypatch.setattr(server, "_SOFT_BLOCK_SCORE_MEMO", {})
    calls = _count_calls(monkeypatch, "_score_soft_block_uncached")
    assert len(server._load_archive_question_scores(scores)) == len(texts)
    assert [server._score_soft_block(text) for text in texts] == before
    server._score_soft_block("A changed transcript.")
    assert len(calls) == 1

    snapshot = tmp_path / "tickets.json"
    ticket = {
        "ref": "TEST-1", "project": "TEST", "status": "closed",
        "claimed_session_id": "worker", "title": "Previous title",
        "resolution": {"summary": "Current outcome"},
        "history": [
            {"event": "claim", "by": {"session_id": "worker"}},
            {"event": "closed", "text": "Large history the worker does not need"},
        ],
    }
    wt_snapshot._persist([ticket], snapshot)
    monkeypatch.setattr(server, "_WT_ITEMS_SNAPSHOT_FILE", snapshot)
    monkeypatch.setattr(server, "_wt_detached_title_memo", {"key": None, "items": []})
    fallback = _count_calls(monkeypatch, "_wt_list_items_snapshot_only")
    projected, = server._wt_detached_title_items()
    assert projected["title"] == "Current outcome"
    assert server._wt_item_worked_by_session(projected, "worker")
    assert not server._wt_item_worked_by_session(projected, "another-worker")
    assert not fallback, "warm workers must not decode the full ticket snapshot"


def test_detached_archive_queries_codex_titles_only_for_requested_ids(monkeypatch):
    from ccc_server.codex import _codex_archive_titles

    calls = []

    def fetch(*, columns, exact_ids):
        assert "rollout_path" not in columns
        calls.append(exact_ids)
        return [{"id": sid, "title": " Latest title "} for sid in exact_ids]

    monkeypatch.setattr(server, "_codex_fetch_threads", fetch)
    ids = {f"thread-{index}" for index in range(950)}
    titles = _codex_archive_titles(ids)
    assert calls == [tuple(sorted(ids))]
    assert set(titles) == ids
    assert titles["thread-949"]["title"] == "Latest title"


def test_archive_worker_titles_skip_idle_activity_scans(monkeypatch, tmp_path):
    workers = tmp_path / "workers.json"
    workers.write_text(json.dumps({"workers": [
        {"pid": 123, "worker_id": "worker-a", "queue": "TEST", "session_id": "recorded"},
        {"pid": 124, "worker_id": "worker-b", "queue": "TEST", "log": "worker.log"},
    ]}))
    monkeypatch.setattr(server, "_wt_workers_path", lambda: workers)
    monkeypatch.setattr(server, "_is_pid_alive", lambda pid: True)
    monkeypatch.setattr(server, "_wt_record_worker_session", lambda *args: None)
    monkeypatch.setattr(server, "_wt_read_worker_session_ids", lambda: [])
    monkeypatch.setattr(server, "_wt_read_session_origins", lambda: {})
    monkeypatch.setattr(server, "_WT_DISPLAY_SNAPSHOT_ONLY", True)
    monkeypatch.setattr(server, "_wt_detached_title_items", lambda: [])
    scans = _count_calls(monkeypatch, "_wt_worker_idle_fields")
    log_reads = []

    def resolve_session(log):
        log_reads.append(log)
        return "recovered"

    monkeypatch.setattr(server, "extract_session_id", resolve_session)
    rows = [{"session_id": sid} for sid in ("recorded", "recovered")]

    server._apply_watchtower_worker_display_names(rows)

    assert not scans
    assert log_reads == ["worker.log"]
    assert [row["display_name"] for row in rows] == [server._wt_display_name("TEST", None)] * 2


def test_archive_incremental_refresh_reparses_only_changed_transcripts(
    big_projects, monkeypatch, tmp_path
):
    n, _ = big_projects
    monkeypatch.setattr(server, "_ARCHIVE_RESPONSE_CACHE", {})
    monkeypatch.setattr(server, "_ARCHIVE_RESPONSE_CACHE_LOADED", True)
    monkeypatch.setattr(server, "_ARCHIVE_STATMAP_BY_SIG", {})
    monkeypatch.setattr(server, "_archive_sig_cache", {"ts": 0.0, "sig": None})
    monkeypatch.setattr(server, "_ARCHIVE_SIG_TTL", 0.0)  # re-walk per call in test
    monkeypatch.setattr(server, "_save_archive_response_cache", lambda **kwargs: None)
    monkeypatch.setattr(server, "_save_conv_meta_cache", lambda: None)

    builds = []
    real_build = server._build_archive_conversations

    def counting_build(**kw):
        builds.append(kw)
        return real_build(**kw)

    monkeypatch.setattr(server, "_build_archive_conversations", counting_build)

    opts = {
        "include_prs": False,
        "resolve_pr_states": False,
        "resolve_effective": False,
        "resolve_worktree_dirty": False,
    }
    key = server._archive_response_cache_key(**opts)

    _, from_cache = server._archive_compute_rows(key, opts)
    assert len(builds) == 1 and from_cache is False  # cold: one full build

    _, from_cache = server._archive_compute_rows(key, opts)
    assert len(builds) == 1 and from_cache is True  # unchanged: rehydrate only

    # A new transcript lands. It must appear in the rows WITHOUT a second
    # full build, and per-row work must be O(delta), not O(all rows).
    root = tmp_path / ".claude" / "projects" / "-tmp-perf-repo"
    new_sid = str(uuid.uuid4())
    _write_transcript(root / f"{new_sid}.jsonl", new_sid, old_ts=time.time())

    rows, from_cache = server._archive_compute_rows(key, opts)

    assert new_sid in {r.get("session_id") for r in rows}, (
        "new transcript missing from the refreshed archive snapshot"
    )
    assert len(builds) == 1, (
        "a single new transcript triggered a full archive rebuild — "
        "the W84 incremental delta path regressed"
    )

    # Deleting the transcript must drop the row on the next refresh —
    # still without a full rebuild.
    (root / f"{new_sid}.jsonl").unlink()
    rows, _ = server._archive_compute_rows(key, opts)
    assert new_sid not in {r.get("session_id") for r in rows}
    assert len(builds) == 1


def test_archive_indexed_update_leaves_unchanged_compound_identities_undecoded(
    tmp_path, monkeypatch
):
    from ccc_server import archive_store

    target = tmp_path / "archive.json"
    rows = [
        {"session_id": f"s{i}", "engine": "claude", "source": "interactive", "jsonl_path": f"/tmp/{i}.jsonl"}
        for i in range(200)
    ]
    snapshot = {"schema_version": 1, "entries": {"key": {"cached_at": 1, "conversations": rows}}}
    archive_store.save(target, snapshot, complete=True)
    identity_reads = []
    loads = archive_store.json.loads

    def count_loads(value, *args, **kwargs):
        if isinstance(value, str) and value.startswith('["claude","interactive",'):
            identity_reads.append(value)
        return loads(value, *args, **kwargs)

    monkeypatch.setattr(archive_store.json, "loads", count_loads)
    entry = archive_store.load(target, key="key", row_index=True)["entries"]["key"]
    fresh = dict(rows[0], mtime=2)
    merged = server._archive_merge_incremental_rows(entry["conversations"], [fresh], [])
    snapshot["entries"]["key"] = {"cached_at": 2, "conversations": merged}
    assert archive_store.save(target, snapshot, complete=True, base_entry=entry)
    assert archive_store.load(target, key="key")["entries"]["key"]["conversations"] == [fresh, *rows[1:]]
    assert len(merged) == 200 and merged[0] is fresh
    assert identity_reads == []
    assert merged[1].get("jsonl_path") == "/tmp/1.jsonl"
    assert merged[1].get("engine") == "claude"
    assert len(identity_reads) == 1


@pytest.mark.parametrize("case", ["replace", "new", "mixed", "changed-identity", "duplicate-sid", "path-key"])
def test_detached_archive_file_delta_uses_point_lookup_when_safe(tmp_path, monkeypatch, case):
    from ccc_server import archive_store

    target = tmp_path / "archive.json"
    options = {"resolve_effective": True} if case == "path-key" else {}
    key = server._archive_response_cache_key(**options)
    now = time.time()
    rows = [
        {"session_id": f"s{i}", "engine": "claude", "jsonl_path": f"/tmp/{i}.jsonl",
         "mtime": now if i == 10 else now - 30 * 86400}
        for i in range(300)
    ]
    changed = rows[10]["jsonl_path"]
    fresh = dict(rows[10], first_message="new transcript text")
    if case == "new":
        fresh.update(session_id="new", jsonl_path="/tmp/new.jsonl")
    elif case == "changed-identity":
        fresh["source"] = "other"
    elif case == "duplicate-sid":
        rows.insert(0, dict(rows[10], jsonl_path="/tmp/other.jsonl"))
    elif case == "path-key":
        fresh["session_id"] = changed
        del rows[10]["session_id"]
    fresh_rows = [fresh]
    if case == "mixed":
        fresh_rows = [
            dict(fresh, session_id="second", jsonl_path="/tmp/second.jsonl"),
            fresh,
            dict(fresh, session_id="first", jsonl_path="/tmp/first.jsonl"),
        ]
    old_files = {row["jsonl_path"]: (1, 1) for row in rows}
    new_files = {**old_files, **{row["jsonl_path"]: (2, 1) for row in fresh_rows}}
    snapshot = {
        "schema_version": server._ARCHIVE_RESPONSE_CACHE_SCHEMA_VERSION,
        "build_id": server._ARCHIVE_RESPONSE_CACHE_BUILD_ID,
        "entries": {key: {"cached_at": now - 10, "signature": "old", "conversations": rows}},
        "signature_maps": {"old": {"files": old_files, "extras": {}}},
    }
    archive_store.save(
        target, snapshot, complete=True, sidebar_key=server._archive_response_cache_key(),
        sidebar_pages=(server._ARCHIVE_SIDEBAR_PACKED_VERSION, server._archive_list_pack_static),
    )
    monkeypatch.setattr(server, "_ARCHIVE_RESPONSE_CACHE_FILE", target)
    monkeypatch.setattr(server, "_ARCHIVE_SIG_TTL", 0)
    monkeypatch.setattr(server, "_ARCHIVE_SERVE_TTL", 0)
    monkeypatch.setattr(server, "_ARCHIVE_STATMAP_BY_SIG", {})
    monkeypatch.setattr(server, "_archive_corpus_signature_parts", lambda: ("new", new_files, {}))
    monkeypatch.setattr(server, "_save_conv_meta_cache", lambda: None)
    monkeypatch.setattr(server, "_rehydrate_archive_hot_rows", lambda rows: rows)
    monkeypatch.setattr(server, "find_all_conversations", lambda **kw: fresh_rows)
    statements = []
    connect = archive_store._connect

    def traced(*args, **kwargs):
        con = connect(*args, **kwargs)
        con.set_trace_callback(statements.append)
        return con

    monkeypatch.setattr(archive_store, "_connect", traced)
    _, from_cache = server._archive_compute_rows(key, options, detached=True)

    assert from_cache
    assert server._ARCHIVE_COMPUTE_LAST_PHASES["changed"] == len(fresh_rows)
    point_update = case in {"replace", "new", "mixed"}
    assert server._ARCHIVE_COMPUTE_LAST_PHASES.get("point_rows") == (
        len(fresh_rows) if point_update else None
    )
    lookups = [sql for sql in statements if "SELECT identity,digest,position FROM rows" in sql]
    assert len(lookups) == len(fresh_rows)
    assert all("AND sid=" in sql for sql in lookups)
    scanned = any("SELECT identity,sid,digest,position FROM rows" in sql for sql in statements)
    assert scanned is not point_update
    persisted = archive_store.load(target, key=key)["entries"][key]
    assert persisted["signature"] == "new"
    expected = server._archive_merge_incremental_rows(rows, fresh_rows, [])
    # A later occurrence can share the exact compound identity of the freshly
    # parsed row. The general merge's publication retains one canonical row.
    if case == "duplicate-sid":
        assert {archive_store.identity(row) for row in persisted["conversations"]} == {
            archive_store.identity(row) for row in expected
        }
    else:
        assert persisted["conversations"] == expected


def test_archive_point_refresh_only_repacks_changed_preview_pages(tmp_path, monkeypatch):
    from ccc_server import archive_preview, archive_store

    path = tmp_path / "archive.json"
    key = "base"
    stamp = 20
    page_size = archive_preview._PACKED_PAGE_SIZE
    rows = [{"session_id": f"s{i}", "mtime": i} for i in range(3 * page_size)]
    store_options = dict(complete=True, sidebar_key=key)

    def snapshot(stamp, rows):
        return {
            "schema_version": 1, "build_id": "test",
            "entries": {key: {"cached_at": stamp, "conversations": rows}},
        }

    archive_store.save(path, snapshot(stamp, rows), **store_options)
    packed_pages = []
    pack_page = archive_preview._pack_page

    def record_page(con, key, page):
        packed_pages.append(page)
        return pack_page(con, key, page)

    monkeypatch.setattr(archive_preview, "_pack_page", record_page)
    replacement = dict(rows[page_size + 1], mtime=10000)
    assert archive_store.save(
        path, snapshot(stamp + 1, [replacement]), base_entry={"cached_at": stamp},
        point_update=True, **store_options,
    )
    assert packed_pages == [1]

    with sqlite3.connect(archive_store.database_path(path)) as con:
        expected = list(con.execute(archive_preview._ORDERED_ROWS, (key,)))
        assert [tuple(row) for row in archive_preview._ordered_rows(con, key)] == expected
        # A legacy writer can change positions without publishing packed pages.
        con.execute("UPDATE rows SET position=? WHERE variant=? AND sid=?",
                    (3 * page_size, key, replacement["session_id"]))
        assert not archive_preview.packed_current(con, key)
        expected = list(con.execute(archive_preview._ORDERED_ROWS, (key,)))
        assert list(archive_preview._ordered_rows(con, key)) == expected
        archive_preview.finish_publication(con, key, stamp + 1)
        assert set(packed_pages[1:]) == {1, 3}
        assert [tuple(row) for row in archive_preview._ordered_rows(con, key)] == expected
        con.execute("UPDATE sidebar_preview_pack_pages SET body=? WHERE variant=? AND page=1",
                    (b"broken", key))
        assert list(archive_preview._ordered_rows(con, key)) == expected


def test_archive_point_update_skips_wal_checkpoint(tmp_path, monkeypatch):
    from contextlib import closing

    from ccc_server import archive_store

    cache = tmp_path / "archive.json"
    database = archive_store.database_path(cache)
    key = "base"
    original = {"session_id": "one", "mtime": 1}

    def snapshot(stamp, row):
        return {
            "schema_version": 1, "build_id": "test",
            "entries": {key: {"cached_at": stamp, "conversations": [row]}},
        }

    with closing(sqlite3.connect(database)) as keeper:
        keeper.execute("PRAGMA page_size=4096")
        keeper.execute("VACUUM")
        archive_store.save(cache, snapshot(1, original), complete=True)
        keeper.execute("SELECT count(*) FROM variants").fetchone()
        # Retain an idle connection, as the dashboard does, and seed a WAL
        # larger than the default auto-checkpoint with a separate writer.
        with closing(sqlite3.connect(database)) as writer, writer:
            writer.execute("PRAGMA wal_autocheckpoint=0")
            writer.execute("CREATE TABLE checkpoint_probe (body BLOB)")
            writer.execute("INSERT INTO checkpoint_probe VALUES (zeroblob(?))", (5 << 20,))
        before = database.stat().st_size

        checkpoints = []
        connect = archive_store._connect

        def traced(*args, **kwargs):
            checkpoints.append(kwargs.get("wal_autocheckpoint"))
            return connect(*args, **kwargs)

        monkeypatch.setattr(archive_store, "_connect", traced)
        replacement = dict(original, mtime=2)
        assert archive_store.save(
            cache, snapshot(2, replacement), complete=True,
            base_entry={"cached_at": 1}, point_update=True,
        )
        assert checkpoints == [0]
        assert database.stat().st_size == before
        entry = archive_store.load(cache, key=key)["entries"][key]
        assert entry["cached_at"] == 2
        assert entry["conversations"] == [replacement]

        # General publications still use SQLite's ordinary threshold.
        monkeypatch.setattr(archive_store, "_connect", connect)
        archive_store.save(cache, snapshot(3, dict(original, mtime=3)), complete=True)
        assert database.stat().st_size >= before + (5 << 20)


def test_incremental_live_candidates_skip_foreign_engine_process_scan(monkeypatch):
    calls = []
    monkeypatch.setattr(server, "_load_session_registry", lambda: {})
    monkeypatch.setattr(server, "_hermes_active_session_ids", lambda: set())
    monkeypatch.setattr(server, "_acp_attached_session_ids", lambda: set())
    monkeypatch.setattr(
        "ccc_server.antigravity_stream.acp_session_ids", lambda: set(),
    )
    monkeypatch.setattr(
        server, "_live_engine_session_ids",
        lambda: calls.append("ps") or {"codex-sid"},
    )

    skipped = server._discover_live_session_ids(include_foreign_engines=False)
    assert calls == []
    assert "codex-sid" not in skipped

    included = server._discover_live_session_ids()
    assert calls == ["ps"]
    assert "codex-sid" in included


def test_one_file_archive_parse_skips_foreign_engine_process_scan(monkeypatch, tmp_path):
    seen = []

    def discover(*, include_foreign_engines=True):
        seen.append(include_foreign_engines)
        return set()

    monkeypatch.setattr(server, "_discover_live_session_ids", discover)
    monkeypatch.setattr(server, "_load_recent_repos", lambda: [])
    monkeypatch.setattr(server, "_load_custom_repos", lambda: [])
    monkeypatch.setattr(server, "_load_session_name_overrides", lambda: {})
    monkeypatch.setattr(server, "_load_conversation_lifecycle_sets", lambda: (set(), set()))
    monkeypatch.setattr(server, "_load_pinned_conversations", lambda: [])
    monkeypatch.setattr(server, "_load_repo_pins", lambda: {})
    monkeypatch.setattr(server, "_spawn_registry_entries_by_session", lambda **_kwargs: {})
    monkeypatch.setattr(server, "_load_spawn_markers", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(server, "_load_session_overrides", lambda: {})
    path = tmp_path / "one.jsonl"
    path.write_text('{"type":"user","message":{"content":"hi"}}\n', encoding="utf-8")

    server.find_all_conversations(
        only_jsonl_paths=[str(path)],
        resolve_pr_states=False,
        resolve_effective=False,
        resolve_worktree_dirty=False,
    )
    assert seen == [False]


def test_archive_signature_dedupes_symlinked_project_dirs(big_projects, tmp_path):
    """A symlink to an existing Claude project must not double-stat its corpus."""
    n, _ = big_projects
    projects = tmp_path / ".claude" / "projects"
    target = projects / "-tmp-perf-repo"
    alias = projects / "-tmp-perf-repo-alias"
    try:
        alias.symlink_to(target, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"directory symlinks unavailable: {exc}")

    _sig, files, _extras = server._archive_corpus_signature_parts()

    assert len(files) == n


# ── /api/system/services (SERVER STATUS chip + System status panel) ──────────
# The chip polls this every 20s and the open panel every 5s. It aggregates four
# services, so the temptation is to fan out to whatever helper is closest —
# build_system_health() (a ps + lsof sweep), _ccc_last_updated_iso() (git log),
# a per-pid `ps`. All of those turn a status readout into a fork per poll.

def test_system_services_no_subprocess_on_warm_cache(monkeypatch):
    """A second call inside the 3s TTL must not fork anything."""
    server._system_services_cache = {"ts": 0.0, "payload": None}

    # Keep the cold build itself deterministic and fork-free.
    monkeypatch.setattr(server, "_control_plane_request", lambda *a, **k: {
        "ok": True, "available": True, "active": 0, "queued": 0, "uncertain": 0,
        "drain": {"enabled": False},
        "worker": {"pid": 42, "started_at": 1.0, "server_version": server.__version__,
                   "capabilities": ["engine-execution-v1"]},
    })
    monkeypatch.setattr(server, "_watchtower_service_status", lambda **k: {
        "ok": True, "installed": False, "running": False, "pid": None,
        "command_verified": False, "pid_reused": False, "api_ok": False,
        "state": "stopped", "host": "127.0.0.1", "port": 8787,
        "url": "http://127.0.0.1:8787", "started_at": None,
        "started_at_approx": False, "uptime_s": None,
    })
    server.build_system_services(force=True)

    import subprocess as _subprocess

    def boom(*a, **k):  # pragma: no cover - only runs on regression
        raise AssertionError(f"/api/system/services forked a subprocess: {a!r}")

    monkeypatch.setattr(_subprocess, "run", boom)
    monkeypatch.setattr(_subprocess, "Popen", boom)
    monkeypatch.setattr(_subprocess, "check_output", boom)

    health_calls = _count_calls(monkeypatch, "build_system_health", passthrough_return={})
    sessions_calls = _count_calls(monkeypatch, "find_all_conversations", passthrough_return=[])

    payload = server.build_system_services()

    assert payload["ok"] is True
    assert {row["id"] for row in payload["services"]} == {
        "dashboard", "worker", "watchtower", "app_server", "kimi_kap"
    }
    assert health_calls == [], (
        "build_system_services called build_system_health — that runs a ps+lsof "
        "sweep and turns a 5s poll into a machine-wide scan"
    )
    assert sessions_calls == [], (
        "build_system_services triggered the O(all sessions) conversation build"
    )


def test_system_services_does_not_call_ccc_last_updated_iso(monkeypatch):
    """_ccc_last_updated_iso() shells out to `git log -1`. Never on a poll."""
    server._system_services_cache = {"ts": 0.0, "payload": None}
    monkeypatch.setattr(server, "_control_plane_request", lambda *a, **k: {
        "ok": False, "available": False,
    })
    monkeypatch.setattr(server, "_watchtower_service_status", lambda **k: {
        "ok": True, "installed": False, "running": False, "state": "stopped",
        "port": 8787, "url": "http://127.0.0.1:8787", "started_at": None,
        "started_at_approx": False, "uptime_s": None,
    })

    git_calls = _count_calls(monkeypatch, "_ccc_last_updated_iso", passthrough_return="")

    server.build_system_services(force=True)

    assert git_calls == [], (
        "build_system_services called _ccc_last_updated_iso — one `git log` "
        "fork per poll, 3x/min from the chip alone"
    )


def test_watchtower_process_argv_is_memoised_per_pid(monkeypatch):
    """A WatchTower restart used to cost ~130 `ps -p` forks. Memoise by pid."""
    server._watchtower_forget_process_argv()
    calls = []

    def fake_uncached(pid):
        calls.append(pid)
        return ["/usr/local/bin/wt", "start"]

    monkeypatch.setattr(server, "_watchtower_process_argv_uncached", fake_uncached)

    for _ in range(50):
        assert server._watchtower_process_argv(4242) == ["/usr/local/bin/wt", "start"]

    assert calls == [4242], (
        f"_watchtower_process_argv probed {len(calls)}x for one live pid — "
        "the per-pid memo is gone and every status poll forks `ps` again"
    )

    # A different pid is a different process: it must be probed, and the stale
    # entry must not survive (pid reuse is the only way this cache can lie).
    server._watchtower_process_argv(4343)
    assert calls == [4242, 4343]
    assert 4242 not in server._WT_ARGV_CACHE

    server._watchtower_forget_process_argv()


def test_watchtower_api_probe_is_cached_and_never_blocks_twice(monkeypatch):
    """A degraded WatchTower must not cost 0.8s of an HTTP thread per poll.

    `_watchtower_api_probe` is a urlopen with a bounded timeout. When the
    daemon is up but its API is not answering, that timeout is paid in full — and the
    System status panel polls on a 5s cadence against a 3s payload TTL, so
    nearly every poll paid it, in exactly the degraded state the panel exists
    to report. It also stretched the window where a settled restart still
    looked unsettled. Cache the verdict; refresh it off the request thread.
    """
    server._watchtower_forget_api_probe()
    calls = []

    def fake_probe(base_url):
        calls.append(base_url)
        return False  # the degraded shape: daemon alive, API silent

    monkeypatch.setattr(server, "_watchtower_api_probe", fake_probe)
    # Keep the background refresh out of the assertion: this test is about the
    # request thread, and a real thread makes the count racy.
    monkeypatch.setattr(server.threading, "Thread", _NoopThread)

    url = "http://127.0.0.1:8787"
    for _ in range(40):
        assert server._watchtower_api_up(url) is False

    assert calls == [url], (
        f"_watchtower_api_up probed {len(calls)}x for 40 polls — the TTL cache "
        "is gone and every System status poll blocks an HTTP handler thread "
        "for up to 0.8s"
    )

    # The verdict must carry its own age so callers can be honest about it.
    age = server._watchtower_api_probe_age(url)
    assert age is not None and age >= 0

    # A restart invalidates it: the new daemon is a different process, so a
    # cached verdict about the old one is worse than no verdict.
    server._watchtower_forget_api_probe()
    assert server._watchtower_api_probe_age(url) is None
    assert server._watchtower_api_up(url) is False
    assert calls == [url, url]

    server._watchtower_forget_api_probe()


class _NoopThread:
    """threading.Thread stand-in that never actually runs the target."""

    def __init__(self, *args, **kwargs):
        self._name = kwargs.get("name", "noop")

    def start(self):
        return None

    def join(self, timeout=None):
        return None


def test_system_services_does_not_probe_watchtower_api_synchronously(monkeypatch):
    """Warm-cache /api/system/services must not touch the network at all."""
    server._system_services_cache = {"ts": 0.0, "payload": None}
    server._watchtower_forget_api_probe()
    monkeypatch.setattr(server, "_control_plane_request", lambda *a, **k: {
        "ok": True, "available": True, "active": 0, "queued": 0, "uncertain": 0,
        "drain": {"enabled": False},
        "worker": {"pid": 42, "started_at": 1.0, "server_version": server.__version__,
                   "capabilities": ["engine-execution-v1"]},
    })
    probes = []
    monkeypatch.setattr(server, "_watchtower_api_probe", lambda url: probes.append(url) or False)
    monkeypatch.setattr(server.threading, "Thread", _NoopThread)

    server.build_system_services(force=True)
    cold = len(probes)
    for _ in range(10):
        server.build_system_services(force=True)

    assert len(probes) == cold, (
        f"the WatchTower API was probed {len(probes) - cold} extra times across "
        "10 rebuilds — the probe cache is not covering the services payload"
    )

    server._watchtower_forget_api_probe()
    server._system_services_cache = {"ts": 0.0, "payload": None}


def test_trash_conversation_stays_o_this_session(
    isolated_archive_cache, tmp_path, monkeypatch,
):
    """Trashing a conversation must do work proportional to that one session.

    This used to assert a <100ms wall clock against the real ~/.claude state:
    it flaked on a loaded VM and wrote test sids into the user's archived and
    trashed lists. The regressions 52a5b437 fixed are call-count shaped, so
    guard those instead: no subprocess (ps/pgrep) on the trash path, the
    lifecycle sidecars served from their (mtime, size) cache rather than
    re-parsed, and the continuation-ancestor transcript search memoised
    instead of re-scanning every project folder on each click.
    """
    from ccc_server.session_graph import _SessionGraph

    monkeypatch.setattr(server, "ARCHIVED_CONVERSATIONS_FILE", tmp_path / "archived.json")
    monkeypatch.setattr(server, "TRASHED_CONVERSATIONS_FILE", tmp_path / "trashed.json")
    monkeypatch.setattr(server, "SIDECAR_STATE_DIR", tmp_path)
    monkeypatch.setattr(server, "_archive_grace", {})
    monkeypatch.setattr(server, "_save_archive_grace", lambda: None)
    monkeypatch.setattr(server, "_log_archive_event", lambda *args: None)
    monkeypatch.setattr(server, "_kill_session_by_id", lambda sid: {"ok": True})
    # A built graph (one unrelated edge) so a leaf's empty descendant set is
    # answered from the graph, as in production after startup.
    graph = _SessionGraph(tmp_path / "session_graph.json")
    graph.add_edge("other-parent", "other-child", source="test")
    monkeypatch.setattr(server, "_session_graph", graph)

    all_project_scans = []
    monkeypatch.setattr(server, "_find_session_jsonl", lambda sid: None)
    monkeypatch.setattr(
        server, "_find_session_jsonl_any_project",
        lambda sid: all_project_scans.append(sid) or None,
    )
    spawns = []

    def _no_spawn(*args, **kwargs):
        spawns.append(args[0] if args else kwargs.get("args"))
        raise AssertionError(f"trash path spawned a subprocess: {spawns[-1]!r}")

    monkeypatch.setattr(subprocess, "Popen", _no_spawn)
    sidecar_reads = []
    real_read_text = Path.read_text
    watched = {tmp_path / "archived.json", tmp_path / "trashed.json"}

    def _counting_read_text(self, *args, **kwargs):
        if self in watched:
            sidecar_reads.append(self.name)
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", _counting_read_text)

    sid = "test-sid-perf-" + uuid.uuid4().hex[:8]
    for _ in range(3):
        res = server._set_conversation_trashed(sid, True)
        mutated = {sid, *(res.get("cascaded") or [])}
        server._restamp_archive_serve_cache_after_mutation(
            archived_set=mutated, trashed_set=mutated, mutated_sids=mutated,
        )
        assert res["trashed"] is True
        server._set_conversation_trashed(sid, False)

    assert spawns == []
    assert len(all_project_scans) <= 1, (
        f"continuation-ancestor lookup scanned every project {len(all_project_scans)}x "
        "for one sid across 3 trash clicks — the origin memo is gone"
    )
    assert sidecar_reads == [], (
        f"lifecycle sidecars re-parsed {sidecar_reads} although CCC wrote them "
        "itself — the (mtime, size) cache is not covering the trash path"
    )


def test_ui_trash_is_optimistic():
    """UI conv-trash-btn click handler must optimistically update before awaiting network."""
    app_js = (Path(__file__).parent.parent / "static" / "app.js").read_text(encoding="utf-8")
    assert "item.style.display = 'none'" in app_js, "Trash button must hide row immediately"
    assert "setOptimisticOverride(sessionId, { archived: targetArchived, trashed: wantTrashed })" in app_js
    assert "requestAnimationFrame(() => {" in app_js, "Sidebar re-render must be scheduled without blocking frame"


# ── Hermes conv_open lineage lookup (CCC-24) ─────────────────────────────────
# Opening one Hermes conversation used to `SELECT * FROM sessions` (every
# column, every row) just to resolve a 1-3 hop parent chain — an O(all
# sessions) scan on every click that got slower as a profile's Hermes DB
# grew (714+ rows in production). The fix walks the chain with one
# targeted `WHERE id=?` fetch per hop instead of preloading the table.


def test_hermes_conv_open_does_not_scan_whole_sessions_table(monkeypatch, tmp_path):
    """A single Hermes conversation open must not load every session row."""
    import sqlite3
    import ccc_server.hermes as hermes_mod

    parent = "20260601_120000_parent"
    child = "20260601_121000_child"
    db = tmp_path / "state.db"
    con = sqlite3.connect(db)
    try:
        con.executescript("""
            CREATE TABLE sessions (
                id TEXT PRIMARY KEY, source TEXT, user_id TEXT, model TEXT,
                system_prompt TEXT, title TEXT, started_at REAL, ended_at REAL,
                parent_session_id TEXT, message_count INTEGER,
                tool_call_count INTEGER, cwd TEXT, archived INTEGER
            );
            CREATE TABLE messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT,
                role TEXT, content TEXT, tool_call_id TEXT, tool_calls TEXT,
                tool_name TEXT, timestamp REAL, token_count INTEGER,
                finish_reason TEXT, reasoning TEXT, active INTEGER
            );
        """)
        # A large unrelated corpus (production-scale: 714+ rows) that a
        # single-session open must never have to read.
        for i in range(600):
            con.execute(
                "INSERT INTO sessions (id, source, started_at, archived) VALUES (?,?,?,0)",
                (f"unrelated-{i}", "cli", 1780300000.0 + i),
            )
        con.execute(
            "INSERT INTO sessions (id, source, started_at, parent_session_id, archived) VALUES (?,?,?,?,0)",
            (parent, "cli", 1780315200.0, "", ),
        )
        con.execute(
            "INSERT INTO sessions (id, source, started_at, parent_session_id, archived) VALUES (?,?,?,?,0)",
            (child, "cli", 1780315800.0, parent),
        )
        con.execute(
            "INSERT INTO messages (session_id, role, content, timestamp, active) VALUES (?,?,?,?,1)",
            (child, "user", "hi", 1780315810.0),
        )
        con.commit()
    finally:
        con.close()

    orig_db = server.HERMES_STATE_DB
    orig_gateway = server.HERMES_GATEWAY_SESSIONS
    server.HERMES_STATE_DB = db
    server.HERMES_GATEWAY_SESSIONS = tmp_path / "sessions" / "sessions.json"
    server._HERMES_ID_CACHE["key"] = None
    server._HERMES_ID_CACHE["ids"] = set()
    server._HERMES_GATEWAY_CACHE["key"] = None
    server._HERMES_GATEWAY_CACHE["by_session"] = {}
    server._ENGINE_DETECT_CACHE.clear()
    calls = []
    orig_fetch_sessions = hermes_mod._hermes_fetch_sessions

    def spy_fetch_sessions(*a, **k):
        calls.append((a, k))
        return orig_fetch_sessions(*a, **k)

    monkeypatch.setattr(hermes_mod, "_hermes_fetch_sessions", spy_fetch_sessions)
    try:
        parsed = server._parse_hermes_conversation(child, after_line=0)
    finally:
        server.HERMES_STATE_DB = orig_db
        server.HERMES_GATEWAY_SESSIONS = orig_gateway
        server._HERMES_ID_CACHE["key"] = None
        server._HERMES_ID_CACHE["ids"] = set()
        server._HERMES_GATEWAY_CACHE["key"] = None
        server._HERMES_GATEWAY_CACHE["by_session"] = {}

    assert calls == [], (
        "_parse_hermes_conversation loaded the whole sessions table via "
        "_hermes_fetch_sessions instead of a targeted per-id lineage walk"
    )
    lineage = [e for e in parsed["events"] if e.get("subtype") == "hermes_lineage"]
    assert lineage and lineage[0]["lineage_session_ids"] == [parent, child]


def _window_fork_recorder():
    """(record, preexisting) for counting forks in a measured window.

    Spies on ``subprocess`` are process-global, so a daemon thread leaked by
    an earlier test (e.g. a background ``wt find`` on live tickets) would
    land in the count and fail the gate on a loaded host (CCC-676). Forks
    from threads that already existed when the window opened -- other than
    the test thread itself -- are not the code under test. Forks from the
    test thread or from threads started inside the window still count, so a
    regression that moves forking onto a new worker thread is still caught.
    """
    me = threading.get_ident()
    preexisting = {t.ident for t in threading.enumerate()} - {me}
    calls = []

    def record(args):
        if threading.get_ident() not in preexisting:
            calls.append(args)

    return calls, record


def _isolate_hermes_search_channel(monkeypatch):
    """Session search also ranks hits from Hermes' own messages_fts, read from
    the host's real ~/.hermes/state.db. Tests that count results must not see
    the host's sessions."""
    from ccc_server import session_fts
    monkeypatch.setattr(session_fts, "_hermes_channel_hits", lambda query, limit: [])
    # Likewise the sandbox-harvest channel: /tmp/ccc-local-* worker sandboxes
    # and the harvested dir leak host transcripts into the index.
    monkeypatch.setenv("CCC_SANDBOX_SCAN_ROOT", "/nonexistent/ccc-test-sandbox")
    monkeypatch.setenv("CCC_HARVESTED_ROOT", "/nonexistent/ccc-test-harvested")
    monkeypatch.setenv("CCC_DEVIN_TRANSCRIPTS_ROOT", "/nonexistent/ccc-test-devin")


def test_session_fts_second_search_does_no_reparse(tmp_path, monkeypatch):
    """A second search must reuse cached (mtime, size) index without re-parsing transcripts."""
    _isolate_hermes_search_channel(monkeypatch)
    from ccc_server import session_fts

    db_path = tmp_path / "session_fts.sqlite"
    projects_dir = tmp_path / "projects"
    repo_dir = projects_dir / "repo"
    repo_dir.mkdir(parents=True)

    monkeypatch.setenv("CCC_SESSION_FTS_DB", str(db_path))
    monkeypatch.setenv("CCC_PROJECTS_ROOT", str(projects_dir))
    monkeypatch.setenv("CCC_CODEX_SESSIONS_ROOT", str(tmp_path / "codex"))
    monkeypatch.setenv("CCC_KIMI_SESSIONS_ROOT", str(tmp_path / "kimi-empty"))
    monkeypatch.setenv("CCC_GEMINI_TMP_ROOT", str(tmp_path / "gemini-empty"))
    monkeypatch.setenv("CCC_AGY_BRAIN_ROOTS", "")
    monkeypatch.setenv("CCC_CURSOR_PROJECTS_ROOT", str(tmp_path / "cursor-empty"))
    monkeypatch.setenv("CCC_DEVIN_TRANSCRIPTS_ROOT", str(tmp_path / "devin-empty"))
    monkeypatch.setenv("CCC_HARVESTED_ROOT", str(tmp_path / "harvested-empty"))
    monkeypatch.setenv("CCC_SESSION_FTS_DAYS", "0")
    monkeypatch.setenv("CCC_SESSION_FTS_ALLOW_SCRATCH", "1")

    # Reset thread local and state
    if hasattr(session_fts._tls, "conn") and session_fts._tls.conn:
        session_fts._tls.conn.close()
        session_fts._tls.conn = None
    session_fts._last_sync_ts = 0.0

    for i in range(5):
        sid = f"session-{i:04d}"
        path = repo_dir / f"{sid}.jsonl"
        lines = [
            {"type": "user", "cwd": "/repo", "message": {"role": "user", "content": f"task number {i} kernel optimization"}},
            {"type": "assistant", "message": {"role": "assistant", "content": "done"}},
        ]
        path.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")

    parse_calls = []
    real_parse = session_fts._parse_file

    def spy_parse(args):
        parse_calls.append(args)
        return real_parse(args)

    monkeypatch.setattr(session_fts, "_parse_file", spy_parse)

    res1 = session_fts.search_sessions("kernel optimization", force_refresh=True)
    assert len(res1) == 5
    assert len(parse_calls) == 5, f"cold build should parse 5 files, got {len(parse_calls)}"

    parse_calls.clear()
    res2 = session_fts.search_sessions("kernel optimization", force_refresh=True)
    assert len(res2) == 5
    assert len(parse_calls) == 0, (
        f"second search re-parsed {len(parse_calls)} files; "
        "incremental (mtime, size) cache regressed"
    )

    parse_calls.clear()
    mod_path = repo_dir / "session-0002.jsonl"
    lines = [
        {"type": "user", "cwd": "/repo", "message": {"role": "user", "content": "updated task number 2 kernel optimization"}},
        {"type": "assistant", "message": {"role": "assistant", "content": "updated done"}},
    ]
    mod_path.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    os.utime(mod_path, None)

    res3 = session_fts.search_sessions("kernel optimization", force_refresh=True)
    assert len(res3) == 5
    assert len(parse_calls) == 1, (
        f"expected exactly 1 re-parse for 1 modified file, got {len(parse_calls)}"
    )


def test_session_fts_section_search_cost_is_independent_of_session_count(tmp_path, monkeypatch):
    """MEMO-FIX-21: long sessions add ssec section rows. A warm search must
    re-parse nothing and run a constant number of section queries (one, via
    the FTS index) however many long sessions exist; section_matches() for
    a page of results is one batched query, never one per sid."""
    _isolate_hermes_search_channel(monkeypatch)
    from ccc_server import session_fts

    monkeypatch.setenv("CCC_SESSION_FTS_DB", str(tmp_path / "session_fts.sqlite"))
    monkeypatch.setenv("CCC_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("CCC_CODEX_SESSIONS_ROOT", str(tmp_path / "codex"))
    monkeypatch.setenv("CCC_KIMI_SESSIONS_ROOT", str(tmp_path / "kimi-empty"))
    monkeypatch.setenv("CCC_GEMINI_TMP_ROOT", str(tmp_path / "gemini-empty"))
    monkeypatch.setenv("CCC_AGY_BRAIN_ROOTS", "")
    monkeypatch.setenv("CCC_CURSOR_PROJECTS_ROOT", str(tmp_path / "cursor-empty"))
    monkeypatch.setenv("CCC_DEVIN_TRANSCRIPTS_ROOT", str(tmp_path / "devin-empty"))
    monkeypatch.setenv("CCC_HARVESTED_ROOT", str(tmp_path / "harvested-empty"))
    monkeypatch.setenv("CCC_SESSION_FTS_DAYS", "0")
    monkeypatch.setenv("CCC_SESSION_FTS_ALLOW_SCRATCH", "1")
    monkeypatch.setenv("CCC_SESSION_FTS_EMBED", "0")
    if hasattr(session_fts._tls, "conn") and session_fts._tls.conn:
        session_fts._tls.conn.close()
    session_fts._tls.conn = None
    session_fts._last_sync_ts = 0.0

    filler = "routine refactor progress with nothing notable " * 30
    repo_dir = tmp_path / "projects" / "repo"
    repo_dir.mkdir(parents=True)
    sids = []
    for n in range(12):
        sid = f"long-{n:03d}"
        sids.append(sid)
        lines = []
        for i in range(1, 121):
            lines.append({"type": "user", "cwd": "/repo", "message": {"role": "user", "content": f"step {i}"}})
            extra = " the wombat ledger" if i == 60 else ""
            lines.append({"type": "assistant", "message": {"role": "assistant", "content": filler + extra}})
        (repo_dir / f"{sid}.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")

    session_fts.search_sessions("wombat ledger", force_refresh=True)
    conn = session_fts._get_connection()
    assert conn.execute("SELECT COUNT(DISTINCT sid) FROM ssec_map").fetchone()[0] == 12

    parse_calls = []
    monkeypatch.setattr(session_fts, "_parse_file", lambda a: parse_calls.append(a))
    stmts = []
    conn.set_trace_callback(stmts.append)
    try:
        res = session_fts.search_sessions("wombat ledger", limit=20, force_refresh=True)
        sec_queries = [q for q in stmts if "FROM ssec" in q]
        stmts.clear()
        matches = session_fts.section_matches("wombat ledger", sids)
        match_queries = [q for q in stmts if "FROM ssec" in q]
    finally:
        conn.set_trace_callback(None)

    assert parse_calls == []
    assert len(res) == 12
    assert len(sec_queries) == 1, sec_queries
    assert len(matches) == 12
    assert len(match_queries) == 1, match_queries


def test_session_fts_search_never_triggers_embedding_backfill_scan(tmp_path, monkeypatch):
    """_backfill_missing_embeddings() scans sdoc for sids missing a semb row --
    an O(corpus) query. It must only ever run from the background loop started
    by warm_start(), never from search_sessions() (the user-facing path),
    regardless of force_refresh. Guards the sdoc/semb backfill added for the
    'sessions indexed while Ollama was down never get embedded' bug."""
    from ccc_server import session_fts

    db_path = tmp_path / "session_fts.sqlite"
    projects_dir = tmp_path / "projects"
    repo_dir = projects_dir / "repo"
    repo_dir.mkdir(parents=True)

    monkeypatch.setenv("CCC_SESSION_FTS_DB", str(db_path))
    monkeypatch.setenv("CCC_PROJECTS_ROOT", str(projects_dir))
    monkeypatch.setenv("CCC_CODEX_SESSIONS_ROOT", str(tmp_path / "codex"))
    monkeypatch.setenv("CCC_KIMI_SESSIONS_ROOT", str(tmp_path / "kimi-empty"))
    monkeypatch.setenv("CCC_GEMINI_TMP_ROOT", str(tmp_path / "gemini-empty"))
    monkeypatch.setenv("CCC_AGY_BRAIN_ROOTS", "")
    monkeypatch.setenv("CCC_CURSOR_PROJECTS_ROOT", str(tmp_path / "cursor-empty"))
    monkeypatch.setenv("CCC_DEVIN_TRANSCRIPTS_ROOT", str(tmp_path / "devin-empty"))
    monkeypatch.setenv("CCC_HARVESTED_ROOT", str(tmp_path / "harvested-empty"))
    monkeypatch.setenv("CCC_SESSION_FTS_DAYS", "0")
    monkeypatch.setenv("CCC_SESSION_FTS_ALLOW_SCRATCH", "1")
    monkeypatch.setenv("CCC_SESSION_FTS_EMBED", "0")

    if hasattr(session_fts._tls, "conn") and session_fts._tls.conn:
        session_fts._tls.conn.close()
        session_fts._tls.conn = None
    session_fts._last_sync_ts = 0.0

    backfill_calls = []
    monkeypatch.setattr(
        session_fts, "_backfill_missing_embeddings",
        lambda conn: backfill_calls.append(1) or 0,
    )

    for i in range(3):
        sid = f"session-{i:04d}"
        path = repo_dir / f"{sid}.jsonl"
        lines = [
            {"type": "user", "cwd": "/repo", "message": {"role": "user", "content": f"task {i} nebula scan"}},
            {"type": "assistant", "message": {"role": "assistant", "content": "done"}},
        ]
        path.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")

    session_fts.search_sessions("nebula scan", force_refresh=True)
    session_fts.search_sessions("nebula scan", force_refresh=False)
    session_fts.search_sessions("nebula scan", force_refresh=True)

    assert backfill_calls == [], (
        f"search_sessions() triggered the embedding backfill scan {len(backfill_calls)} time(s); "
        "that O(corpus) scan must only run from the background loop started by warm_start()"
    )


def test_ship_graph_second_call_does_no_reparse_or_subprocesses(tmp_path, monkeypatch):
    """Calling ship_graph a second time re-parses nothing and spawns no per-row subprocesses."""
    import sqlite3
    from ccc_server import ship_graph

    db_path = tmp_path / "ship_graph.sqlite"
    wt_db_path = tmp_path / "queues.db"
    projects_dir = tmp_path / "projects"
    codex_dir = tmp_path / "codex"
    repo_dir = tmp_path / "repo"

    projects_dir.mkdir(parents=True)
    codex_dir.mkdir(parents=True)
    repo_dir.mkdir(parents=True)

    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo_dir, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo_dir, check=True)

    test_file = repo_dir / "index.js"
    test_file.write_text("console.log('init');", encoding="utf-8")
    subprocess.run(["git", "add", "index.js"], cwd=repo_dir, check=True)
    subprocess.run(["git", "commit", "-m", "feat(export): add csv export for dashboard tables"], cwd=repo_dir, check=True)

    commit_sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo_dir, check=True, capture_output=True, text=True).stdout.strip()

    with sqlite3.connect(wt_db_path) as wt_conn:
        wt_conn.execute("""
            CREATE TABLE items (
                ref TEXT PRIMARY KEY,
                project TEXT,
                number INTEGER,
                status TEXT,
                updated_at TEXT,
                item_json TEXT
            )
        """)
        item = {
            "title": "Add csv export for dashboard tables",
            "text": "Closed with commit",
            "resolution": {"commit": commit_sha},
        }
        wt_conn.execute(
            """INSERT INTO items (ref, project, number, status, updated_at, item_json)
               VALUES (?, ?, ?, ?, datetime('now'), ?)""",
            ("DASH-12", "DASH", 12, "closed", json.dumps(item)),
        )
        wt_conn.commit()

    repo_sessions_dir = projects_dir / "repo"
    repo_sessions_dir.mkdir(parents=True)
    session_file = repo_sessions_dir / "session-001.jsonl"
    lines = [
        {
            "type": "user",
            "cwd": str(repo_dir),
            "timestamp": "2026-09-20T10:00:00Z",
            "message": {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "content": f"[main {commit_sha[:7]}] feat(export): add csv export for dashboard tables\n 1 file changed",
                    }
                ],
            },
        },
    ]
    session_file.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")

    monkeypatch.setenv("CCC_SHIP_GRAPH_DB", str(db_path))
    monkeypatch.setenv("WATCHTOWER_DB", str(wt_db_path))
    monkeypatch.setenv("CCC_PROJECTS_ROOT", str(projects_dir))
    monkeypatch.setenv("CCC_CODEX_SESSIONS_ROOT", str(codex_dir))
    monkeypatch.setenv("CCC_KIMI_SESSIONS_ROOT", str(tmp_path / "kimi-empty"))
    monkeypatch.setenv("CCC_GEMINI_TMP_ROOT", str(tmp_path / "gemini-empty"))
    monkeypatch.setenv("CCC_AGY_BRAIN_ROOTS", "")
    monkeypatch.setenv("CCC_CURSOR_PROJECTS_ROOT", str(tmp_path / "cursor-empty"))
    monkeypatch.setenv("CCC_DEVIN_TRANSCRIPTS_ROOT", str(tmp_path / "devin-empty"))
    monkeypatch.setenv("CCC_HARVESTED_ROOT", str(tmp_path / "harvested-empty"))
    monkeypatch.setenv("CCC_SHIP_GRAPH_DAYS", "45")
    monkeypatch.setenv("CCC_SHIP_GRAPH_REPOS", str(repo_dir))

    if hasattr(ship_graph._tls, "conn") and ship_graph._tls.conn:
        try:
            ship_graph._tls.conn.close()
        except Exception:
            pass
        ship_graph._tls.conn = None
    ship_graph._last_sync_ts = 0.0

    parse_calls = []
    real_parse = ship_graph._parse_transcript

    def spy_parse(args):
        parse_calls.append(args)
        return real_parse(args)

    monkeypatch.setattr(ship_graph, "_parse_transcript", spy_parse)

    subprocess_calls = []
    real_run = subprocess.run
    real_popen = subprocess.Popen

    def spy_run(*args, **kwargs):
        subprocess_calls.append(args)
        return real_run(*args, **kwargs)

    def spy_popen(*args, **kwargs):
        subprocess_calls.append(args)
        return real_popen(*args, **kwargs)

    monkeypatch.setattr(subprocess, "run", spy_run)
    monkeypatch.setattr(subprocess, "Popen", spy_popen)

    # First call builds the graph
    res1 = ship_graph.is_shipped("Did we add csv export for dashboard tables?")
    assert res1["shipped"] is True
    assert len(parse_calls) == 1, f"Cold run should parse 1 transcript, got {len(parse_calls)}"

    # Clear spies for warm call
    parse_calls.clear()
    subprocess_calls.clear()
    # Force freshness check to exercise incremental checks
    ship_graph._last_sync_ts = 0.0

    res2 = ship_graph.is_shipped("Did we add csv export for dashboard tables?")
    assert res2["shipped"] is True
    assert len(parse_calls) == 0, (
        f"Warm run re-parsed {len(parse_calls)} transcripts; incremental (mtime, size) cache regressed"
    )
    # The fast head check reads .git/HEAD and refs directly; no subprocesses per row or git log should be spawned
    git_log_calls = [c for c in subprocess_calls if any("log" in str(arg) for arg in c)]
    assert len(git_log_calls) == 0, (
        f"Warm run spawned git log subprocesses: {git_log_calls}"
    )
    assert len(subprocess_calls) == 0, (
        f"Warm run spawned subprocesses: {subprocess_calls}"
    )


def test_ship_graph_is_shipped_spawns_no_fetch_or_ls_remote(tmp_path, monkeypatch):
    """MEMORY-6 (multi-machine S1): origin freshness is kept warm by a
    background thread (_run_origin_freshness_loop), started only from
    warm_start() -- never from the is_shipped() request path. Even with a
    repo overdue for a freshness check (fetched_at is unset), a request-path
    call must spawn zero `git fetch`/`git ls-remote` subprocesses of its own."""
    import sqlite3
    from ccc_server import ship_graph

    db_path = tmp_path / "ship_graph.sqlite"
    wt_db_path = tmp_path / "queues.db"
    projects_dir = tmp_path / "projects"
    codex_dir = tmp_path / "codex"
    repo_dir = tmp_path / "repo"

    projects_dir.mkdir(parents=True)
    codex_dir.mkdir(parents=True)
    repo_dir.mkdir(parents=True)

    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo_dir, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo_dir, check=True)

    test_file = repo_dir / "index.js"
    test_file.write_text("console.log('init');", encoding="utf-8")
    subprocess.run(["git", "add", "index.js"], cwd=repo_dir, check=True)
    subprocess.run(["git", "commit", "-m", "feat(export): add csv export for dashboard tables"], cwd=repo_dir, check=True)

    with sqlite3.connect(wt_db_path) as wt_conn:
        wt_conn.execute("""
            CREATE TABLE items (
                ref TEXT PRIMARY KEY, project TEXT, number INTEGER,
                status TEXT, updated_at TEXT, item_json TEXT
            )
        """)
        wt_conn.commit()

    monkeypatch.setenv("CCC_SHIP_GRAPH_DB", str(db_path))
    monkeypatch.setenv("WATCHTOWER_DB", str(wt_db_path))
    monkeypatch.setenv("CCC_PROJECTS_ROOT", str(projects_dir))
    monkeypatch.setenv("CCC_CODEX_SESSIONS_ROOT", str(codex_dir))
    monkeypatch.setenv("CCC_KIMI_SESSIONS_ROOT", str(tmp_path / "kimi-empty"))
    monkeypatch.setenv("CCC_GEMINI_TMP_ROOT", str(tmp_path / "gemini-empty"))
    monkeypatch.setenv("CCC_AGY_BRAIN_ROOTS", "")
    monkeypatch.setenv("CCC_CURSOR_PROJECTS_ROOT", str(tmp_path / "cursor-empty"))
    monkeypatch.setenv("CCC_DEVIN_TRANSCRIPTS_ROOT", str(tmp_path / "devin-empty"))
    monkeypatch.setenv("CCC_HARVESTED_ROOT", str(tmp_path / "harvested-empty"))
    monkeypatch.setenv("CCC_SHIP_GRAPH_DAYS", "45")
    monkeypatch.setenv("CCC_SHIP_GRAPH_REPOS", str(repo_dir))

    if hasattr(ship_graph._tls, "conn") and ship_graph._tls.conn:
        try:
            ship_graph._tls.conn.close()
        except Exception:
            pass
        ship_graph._tls.conn = None
    ship_graph._last_sync_ts = 0.0

    # Cold call builds the graph (repos.fetched_at is left at its default 0
    # -- every repo starts "overdue" for a freshness check).
    ship_graph.is_shipped("Did we add csv export for dashboard tables?")

    subprocess_calls = []
    real_run = subprocess.run

    def spy_run(*args, **kwargs):
        subprocess_calls.append(args)
        return real_run(*args, **kwargs)

    monkeypatch.setattr(subprocess, "run", spy_run)
    ship_graph.is_shipped("Did we add csv export for dashboard tables?")

    fetch_or_ls_remote = [
        c for c in subprocess_calls
        if any(isinstance(arg, list) and ("fetch" in arg or "ls-remote" in arg) for arg in c)
    ]
    assert fetch_or_ls_remote == [], (
        f"is_shipped() request path spawned fetch/ls-remote: {fetch_or_ls_remote}"
    )


def test_memory_recall_warm_call_spawns_no_subprocesses(tmp_path, monkeypatch):
    """ccc_server.memory_api.recall() joins two already-synced tables; a warm
    repeat call (within the 5s sync TTL) must spawn zero subprocesses — the
    ticket's explicit "no per-row subprocess" requirement for the recall path."""
    import sqlite3
    from ccc_server import memory_api, session_fts, ship_graph

    ship_db = tmp_path / "ship_graph.sqlite"
    fts_db = tmp_path / "session_fts.sqlite"
    wt_db_path = tmp_path / "queues.db"
    projects_dir = tmp_path / "projects"
    codex_dir = tmp_path / "codex"
    repo_dir = tmp_path / "widget-repo"

    projects_dir.mkdir(parents=True)
    codex_dir.mkdir(parents=True)
    repo_dir.mkdir(parents=True)

    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo_dir, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo_dir, check=True)
    (repo_dir / "app.py").write_text("# initial", encoding="utf-8")
    subprocess.run(["git", "add", "app.py"], cwd=repo_dir, check=True)
    subprocess.run(
        ["git", "commit", "-m", "feat(widgets): add confetti animation"],
        cwd=repo_dir, check=True,
    )
    commit_sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo_dir, check=True, capture_output=True, text=True,
    ).stdout.strip()

    session_dir = projects_dir / "widget-repo"
    session_dir.mkdir(parents=True)
    session_file = session_dir / "session-abc.jsonl"
    lines = [
        {
            "type": "user",
            "cwd": str(repo_dir),
            "timestamp": "2026-09-20T10:00:00Z",
            "message": {"role": "user", "content": "add a confetti animation on save"},
        },
        {
            "type": "assistant",
            "cwd": str(repo_dir),
            "timestamp": "2026-09-20T10:01:00Z",
            "message": {
                "role": "assistant",
                "content": f"Done — [main {commit_sha[:7]}] feat(widgets): add confetti animation",
            },
        },
    ]
    session_file.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")

    _isolate_hermes_search_channel(monkeypatch)
    monkeypatch.setenv("CCC_SHIP_GRAPH_DB", str(ship_db))
    monkeypatch.setenv("WATCHTOWER_DB", str(wt_db_path))
    monkeypatch.setenv("CCC_PROJECTS_ROOT", str(projects_dir))
    monkeypatch.setenv("CCC_CODEX_SESSIONS_ROOT", str(codex_dir))
    monkeypatch.setenv("CCC_KIMI_SESSIONS_ROOT", str(tmp_path / "kimi-empty"))
    monkeypatch.setenv("CCC_GEMINI_TMP_ROOT", str(tmp_path / "gemini-empty"))
    monkeypatch.setenv("CCC_AGY_BRAIN_ROOTS", "")
    monkeypatch.setenv("CCC_CURSOR_PROJECTS_ROOT", str(tmp_path / "cursor-empty"))
    monkeypatch.setenv("CCC_DEVIN_TRANSCRIPTS_ROOT", str(tmp_path / "devin-empty"))
    monkeypatch.setenv("CCC_HARVESTED_ROOT", str(tmp_path / "harvested-empty"))
    monkeypatch.setenv("CCC_SHIP_GRAPH_DAYS", "0")
    monkeypatch.setenv("CCC_SHIP_GRAPH_REPOS", str(repo_dir))
    monkeypatch.setenv("CCC_SESSION_FTS_DB", str(fts_db))
    monkeypatch.setenv("CCC_SESSION_FTS_DAYS", "0")
    monkeypatch.setenv("CCC_SESSION_FTS_ALLOW_SCRATCH", "1")

    for mod in (ship_graph, session_fts):
        if hasattr(mod._tls, "conn") and mod._tls.conn:
            try:
                mod._tls.conn.close()
            except Exception:
                pass
            mod._tls.conn = None
    ship_graph._last_sync_ts = 0.0
    session_fts._last_sync_ts = 0.0
    # ship_graph.search_sessions() re-ranks a *separate* dynamically-loaded
    # copy of session_fts (see _get_base_search_sessions) with its own TTL
    # clock; an earlier test's warm copy would otherwise skip syncing this
    # test's fixture data. Force a fresh copy so the cold call below actually
    # syncs.
    ship_graph._base_search_sessions = None

    # Cold call: allowed to sync (spawn git log, parse the transcript, etc).
    cold = memory_api.recall("confetti animation", limit=10)
    assert cold["results"], "expected at least one hit to enrich"

    # Pin the warm window inside the sync TTL. On a loaded host the cold call
    # can finish >5s after it stamped _last_sync_ts, so the "warm" calls would
    # legitimately re-sync (CCC-676). The TTL value isn't what this test
    # measures; the warm path's fork count is. That includes the separately
    # loaded session_fts copy ship_graph re-ranks with.
    monkeypatch.setattr(ship_graph, "_SYNC_TTL", 3600.0)
    monkeypatch.setattr(session_fts, "_SYNC_TTL", 3600.0)
    base_globals = getattr(ship_graph._get_base_search_sessions(), "__globals__", {})
    if "_SYNC_TTL" in base_globals:
        monkeypatch.setitem(base_globals, "_SYNC_TTL", 3600.0)

    subprocess_calls, record = _window_fork_recorder()
    real_run = subprocess.run
    real_popen = subprocess.Popen

    def spy_run(*args, **kwargs):
        record(args)
        return real_run(*args, **kwargs)

    def spy_popen(*args, **kwargs):
        record(args)
        return real_popen(*args, **kwargs)

    monkeypatch.setattr(subprocess, "run", spy_run)
    monkeypatch.setattr(subprocess, "Popen", spy_popen)

    # Warm repeat calls (within the sync TTL) must not spawn anything,
    # and must keep returning the same enriched result.
    for _ in range(5):
        warm = memory_api.recall("confetti animation", limit=10)
        assert warm == cold, "warm recall() result drifted from the cold call"

    assert len(subprocess_calls) == 0, (
        f"Warm recall() calls spawned subprocesses: {subprocess_calls}"
    )


def test_session_fts_embeddings_warm_search_does_no_reembed(tmp_path, monkeypatch):
    """MEMO-FIX-4: the optional local-embeddings channel must follow the same
    (mtime, size) incremental gate as the FTS index — a warm search over
    unchanged transcripts must not re-embed any session, and a single changed
    transcript must re-embed only that session, not the whole corpus."""
    from ccc_server import session_fts

    db_path = tmp_path / "session_fts.sqlite"
    projects_dir = tmp_path / "projects"
    repo_dir = projects_dir / "repo"
    repo_dir.mkdir(parents=True)

    monkeypatch.setenv("CCC_SESSION_FTS_DB", str(db_path))
    monkeypatch.setenv("CCC_PROJECTS_ROOT", str(projects_dir))
    monkeypatch.setenv("CCC_CODEX_SESSIONS_ROOT", str(tmp_path / "codex"))
    monkeypatch.setenv("CCC_KIMI_SESSIONS_ROOT", str(tmp_path / "kimi-empty"))
    monkeypatch.setenv("CCC_GEMINI_TMP_ROOT", str(tmp_path / "gemini-empty"))
    monkeypatch.setenv("CCC_AGY_BRAIN_ROOTS", "")
    monkeypatch.setenv("CCC_CURSOR_PROJECTS_ROOT", str(tmp_path / "cursor-empty"))
    # CCC-272: unisolated, a live Devin session on the host grows between
    # the two searches and is (correctly) re-embedded, flaking the bound.
    monkeypatch.setenv("CCC_DEVIN_TRANSCRIPTS_ROOT", str(tmp_path / "devin-empty"))
    monkeypatch.setenv("CCC_HARVESTED_ROOT", str(tmp_path / "harvested-empty"))
    monkeypatch.setenv("CCC_SESSION_FTS_DAYS", "0")
    monkeypatch.setenv("CCC_SESSION_FTS_ALLOW_SCRATCH", "1")
    monkeypatch.setenv("CCC_SESSION_FTS_EMBED", "1")

    if hasattr(session_fts._tls, "conn") and session_fts._tls.conn:
        session_fts._tls.conn.close()
        session_fts._tls.conn = None
    session_fts._last_sync_ts = 0.0
    session_fts._ollama_state["ts"] = 0.0
    session_fts._ollama_state["ok"] = False
    session_fts._vec_cache["sids"] = []
    session_fts._vec_cache["vecs"] = []
    session_fts._vec_cache["sig"] = None

    monkeypatch.setattr(session_fts, "_ollama_available", lambda: True)

    doc_embed_calls = []

    def counting_embed(texts, batch=32, timeout=None):
        if texts and texts[0].startswith("search_document: "):
            doc_embed_calls.append(len(texts))
        return [[1.0, 0.0] for _ in texts]

    monkeypatch.setattr(session_fts, "_embed_texts", counting_embed)

    for i in range(20):
        sid = f"session-{i:04d}"
        path = repo_dir / f"{sid}.jsonl"
        lines = [
            {"type": "user", "cwd": "/repo", "message": {"role": "user", "content": f"task number {i} kernel optimization"}},
            {"type": "assistant", "message": {"role": "assistant", "content": "done"}},
        ]
        path.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")

    session_fts.search_sessions("kernel optimization", force_refresh=True)
    assert len(doc_embed_calls) == 1, f"cold build should embed documents in one batch, got {doc_embed_calls}"

    doc_embed_calls.clear()
    session_fts.search_sessions("kernel optimization", force_refresh=True)
    assert doc_embed_calls == [], (
        f"warm search re-embedded {doc_embed_calls}; incremental (mtime, size) embedding cache regressed"
    )

    doc_embed_calls.clear()
    mod_path = repo_dir / "session-0002.jsonl"
    lines = [
        {"type": "user", "cwd": "/repo", "message": {"role": "user", "content": "updated task number 2 kernel optimization"}},
        {"type": "assistant", "message": {"role": "assistant", "content": "updated done"}},
    ]
    mod_path.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    os.utime(mod_path, None)

    session_fts.search_sessions("kernel optimization", force_refresh=True)
    assert len(doc_embed_calls) == 1, f"expected one re-embed batch for the 1 modified file, got {doc_embed_calls}"
    assert doc_embed_calls[0] == 1, (
        f"re-embedding 1 changed session should embed 1 chunk (its card), not the whole 20-session corpus: {doc_embed_calls}"
    )


def test_recall_path_search_does_not_block_on_document_embedding(tmp_path, monkeypatch):
    """MEMO-FIX-13: measured live, a cold Ollama model-load takes ~10s vs
    ~0.05s warm. recall() -> ship_graph.search_sessions() ->
    session_fts.search_sessions() runs with force_refresh=False -- the real
    request-thread path -- so a newly-changed transcript's document
    embedding (a side effect of sync) must be handed to a background thread,
    never awaited inline, or every recall() call after a restart eats the
    full cold-load time."""
    _isolate_hermes_search_channel(monkeypatch)
    from ccc_server import session_fts

    db_path = tmp_path / "session_fts.sqlite"
    projects_dir = tmp_path / "projects"
    repo_dir = projects_dir / "repo"
    repo_dir.mkdir(parents=True)

    monkeypatch.setenv("CCC_SESSION_FTS_DB", str(db_path))
    monkeypatch.setenv("CCC_PROJECTS_ROOT", str(projects_dir))
    monkeypatch.setenv("CCC_CODEX_SESSIONS_ROOT", str(tmp_path / "codex"))
    monkeypatch.setenv("CCC_KIMI_SESSIONS_ROOT", str(tmp_path / "kimi-empty"))
    monkeypatch.setenv("CCC_GEMINI_TMP_ROOT", str(tmp_path / "gemini-empty"))
    monkeypatch.setenv("CCC_AGY_BRAIN_ROOTS", "")
    monkeypatch.setenv("CCC_CURSOR_PROJECTS_ROOT", str(tmp_path / "cursor-empty"))
    monkeypatch.setenv("CCC_DEVIN_TRANSCRIPTS_ROOT", str(tmp_path / "devin-empty"))
    monkeypatch.setenv("CCC_HARVESTED_ROOT", str(tmp_path / "harvested-empty"))
    monkeypatch.setenv("CCC_SESSION_FTS_DAYS", "0")
    monkeypatch.setenv("CCC_SESSION_FTS_ALLOW_SCRATCH", "1")
    monkeypatch.setenv("CCC_SESSION_FTS_EMBED", "1")

    if hasattr(session_fts._tls, "conn") and session_fts._tls.conn:
        session_fts._tls.conn.close()
        session_fts._tls.conn = None
    session_fts._last_sync_ts = 0.0
    session_fts._ollama_state["ts"] = 0.0
    session_fts._ollama_state["ok"] = False
    session_fts._vec_cache["sids"] = []
    session_fts._vec_cache["vecs"] = []
    session_fts._vec_cache["sig"] = None

    monkeypatch.setattr(session_fts, "_ollama_available", lambda: True)

    embed_started = threading.Event()
    release_embed = threading.Event()

    def slow_embed(texts, batch=32, timeout=None):
        embed_started.set()
        # Stands in for a cold Ollama model-load. If this ever runs on the
        # request thread, search_sessions() below blocks on it and the
        # test's elapsed-time assertion fails.
        release_embed.wait(timeout=5)
        return [[1.0, 0.0] for _ in texts]

    monkeypatch.setattr(session_fts, "_embed_texts", slow_embed)

    path = repo_dir / "session-0000.jsonl"
    lines = [
        {"type": "user", "cwd": "/repo", "message": {"role": "user", "content": "kernel optimization task"}},
        {"type": "assistant", "message": {"role": "assistant", "content": "done"}},
    ]
    path.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")

    try:
        start = time.monotonic()
        results = session_fts.search_sessions("kernel optimization")  # force_refresh=False
        elapsed = time.monotonic() - start

        assert results, "FTS should still return the newly-indexed session"
        assert elapsed < 2.0, (
            f"search_sessions(force_refresh=False) took {elapsed:.2f}s -- document "
            "embedding must be backgrounded, not awaited on the request thread"
        )
        assert embed_started.wait(timeout=2.0), "embedding should still happen, just off the request thread"
    finally:
        release_embed.set()


def test_vector_rank_caps_query_embed_to_short_timeout(monkeypatch):
    """MEMO-FIX-13: the per-query embed in _vector_rank() must run
    synchronously on the request thread (it has to, to rank *this* call's
    results) -- so unlike document embedding, it can't be backgrounded.
    It must instead ask for a short timeout so a cold Ollama model-load
    (measured ~10s) degrades this one call to FTS-only instead of blocking
    recall() for the full model-load time."""
    from ccc_server import session_fts

    session_fts._vec_cache["sids"] = ["sid-a"]
    session_fts._vec_cache["vecs"] = [[1.0, 0.0]]
    try:
        seen = {}

        def fake_embed(texts, batch=32, timeout=None):
            seen["timeout"] = timeout
            return [[1.0, 0.0]]

        monkeypatch.setattr(session_fts, "_embed_texts", fake_embed)
        session_fts._vector_rank("some query", 10)

        assert seen.get("timeout") == session_fts._QUERY_EMBED_TIMEOUT
        assert seen["timeout"] < session_fts._EMBED_TIMEOUT, (
            "query-time embed must use a short budget, not the full document-embedding timeout"
        )
    finally:
        session_fts._vec_cache["sids"] = []
        session_fts._vec_cache["vecs"] = []
        session_fts._vec_cache["sig"] = None


def test_decision_extraction_warm_scan_does_no_reparse_or_subprocesses(tmp_path, monkeypatch):
    """MEMO-FIX-7: the nightly decision-extraction scan must follow the same
    (mtime, size) incremental gate as ship_graph -- a warm run over
    unchanged transcripts re-parses nothing and spawns no subprocesses."""
    from ccc_server import decision_extraction as dex

    db_path = tmp_path / "decisions.sqlite"
    projects_dir = tmp_path / "projects"
    codex_dir = tmp_path / "codex"
    repo_sessions_dir = projects_dir / "repo"
    repo_sessions_dir.mkdir(parents=True)
    codex_dir.mkdir(parents=True)

    monkeypatch.setenv("CCC_DECISIONS_DB", str(db_path))
    monkeypatch.setenv("CCC_PROJECTS_ROOT", str(projects_dir))
    monkeypatch.setenv("CCC_CODEX_SESSIONS_ROOT", str(codex_dir))
    dex._reset_connection_for_tests()

    session_file = repo_sessions_dir / "session-001.jsonl"
    session_file.write_text(json.dumps({
        "type": "user",
        "cwd": str(repo_sessions_dir),
        "timestamp": "2026-09-20T10:00:00Z",
        "message": {"role": "user", "content": "We decided to ship the retry button behind a flag."},
    }) + "\n", encoding="utf-8")

    parse_calls = []
    real_extract = dex.extract_decisions_from_file

    def spy_extract(path, engine):
        parse_calls.append(path)
        return real_extract(path, engine=engine)

    monkeypatch.setattr(dex, "extract_decisions_from_file", spy_extract)

    subprocess_calls = []
    real_run = subprocess.run
    real_popen = subprocess.Popen

    def spy_run(*args, **kwargs):
        subprocess_calls.append(args)
        return real_run(*args, **kwargs)

    def spy_popen(*args, **kwargs):
        subprocess_calls.append(args)
        return real_popen(*args, **kwargs)

    monkeypatch.setattr(subprocess, "run", spy_run)
    monkeypatch.setattr(subprocess, "Popen", spy_popen)

    rec1 = dex.run_once()
    assert rec1["new_decisions"] == 1
    assert len(parse_calls) == 1, f"Cold run should parse 1 transcript, got {len(parse_calls)}"

    parse_calls.clear()
    subprocess_calls.clear()

    rec2 = dex.run_once()
    assert rec2["scanned"] == 0
    assert len(parse_calls) == 0, (
        f"Warm run re-parsed {len(parse_calls)} transcripts; incremental (mtime, size) cache regressed"
    )
    assert len(subprocess_calls) == 0, f"Warm run spawned subprocesses: {subprocess_calls}"

    dex._reset_connection_for_tests()


def test_sidebar_recall_search_never_spawns_a_subprocess(tmp_path, monkeypatch):
    """/api/search-recall-sessions (MEMO-FIX-15, re-pointed at session_fts by
    MEMO-FIX-19) must behave identically whether a third-party memory CLI is
    installed on PATH or not: this is an in-process, indexed lookup
    (ccc_server/recent_search.py -> ccc_server/session_fts.py), never a
    subprocess call. Guard against a regression that reintroduces a shell-out
    on this path — with or without that binary on PATH, zero forks either way."""
    _isolate_hermes_search_channel(monkeypatch)
    from ccc_server import session_fts

    db_path = tmp_path / "session_fts.sqlite"
    projects_dir = tmp_path / "projects"
    session_dir = projects_dir / "repo"
    session_dir.mkdir(parents=True)
    (session_dir / "550e8400-e29b-41d4-a716-446655440000.jsonl").write_text(
        json.dumps({
            "type": "user",
            "cwd": str(session_dir),
            "message": {"role": "user", "content": "discuss the memo fix worker rollout"},
        }) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("CCC_SESSION_FTS_DB", str(db_path))
    monkeypatch.setenv("CCC_PROJECTS_ROOT", str(projects_dir))
    monkeypatch.setenv("CCC_CODEX_SESSIONS_ROOT", str(tmp_path / "codex-empty"))
    monkeypatch.setenv("CCC_KIMI_SESSIONS_ROOT", str(tmp_path / "kimi-empty"))
    monkeypatch.setenv("CCC_GEMINI_TMP_ROOT", str(tmp_path / "gemini-empty"))
    monkeypatch.setenv("CCC_AGY_BRAIN_ROOTS", "")
    monkeypatch.setenv("CCC_CURSOR_PROJECTS_ROOT", str(tmp_path / "cursor-empty"))
    monkeypatch.setenv("CCC_DEVIN_TRANSCRIPTS_ROOT", str(tmp_path / "devin-empty"))
    monkeypatch.setenv("CCC_HARVESTED_ROOT", str(tmp_path / "harvested-empty"))
    monkeypatch.setenv("CCC_SESSION_FTS_DAYS", "0")
    monkeypatch.setenv("CCC_SESSION_FTS_ALLOW_SCRATCH", "1")
    monkeypatch.setenv("CCC_SESSION_FTS_EMBED", "0")
    if hasattr(session_fts._tls, "conn") and session_fts._tls.conn:
        session_fts._tls.conn.close()
        session_fts._tls.conn = None
    session_fts._last_sync_ts = 0.0

    def boom(*a, **k):  # pragma: no cover - only runs on regression
        raise AssertionError(f"sidebar recall search forked a subprocess: {a!r}")

    monkeypatch.setattr(subprocess, "run", boom)
    monkeypatch.setattr(subprocess, "Popen", boom)
    monkeypatch.setattr(subprocess, "check_output", boom)

    # Third-party memory CLI "absent": no such binary resolvable on PATH.
    monkeypatch.setenv("PATH", str(tmp_path / "empty-bin"))
    out_absent = server.search_recent_sessions("memo fix worker", days=2, limit=5)
    assert len(out_absent["results"]) == 1

    # Third-party memory CLI "present": a fake binary sits on PATH. The result
    # and the zero-subprocess guarantee must not change either way.
    fake_bin = tmp_path / "fake-bin"
    fake_bin.mkdir()
    fake_brain = fake_bin / "brain"
    fake_brain.write_text("#!/bin/sh\necho '{\"results\": []}'\n", encoding="utf-8")
    fake_brain.chmod(0o755)
    monkeypatch.setenv("PATH", str(fake_bin))
    out_present = server.search_recent_sessions("memo fix worker", days=2, limit=5)
    assert out_present == out_absent


def _session_fts_perf_env(tmp_path, monkeypatch, n_docs=300):
    """MEMO-FIX-19 fixture: a warm session_fts corpus large enough that an
    O(corpus) regression on the two sidebar-search endpoints would show up as
    a real slowdown or a growing SQL call count, not just wrong results."""
    from ccc_server import session_fts, ship_graph

    projects_dir = tmp_path / "projects"
    repo_dir = projects_dir / "repo"
    repo_dir.mkdir(parents=True)
    monkeypatch.setenv("CCC_SESSION_FTS_DB", str(tmp_path / "session_fts.sqlite"))
    # search_sessions_enriched()'s lineage collapsing (MEMO-FIX-lineage) reads
    # continuation_origin from ship_graph's own DB -- point it at an isolated
    # file too, or it falls through to the real ~/.claude/command-center one.
    monkeypatch.setenv("CCC_SHIP_GRAPH_DB", str(tmp_path / "ship_graph.sqlite"))
    monkeypatch.setenv("CCC_PROJECTS_ROOT", str(projects_dir))
    monkeypatch.setenv("CCC_CODEX_SESSIONS_ROOT", str(tmp_path / "codex-empty"))
    monkeypatch.setenv("CCC_KIMI_SESSIONS_ROOT", str(tmp_path / "kimi-empty"))
    monkeypatch.setenv("CCC_GEMINI_TMP_ROOT", str(tmp_path / "gemini-empty"))
    monkeypatch.setenv("CCC_AGY_BRAIN_ROOTS", "")
    monkeypatch.setenv("CCC_CURSOR_PROJECTS_ROOT", str(tmp_path / "cursor-empty"))
    monkeypatch.setenv("CCC_DEVIN_TRANSCRIPTS_ROOT", str(tmp_path / "devin-empty"))
    monkeypatch.setenv("CCC_HARVESTED_ROOT", str(tmp_path / "harvested-empty"))
    monkeypatch.setenv("CCC_SESSION_FTS_DAYS", "0")
    monkeypatch.setenv("CCC_SESSION_FTS_ALLOW_SCRATCH", "1")
    monkeypatch.setenv("CCC_SESSION_FTS_EMBED", "0")
    # Session search also ranks hits from Hermes' messages_fts and enriches
    # Hermes sids from the host's real ~/.hermes/state.db (+ profile DBs).
    # On a box running the gateway that DB is hundreds of MB and constantly
    # written, so a cold first keystroke paid for an FTS scan of it (0.69s
    # vs a 0.5s bound) -- timing the host, not the code. Point both at
    # files that don't exist so the Hermes channel short-circuits.
    hermes_home = tmp_path / ".hermes"
    monkeypatch.setattr(server, "HERMES_STATE_DB", hermes_home / "state.db")
    monkeypatch.setattr(server, "HERMES_PROFILES_DIR", hermes_home / "profiles")
    for mod in (session_fts, ship_graph):
        if hasattr(mod._tls, "conn") and mod._tls.conn:
            mod._tls.conn.close()
            mod._tls.conn = None
    session_fts._last_sync_ts = 0.0
    ship_graph._last_sync_ts = 0.0

    for i in range(n_docs):
        sid = f"perf-session-{i:05d}"
        lines = [{
            "type": "user", "cwd": str(repo_dir),
            "message": {"role": "user", "content": f"task {i} the quarterly rollout deadline"},
        }]
        (repo_dir / f"{sid}.jsonl").write_text(
            "\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8"
        )
    # Warm the index once so the timed/counted calls below hit steady state,
    # not the one-time cold-start build.
    session_fts.search_sessions("quarterly rollout", force_refresh=True)
    return session_fts


def test_search_history_endpoint_keystrokes_do_not_reparse_or_fork(tmp_path, monkeypatch):
    """/api/search-history (session_fts-backed since MEMO-FIX-19) simulates
    typing a query character-by-character: each keystroke re-runs the search,
    but none may re-parse an already-indexed transcript or spawn a subprocess
    -- that's the whole point of moving off a per-keystroke shell-out."""
    session_fts = _session_fts_perf_env(tmp_path, monkeypatch)

    parse_calls = []
    real_parse = session_fts._parse_file
    monkeypatch.setattr(session_fts, "_parse_file", lambda a: (parse_calls.append(a), real_parse(a))[1])

    def boom(*a, **k):  # pragma: no cover - only runs on regression
        raise AssertionError(f"search-history forked a subprocess: {a!r}")

    monkeypatch.setattr(subprocess, "run", boom)
    monkeypatch.setattr(subprocess, "Popen", boom)
    monkeypatch.setattr(subprocess, "check_output", boom)

    prefixes = ["q", "qu", "qua", "quar", "quart", "quarterly", "quarterly rollout"]
    for prefix in prefixes:
        out = server.search_conversation_history(prefix, limit=20)
        assert "error" not in out, out

    assert parse_calls == [], (
        f"search-history re-parsed {len(parse_calls)} already-indexed transcripts "
        "across a simulated keystroke sequence"
    )


def test_search_recall_sessions_endpoint_keystrokes_do_not_reparse_or_fork(tmp_path, monkeypatch):
    """/api/search-recall-sessions, same guarantee as above for the sidebar's
    other search channel (ccc_server/recent_search.py -> session_fts)."""
    session_fts = _session_fts_perf_env(tmp_path, monkeypatch)

    parse_calls = []
    real_parse = session_fts._parse_file
    monkeypatch.setattr(session_fts, "_parse_file", lambda a: (parse_calls.append(a), real_parse(a))[1])

    def boom(*a, **k):  # pragma: no cover - only runs on regression
        raise AssertionError(f"search-recall-sessions forked a subprocess: {a!r}")

    monkeypatch.setattr(subprocess, "run", boom)
    monkeypatch.setattr(subprocess, "Popen", boom)
    monkeypatch.setattr(subprocess, "check_output", boom)

    for prefix in ["q", "qu", "qua", "quarterly", "quarterly rollout"]:
        out = server.search_recent_sessions(prefix, days=30, limit=20)
        assert isinstance(out.get("results"), list)

    assert parse_calls == [], (
        f"search-recall-sessions re-parsed {len(parse_calls)} already-indexed transcripts "
        "across a simulated keystroke sequence"
    )


def test_search_sessions_enriched_keystroke_latency_is_bounded(tmp_path, monkeypatch):
    """MEMO-FIX-19: enrichment (cwd/engine/snippet lookups) adds SQL work on
    top of session_fts's own BM25 query -- it must stay a handful of batched,
    indexed queries (see _meta_for_sids / _snippet_for_sids / _plain_snippets),
    not scale with corpus size. Measures real latency against a corpus sized
    close to the production one (~2.8k sessions) mentioned in the MEMO-FIX-19
    ticket, scaled down for CI runtime while still being big enough that an
    O(corpus) regression would blow the budget."""
    session_fts = _session_fts_perf_env(tmp_path, monkeypatch, n_docs=800)

    durations = []
    for prefix in ["q", "qu", "qua", "quarterly rollout deadline"]:
        t0 = time.time()
        out = session_fts.search_sessions_enriched(prefix, limit=20)
        durations.append(time.time() - t0)
        assert isinstance(out, list)

    assert max(durations) < 0.5, (
        f"search_sessions_enriched took {max(durations):.3f}s against an 800-session "
        "corpus -- likely scanning per-hit instead of batching"
    )


def test_lineage_spawn_edges_cached_by_mtime_size(tmp_path, monkeypatch):
    """MEMO-FIX-lineage: session-graph.json accumulates one entry per spawn
    ever made (hundreds of KB on a machine with months of history) and
    collapse_chain_hits() can run once per sidebar keystroke via
    search_sessions_enriched() -- it must not re-parse the file on every
    call, only when a spawn actually changes it (see lineage._spawn_edges_cache)."""
    from ccc_server import lineage

    lineage._spawn_edges_cache.update(path=None, mtime=None, size=None, parent_of={}, children_of={})
    graph_path = str(tmp_path / "session-graph.json")
    with open(graph_path, "w", encoding="utf-8") as f:
        json.dump({"edges": [{
            "parent": "orch-1", "child": "child-1", "source": "test",
            "engine": "claude", "resumable": True, "name": "", "model": "",
        }]}, f)

    parse_calls = []
    real_load = lineage.json.load
    monkeypatch.setattr(lineage.json, "load", lambda fh: (parse_calls.append(1), real_load(fh))[1])

    for _ in range(5):
        assert lineage.spawn_parent_of("child-1", path=graph_path) == "orch-1"
    assert len(parse_calls) == 1, (
        f"session-graph.json was re-parsed {len(parse_calls)} times across 5 calls against an "
        "unchanged file -- collapse_chain_hits()/spawn_parent_of() can run once per keystroke"
    )


def _assert_reader_not_blocked_by_open_writer(connect, db_path, init_db, table):
    """Shared body for the MEMO-FIX-14 regression below: hold an uncommitted
    write transaction on one connection (standing in for the cold-start
    catch-up sync's long INSERT loop after a real restart) and confirm a
    second connection's read doesn't wait behind it.

    Root cause (measured via real restart, MEMO-FIX-14): session_fts.sqlite
    and ship_graph.sqlite opened in SQLite's default rollback-journal mode,
    which gives a writer an EXCLUSIVE lock for its *entire* transaction --
    any reader blocks (up to its own busy_timeout) for as long as the
    catch-up sync's insert loop runs, producing the 20-45s first `recall()`
    seen after a restart. WAL mode (now set by `_connect()` in both modules)
    lets readers proceed against the last committed snapshot while a writer
    is still open.
    """
    # Create the schema up front so the writer thread below opens straight
    # into an existing db.
    setup_conn = connect(db_path)
    init_db(setup_conn)
    setup_conn.close()

    hold_seconds = 1.5
    release = threading.Event()
    started = threading.Event()

    def _hold_writer() -> None:
        # sqlite3 connections are single-thread by default; open and hold
        # the write transaction on this thread (the cold-start sync's own
        # thread in production), not the connection created by the caller.
        writer = connect(db_path)
        # An implicit transaction opens on the first write and is NOT
        # released until commit() -- exactly the shape of the catch-up
        # sync's insert loop holding the lock while working through a
        # large backlog.
        writer.execute(
            f"INSERT INTO {table} (path, sid, mtime, size, indexed) VALUES (?, ?, ?, ?, 0)",
            ("held/path", "sid-held", 1.0, 1),
        )
        started.set()
        release.wait(hold_seconds)
        writer.commit()
        writer.close()

    t = threading.Thread(target=_hold_writer)
    t.start()
    started.wait(5.0)
    try:
        reader = connect(db_path)
        start = time.time()
        reader.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
        elapsed = time.time() - start
        reader.close()
    finally:
        release.set()
        t.join()

    assert elapsed < 0.5, (
        f"reader blocked {elapsed:.2f}s behind an open writer transaction -- "
        f"WAL mode regressed (MEMO-FIX-14)"
    )


def test_session_fts_reader_not_blocked_by_open_writer(tmp_path, monkeypatch):
    from ccc_server import session_fts

    monkeypatch.setenv("CCC_SESSION_FTS_DB", str(tmp_path / "session_fts.sqlite"))
    _assert_reader_not_blocked_by_open_writer(
        session_fts._connect, tmp_path / "session_fts.sqlite", session_fts._init_db, "file_cache"
    )


def test_ship_graph_reader_not_blocked_by_open_writer(tmp_path, monkeypatch):
    from ccc_server import ship_graph

    monkeypatch.setenv("CCC_SHIP_GRAPH_DB", str(tmp_path / "ship_graph.sqlite"))
    _assert_reader_not_blocked_by_open_writer(
        ship_graph._connect, tmp_path / "ship_graph.sqlite", ship_graph._init_db, "transcripts"
    )


@pytest.mark.parametrize("previous_sync", [0.0, 1.0], ids=["cold", "expired-warm"])
def test_session_fts_skips_filesystem_scan_for_large_corpus(tmp_path, monkeypatch, previous_sync):
    """Cold and expired warm searches must use the index without walking
    the transcript corpus on the request thread."""
    from ccc_server import session_fts

    db_path = tmp_path / "session_fts.sqlite"
    monkeypatch.setenv("CCC_SESSION_FTS_DB", str(db_path))
    monkeypatch.setenv("CCC_SESSION_FTS_EMBED", "0")

    if getattr(session_fts._tls, "conn", None):
        session_fts._tls.conn.close()
    session_fts._tls.conn = None
    monkeypatch.setattr(session_fts, "_last_sync_ts", previous_sync)

    conn = session_fts._get_connection()
    session_fts._init_db(conn)
    rows = [
        (f"/fake/path-{i}.jsonl", f"sid-{i}", float(i), 100, 1)
        for i in range(session_fts._BG_SYNC_THRESHOLD + 5)
    ]
    with conn:
        conn.executemany(
            "INSERT INTO file_cache (path, sid, mtime, size, indexed) VALUES (?, ?, ?, ?, ?)",
            rows,
        )

    scan_calls = []
    monkeypatch.setattr(session_fts, "_candidate_files", lambda: scan_calls.append(1) or [])
    bg_calls = []
    monkeypatch.setattr(session_fts, "_start_background_sync", lambda: bg_calls.append(1))

    session_fts._sync_index(conn, force=False)

    assert scan_calls == [], "large-corpus refresh scanned the filesystem inline"
    assert bg_calls == [1], "large-corpus refresh did not defer to the background sync"


@pytest.mark.parametrize("previous_sync", [0.0, 1.0], ids=["cold", "expired-warm"])
def test_ship_graph_skips_filesystem_scan_for_large_corpus(tmp_path, monkeypatch, previous_sync):
    """MEMO-FIX-14: the ship_graph analog of the session_fts test above --
    `_count_pending_transcripts()` calls `_candidate_transcript_files()`,
    which is the same O(corpus) filesystem walk/stat, unconditionally."""
    from ccc_server import ship_graph

    db_path = tmp_path / "ship_graph.sqlite"
    monkeypatch.setenv("CCC_SHIP_GRAPH_DB", str(db_path))

    if getattr(ship_graph._tls, "conn", None):
        ship_graph._tls.conn.close()
    ship_graph._tls.conn = None
    monkeypatch.setattr(ship_graph, "_last_sync_ts", previous_sync)

    conn = ship_graph._get_connection()
    ship_graph._init_db(conn)
    # Finish fresh-database migrations before seeding transcripts, so the
    # test exercises the size guard rather than the migration deferral.
    assert not ship_graph._session_files_migration_pending(conn)
    assert not ship_graph._continuation_origin_migration_pending(conn)
    rows = [
        (f"/fake/path-{i}.jsonl", f"sid-{i}", float(i), 100, 1)
        for i in range(ship_graph._BG_SYNC_THRESHOLD + 5)
    ]
    with conn:
        conn.executemany(
            "INSERT INTO transcripts (path, sid, mtime, size, indexed) VALUES (?, ?, ?, ?, ?)",
            rows,
        )

    scan_calls = []
    monkeypatch.setattr(
        ship_graph, "_candidate_transcript_files", lambda days: scan_calls.append(1) or []
    )
    bg_calls = []
    monkeypatch.setattr(ship_graph, "_start_background_sync", lambda: bg_calls.append(1))

    ship_graph._sync_all(conn, force=False)

    assert scan_calls == [], "large-corpus refresh scanned the filesystem inline"
    assert bg_calls == [1], "large-corpus refresh did not defer to the background sync"


def test_sandbox_harvest_warm_tick_copies_nothing(monkeypatch, tmp_path):
    """S8b harvest sweep runs every 60s forever; a warm tick over unchanged
    sandboxes must not re-copy already-harvested files, or the sweep does
    O(all sandboxes * all files) file-copy work every minute forever."""
    scan_root = tmp_path / "tmp"
    harvested_root = tmp_path / "harvested"
    scan_root.mkdir()
    monkeypatch.setenv("CCC_SANDBOX_SCAN_ROOT", str(scan_root))
    monkeypatch.setenv("CCC_HARVESTED_ROOT", str(harvested_root))

    for i in range(20):
        proj = scan_root / f"ccc-local-{i}" / "home" / ".claude" / "projects" / "repo"
        proj.mkdir(parents=True)
        (proj / "sess.jsonl").write_text('{"type": "user"}\n')

    first = sandbox_harvest.harvest_tick()
    assert first["files_copied"] == 20

    copy_calls = []
    orig_copy2 = sandbox_harvest.shutil.copy2

    def spy(*a, **k):
        copy_calls.append((a, k))
        return orig_copy2(*a, **k)

    monkeypatch.setattr(sandbox_harvest.shutil, "copy2", spy)

    second = sandbox_harvest.harvest_tick()

    assert second["files_copied"] == 0
    assert copy_calls == [], f"warm harvest tick re-copied {len(copy_calls)} unchanged files"




def test_conversation_path_skips_projects_walk_for_known_non_claude(monkeypatch, tmp_path):
    """CCC-1247: a Codex open walked every ~/.claude/projects dir (2 stats each,
    misses never cached) several times per request. A memoized non-Claude
    verdict must skip the walk; an unknown or Claude sid still walks."""
    root = tmp_path / "projects"
    for i in range(50):
        (root / f"-proj-{i}").mkdir(parents=True)
    claude_sid = "11111111-2222-3333-4444-555555555555"
    (root / "-proj-49" / f"{claude_sid}.jsonl").write_text("{}\n")
    monkeypatch.setattr(server, "PROJECTS_ROOT", root)
    codex_sid = "01a0f2a9-0000-7000-8000-000000000000"
    monkeypatch.setitem(server._ENGINE_DETECT_CACHE, codex_sid, ("codex", None))

    iterdirs = []
    real_iterdir = type(root).iterdir

    def counting_iterdir(self):
        if self == root:
            iterdirs.append(self)
        return real_iterdir(self)

    monkeypatch.setattr(type(root), "iterdir", counting_iterdir)
    for _ in range(3):
        path = server._resolve_conversation_path(codex_sid)
        assert not path.is_file()
    assert iterdirs == [], "known Codex sid walked ~/.claude/projects"

    assert server._resolve_conversation_path(claude_sid).is_file()
    assert len(iterdirs) == 1


def test_voice_briefing_is_bounded_and_subprocess_free(monkeypatch):
    """The realtime-voice seed builds from cached feeds only: one attention
    feed call + one queue rollup, zero per-row work, zero subprocesses —
    even on repeated builds (no hidden all-sessions scan)."""
    import ccc_server.realtime_voice as rv

    feed_calls, roll_calls, proc_calls = [], [], []

    def feed(**kw):
        feed_calls.append(kw)
        # A heavy feed still only costs the one cached call.
        return {"items": [{"kind": "question", "where": f"s{i}",
                           "session_id": f"sess_{i}",
                           "question_text": "q"} for i in range(50)]}

    def roll():
        roll_calls.append(1)
        return {"open_total": 9, "queues_total": 3,
                "workers_live": 2, "stuck_total": 1}

    def no_popen(*a, **k):
        proc_calls.append((a, k))
        raise AssertionError("briefing spawned a subprocess")

    monkeypatch.setattr(rv.subprocess, "Popen", no_popen)
    for _ in range(3):
        text = rv.build_briefing(feed_fn=feed, rollup_fn=roll)
        assert "need attention" in text
        assert len(text) <= 3500
    assert feed_calls and len(feed_calls) == 3, "briefing did not use exactly one feed call each"
    assert len(roll_calls) == 3
    assert proc_calls == []


def test_fleet_failover_get_reuses_watcher_state(monkeypatch):
    now = time.time()
    tracked = {f"limit-{engine}-{i}": {
        "engine": engine, "detected_at": now - 60, "resume_at": now + 3600,
    } for engine in ("claude", "codex", "devin") for i in range(7)}
    monkeypatch.setattr(server, "_load_usage_limit_resumes", lambda: tracked)
    monkeypatch.setattr(server, "_load_free_failovers", lambda: {})
    monkeypatch.setattr(server, "_free_ready_info", lambda: {"ready": True})
    monkeypatch.setattr(server, "_devin_free_model_candidates", lambda model=None: ["swe-2-medium"])

    def forbidden(*args, **kwargs):
        raise AssertionError("fleet poll performed fresh session work")

    for name in ("find_all_conversations", "_archive_all_rows_cached", "_tail_read_lines",
                 "_usage_limit_claude_candidates", "_usage_limit_codex_candidates",
                 "_usage_limit_kimi_candidates", "_free_failover_devin_candidates"):
        monkeypatch.setattr(server, name, forbidden)
    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    for _ in range(10):
        fleet = server.free_failover_fleet()
        assert len(fleet["groups"]) == 3
        assert sum(g["limited_count"] for g in fleet["groups"]) == 21


def test_archive_list_projection_loads_per_row_stores_once(monkeypatch):
    """The 7d sidebar list ran a stat()+lock (usage-limit store) and a lock
    (session graph) per row; under GIL contention after a restart that was a
    20s request. Bulk projection must read each store once per call."""
    import server
    loads, parents = [], []
    monkeypatch.setattr(server, "_load_usage_limit_resumes", lambda: loads.append(1) or {})
    monkeypatch.setattr(server._session_graph, "parent_of", lambda sid: parents.append(sid))
    rows = [{"id": f"s{i}", "session_id": f"s{i}", "mtime": 1} for i in range(500)]
    server._archive_list_project_rows(rows, window="all")
    assert len(loads) == 1
    assert parents == []


def test_archive_list_acp_overlay_skips_sidecars_without_candidates(monkeypatch):
    """CCC-142: every /api/conversations/list poll ran the ACP overlay, which
    loaded (and re-stat'd) every spawn marker on disk before checking for a
    single attached ACP session. Live stack dumps caught 3-4s list requests
    sitting there. With no candidate, no sidecar may be read; with one
    missing attached session, only its marker is read."""
    import server
    loads = []
    def unexpected_scan():
        raise AssertionError("ACP sidebar must not scan historical spawn markers")
    monkeypatch.setattr(server, "_load_spawn_markers", unexpected_scan)
    marker_reads = []
    monkeypatch.setattr(server, "_decode_spawn_marker_file",
                        lambda marker: marker_reads.append(marker.name) or None)
    monkeypatch.setattr(server, "_load_session_name_overrides", lambda: loads.append("n") or {})
    monkeypatch.setattr(server, "_load_conversation_lifecycle_sets",
                        lambda: loads.append("l") or (set(), set()))
    monkeypatch.setattr(server, "_load_pinned_conversations", lambda: loads.append("p") or [])
    monkeypatch.setattr(server, "_ACP_HARNESSES", {"kimi": {"label": "Kimi"}})
    monkeypatch.setattr(server, "_acp_harness_enabled", lambda h: True)
    rows = [{"id": f"s{i}", "session_id": f"s{i}"} for i in range(2000)]
    state = {"kimi": {"s5": {"attached": True, "cwd": "/tmp", "status": "active"}}}
    monkeypatch.setattr(server, "_ACP_SESSION_STATE", state)
    assert server._archive_overlay_acp_sessions(rows) == []
    assert loads == []
    assert marker_reads == []
    state["kimi"]["new-acp"] = {"attached": True, "cwd": "/tmp", "status": "active"}
    state["kimi"]["other-acp"] = {"attached": True, "cwd": "/tmp", "status": "idle"}
    out = server._archive_overlay_acp_sessions(rows)
    assert sorted(r["session_id"] for r in out) == ["new-acp", "other-acp"]
    assert sorted(loads) == ["l", "n", "p"]
    assert sorted(marker_reads) == ["new-acp.json", "other-acp.json"]


def test_restart_recovery_reads_only_window_tails_once_per_boot(monkeypatch, tmp_path):
    """Restart recovery stats every transcript once per boot, opens only the
    ones that went quiet in the window before a shutdown, and serves every
    later request (same boot) from the persisted result."""
    import json as _json
    from ccc_server import restart_recovery as rr

    boot = 1_800_000_000.0
    down = boot - 3600
    proj = tmp_path / "projects" / "-w"
    proj.mkdir(parents=True)
    rec = _json.dumps({"type": "user", "message": {"content": "go"}}) + "\n"
    for i in range(200):
        p = proj / ("old-%03d.jsonl" % i)
        p.write_text(rec)
        old = down - 30 * 86400
        os.utime(p, (old, old))
    near = proj / "near.jsonl"
    near.write_text(rec)
    os.utime(near, (down - 60, down - 60))

    opened = []
    real_tail = rr._read_tail
    monkeypatch.setattr(rr, "_read_tail", lambda path, size: opened.append(path) or real_tail(path, size))
    monkeypatch.setattr(rr, "_MEMO", None)
    # Codex / ACP stores: a stat per file, tails only in the window.
    acp = tmp_path / "acp" / "kimi"
    acp.mkdir(parents=True)
    for i in range(100):
        p = acp / ("session_old-%03d.jsonl" % i)
        p.write_text(_json.dumps({"type": "user_text", "text": "go"}) + "\n")
        old = down - 30 * 86400
        os.utime(p, (old, old))
    kw = dict(projects_root=tmp_path / "projects", state_file=tmp_path / "rr.json",
              boot=boot, now=boot + 60, shutdowns=[down],
              codex_root=tmp_path / "codex", acp_root=tmp_path / "acp")
    assert [s["session_id"] for s in rr.state(**kw)["sessions"]] == ["near"]
    assert len(opened) == 1
    monkeypatch.setattr(rr, "_MEMO", None)
    rr.state(**kw)
    rr.state(**kw)
    assert len(opened) == 1


def test_dead_session_check_reads_only_on_a_transition(monkeypatch, tmp_path):
    """The dead-session toast looks at a transcript only when a session leaves
    "working", never per session per tick, and writes state only on change."""
    from ccc_server import notify, popups
    from ccc_server import session_death as sd

    monkeypatch.setattr(sd, "STATE_FILE", tmp_path / "death.json")
    monkeypatch.setattr(sd, "STOPS_FILE", tmp_path / "stops.json")
    monkeypatch.setattr(notify, "STATE_FILE", tmp_path / "notify-state.json")
    monkeypatch.setattr(notify, "LOG_FILE", tmp_path / "notify-log.json")
    monkeypatch.setattr(popups, "APPROVED", frozenset())
    looked, saves = [], []
    monkeypatch.setattr(sd, "_find_path", lambda sid: looked.append(sid))
    real_save = sd._save
    monkeypatch.setattr(sd, "_save", lambda: saves.append(1) or real_save())
    notify.reset_for_tests()
    sd.reset_for_tests()
    try:
        cur = {f"s{i}": {"state": "working" if i % 2 else "idle"} for i in range(1000)}
        notify.observe_session_states(None, cur, publish=lambda item: None)
        for _ in range(20):
            notify.observe_session_states(cur, cur, publish=lambda item: None)
        assert looked == []
        assert len(saves) == 1
        after = dict(cur, s1={"state": "idle"})
        notify.observe_session_states(cur, after, publish=lambda item: None)
        assert looked == ["s1"]
    finally:
        notify.reset_for_tests()


def test_federation_pipe_warm_fanout_and_prewarm_tick_spawn_nothing(monkeypatch):
    """multi-machine S5: with a peer's persistent pipe live, a scope=all
    memory fan-out sends over it (zero subprocess spawns per request), and
    a prewarm refresh tick for already-warm peers spawns nothing either.
    A spawn per request or per tick is the cold-ssh cost S5 exists to drop."""
    import federation
    from ccc_server import federation_pipe, memory_fanout

    class FakePipe:
        sent = 0

        def alive(self):
            return True

        def request(self, envelope, timeout):
            FakePipe.sent += 1
            return {"status": 200, "body": {"ok": True, "result": {"ok": True, "results": []}}}

        def close(self):
            pass

    peers = [{"node_id": f"n{i}", "name": f"n{i}", "secret": "s",
              "transport": {"type": "ssh", "host": f"u@h{i}"}} for i in range(3)]
    federation_pipe.reset_state()
    memory_fanout.reset_state()
    try:
        for p in peers:
            federation_pipe._PIPES[p["node_id"]] = (federation_pipe._fingerprint(p), FakePipe())

        def forbidden(*a, **k):
            raise AssertionError(f"warm federation path spawned a subprocess: {a[:1]}")

        monkeypatch.setattr(subprocess, "run", forbidden)
        monkeypatch.setattr(subprocess, "Popen", forbidden)
        started = []
        monkeypatch.setattr(federation_pipe, "_start", lambda *a, **k: started.append(a))
        for _ in range(5):
            entries = memory_fanout.fan_out("memory_recall", {"q": "x", "limit": 5}, peers=peers)
            assert [e["status"] for e in entries] == ["ok"] * 3
        assert FakePipe.sent == 15
        federation_pipe.refresh(peers)
        time.sleep(0.1)
        assert started == [], "prewarm tick restarted an already-warm pipe"
        assert all(federation_pipe._PIPES[p["node_id"]][1].alive() for p in peers)
    finally:
        federation_pipe._PIPES.clear()
        federation_pipe.reset_state()
        memory_fanout.reset_state()


@pytest.mark.parametrize("surface", ["brief", "family"])
def test_memory_brief_continuation_resolution_request_bounds(monkeypatch, tmp_path, surface):
    """multi-machine S6: a brief whose lineage is all on this node builds no
    peer client and sends nothing; a dangling origin costs at most one
    routed request per paired peer (one hop, no recursion). A request per
    successor, or a second hop, is the O(chain x peers) path S6 must avoid."""
    import federation
    from ccc_server import memory_fanout, lineage, ship_graph

    def render(sid, local):
        if surface == "brief":
            return memory_fanout.brief_all(sid, local)
        monkeypatch.setattr(ship_graph, "_get_connection", lambda: None)
        monkeypatch.setattr(ship_graph, "_sync_all", lambda *a, **k: pytest.fail("family synced transcripts"))
        monkeypatch.setattr(lineage, "continuation_links", lambda conn, query: local(query))
        return memory_fanout.family_continuations(sid)

    here = "11111111-0000-0000-0000-00000000000a"
    peers = [{"node_id": f"2222222{i}-0000-0000-0000-00000000000b", "name": f"n{i}",
              "secret": "s", "transport": {"type": "ssh", "host": f"u@h{i}"}} for i in range(3)]
    x, y = "aaaaaaaa-1111-2222-3333-444444444444", "bbbbbbbb-1111-2222-3333-444444444444"
    built, sent = [], []

    class CountingClient:
        def __init__(self, peer, self_node_id=None):
            built.append(peer["node_id"])
            self.peer = peer

        def request(self, method, path, body=None, timeout=30.0, pipe=False):
            sent.append((self.peer["node_id"], body["args"]["q"]))
            q = body["args"]["q"]
            # Every peer answers with a session that also has a dangling
            # origin: resolution must not follow it.
            return {"ok": True, "result": {"query": q, "session_id": q, "found": True,
                                           "predecessor": {"session_id": "c" * 8 + y[8:], "ref": "c" * 8 + y[8:],
                                                           "dangling": True},
                                           "successors": []}}

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(federation, "PeerClient", CountingClient)
    monkeypatch.setattr(federation, "load_peers", lambda: list(peers))
    monkeypatch.setattr(federation, "node_id", lambda: here)
    monkeypatch.setattr(federation, "node_identity", lambda: {"node_id": here, "display_name": "mac"})
    memory_fanout.reset_state()
    try:
        local_chain = {
            y: {"query": y, "session_id": y, "found": True,
                "predecessor": {"session_id": x, "ref": x},
                "successors": [{"session_id": f"{i:08x}" + y[8:], "ref": f"{i:08x}" + y[8:]} for i in range(20)]},
        }
        out = render(y, lambda q: local_chain[q])
        assert out["predecessor"]["local"] is True
        assert built == [] and sent == [], "same-node lineage touched the network"

        dangling = {y: {"query": y, "session_id": y, "found": True,
                        "predecessor": {"session_id": x, "ref": x, "dangling": True},
                        "successors": []}}
        out = render(y, lambda q: dangling.get(q, {"query": q, "found": False}))
        assert len(sent) <= len(peers), f"dangling origin cost {len(sent)} requests for {len(peers)} peers"
        assert {q for _, q in sent} == {x}, "resolution followed a second hop"
    finally:
        memory_fanout.reset_state()


def test_session_fts_recall_sync_kicks_and_sdoc_lookups_are_bounded(monkeypatch, tmp_path):
    """MEMORY-20: above the inline threshold, a burst of recall requests
    within one sync TTL sends at most ONE fts_sync to the background helper
    and starts no dashboard sync thread; and looking up a page of hits'
    sdoc rows costs the same SQLite work at 100 or 2000 indexed sessions
    (rowid lookups via sdoc_map, not a scan of the UNINDEXED sid column)."""
    from ccc_server import bg_helper, memory_api, session_fts

    monkeypatch.setenv("CCC_SESSION_FTS_DB", str(tmp_path / "fts.sqlite"))
    monkeypatch.delenv(bg_helper.CHILD_ENV, raising=False)
    if getattr(session_fts._tls, "conn", None):
        session_fts._tls.conn.close()
    session_fts._tls.conn = None
    saved_state = dict(bg_helper._state)
    saved_ts = session_fts._last_sync_ts
    calls = []
    try:
        conn = session_fts._get_connection()
        session_fts._init_db(conn)

        def fill(n):
            with conn:
                for i in range(n):
                    sid = f"perf-{i:05d}"
                    cur = conn.execute("INSERT INTO sdoc VALUES (?, ?, ?, ?, ?, ?, ?)",
                                       (sid, "t", "p " * 50, "r", "b " * 200, "m", ""))
                    conn.execute("INSERT INTO sdoc_map (sid, rid) VALUES (?, ?)", (sid, cur.lastrowid))
                for i in range(session_fts._BG_SYNC_THRESHOLD + 1):
                    conn.execute("INSERT OR REPLACE INTO file_cache (path, sid, mtime, size, indexed) "
                                 "VALUES (?, '', 0, 0, 0)", (f"/x/{i}",))

        def ops(sids):
            n = [0]
            conn.set_progress_handler(lambda: n.__setitem__(0, n[0] + 1) or 0, 10)
            try:
                rows = memory_api._sdoc_rows(sids)
            finally:
                conn.set_progress_handler(None, 0)
            assert set(rows) == set(sids)
            return n[0]

        fill(100)
        small = ops([f"perf-{i:05d}" for i in range(0, 100, 10)])
        with conn:
            conn.execute("DELETE FROM sdoc"); conn.execute("DELETE FROM sdoc_map")
        fill(2000)
        large = ops([f"perf-{i:05d}" for i in range(0, 2000, 200)])
        assert large <= small * 2 + 20, f"sdoc lookup grew with corpus: {small} -> {large} VM steps"

        bg_helper._state.update(ready=True, sock=str(tmp_path / "h.sock"), started_at=0.0)
        monkeypatch.setattr(bg_helper, "call", lambda op, timeout=None, **k: calls.append(op) or {"ok": True})
        monkeypatch.setattr(session_fts, "_refresh_vec_cache_async", lambda: None)
        monkeypatch.setattr(session_fts.threading, "Thread",
                            lambda *a, **k: pytest.fail("recall started an in-process sync thread"))
        session_fts._last_sync_ts = 0.0
        for _ in range(50):
            session_fts._sync_index(conn, force=False)
        assert calls == ["fts_sync"], f"expected one helper kick per TTL, got {len(calls)}"
    finally:
        bg_helper._state.clear()
        bg_helper._state.update(saved_state)
        session_fts._last_sync_ts = saved_ts
        if getattr(session_fts._tls, "conn", None):
            session_fts._tls.conn.close()
        session_fts._tls.conn = None


def test_runaway_scan_opens_only_changed_active_transcripts(tmp_path, monkeypatch):
    """ccc_server/runaway.py: candidacy is stat-only and warm rescans read
    nothing. Stale transcripts are never opened; an unchanged active one is
    not re-read; an appended one is read once from its saved offset."""
    import builtins
    from ccc_server import runaway

    now = time.time()
    projects = tmp_path / "projects" / "p"
    projects.mkdir(parents=True)
    rec = json.dumps({"type": "user", "timestamp": "2026-01-01T00:00:00Z", "turnOrigin": "scheduled",
                      "message": {"role": "user", "content": "tick"}}) + "\n"
    for i in range(300):  # stale: outside the active window
        stale = projects / ("stale-%04d-aaaa.jsonl" % i)
        stale.write_text(rec)
        os.utime(stale, (now - 30 * 86400, now - 30 * 86400))
    active = projects / "active-0001-aaaa.jsonl"
    active.write_text(rec * 50)
    kw = dict(projects_root=tmp_path / "projects", codex_root=tmp_path / "no-codex",
              kimi_root=tmp_path / "no-kimi", state_file=tmp_path / "scan.json")

    opened = []
    real_open = builtins.open

    # Count only this thread: in the full suite, background threads left by
    # earlier tests open real transcripts through the patched builtin.
    me = threading.get_ident()

    def counting_open(path, *args, **kwargs):
        if threading.get_ident() == me and str(path).endswith(".jsonl"):
            opened.append(str(path))
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", counting_open)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("runaway scan forked"))
    runaway.scan(now=now, **kw)
    assert opened == [str(active)]
    opened.clear()
    runaway.scan(now=now, **kw)
    assert opened == []
    with real_open(active, "a") as fh:
        fh.write(rec)
    runaway.scan(now=now, **kw)
    assert opened == [str(active)]


def test_swr_cache_polled_endpoints_compute_once_and_never_block_when_stale():
    """Polled status endpoints must serve a stale answer instantly and
    refresh in the background (single-flight), not recompute per poll."""
    from ccc_server import swr_cache
    swr_cache.clear()
    calls = []
    gate = threading.Event()

    def compute():
        calls.append(1)
        if len(calls) > 1:
            gate.wait(5)
        return {"n": len(calls)}

    assert swr_cache.cached("k", compute, fresh_s=0.05) == {"n": 1}
    for _ in range(20):
        assert swr_cache.cached("k", compute, fresh_s=0.05) == {"n": 1}
    assert len(calls) == 1
    time.sleep(0.08)
    t0 = time.time()
    for _ in range(20):
        assert swr_cache.cached("k", compute, fresh_s=0.05) == {"n": 1}
    assert time.time() - t0 < 0.5
    time.sleep(0.05)
    assert len(calls) == 2  # exactly one background refresh in flight
    gate.set()
    time.sleep(0.1)
    assert swr_cache.cached("k", compute, fresh_s=5) == {"n": 2}
    # errors are not cached
    swr_cache.clear()
    n = []
    def bad():
        n.append(1)
        return {"ok": False}, 500
    swr_cache.cached("e", bad, fresh_s=60)
    swr_cache.cached("e", bad, fresh_s=60)
    assert len(n) == 2
    swr_cache.clear()


def test_codex_fetch_threads_reuses_rows_until_state_db_changes(tmp_path, monkeypatch):
    """Polled stuck-summary/thread-row paths must not reopen SQLite per call."""
    import sqlite3
    from ccc_server import codex
    db = tmp_path / "state_5.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE threads (id TEXT, rollout_path TEXT, updated_at INTEGER, created_at INTEGER)")
    con.execute("INSERT INTO threads VALUES ('t1', '/x', 1, 1)")
    con.commit()
    con.close()
    monkeypatch.setattr(codex, "_codex_state_db_candidates", lambda: [db])
    monkeypatch.setattr(codex._core, "_codex_deleted_thread_ids", lambda: set())
    codex._CODEX_THREADS_CACHE.clear()
    opens = []
    real = sqlite3.connect
    me = threading.get_ident()  # other tests' background threads also connect
    monkeypatch.setattr(codex.sqlite3, "connect", lambda *a, **k: (
        opens.append(1) if threading.get_ident() == me else None, real(*a, **k))[1])
    for _ in range(30):
        assert [r["id"] for r in codex._codex_fetch_threads("id = ?", ("t1",), limit=1)] == ["t1"]
    assert len(opens) == 1
    w = real(db)
    w.execute("INSERT INTO threads VALUES ('t2', '/y', 2, 2)")
    w.commit()
    w.close()
    assert len(codex._codex_fetch_threads()) == 2


def test_send_json_reuses_encoded_body_for_memoised_payload():
    """A multi-MB memoised list (queue/list is ~20 MB) must be serialised and
    gzipped once per rebuild, not once per poll."""
    import io
    H = server.CommandCenterHandler

    def make(accept):
        h = H.__new__(H)
        h.headers = {"Accept-Encoding": accept}
        h.path = "/api/queue/list"
        h.command = "GET"
        h.wfile = io.BytesIO()
        h.send_response = lambda *a, **k: None
        h.send_header = lambda *a, **k: None
        h.end_headers = lambda: None
        h._send_server_timing = lambda: None
        h._send_list_server_timing = lambda: None
        return h

    class Counted(dict):
        dumps = 0

    real = server.json.dumps
    calls = []
    me = threading.get_ident()  # json.dumps is process-global; count this thread only
    server.json.dumps = lambda *a, **k: (
        calls.append(1) if threading.get_ident() == me else None, real(*a, **k))[1]
    try:
        cache = {}
        payload = {"items": [{"ref": "X-%d" % i, "note": "n" * 80} for i in range(500)]}
        outs = []
        for _ in range(10):
            h = make("gzip")
            h.send_json(payload, encoded=cache)
            outs.append(h.wfile.getvalue())
        assert len(calls) == 1
        assert len(set(outs)) == 1
        h = make("")
        h.send_json(payload, encoded=cache)
        assert len(calls) == 2  # identity encoding is a separate entry
    finally:
        server.json.dumps = real


def test_question_tags_sources_walk_is_memoised_between_scans(tmp_path, monkeypatch):
    from ccc_server import question_tags as qt
    monkeypatch.setattr(qt, "_projects_root", lambda: tmp_path)
    (tmp_path / "p").mkdir()
    (tmp_path / "p" / "a.jsonl").write_text("")
    qt._sources_memo.update(at=0.0, key=None, out=[])
    walks = []
    real = qt._sources_walk
    monkeypatch.setattr(qt, "_sources_walk", lambda h: (walks.append(1), real(h))[1])
    for _ in range(10):
        qt._sources(use_memo=True)
    assert len(walks) == 1
    qt._sources(use_memo=False)
    assert len(walks) == 2


def test_question_ticket_links_fold_once_per_ticket_refresh():
    """The index is polled per client; thousands of tickets must not be
    re-folded on each poll, only when a refresh hands over a new list."""
    from ccc_server import question_tags as qt

    class Counted(list):
        reads = 0

        def __iter__(self):
            type(self).reads += 1
            return super().__iter__()

    rows = [{"ref": "OPS-1", "needs_input": True, "status": "open",
             "block_question": "[Q7:publish] OK?"}]
    items, refreshed = Counted(rows), Counted(rows)
    for _ in range(10):
        qt.apply_tickets([{"n": 7, "answered": False}], items)
    assert Counted.reads == 1
    qt.apply_tickets([{"n": 7, "answered": False}], refreshed)
    assert Counted.reads == 2


# ── Attribution journal on the conversation-open path (CCC-143) ──────────────

def test_attribution_journal_append_does_not_reread_the_month(monkeypatch, tmp_path):
    """A compact sender header sends every open through this index, and every
    send appends a row, so a full re-read cost ~1s of CPU per open."""
    import sender_envelope as envelope
    monkeypatch.setenv("WATCHTOWER_STATE_DIR", str(tmp_path / "wt"))
    monkeypatch.setenv("CCC_STATE_DIR", str(tmp_path / "ccc"))
    monkeypatch.setenv("WT_ATTRIBUTION_EMIT", "1")
    monkeypatch.setattr(envelope, "_cache", {})
    for i in range(50):
        assert envelope.journal(envelope.make("r", basis="runtime"), app="wt", transport_id=f"t{i}")
    assert envelope.lookup(transport_id="t0")
    rows = []
    real = envelope._journal_add
    monkeypatch.setattr(envelope, "_journal_add",
                        lambda entry, line, nodes: (rows.append(line), real(entry, line, nodes))[1])
    assert envelope.journal(envelope.make("r", basis="runtime"), app="wt", transport_id="t-new")
    assert envelope.lookup(transport_id="t-new")
    assert len(rows) == 1


def test_share_stats_card_reuses_caches_and_never_walks_sessions(monkeypatch):
    """The nudge reads this on page load, so it must stay O(1) in sessions."""
    from ccc_server import share_run

    share_run._stats_cache.clear()
    calls = {"throughput": 0, "productivity": 0}

    def throughput():
        calls["throughput"] += 1
        return {"ok": True, "pending": False, "agents": {"7": 3, "30": 3}, "daily": []}, 200

    def productivity():
        calls["productivity"] += 1
        return {"daily": []}, 200

    def forbidden(*_args, **_kwargs):
        raise AssertionError("stats card walked the filesystem or forked")

    monkeypatch.setattr(Path, "glob", forbidden)
    monkeypatch.setattr(Path, "rglob", forbidden)
    monkeypatch.setattr(Path, "iterdir", forbidden)
    monkeypatch.setattr(os, "walk", forbidden)
    monkeypatch.setattr(os, "scandir", forbidden)
    monkeypatch.setattr(subprocess, "run", forbidden)
    for _ in range(50):
        share_run.stats_card(throughput=throughput, productivity=productivity)
    assert calls == {"throughput": 1, "productivity": 1}, "warm stats card re-read its sources"


def test_share_export_reads_one_session_and_forks_git_once(monkeypatch):
    """Export cost follows one session, never the whole session store."""
    from ccc_server import share_run

    share_run._identity_cache.clear()
    forks, record = _window_fork_recorder()
    real_run = subprocess.run

    def counting_run(*args, **kwargs):
        record(args)
        return real_run(*args, **kwargs)

    def forbidden(*_args, **_kwargs):
        raise AssertionError("export walked beyond its own session")

    monkeypatch.setattr(subprocess, "run", counting_run)
    monkeypatch.setattr(Path, "glob", forbidden)
    monkeypatch.setattr(Path, "rglob", forbidden)
    monkeypatch.setattr(os, "walk", forbidden)
    parses = []
    events = [
        {"type": "assistant", "ts": "2026-11-05T10:00:00Z", "blocks": [
            {"kind": "text", "text": "Checked the handler and it works."},
            {"kind": "tool_use", "name": "Bash", "id": str(i), "command": "pytest"},
        ]}
        for i in range(5000)
    ]
    events.append({"type": "user_text", "entrypoint": "cli", "text": "go",
                   "ts": "2026-11-05T10:00:00Z"})

    def parse(session_id):
        parses.append(session_id)
        return {"events": events}

    started = time.monotonic()
    for _ in range(3):
        payload, status = share_run.export_conversation(
            "s", parse=parse, transcript_path="", engine="claude",
        )
        assert status == 200 and payload["ok"]
    assert len(parses) == 3
    assert len(forks) == 1, "identity lookup must be cached, not forked per export or event"
    assert time.monotonic() - started < 6.0


def _small_archive_watch_env(monkeypatch, tmp_path):
    project = tmp_path / "projects" / "-code-app"
    project.mkdir(parents=True)
    monkeypatch.setattr(server, "PROJECTS_ROOT", tmp_path / "projects")
    monkeypatch.setattr(server, "_ARCHIVE_REFRESH_GATE_BYPASS_UNTIL", [0.0])
    invalidated = []
    monkeypatch.setattr(
        server, "_invalidate_dashboard",
        lambda resource, **kw: invalidated.append((resource, kw.get("reason"))),
    )
    return project, invalidated


def test_small_archive_watch_announces_only_new_transcripts(
    isolated_archive_cache, monkeypatch, tmp_path,
):
    """A session started in a terminal has no spawn to announce it; on a new
    install the file appearing is the only signal the board gets."""
    project, invalidated = _small_archive_watch_env(monkeypatch, tmp_path)
    first = project / "a.jsonl"
    first.write_text("{}\n")
    baseline = server._small_archive_transcripts()

    first.write_text("{}\n{}\n")  # an append is not a new session
    assert server._dashboard_small_archive_watch_tick(baseline) == baseline
    assert invalidated == []

    (project / "b.jsonl").write_text("{}\n")
    nxt = server._dashboard_small_archive_watch_tick(baseline)
    assert len(nxt) == 2
    assert invalidated == [("archive", "new-transcript")]


def test_new_transcript_passes_the_load_gate_once(
    isolated_archive_cache, monkeypatch, tmp_path,
):
    """Saturation must not hide the session the user just started, but the
    pass is time-boxed so ordinary polls stay gated."""
    project, _invalidated = _small_archive_watch_env(monkeypatch, tmp_path)
    monkeypatch.setattr(server, "_machine_load", lambda: (13.0, 8))
    now = time.time()
    assert server._archive_refresh_load_blocked(now) is True

    (project / "b.jsonl").write_text("{}\n")
    server._dashboard_small_archive_watch_tick(set())
    assert server._archive_refresh_load_blocked(time.time()) is False
    later = time.time() + server._ARCHIVE_NEW_TRANSCRIPT_GATE_GRACE_S + 1
    assert server._archive_refresh_load_blocked(later) is True


def test_small_archive_watch_counts_sessions_from_before_the_page():
    """A transcript written before the first subscriber must still refresh a
    snapshot built earlier, or the list stays empty on a saturated box."""
    source = inspect.getsource(server._dashboard_event_watch_loop)
    assert "previous_transcripts = set()" in source
    assert "previous_transcripts = _small_archive_transcripts()" not in source


def test_small_archive_watch_retires_past_its_limit(
    isolated_archive_cache, monkeypatch, tmp_path,
):
    """An established archive must never pay for this walk: it stops at the
    limit and the loop drops the watch."""
    project, invalidated = _small_archive_watch_env(monkeypatch, tmp_path)
    monkeypatch.setattr(server, "_SMALL_ARCHIVE_TRANSCRIPT_LIMIT", 2)
    for i in range(3):
        (project / f"{i}.jsonl").write_text("{}\n")
    assert server._small_archive_transcripts() is None
    assert server._dashboard_small_archive_watch_tick(set()) is None
    assert invalidated == []


def test_refresh_that_changes_row_count_tells_dashboards(
    isolated_archive_cache, monkeypatch, tmp_path,
):
    _project, invalidated = _small_archive_watch_env(monkeypatch, tmp_path)
    assert server._archive_serve_cache_store(
        _ALL_KEY, [{"session_id": "a"}], server._archive_serve_generation)
    monkeypatch.setattr(
        server, "_archive_compute_rows_detached",
        lambda *a: ([{"session_id": "a"}, {"session_id": "b"}], False),
    )
    server._archive_serve_refresh(_ALL_KEY, _ALL_OPTS, 0, 1.0)
    assert invalidated == [("archive", "refresh-row-count")]

    invalidated.clear()
    monkeypatch.setattr(
        server, "_archive_compute_rows_detached",
        lambda *a: ([{"session_id": "a"}], False),
    )
    server._archive_serve_refresh(_ALL_KEY, _ALL_OPTS, 0, 1.0)
    assert invalidated == []


def test_oncall_only_probes_idle_and_permission_candidates(tmp_path):
    from ccc_server.oncall import engine, session_signals, store
    class Deps:
        def __init__(self):
            self.calls = []
        def question(self, sid, db, since=0):
            self.calls.append(('question', sid))
        def permission(self, sid):
            self.calls.append(('permission', sid))
    cfg = store.default_config()
    cfg['enabled'] = True
    store.save_config(tmp_path, cfg)
    deps = Deps()
    eng = engine.Engine(tmp_path, deps=deps, flag_on=lambda: True)
    rows = {str(i): {'state': 'working'} for i in range(2000)}
    rows.update(idle={'state': 'idle'}, approval={'needs_approval': True},
                formal={'state': 'idle', 'question_waiting': True})
    now = [1_800_000_000.0]
    eng.clock = lambda: now[0]
    session_signals.observe(eng, rows)
    # Inside the idle grace period no transcript is looked up at all.
    assert deps.calls == [('permission', 'approval')]
    now[0] += session_signals.GRACE_S
    session_signals.observe(eng, rows)
    assert deps.calls == [('permission', 'approval'), ('question', 'idle'), ('permission', 'approval')]
    # Later ticks never look the idle session up again.
    for _ in range(50):
        now[0] += 5
        session_signals.observe(eng, rows)
    assert [c for c in deps.calls if c[0] == 'question'] == [('question', 'idle')]
    del deps.calls[2:]
    eng.flag_on = lambda: False
    session_signals.observe(eng, rows)
    assert len(deps.calls) == 2
    eng.store.close()


def test_oncall_formal_questions_probe_only_new_or_missing_candidates(tmp_path):
    from ccc_server.oncall import api, engine, store
    cfg = store.default_config()
    cfg['enabled'] = True
    store.save_config(tmp_path, cfg)
    eng = engine.Engine(tmp_path, flag_on=lambda: True, clock=lambda: 1000)
    calls = []
    rows = {str(i): {'state': 'working'} for i in range(2000)}
    rows['candidate'] = {'question_waiting': True}
    def describe(sid):
        calls.append(sid)
        return 'Fix checkout', ''
    api.observe_sessions({}, rows, describe, eng=eng)
    assert calls == ['candidate']
    api.observe_sessions(rows, rows, describe, eng=eng)
    assert calls == ['candidate', 'candidate']
    for _ in range(50):
        api.observe_sessions(rows, rows, describe, eng=eng)
    assert len(calls) == 2, 'Unreadable questions must not trigger repeated scans'
    eng.store.close()


def test_cold_census_pollers_share_one_build_and_never_wait_for_it():
    """A cold/blocked index must not turn concurrent CLI polls into minute waits."""
    from ccc_server.census_readiness import CensusCache
    cache = CensusCache()
    release = threading.Event()
    started = threading.Event()
    calls = []
    def slow_build(key):
        calls.append(key)
        started.set()
        release.wait(3)
        return {'ok': True, 'sessions': [{'session_id': str(i)} for i in range(5000)]}
    try:
        t0 = time.monotonic()
        with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
            responses = list(pool.map(lambda _: cache.get(86400, slow_build), range(32)))
        assert time.monotonic() - t0 < 1.0
        assert started.wait(1)
        assert calls == [86400]
        assert all(code == 503 and body['sessions_readiness']['state'] == 'warming'
                   for body, code in responses)
    finally:
        release.set()
        deadline = time.monotonic() + 3
        while cache.readiness()['state'] != 'ready' and time.monotonic() < deadline:
            time.sleep(.005)
    body, code = cache.get(86400, slow_build)
    assert code == 200 and len(body['sessions']) == 5000
    assert calls == [86400]


def test_concurrent_identity_misses_join_archive_once(monkeypatch, tmp_path):
    """The expensive cold archive/Codex identity join is single-flight too."""
    monkeypatch.setattr(server, '_CENSUS_IDENTITY_CACHE', {'token': None, 'map': {}})
    monkeypatch.setattr(server, '_ARCHIVE_RESPONSE_CACHE', {})
    monkeypatch.setattr(server, '_load_archive_response_cache', lambda: None)
    monkeypatch.setattr(server, 'SPAWNED_PIDS_FILE', tmp_path / 'missing')
    monkeypatch.setattr(server, '_load_spawn_markers', lambda: {})
    monkeypatch.setattr(server, '_load_spawn_registry', lambda: [])
    monkeypatch.setattr(server, '_archive_refresh_response_cache_async', lambda *a: False)
    monkeypatch.setattr(server, '_overlay_wt_worker_display_names_on_census', lambda out: None)
    monkeypatch.setattr(server._session_graph, 'parent_revision', lambda: 0)
    monkeypatch.setattr(server._session_graph, 'parent_snapshot', lambda: {})
    calls = []
    def fetch(**kwargs):
        calls.append(1)
        time.sleep(.05)
        return [{'id': 'single', 'title': 'Session'}]
    monkeypatch.setattr(server, '_codex_fetch_threads', fetch)
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        maps = list(pool.map(lambda _: server._census_identity_map(), range(8)))
    assert len(calls) == 1, 'concurrent misses repeated the archive/Codex join'
    assert all('single' in value for value in maps)


def test_census_missing_transcripts_do_not_repeat_filesystem_search(monkeypatch, tmp_path):
    """Missing identities cost one directory pass, independent of row count."""
    from unittest import mock
    for n in range(12):
        project = tmp_path / f"project-{n}"
        project.mkdir()
        (project / "unrelated.jsonl").write_text("{}\n")
    known = tmp_path / "project-0" / "known.jsonl"
    known.write_text(json.dumps({"type": "user", "message": {
        "role": "user", "content": "Find the regression"}}) + "\n")
    monkeypatch.setattr(server, '_SYS_PROJECTS_DIR', str(tmp_path))
    monkeypatch.setattr(server, '_CENSUS_TRANSCRIPT_PATHS_CACHE',
                        {"key": None, "ts": 0.0, "paths": {}})
    monkeypatch.setattr(server, '_CENSUS_PROBE_CACHE', {})
    activity = {f"missing-{n}": {"is_live": True} for n in range(100)}
    activity['known'] = {"is_live": True}
    monkeypatch.setattr(server, 'build_live_sessions_activity', lambda: activity)
    monkeypatch.setattr(server, '_census_identity_map', lambda: {})
    original_lookup = server._census_transcript_paths
    original_is_file = Path.is_file
    with mock.patch.object(server, '_census_transcript_paths', wraps=original_lookup) as lookup, \
         mock.patch.object(Path, 'is_file', autospec=True, side_effect=original_is_file) as checks:
        rows = server.build_session_census()['sessions']
    assert len(rows) == len(activity)
    assert next(r for r in rows if r['session_id'] == 'known')['name'] == 'Find the regression'
    assert lookup.call_count == 1, 'negative bulk lookups must not be searched again per row'
    assert checks.call_count <= len(activity), 'do not stat every missing sid in every project'


def test_decision_projection_batches_large_registries_without_per_request_reads(tmp_path, monkeypatch):
    from ccc_server import sqlite_batch
    from ccc_server.decision_registry import DecisionRegistry
    from ccc_server.decision_requests import read_requests
    registry = DecisionRegistry(tmp_path / 'requests.sqlite3')
    count = 1200
    with registry._transaction() as db:
        db.executemany('INSERT INTO requests VALUES (?,?,?,?,?,?,?,?,?,?,?)', [
            (str(i), registry.installation_id, 'session-question', f'question-{i:04}',
             '1', 1, json.dumps({'visibility': 'global', 'kind': 'question',
                                'body': f'Question {i}', 'created_at': str(i)}),
             '[]', 'open', 'none', 'none') for i in range(count)])
        db.execute('CREATE TABLE session_question_events (request_id TEXT, operation TEXT)')
        db.executemany('INSERT INTO session_question_events VALUES (?,?)',
                       [(str(i), 'promote') for i in range(count)])
    original = sqlite_batch.fetch_rows
    calls = []
    def tracked(conn, sql, params, columns):
        calls.append(sql)
        assert 'LIMIT ? OFFSET ?' in sql
        return original(conn, sql, params, columns)
    monkeypatch.setattr(sqlite_batch, 'fetch_rows', tracked)
    start = time.monotonic()
    result = read_requests(registry.db_path, answers_enabled=True)
    assert len(result) == count and all(row['can_answer'] for row in result)
    assert [row['body'] for row in result] == [f'Question {i}' for i in range(count)]
    assert len(calls) <= 12, 'projection repeated a query per request'
    assert time.monotonic() - start < 3
    calls.clear()
    assert len(registry.list_requests()) == count
    assert len(calls) == 5


@pytest.mark.parametrize("indexed", [False, True])
def test_devin_version_batch_uses_one_row_callback_for_many_sessions(indexed):
    import sqlite3
    from ccc_server.devin import _devin_cli_session_versions
    with sqlite3.connect(':memory:') as db:
        db.execute('CREATE TABLE message_nodes (row_id INTEGER PRIMARY KEY, session_id TEXT, created_at TEXT)')
        if indexed:
            db.execute('CREATE INDEX idx_message_nodes_session ON message_nodes (session_id)')
        db.executemany('INSERT INTO message_nodes VALUES (?,?,?)',
                       [(i, f'session-{i // 2}', str(i)) for i in range(1000)])
        db.execute("UPDATE message_nodes SET created_at = NULL WHERE row_id = 999")
        db.execute("DELETE FROM message_nodes WHERE row_id = 998")
        callbacks = []
        db.row_factory = lambda _cur, row: (callbacks.append(1), row)[1]
        requested = [f'session-{i}' for i in range(500)]
        result = _devin_cli_session_versions(db, requested + ['session-499', 'missing'])
    assert len(result) == 500
    assert result['session-0'] == [1, 2, '1']
    assert result['session-499'] == [999, 1, None]
    assert len(callbacks) == 1


def test_embedding_backfill_batches_only_one_bounded_slice(monkeypatch):
    import sqlite3
    from ccc_server import session_fts
    with sqlite3.connect(':memory:') as db:
        db.execute('CREATE TABLE sdoc (sid TEXT)')
        db.execute('CREATE TABLE semb (sid TEXT)')
        db.execute('CREATE TABLE semb_pending (sid TEXT PRIMARY KEY)')
        db.executemany('INSERT INTO sdoc VALUES (?)', [(str(i),) for i in range(2000)])
        callbacks = []
        db.row_factory = lambda _cur, row: (callbacks.append(1), row)[1]
        monkeypatch.setattr(session_fts, '_MAX_EMBED_SESSIONS_PER_SYNC', 32)
        assert session_fts._backfill_missing_embeddings(db) == 32
        assert len(callbacks) == 1
        assert session_fts._backfill_missing_embeddings(db) == 32
        assert db.execute('SELECT COUNT(*) FROM semb_pending').fetchone()[0] == 64


def test_model_observations_dedupe_before_catalog_enrichment(monkeypatch):
    row = {'engine': 'claude', 'model': 'example-model'}
    monkeypatch.setattr(server, '_load_session_overrides', lambda: {str(i): row for i in range(5000)})
    monkeypatch.setattr(server, '_load_spawn_registry', lambda: [row] * 5000)
    monkeypatch.setattr(server, '_codex_thread_registry_entries', lambda: {str(i): row for i in range(5000)})
    monkeypatch.setattr(server, '_spawned_sessions', [row] * 5000)
    monkeypatch.setattr(server, '_conv_meta_cache', {str(i): row for i in range(5000)})
    records = server._observed_model_records()
    assert len(records) == 5
    assert {r['source'] for r in records} == {
        'session-override', 'spawn-registry', 'codex-registry', 'live-spawn', 'transcript-cache'}


def test_existing_model_bucket_never_reloads_its_default(monkeypatch):
    monkeypatch.setattr(server, '_model_catalog_allows_model', lambda *a: True)
    monkeypatch.setattr(server, '_model_policy_blocks', lambda *a: False)
    def forbidden(*a):
        raise AssertionError('per-model enrichment re-read the engine default')
    monkeypatch.setattr(server, '_spawn_fallback_model_for_engine', forbidden)
    catalog = {'codex': {'models': [], '_index': {}, 'default': 'configured'}}
    for i in range(2000):
        server._model_catalog_add(catalog, 'codex', 'example-model', source='observed')
    assert len(catalog['codex']['models']) == 1
    assert catalog['codex']['default'] == 'configured'


def test_claude_family_only_saves_changed_edges(tmp_path, monkeypatch):
    from ccc_server import session_graph
    root = tmp_path / 'projects'
    project = root / 'known'
    agents = project / 'parent-session' / 'subagents'
    agents.mkdir(parents=True)
    transcript = project / 'parent-session.jsonl'
    transcript.write_text('{}\n')
    graph = session_graph._SessionGraph(tmp_path / 'graph.json')
    monkeypatch.setattr(server, 'PROJECTS_ROOT', root)
    monkeypatch.setattr(server, '_session_graph', graph)
    monkeypatch.setattr(server, '_find_session_jsonl', lambda sid: transcript)
    def enrich():
        graph._claude_task_enriched.clear()
        session_graph._session_graph_enrich_claude_task_subagents('parent-session')
    enrich()
    assert not graph._path.exists(), 'timestamp-only poll serialized an empty graph'
    agent = agents / 'agent-first.jsonl'
    agent.write_text(json.dumps({'type': 'user', 'message': {'content': 'First task'}}) + '\n')
    enrich()
    assert graph.parent_of('agent-first') == 'parent-session'
    first_write = graph._path.stat().st_mtime_ns
    enrich()
    assert graph._path.stat().st_mtime_ns == first_write, 'unchanged edges rewrote the graph'
    later_agents = root / 'other-copy' / 'parent-session' / 'subagents'
    later_agents.mkdir(parents=True)
    (later_agents / 'agent-later.jsonl').write_text('{}\n')
    enrich()
    assert graph.parent_of('agent-later') == 'parent-session', 'later subagent was hidden by caching'
    loaded = session_graph._SessionGraph(graph._path)
    loaded.load()
    assert loaded.parent_of('agent-later') == 'parent-session'
    loaded.add_edge('other-parent', 'agent-later', name='Updated task')
    loaded.save()
    assert loaded.parent_of('agent-later') == 'parent-session'
    assert loaded.edge_meta('agent-later')['name'] == 'Updated task'


def test_known_claude_status_and_usage_do_not_walk_other_projects(tmp_path, monkeypatch):
    from ccc_server import session_graph, morning_launch
    root = tmp_path / 'projects'
    project = root / 'known'
    project.mkdir(parents=True)
    sid = 'cached-session'
    transcript = project / (sid + '.jsonl')
    transcript.write_text(json.dumps({'type': 'assistant', 'message': {
        'id': 'message-1', 'model': 'example-model', 'content': [],
        'usage': {'input_tokens': 12, 'output_tokens': 3}}}) + '\n')
    monkeypatch.setattr(server, 'PROJECTS_ROOT', root)
    monkeypatch.setattr(server, '_find_session_jsonl', lambda requested: transcript)
    for engine in ('hermes', 'kimi', 'grok', 'codex', 'gemini', 'devin_cli', 'cursor', 'antigravity'):
        monkeypatch.setattr(server, '_is_' + engine + '_session', lambda sid: False)
    monkeypatch.setattr(server, '_load_session_registry', lambda: {})
    monkeypatch.setattr(server, '_load_desktop_app_metadata', lambda: {})
    monkeypatch.setattr(server, '_get_session_override', lambda sid: {})
    original_iterdir = Path.iterdir
    def iterdir(directory):
        assert directory != root, 'known transcript re-enumerated every project'
        return original_iterdir(directory)
    monkeypatch.setattr(Path, 'iterdir', iterdir)
    status = session_graph.session_live_status(sid, '')
    assert status['recently_written'] and not status['live']
    first_mtime = status['transcript_mtime']
    os.utime(transcript, (first_mtime + 1, first_mtime + 1))
    assert session_graph.session_live_status(sid, '')['transcript_mtime'] > first_mtime
    usage = morning_launch.extract_session_usage(sid)
    assert usage['total_input_tokens'] == 12
    assert usage['total_output_tokens'] == 3


def test_known_task_liveness_uses_fresh_stats_without_project_globs(tmp_path, monkeypatch):
    from ccc_server import session_graph
    root = tmp_path / 'projects'
    agents = root / 'known' / 'parent-session' / 'subagents'
    agents.mkdir(parents=True)
    transcript = agents / 'agent-child.jsonl'
    transcript.write_text(json.dumps({'type': 'assistant', 'message': {
        'content': [{'type': 'tool_use', 'id': 'tool-1', 'name': 'Read', 'input': {}}]}}) + '\n')
    graph = session_graph._SessionGraph(tmp_path / 'graph.json')
    monkeypatch.setattr(server, 'PROJECTS_ROOT', root)
    monkeypatch.setattr(server, '_session_graph', graph)
    session_graph._session_graph_enrich_claude_task_subagents('parent-session')
    original_glob = type(root).glob
    calls = []
    def observed_glob(path, pattern, *args, **kwargs):
        calls.append((path, pattern))
        return original_glob(path, pattern, *args, **kwargs)
    monkeypatch.setattr(type(root), 'glob', observed_glob)
    child = graph.family_tree('parent-session')['children'][0]
    assert child['active'] is True and not calls
    transcript.write_text(json.dumps({'type': 'assistant', 'message': {
        'content': [{'type': 'text', 'text': 'Finished.'}], 'stop_reason': 'end_turn'}}) + '\n')
    child = graph.family_tree('parent-session')['children'][0]
    assert child['active'] is False and child['mtime'] == transcript.stat().st_mtime
    assert not calls, 'known children re-walked every project during family polling'
    # Removed copies fall back to another project, then become cheap again.
    other = root / 'copy' / 'parent-session' / 'subagents' / transcript.name
    other.parent.mkdir(parents=True)
    other.write_bytes(transcript.read_bytes())
    transcript.unlink()
    assert graph.family_tree('parent-session')['children'][0]['mtime'] == other.stat().st_mtime
    assert calls
    calls.clear()
    assert graph.family_tree('parent-session')['children'][0]['active'] is False
    assert not calls


def test_concurrent_family_polls_share_task_discovery(tmp_path, monkeypatch):
    """A slow directory walk must not be duplicated by each boot request."""
    from ccc_server import session_graph
    import threading
    root = tmp_path / 'projects'
    root.mkdir()
    graph = session_graph._SessionGraph(tmp_path / 'graph.json')
    monkeypatch.setattr(server, 'PROJECTS_ROOT', root)
    monkeypatch.setattr(server, '_session_graph', graph)
    entered, release = threading.Event(), threading.Event()
    walks = []
    original = Path.glob
    def glob(directory, pattern):
        if directory == root:
            walks.append(pattern)
            entered.set()
            assert release.wait(3)
        return original(directory, pattern)
    monkeypatch.setattr(Path, 'glob', glob)
    first = threading.Thread(target=session_graph._session_graph_enrich_claude_task_subagents, args=('parent',))
    first.start()
    try:
        assert entered.wait(3)
        second = threading.Thread(target=session_graph._session_graph_enrich_claude_task_subagents, args=('parent',))
        second.start()
        second.join(.5)
        shared = not second.is_alive()
    finally:
        release.set()
        first.join(3)
        second.join(3)
    assert shared, 'concurrent poll waited on or duplicated the slow discovery'
    assert len(walks) == 1
    # Completion must not permanently hide agents written after the first poll.
    agents = root / 'later-copy' / 'parent' / 'subagents'
    agents.mkdir(parents=True)
    (agents / 'agent-later.jsonl').write_text('{}\n')
    graph._claude_task_enriched.clear()
    session_graph._session_graph_enrich_claude_task_subagents('parent')
    assert graph.parent_of('agent-later') == 'parent'


def test_claude_status_polls_share_process_snapshot(monkeypatch):
    from ccc_server import session_graph
    from types import SimpleNamespace
    server._reset_ttl_memo_caches()
    scans = []
    def run(args, **kwargs):
        scans.append(args)
        return SimpleNamespace(stdout='123 claude\n' if '-A' in args else 'PID TT\n123 pts/1\n')
    monkeypatch.setattr(session_graph.subprocess, 'run', run)
    monkeypatch.setattr(server, '_proc_cwd', lambda pid: '/example')
    monkeypatch.setattr(server, '_proc_ancestor_terminal', lambda pid: ('terminal', 100))
    monkeypatch.setattr(server, '_is_real_tty', lambda tty: bool(tty))
    try:
        for _ in range(25):
            assert session_graph.find_live_claude_processes()[0]['pid'] == 123
        assert len(scans) == 2, 'each status poll launched its own process enumeration'
        server._reset_ttl_memo_caches()
        assert session_graph.find_live_claude_processes()[0]['pid'] == 123
        assert len(scans) == 4, 'snapshot never refreshed'
    finally:
        server._reset_ttl_memo_caches()


def test_indexed_hot_change_skips_cold_sidebar_page_scan(tmp_path, monkeypatch):
    from ccc_server import archive_sidebar_pages, archive_store

    stamp = 2_000_000_000
    cache_file = tmp_path / "archive.json"
    cold = [
        {"session_id": f"cold-{i}", "mtime": stamp - 30 * 86400}
        for i in range(300)
    ]
    aging = {"session_id": "aging", "mtime": stamp - archive_store.HOT_SECONDS + 5}
    aging_next = {"session_id": "aging-next", "mtime": stamp - archive_store.HOT_SECONDS + 15}
    monkeypatch.setattr(archive_sidebar_pages, "_MAX_DEFERRED_COLD_ROWS", 1)
    recent = {"session_id": "hot", "mtime": stamp}
    options = dict(
        complete=True, sidebar_key=_ALL_KEY,
        sidebar_pages=(server._ARCHIVE_SIDEBAR_PACKED_VERSION, server._archive_list_pack_static),
    )

    def publish(at, rows, base=None):
        return archive_store.save(cache_file, {
            "schema_version": 1, "build_id": "1",
            "entries": {_ALL_KEY: {"cached_at": at, "conversations": rows}},
        }, base_entry=base, **options)

    def refresh(at, *updates):
        data = archive_store.load(cache_file, key=_ALL_KEY, row_index=True)
        entry = data["entries"][_ALL_KEY]
        replacements = {row["session_id"]: row for row in updates}
        merged = [replacements.get(row["session_id"], row) for row in entry["conversations"]]
        assert publish(at, merged, entry)

    assert publish(stamp, [*cold, aging, aging_next, recent]) == 303
    statements = []
    connect = archive_store._connect

    def traced(*args, **kwargs):
        con = connect(*args, **kwargs)
        con.set_trace_callback(statements.append)
        return con

    monkeypatch.setattr(archive_store, "_connect", traced)
    refresh(stamp + 2, dict(recent, first_message="first change after full publication"))
    assert not any("SELECT identity,rowid,digest FROM rows" in sql for sql in statements)
    assert not any("INTO sidebar_pages" in sql for sql in statements)

    statements.clear()
    refresh(stamp + 6, dict(recent, first_message="one hot row became cold"))
    assert not any("SELECT identity,rowid,digest FROM rows" in sql for sql in statements)
    packed_pages = [sql for sql in statements if "INTO sidebar_pages" in sql]
    assert len(packed_pages) == 1
    assert f",{archive_sidebar_pages._DEFERRED_COLD_BUCKET}," in packed_pages[0]

    statements.clear()
    edited = dict(cold[0], first_message="cold edit")
    refresh(stamp + 7, edited)
    scans = [sql for sql in statements if "SELECT identity,rowid,digest FROM rows" in sql]
    assert len(scans) == 1
    assert "rowid%128 IN" in scans[0]

    version, project = options["sidebar_pages"]

    def read_at(con, at):
        hot = archive_store.load(cache_file, key=_ALL_KEY, hot=True, now=at)
        current = {archive_store.identity(row): row for row in hot["entries"][_ALL_KEY]["conversations"]}
        rows, _ = archive_sidebar_pages.read(
            con, _ALL_KEY, at, version, dict(current), 1 << 24, {},
        )
        return rows, current

    with connect(cache_file, write=True) as con:
        observed, current = read_at(con, stamp + 7)
        assert observed[0]["first_message"] == "cold edit"
        assert isinstance(observed[-3], archive_sidebar_pages.StoredRow)
        con.execute("BEGIN")
        archive_sidebar_pages.publish(con, _ALL_KEY, stamp + 7, version, current, project)
        expected, _ = read_at(con, stamp + 7)
        assert observed == expected
        con.rollback()

    refresh(stamp + 16, dict(recent, first_message="cold spill page reached capacity"))
    with connect(cache_file) as con:
        observed, _ = read_at(con, stamp + 16)
        assert [row["session_id"] for row in observed[-3:]] == ["aging", "aging-next", "hot"]
        assert con.execute(
            "SELECT 1 FROM sidebar_pages WHERE bucket=?",
            (archive_sidebar_pages._DEFERRED_COLD_BUCKET,),
        ).fetchone() is None


@pytest.mark.parametrize("body_size", [10, 12_000])
def test_point_update_cools_many_small_rows_within_page_byte_budget(tmp_path, monkeypatch, body_size):
    from ccc_server import archive_sidebar_pages, archive_store

    stamp = 2_000_000_000
    cache_file = tmp_path / "archive.json"
    cold = [
        {"session_id": f"cold-{index}", "mtime": stamp - 30 * 86400}
        for index in range(300)
    ]
    cooling = [
        {"session_id": f"cooling-{index}", "mtime": stamp - archive_store.HOT_SECONDS + 5,
         "first_message": "a" * body_size}
        for index in range(48)
    ]
    recent = {"session_id": "recent", "mtime": stamp}
    version = server._ARCHIVE_SIDEBAR_PACKED_VERSION
    project = server._archive_list_pack_static

    def publish(at, rows, base=None):
        return archive_store.save(cache_file, {
            "schema_version": 1, "build_id": "1",
            "entries": {_ALL_KEY: {"cached_at": at, "conversations": rows}},
        }, base_entry=base, point_update=base is not None, complete=True,
            sidebar_key=_ALL_KEY, sidebar_pages=(version, project))

    assert publish(stamp, [*cold, *cooling, recent]) == 349
    first = archive_store.load(cache_file, key=_ALL_KEY, metadata_only=True)["entries"][_ALL_KEY]
    assert publish(stamp + 1, [dict(recent, first_message="prime")], first)
    base = archive_store.load(cache_file, key=_ALL_KEY, metadata_only=True)["entries"][_ALL_KEY]

    reads = []
    build_bucket = archive_sidebar_pages._build_bucket

    def count_build(con, group, project):
        reads.append(len(group))
        return build_bucket(con, group, project)

    monkeypatch.setattr(archive_sidebar_pages, "_build_bucket", count_build)
    finished = stamp + 6
    assert publish(finished, [dict(recent, first_message="updated")], base)
    if body_size == 10:
        assert reads == [48], "ordinary cold buckets were read after a hot-only update"

    conn = archive_store._connect(cache_file, write=True)
    try:
        payload, = conn.execute(
            "SELECT payload FROM sidebar_pages WHERE variant=? AND bucket=?",
            (_ALL_KEY, archive_sidebar_pages._DEFERRED_COLD_BUCKET),
        ).fetchone()
        _, cooled = archive_sidebar_pages._decode_page(payload)
        assert 0 < len(cooled) <= len(cooling)
        if body_size == 12_000:
            assert len(cooled) < len(cooling)
        raw_bytes = sum(len(conn.execute(
            "SELECT CAST(body AS BLOB) FROM rows WHERE variant=? AND identity=?",
            (_ALL_KEY, rid),
        ).fetchone()[0]) for rid in cooled)
        assert raw_bytes <= 512 << 10

        hot = archive_store.load(cache_file, key=_ALL_KEY, hot=True, now=finished)
        current = {archive_store.identity(row): row for row in hot["entries"][_ALL_KEY]["conversations"]}
        packed, _ = archive_sidebar_pages.read(conn, _ALL_KEY, finished, version, dict(current), 1 << 24, {})
        conn.execute("BEGIN")
        archive_sidebar_pages.publish(conn, _ALL_KEY, finished, version, current, project)
        rebuilt, _ = archive_sidebar_pages.read(conn, _ALL_KEY, finished, version, dict(current), 1 << 24, {})
        assert packed == rebuilt
        assert [row["session_id"] for row in packed] == [
            row["session_id"] for row in [*cold, *cooling, recent]
        ]
    finally:
        conn.close()


@pytest.mark.parametrize("legacy_index", [False, True])
def test_archive_hot_body_reads_sort_only_row_ids(tmp_path, monkeypatch, legacy_index):
    """Keep hot archive bodies out of SQLite's temporary sorter."""
    from ccc_server import archive_store

    now = 2_000_000_000
    target = tmp_path / "archive.json"
    rows = [{"session_id": f"row-{i}", "mtime": now} for i in range(400)]
    archive_store.save(target, {
        "entries": {"base": {"cached_at": 9, "conversations": rows}},
    }, complete=True)
    conn = archive_store._connect(target, write=True)
    try:
        with conn:
            conn.execute("UPDATE rows SET position = 399 - position")
            if legacy_index:
                conn.execute("DROP INDEX rows_hot_roots")
    finally:
        conn.close()
    connect = archive_store._connect
    statements = []

    def traced(*args, **kwargs):
        con = connect(*args, **kwargs)
        con.set_trace_callback(statements.append)
        return con

    monkeypatch.setattr(archive_store, "_connect", traced)
    snapshot = archive_store.load(target, hot=True, now=now)
    assert snapshot["entries"]["base"]["conversations"] == rows[::-1]
    ordered = next(sql for sql in statements if "ORDER BY position" in sql)
    assert "SELECT rowid FROM selected" in ordered
    assert "body" not in ordered
    body_reads = [sql for sql in statements if "SELECT rowid,body FROM rows" in sql]
    assert len(body_reads) == 3


def test_detached_archive_lineage_loads_full_metadata_only_for_misses(monkeypatch, tmp_path):
    from ccc_server import conv_meta_store, log_parse

    target = tmp_path / "metadata.json"
    version = log_parse._CONV_META_SCHEMA_VERSION
    entries = {}
    transcripts = []
    for index in range(100):
        path = tmp_path / f"transcript-{index}.jsonl"
        path.write_text("{}\n")
        stat = path.stat()
        entries[str(path)] = {
            "mtime": stat.st_mtime,
            "lineage_head": {"parent": "", "origin": "", "token": [1, stat.st_mtime_ns, stat.st_size]},
        }
        transcripts.append(path)
    conv_meta_store.save(target, version, entries)
    # Simulate a pre-upgrade store. One pass should warm the projection
    # while retaining an unrelated full metadata field.
    writer = sqlite3.connect(conv_meta_store.database_path(target))
    try:
        writer.execute("DROP TABLE lineage")
    finally:
        writer.close()
    monkeypatch.setattr(server, "_CONV_META_CACHE_FILE", target)
    monkeypatch.setattr(server, "_conv_meta_cache", {})
    monkeypatch.setattr(server, "_conv_meta_cache_dirty", False)
    monkeypatch.setattr(log_parse, "_conv_meta_dirty_paths", set())

    read = conv_meta_store.get
    calls = []

    def read_metadata(conn, version, path):
        calls.append(path)
        return read(conn, version, path)

    monkeypatch.setattr(conv_meta_store, "get", read_metadata)
    server._load_conv_meta_cache(lazy=True)
    try:
        for path in transcripts:
            assert server._continued_from_session_id_from_transcript(path) == ""
        assert len(calls) == len(transcripts)
        server._save_conv_meta_cache()
    finally:
        server._conv_meta_cache.connection.close()
    calls.clear()
    changed = transcripts[-1]
    changed.write_text(json.dumps({"type": "user", "message": {
        "content": "Origin session id: changed-12345678",
    }}) + "\n")
    server._load_conv_meta_cache(lazy=True)
    try:
        for path in transcripts[:-1]:
            assert server._continued_from_session_id_from_transcript(path) == ""
        assert server._continued_from_session_id_from_transcript(changed) == "changed-12345678"
        assert calls == [str(changed)]
        assert server._conv_meta_cache[str(changed)]["mtime"] == entries[str(changed)]["mtime"]
    finally:
        server._conv_meta_cache.connection.close()


def test_archive_scoped_spawn_markers_stat_only_requested_sessions(monkeypatch, tmp_path):
    from contextlib import contextmanager

    import server

    marker_dir = tmp_path / "markers"
    marker_dir.mkdir()
    requested = marker_dir / " selected .json"
    requested.write_text('{"spawned_via":"ui"}')
    for index in range(20):
        (marker_dir / f"other-{index}.json").write_text('{"spawned_via":"api"}')
    monkeypatch.setattr(server, "SPAWN_MARKERS_DIR", marker_dir)
    monkeypatch.setattr(server, "_SPAWN_MARKER_MEMO", {"dir": None, "ts": 0, "out": {}})
    monkeypatch.setattr(server, "_SPAWN_MARKER_FILE_CACHE", {})
    monkeypatch.setattr(server, "_SPAWN_MARKER_INDEX_LOADED", set())
    monkeypatch.setattr(server, "_SPAWN_MARKER_INDEX_DIR_MTIME", {})

    scans = []
    real_scandir = os.scandir

    class Entry:
        def __init__(self, entry):
            self.entry = entry
            self.name = entry.name
            self.path = entry.path

        def is_file(self):
            return self.entry.is_file()

        def stat(self):
            scans.append(self.name)
            return self.entry.stat()

    @contextmanager
    def track_scandir(directory):
        with real_scandir(directory) as entries:
            yield (Entry(entry) if directory == marker_dir else entry for entry in entries)

    monkeypatch.setattr(os, "scandir", track_scandir)
    assert server._load_spawn_markers([]) == {}
    assert scans == []
    scoped = server._load_spawn_markers(["selected", "missing"])
    assert scoped == {"selected": {"lane": "workers", "spawned_via": "ui"}}
    assert scans == [requested.name]
    assert not server._spawn_marker_index_path().exists()

    full = server._load_spawn_markers()
    assert len(full) == 21
    assert full["selected"] == scoped["selected"]
    assert server._spawn_marker_index_path().is_file()

    scans.clear()
    scoped = server._load_spawn_markers(["selected"])
    scoped["selected"]["spawned_via"] = "changed"
    assert server._load_spawn_markers(["selected"]) == {"selected": full["selected"]}
    assert scans == []


def test_one_shot_archive_refresh_does_not_schedule_full_marker_rescan(monkeypatch, tmp_path):
    from unittest import mock

    from ccc_server import cpu_priority

    marker_dir = tmp_path / "markers"
    marker_dir.mkdir()
    marker = marker_dir / "one.json"
    marker.write_text('{"spawned_via":"ui"}')
    monkeypatch.setattr(server, "SPAWN_MARKERS_DIR", marker_dir)
    monkeypatch.setattr(server, "_SPAWN_MARKER_MEMO", {"dir": None, "ts": 0, "out": {}})
    monkeypatch.setattr(server, "_SPAWN_MARKER_FILE_CACHE", {})
    monkeypatch.setattr(server, "_SPAWN_MARKER_INDEX_LOADED", set())
    monkeypatch.setattr(server, "_SPAWN_MARKER_INDEX_DIR_MTIME", {})
    monkeypatch.setattr(server, "_SPAWN_MARKER_REVALIDATING", threading.Event())
    monkeypatch.setattr(server, "_WT_DISPLAY_SNAPSHOT_ONLY", False)
    assert server._load_spawn_markers()["one"]["spawned_via"] == "ui"
    assert server._spawn_marker_index_path().is_file()

    # Give the worker a cold memo with a valid on-disk marker index.
    server._SPAWN_MARKER_MEMO.update(dir=None, ts=0, out={})
    server._SPAWN_MARKER_FILE_CACHE.clear()
    server._SPAWN_MARKER_INDEX_LOADED.clear()
    server._SPAWN_MARKER_INDEX_DIR_MTIME.clear()

    def compute(*args, **kwargs):
        assert server._load_spawn_markers(["one"])["one"]["spawned_via"] == "ui"
        marker.write_text('{"spawned_via":"api"}')
        server._SPAWN_MARKER_MEMO["ts"] -= server._SPAWN_MARKER_MEMO_TTL_S + 1
        assert server._load_spawn_markers(["one"])["one"]["spawned_via"] == "api"
        return [], True

    monkeypatch.setattr(cpu_priority, "set_background_priority", lambda role: None)
    monkeypatch.setattr(server, "_load_conv_meta_cache", lambda **kwargs: None)
    monkeypatch.setattr(server, "_load_archive_question_scores", lambda path: server._SOFT_BLOCK_SCORE_MEMO)
    monkeypatch.setattr(server, "_archive_compute_rows", compute)
    monkeypatch.setattr(server, "_ARCHIVE_COMPUTE_LAST_PHASES", {})
    output = tmp_path / "result.json"
    with mock.patch.object(server.threading, "Thread") as thread:
        assert server._archive_refresh_worker_main("e30=", output) == 0
        thread.assert_not_called()
    assert server._SPAWN_MARKER_BACKGROUND_REVALIDATION


@pytest.mark.parametrize("full_seed", [False, True], ids=["signature-match", "full-rebuild"])
def test_detached_archive_reuses_proven_row_bodies_after_one_canonical_change(
    tmp_path, monkeypatch, full_seed,
):
    from ccc_server import archive_store, cpu_priority

    now = 2_000_000_000
    key = server._archive_response_cache_key()
    cache = tmp_path / "archive.json"
    output = tmp_path / "result.json"
    basis_path = output.with_suffix(".json.basis")
    previous = {}
    signature = "match"
    live = set()
    refresh_engines = set()
    codex_rows = []
    rows = [
        {"session_id": f"dormant-{i}", "engine": "hermes", "mtime": now - 86400}
        for i in range(300)
    ]
    rows.extend([
        {"session_id": " legacy ", "engine": "hermes", "mtime": now - 86400},
        {"session_id": "parent", "engine": "claude", "mtime": 1},
        {"session_id": "child", "engine": "claude", "mtime": now - 86400,
         "parent_session_id": "parent"},
    ])

    def publish():
        archive_store.save(cache, {
            "schema_version": server._ARCHIVE_RESPONSE_CACHE_SCHEMA_VERSION,
            "build_id": server._ARCHIVE_RESPONSE_CACHE_BUILD_ID,
            "entries": {key: {"cached_at": now, "signature": signature, "conversations": rows}},
        }, complete=True, sidebar_key=key,
           sidebar_pages=(server._ARCHIVE_SIDEBAR_PACKED_VERSION, server._archive_list_pack_static))

    def worker(*, proof=None):
        inputs = {"rows": list(previous)}
        if proof is not None:
            inputs["hot_reuse"] = proof
        basis_path.write_text(json.dumps(inputs))
        assert server._archive_refresh_worker_main("e30=", output) == 0
        return server._read_archive_refresh_result(output, basis=previous)[0]

    monkeypatch.setattr(server, "_ARCHIVE_RESPONSE_CACHE_FILE", cache)
    monkeypatch.setattr(server, "_ARCHIVE_RESPONSE_CACHE", {})
    monkeypatch.setattr(server, "_ARCHIVE_RESPONSE_CACHE_LOADED", True)
    monkeypatch.setattr(server, "_ARCHIVE_SERVE_TTL", 0)
    monkeypatch.setattr(server, "_WT_DISPLAY_SNAPSHOT_ONLY", False)
    monkeypatch.setattr(server.time, "time", lambda: now)
    monkeypatch.setattr(server, "_archive_corpus_signature", lambda: signature)
    monkeypatch.setattr(server, "_archive_signature_delta", lambda *_: (["changed.jsonl"], [], refresh_engines))
    monkeypatch.setattr(server, "_build_archive_conversations", lambda **kwargs: rows)
    monkeypatch.setattr(server, "find_all_conversations", lambda **kwargs: [rows[0]])
    monkeypatch.setattr(server, "find_codex_conversations", lambda **kwargs: codex_rows)
    monkeypatch.setattr(server, "find_codex_cloud_conversations", lambda **kwargs: [])
    monkeypatch.setattr(server, "_load_conv_meta_cache", lambda **kwargs: None)
    monkeypatch.setattr(server, "_save_conv_meta_cache", lambda: None)
    monkeypatch.setattr(server, "_load_archive_question_scores", lambda path: server._SOFT_BLOCK_SCORE_MEMO)
    monkeypatch.setattr(server, "_discover_live_session_ids", lambda: live)
    monkeypatch.setattr(server, "_archive_session_is_live", lambda sid: sid in live)
    monkeypatch.setattr(server, "_load_session_registry", lambda: {})
    monkeypatch.setattr(server, "_load_spawn_markers", lambda ids: {
        "legacy": {"spawned_via": "api"},
    } if "legacy" in ids else {})
    monkeypatch.setattr(server, "_spawn_registry_entries_by_session", lambda **kwargs: {})
    monkeypatch.setattr(server, "_watchtower_worker_display_inputs", lambda: (set(), {}, {}, [], {}))
    monkeypatch.setattr(server, "_WT_DISPLAY_SNAPSHOT_ONLY", False)
    monkeypatch.setattr(cpu_priority, "set_background_priority", lambda role: None)
    names = {}
    monkeypatch.setattr(server, "_load_session_name_overrides", lambda: names)
    if not full_seed:
        publish()
    seed = worker(proof={})
    assert seed["phases"]["tier"] == ("full" if full_seed else "match")
    assert seed["from_cache"] is not full_seed
    assert seed["hot_reuse"]["stamp"] == now
    assert len(seed["hot_reuse"]["rows"]) == len(rows) - 1
    assert " legacy " not in seed["hot_reuse"]["rows"]
    if full_seed:
        assert list(seed["transfer_rows"]) == list(worker()["transfer_rows"])
    previous.update(seed["transfer_rows"])

    # One changed canonical body and a new name outside the corpus signature.
    rows[0]["last_assistant_text"] = "New reply"
    names["dormant-1"] = "Renamed"
    live.add("dormant-2")
    now += 1
    signature = "one-file"
    decoded_sids = []
    decode = archive_store._decode_full_batch

    def recorded(bodies):
        decoded = decode(bodies)
        decoded_sids.extend(row.get("session_id") for row in decoded)
        return decoded

    monkeypatch.setattr(archive_store, "_decode_full_batch", recorded)
    reused = worker(proof=seed["hot_reuse"])
    assert set(decoded_sids) == {"dormant-0", "dormant-1", "dormant-2", " legacy "}
    assert len(decoded_sids) == 4
    assert reused["phases"]["point_rows"] == 1
    assert reused["phases"]["hot_reused"] == 299
    assert reused["hot_reuse"]["carry_from"] == now - 1
    assert reused["hot_reuse"]["changed"] == ["dormant-0"]
    assert set(reused["hot_reuse"]["rows"]) == {"dormant-0"}
    assert list(reused["transfer_rows"]) == list(worker()["transfer_rows"])
    assert reused["rows"][0]["last_assistant_text"] == "New reply"
    assert reused["rows"][1]["display_name"] == "Renamed"
    assert reused["rows"][2]["is_live"] is True
    assert reused["rows"][-3]["spawned_via"] == "api"
    assert [row["session_id"] for row in reused["rows"][-2:]] == ["parent", "child"]


    # A basis from before a different publication must not borrow raw bodies.
    decoded_sids.clear()
    fallback = worker(proof=seed["hot_reuse"])
    assert len(decoded_sids) == len(rows)
    assert fallback["phases"]["hot_reused"] == 0
    assert list(fallback["transfer_rows"]) == list(reused["transfer_rows"])

    current = server._archive_refresh_reuse_basis(seed["hot_reuse"], reused)
    assert current["stamp"] == now
    assert len(current["rows"]) == 300
    assert "dormant-1" not in current["rows"]
    assert "dormant-2" not in current["rows"]
    assert current["rows"]["dormant-0"] == reused["hot_reuse"]["rows"]["dormant-0"]
    previous.clear()
    previous.update(reused["transfer_rows"])
    decoded_sids.clear()
    steady = worker(proof=current)
    assert set(decoded_sids) == {"dormant-1", "dormant-2", " legacy "}
    assert steady["phases"]["hot_reused"] == 300
    assert list(steady["transfer_rows"]) == list(reused["transfer_rows"])

    # A mixed refresh uses the comparison inside the canonical writer.
    previous.clear()
    previous.update(steady["transfer_rows"])
    now += 1
    signature = "one-file-and-codex"
    rows[0]["last_assistant_text"] = "Second reply"
    refresh_engines.add("codex")
    codex_rows.append({"session_id": "codex-1", "source": "codex", "engine": "codex",
                       "mtime": now - 86400})
    decoded_sids.clear()
    mixed = worker(proof=current)
    assert mixed["phases"]["engines"] == ["codex"]
    assert mixed["phases"]["hot_reused"] == 299
    assert set(decoded_sids) == {"dormant-0", "dormant-1", "dormant-2", " legacy ", "codex-1"}
    assert mixed["hot_reuse"]["carry_from"] == now - 1
    assert mixed["hot_reuse"]["changed"] == ["codex-1", "dormant-0"]
    assert mixed["rows"][0]["last_assistant_text"] == "Second reply"
    assert list(mixed["transfer_rows"]) == list(worker()["transfer_rows"])

    current = server._archive_refresh_reuse_basis(current, mixed)
    previous.clear()
    previous.update(mixed["transfer_rows"])
    now += 1
    signature = "codex-removal"
    codex_rows.clear()
    after_removal = worker(proof=current)
    assert after_removal["hot_reuse"]["changed"] == ["codex-1"]
    assert all(row.get("session_id") != "codex-1" for row in after_removal["rows"])
    assert list(after_removal["transfer_rows"]) == list(worker()["transfer_rows"])


def test_client_conversations_scale_is_one_wt_query_and_warm_polls_are_free(tmp_path, monkeypatch):
    """Client conversations: N chats must cost N parses once, one batched
    WatchTower read, and nothing at all on an unchanged poll."""
    from ccc_server import client_conversations as cc
    from tests.test_client_conversations import write_eve, write_wt

    for n in range(60):
        write_eve(tmp_path, sid=f"00000000-0000-0000-0000-{n:012d}", run=f"wrun_{n}")
    _, requests = write_eve(tmp_path)
    wt = write_wt(tmp_path)
    history = tmp_path / "history.json"
    history.write_text(json.dumps({"chats": [
        {"chat": f"chat-{n}", "client": "Example", "messages": [
            {"timestamp": 1_800_000_000, "text": "Hello", "direction": "inbound"}
        ]}
        for n in range(250)
    ]}))
    state = tmp_path / "state"
    state.mkdir()
    (state / cc.CONFIG_NAME).write_text(json.dumps({
        "sources": [{"type": "eve", "sessions_dir": str(tmp_path / "eve-sessions"),
                     "requests": str(requests)}, {"type": "history", "snapshot": str(history)}],
        "watchtower_db": str(wt)}))
    monkeypatch.setattr(cc, "_state_dir", lambda: state)
    cc.reset_for_tests()
    try:
        rows = cc.payload(now=1_800_000_000 + 86400)["rows"]
        assert len(rows) >= 61
        assert sum(row["system"] == "history" for row in rows) == 250
        assert cc.COUNTERS["parse"] == 63          # 61 sessions, request log, history snapshot
        assert cc.COUNTERS["wt_query"] == 1        # batched, not per row
        before = dict(cc.COUNTERS)
        for _ in range(5):
            cc.payload(now=1_800_000_000 + 86400)
        assert cc.COUNTERS == before
        cc.reset_for_tests()                       # restart: persisted cache
        cc.payload(now=1_800_000_000 + 86400)
        assert cc.COUNTERS["parse"] == 0
    finally:
        cc.reset_for_tests()


def test_freehand_rows_read_each_transcript_once_even_after_a_restart(tmp_path, monkeypatch):
    """N transcripts cost N reads once, shared sidecars are loaded once per
    call, and neither an unchanged poll nor a restart reads any of them."""
    from ccc_server import freehand

    folder = tmp_path / "acp" / "freehand"
    folder.mkdir(parents=True)
    for n in range(60):
        (folder / f"20260101-000000-{n:06x}.jsonl").write_text(
            json.dumps({"type": "user_text", "text": f"task {n}"}) + "\n")
    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path / "freehand-home"))
    monkeypatch.setattr(server, "COMMAND_CENTER_STATE_DIR", tmp_path)
    monkeypatch.setattr(server, "_ACP_TRANSCRIPT_DIR", tmp_path / "acp")
    monkeypatch.setattr(freehand, "_FREEHAND_ROW_CACHE_SOURCE", [None])
    calls = {"read": 0, "names": 0}
    real_summary = freehand._freehand_transcript_summary

    def summary(path):
        calls["read"] += 1
        return real_summary(path)

    def names():
        calls["names"] += 1
        return {}

    monkeypatch.setattr(freehand, "_freehand_transcript_summary", summary)
    monkeypatch.setattr(server, "_load_session_name_overrides", names)

    def poll():
        return freehand.find_freehand_conversations(repo_only=False)

    assert len(poll()) == 60
    assert calls == {"read": 60, "names": 1}
    assert len(poll()) == 60
    assert calls == {"read": 60, "names": 2}
    freehand._FREEHAND_ROW_CACHE_SOURCE[0] = None  # restart: persisted cache
    freehand._FREEHAND_ROW_CACHE.clear()
    assert len(poll()) == 60
    assert calls == {"read": 60, "names": 3}
