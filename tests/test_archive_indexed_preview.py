import json
import math
import os
import sqlite3
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import server
from ccc_server import archive_preview, archive_sidebar_pages, archive_store, continuation_topics, engines


@pytest.mark.parametrize("edge_limit, edge_bytes, body_bytes", [
    (8192, 512, 65536),
    (1, 512, 65536),
    (8192, 1, 1),
])
def test_indexed_preview_preserves_order_counts_and_live_context(tmp_path, monkeypatch,
                                                                 edge_limit, edge_bytes, body_bytes):
    monkeypatch.setattr(archive_preview, "_MAX_BATCHED_EDGES", edge_limit)
    monkeypatch.setattr(archive_preview, "_MAX_EDGE_BYTES", edge_bytes)
    monkeypatch.setattr(archive_preview, "_MAX_BATCHED_BODY_BYTES", body_bytes)
    now = 2_000_000_000
    key = server._archive_response_cache_key()
    path = tmp_path / "archive.json"
    monkeypatch.setattr(server, "_ARCHIVE_RESPONSE_CACHE_FILE", path)
    monkeypatch.setattr(server._idea_tickets, "idea_ticket_rows_map", lambda: {
        "archived-child": {"explicitly_archived": True},
    })
    monkeypatch.setattr(server, "_archive_list_ticket_updates", lambda *args: None)
    monkeypatch.setattr(server, "_trace_row_flicker", lambda *args, **kwargs: None)
    monkeypatch.setattr(continuation_topics, "attach_topics", lambda *args, **kwargs: None)
    monkeypatch.setattr(server, "_load_conversation_lifecycle_sets",
                        lambda: ({"archived"}, {"trashed-child"}))
    monkeypatch.setattr(server, "_codex_deleted_thread_ids", lambda: {"deleted"})
    monkeypatch.setattr(server, "_load_session_lane_overrides", lambda: {"archived": "other"})
    monkeypatch.setattr(server, "_load_usage_limit_resumes", lambda: {})
    monkeypatch.setattr(server, "_archive_list_row_overlays", lambda: {
        "old-root": {"task_title": "Live title update"},
    })
    monkeypatch.setattr(server._session_graph, "parent_snapshot", lambda: {
        "graph-child": "old-root",
    })
    monkeypatch.setattr(server, "queued_wait_snapshot", lambda **kwargs: {
        "old-root": {"items": 2, "wait_s": 7.5},
        "archived": {"items": 1, "wait_s": 3},
        "missing": {"items": 1, "wait_s": 2},
    })
    older = [
        {"session_id": "old-root", "mtime": now - 20_000, "state": "working"},
        {"session_id": "old-lane", "mtime": 2, "continued_from_session_id": "old-root"},
        {"session_id": "old-grandchild", "mtime": 3, "parent_session_id": "old-lane"},
        {"session_id": "graph-child", "mtime": 3},
        {"session_id": "pin", "mtime": 5, "pinned": True},
        {"session_id": "trashed-child", "mtime": 6, "parent_session_id": "old-root"},
        {"session_id": "archived-child", "mtime": 7, "parent_session_id": "old-root"},
        {"session_id": "archived", "mtime": 8, "codex_state": "working"},
        {"session_id": "deleted", "mtime": now + 1, "engine": "codex", "state": "working"},
        {"session_id": "moved", "mtime": 1, "idea_ticket": {"moved_at": now}},
    ]
    recent = [{"session_id": f"row-{i}", "mtime": now - i} for i in range(540)]
    rows = older + recent
    schema = server._ARCHIVE_RESPONSE_CACHE_SCHEMA_VERSION
    build = server._ARCHIVE_RESPONSE_CACHE_BUILD_ID
    snapshot = {"schema_version": schema, "build_id": build, "entries": {
        key: {"cached_at": now, "conversations": rows},
    }}
    archive_store.save(path, snapshot, complete=True, sidebar_key=key)

    overlay = {
        "session_id": "new-overlay", "mtime": now + 1, "parent_session_id": "old-root",
    }
    hot = [
        dict(recent[0], mtime=2),
        dict(older[5], trashed=False),
        dict(older[7], archived=False, pinned=True),
        dict(older[8]),
        {"session_id": "new-hot", "mtime": now + 2},
    ]
    monkeypatch.setattr(server, "_archive_serve_hot_rows_versioned",
                        lambda *args, **kwargs: (hot, True, 3))
    seen = set()

    def engine_overlays(rows, ids, phase):
        seen.update(ids)
        return [overlay], [overlay]

    monkeypatch.setattr(server, "_archive_list_source_overlays", engine_overlays)
    expected = archive_store.load_with_overrides(
        path, key, hot, schema_version=schema, build_id=build, min_cached_at=0,
    )["conversations"]
    expected = server._overlay_conversation_lifecycle_flags(expected, copy_on_change=True) + [overlay]
    normal = server._archive_list_initial_payload(expected, window="all", now=now, cached=True)
    source_phases = {}
    indexed = server._archive_list_indexed_initial_payload({}, phases={}, source_phases=source_phases)
    assert indexed is not None
    assert seen == server._archive_overlay_existing_ids(expected) - {"new-overlay"}
    assert json.dumps(indexed) == json.dumps(normal)
    archived_row = next(row for row in indexed["conversations"] if row["session_id"] == "archived")
    assert archived_row["archived"] is True and archived_row["all_lane_override"] == "other"
    assert not hot[1]["trashed"] and not hot[2]["archived"]
    assert set(source_phases) == {"hot", "lifecycle", "index", "engine_overlays", "selection"}
    for timing in source_phases.values():
        assert set(timing) == {"wall_ms", "cpu_ms"}
        assert all(value >= 0 for value in timing.values())

    # Older code can publish ordinary archive updates. A direct body write
    # with the original metadata timestamp must also invalidate the index.
    with sqlite3.connect(archive_store.database_path(path)) as conn:
        conn.execute("UPDATE rows SET body=? WHERE variant=? AND sid=?",
                     (json.dumps(dict(older[0], mtime=now + 3)), key, "old-root"))
    assert server._archive_list_indexed_initial_payload({}, phases={}) is None


def test_legacy_database_allows_index_fallback(tmp_path, monkeypatch):
    key = server._archive_response_cache_key()
    path = tmp_path / "archive.json"
    rows = [{"session_id": "legacy"}]
    archive_store.save(path, {"entries": {key: {"cached_at": 1, "conversations": rows}}})
    monkeypatch.setattr(server, "_ARCHIVE_RESPONSE_CACHE_FILE", path)
    monkeypatch.setattr(server, "_archive_serve_hot_rows_versioned",
                        lambda *args, **kwargs: (rows, True, 1))
    assert server._archive_list_indexed_initial_payload({}, phases={}) is None



@pytest.mark.parametrize("include_boundary_hot", [False, True])
def test_indexed_preview_preserves_precision_ties_pins_and_deletions(tmp_path, include_boundary_hot):
    path = tmp_path / "archive.json"
    key = "base"
    colder = {"session_id": "colder", "mtime": math.nextafter(5, 0)}
    tied = {"session_id": "tied", "mtime": 5}
    pinned = {"session_id": "pinned", "mtime": 1, "pinned": True}
    deleted = {"session_id": "deleted", "engine": "codex", "mtime": 20}
    hot = [deleted, *({"session_id": f"hot-{i}", "mtime": 10} for i in range(499))]
    if include_boundary_hot:
        hot.append({"session_id": "boundary-hot", "mtime": 5})
    archive_store.save(path, {"entries": {
        key: {"cached_at": 20, "conversations": [colder, tied, pinned, *hot]},
    }}, complete=True, sidebar_key=key)
    overrides = {archive_store.identity(row): row for row in hot}
    with archive_store._connect(path) as conn:
        preview = archive_preview.Preview(conn, key, overrides, {"deleted"}, lambda row: row)
        selected = [row["session_id"] for row in preview.select({}, {})]
    assert selected == ["tied", "pinned", *(f"hot-{i}" for i in range(499))]
    assert len(preview.items) == len(hot) + 2
    assert preview.items[0][1] == colder["mtime"]


def test_signature_match_backfills_existing_sidebar_generation(tmp_path, monkeypatch):
    path = tmp_path / "archive.json"
    result_path = tmp_path / "refresh-result.json"
    key = server._archive_response_cache_key()
    version = server._ARCHIVE_SIDEBAR_PACKED_VERSION
    rows = [{"session_id": "cold", "mtime": 1, "last_assistant_text": "Old reply"}]
    snapshot = {
        "schema_version": server._ARCHIVE_RESPONSE_CACHE_SCHEMA_VERSION,
        "build_id": server._ARCHIVE_RESPONSE_CACHE_BUILD_ID,
        "entries": {key: {"cached_at": 2_000_000_000, "conversations": rows}},
    }
    archive_store.save(path, snapshot, complete=True)
    before = archive_store.load(path)
    assert not archive_store.sidebar_pages_available(path, key, version)
    monkeypatch.setattr(server, "_ARCHIVE_RESPONSE_CACHE_FILE", path)
    monkeypatch.setattr(server, "_load_conv_meta_cache", lambda **kwargs: None)
    monkeypatch.setattr(server, "_archive_compute_rows", lambda *args, **kwargs: (rows, True))
    monkeypatch.setattr(server, "_ARCHIVE_COMPUTE_LAST_PHASES", {"tier": "match"})
    monkeypatch.setattr(server, "_WT_DISPLAY_SNAPSHOT_ONLY", False)
    with patch("ccc_server.cpu_priority.set_background_priority"):
        assert server._archive_refresh_worker_main("e30=", result_path) == 0
    assert archive_store.sidebar_pages_available(path, key, version)
    result, _ = server._read_archive_refresh_result(result_path)
    assert "sidebar_backfill_ms" in result["phases"]
    assert archive_store.load(path) == before
    assert not archive_store.backfill_sidebar_pages(path, key, version, server._archive_list_pack_static)


def test_packed_history_is_exact_after_live_lifecycle_changes(tmp_path, monkeypatch):
    now = 2_000_000_000
    key = server._archive_response_cache_key()
    path = tmp_path / "archive.json"
    schema = server._ARCHIVE_RESPONSE_CACHE_SCHEMA_VERSION
    build = server._ARCHIVE_RESPONSE_CACHE_BUILD_ID
    version = server._ARCHIVE_SIDEBAR_PACKED_VERSION
    hot = {"session_id": "hot", "mtime": now}
    cold = {"session_id": "cold", "mtime": 10, "cwd": "/tmp/te-side-demo",
            "archived": True, "trashed": True, "all_lane_override": "project",
            "question_options": ("x", "y"), "last_assistant_text": "A **reply**"}
    deleted = {"session_id": "deleted", "engine": "codex", "mtime": 1}
    rows = [cold, hot, deleted]
    monkeypatch.setattr(server, "_load_conversation_lifecycle_sets", lambda: ({"cold"}, set()))
    monkeypatch.setattr(server, "_load_session_lane_overrides", lambda: {})
    monkeypatch.setattr(server, "_codex_deleted_thread_ids", lambda: {"deleted"})

    def publish(stamp):
        return archive_store.save(path, {
            "schema_version": schema,
            "build_id": build,
            "entries": {key: {"cached_at": stamp, "conversations": rows}},
        }, complete=True, sidebar_key=key, sidebar_pages=(version, server._archive_list_pack_static))

    assert publish(now) == 3

    def load(packed_version, *, check_client=None):
        return archive_store.load_with_overrides(path, key, [hot], schema_version=schema,
            build_id=build, min_cached_at=0, reuse_sidebar_history=True, copy_history=False,
            packed_version=packed_version, check_client=check_client)["conversations"]

    try:
        pages = iter((None, None))

        def disconnect_during_read():
            if next(pages, False) is False:
                raise server._ArchiveListClientDisconnected()

        with pytest.raises(server._ArchiveListClientDisconnected):
            load(version, check_client=disconnect_during_read)
        assert archive_store._SIDEBAR_HISTORY_READER.conn is None

        raw = server._overlay_conversation_lifecycle_flags(load(None), copy_on_change=True)
        original_packed = load(version)
        borrowed_cold = original_packed[0]
        unchanged = original_packed[2]
        packed = server._overlay_conversation_lifecycle_flags(original_packed, copy_on_change=True)
        assert len(packed) == 2
        assert isinstance(packed[0], server._archive_sidebar_pages.StoredRow)
        assert packed[0] is not borrowed_cold
        assert packed[0].cwd == borrowed_cold.cwd
        assert list(packed[0]) == list(borrowed_cold)
        assert borrowed_cold["archived"] is True
        assert borrowed_cold["trashed"] is True
        assert borrowed_cold["all_lane_override"] == "project"
        assert packed[0]["all_lane_override"] == "other"
        assert packed[0]["archived"] is True
        assert packed[0]["trashed"] is False
        normal = server._archive_list_project_rows([raw[0]], _retain_templates=False)
        compact = server._archive_list_project_rows([packed[0]], _retain_templates=False)
        assert json.dumps(compact) == json.dumps(normal)
        assert compact[0]["last_assistant_preview"] == "A reply"
        assert compact[0]["question_options"] == ["x", "y"]

        matching = server._overlay_conversation_lifecycle_flags(
            load(version), copy_on_change=True,
            snapshot=({"cold"}, {"cold"}, {"deleted"}, {"cold": "project"}))
        assert matching[0] is borrowed_cold

        monkeypatch.setattr(server, "_load_conversation_lifecycle_sets", lambda: (set(), set()))
        restored = server._overlay_conversation_lifecycle_flags(load(version), copy_on_change=True)
        assert restored[0]["archived"] is False
        assert restored[0]["trashed"] is False
        assert borrowed_cold["archived"] is True

        cold["last_assistant_text"] = "New publication"
        assert publish(now + 0.5) == 1
        refreshed = load(version)
        assert refreshed[0]["last_assistant_preview"] == "New publication"
        assert refreshed[1] is hot
        assert refreshed[2] is unchanged

        # A peer modifying a body directly invalidates the current generation,
        # including when the canonical digest and publication timestamp stay put.
        with sqlite3.connect(archive_store.database_path(path)) as conn:
            conn.execute("UPDATE rows SET body=? WHERE variant=? AND sid=?",
                         (json.dumps(dict(cold, last_assistant_text="Peer reply")), key, "cold"))
        assert load(version)[0]["last_assistant_text"] == "Peer reply"
        assert publish(now + 1) == 0
        assert load(version)[0]["last_assistant_preview"] == "Peer reply"
    finally:
        reader = archive_store._SIDEBAR_HISTORY_READER
        with reader.lock:
            reader._close()


def test_late_packed_sidebar_read_renews_its_layout_once(tmp_path, monkeypatch):
    cache_file = tmp_path / "archive.json"
    stamp = 2_000_000_000
    packed_version = server._ARCHIVE_SIDEBAR_PACKED_VERSION
    cold = {"session_id": "cold", "mtime": 10}
    hot = {"session_id": "hot", "mtime": stamp}
    archive_store.save(cache_file, {
        "schema_version": 1,
        "build_id": "1",
        "entries": {"base": {"cached_at": stamp, "conversations": [cold, hot]}},
    }, complete=True, sidebar_key="base",
        sidebar_pages=(packed_version, server._archive_list_pack_static))

    reader = archive_store._SidebarHistoryReader()
    now = 100.0
    monkeypatch.setattr(archive_store, "time", SimpleNamespace(monotonic=lambda: now))

    def read(live):
        return reader.read(
            cache_file, "base", {archive_store.identity(live): live}, 1, "1", stamp,
            copy_history=False, packed_version=packed_version,
        )["conversations"]

    try:
        stored_cold, _ = read(hot)
        assert isinstance(stored_cold, archive_sidebar_pages.StoredRow)
        initial_marker = reader.memo[0]
        now = 105.0
        assert read(hot)[0] is stored_cold
        assert reader.memo[0] is initial_marker

        now = 115.0
        updated_hot = dict(hot, first_message="updated")
        assert read(updated_hot) == [stored_cold, updated_hot]
        assert reader.expires_at == now + archive_store._SIDEBAR_HISTORY_REUSE_S
        renewal_marker = reader.memo[0]
        reader._expire(initial_marker)
        assert reader.memo[0] is renewal_marker

        now = 130.0
        assert read(updated_hot)[0] is stored_cold
        assert reader.memo[0] is renewal_marker

        now = reader.expires_at
        reader._expire(renewal_marker)
        assert reader.conn is None and not reader.pages
        assert read(hot)[0] is not stored_cold
    finally:
        with reader.lock:
            reader._close()


def test_packed_history_recovers_rows_that_aged_out_of_hot_snapshot(tmp_path, monkeypatch):
    path = tmp_path / "archive.json"
    key = "base"
    stamp = 2_000_000_000
    version = server._ARCHIVE_SIDEBAR_PACKED_VERSION
    expired = [
        {"session_id": f"recent-{i}", "mtime": stamp - archive_store.HOT_SECONDS,
         "last_assistant_text": f"Reply {i}"}
        for i in range(300)
    ]
    # An oversized row takes the individual read path within a sparse batch.
    expired[120]["last_assistant_text"] = "α" * (32 << 10)
    cold = {"session_id": "history", "mtime": stamp - 2 * archive_store.HOT_SECONDS}
    hot = {"session_id": "live", "mtime": stamp}
    cold_position = len(expired) // 2
    rows = [*expired[:cold_position], cold, *expired[cold_position:], hot]
    archive_store.save(
        path, {"entries": {key: {"cached_at": stamp, "conversations": rows}}},
        complete=True, sidebar_key=key, sidebar_pages=(version, server._archive_list_pack_static),
    )

    current = archive_store.load(path, hot=True, key=key, now=stamp + 1)
    assert current["entries"][key]["conversations"] == [hot]
    live = dict(hot, last_assistant_text="New reply")
    overrides = {archive_store.identity(live): live}
    page_cache = {}
    with archive_store._connect(path) as conn:
        conn.execute("BEGIN")
        packed, _ = archive_sidebar_pages.read(
            conn, key, stamp, version, overrides.copy(), 1 << 20, page_cache,
        )
        assert [row["session_id"] for row in packed] == [row["session_id"] for row in rows]
        assert isinstance(packed[cold_position], archive_sidebar_pages.StoredRow)
        assert packed[:cold_position] + packed[cold_position + 1:-1] == expired
        assert packed[-1] is live

        sparse_reads = 0
        fetch_rows = archive_sidebar_pages.fetch_rows

        def count_sparse_read(*args, **kwargs):
            nonlocal sparse_reads
            sparse_reads += 1
            return fetch_rows(*args, **kwargs)

        def disconnect():
            if sparse_reads:
                raise server._ArchiveListClientDisconnected()

        monkeypatch.setattr(archive_sidebar_pages, "fetch_rows", count_sparse_read)
        with pytest.raises(server._ArchiveListClientDisconnected):
            archive_sidebar_pages.read(
                conn, key, stamp, version, overrides.copy(), 1 << 20, page_cache,
                check_client=disconnect,
            )
        assert sparse_reads == 1

        packed_bytes = sum(weight for weight, _ in page_cache.values())
        assert archive_sidebar_pages.read(
            conn, key, stamp, version, overrides.copy(), packed_bytes, page_cache,
        ) is None

        monkeypatch.setattr(archive_sidebar_pages, "_MAX_UNPACKED_ROWS", len(expired) - 1)
        assert archive_sidebar_pages.read(
            conn, key, stamp, version, overrides.copy(), 1 << 20, page_cache,
        ) is None


def test_packed_history_order_is_exact_at_batch_limit(monkeypatch):
    with sqlite3.connect(":memory:") as conn:
        conn.execute("CREATE TABLE rows (variant TEXT, identity TEXT, position INTEGER)")
        conn.executemany("INSERT INTO rows VALUES (?, ?, ?)", [
            ("scope", "later", 2),
            ("scope", "second in lexical order", 1),
            ("scope", 'first "quoted" ☃', 1),
            ("other", "unrelated", 0),
        ])
        expected = ["second in lexical order", 'first "quoted" ☃', "later"]
        monkeypatch.setattr(archive_sidebar_pages, "_ORDER_BATCH_ITEMS", 3)
        assert archive_sidebar_pages._ordered_identities(conn, "scope") == expected
        assert archive_sidebar_pages._ordered_identities(conn, "missing") == []
        monkeypatch.setattr(archive_sidebar_pages, "_ORDER_BATCH_ITEMS", 2)
        assert archive_sidebar_pages._ordered_identities(conn, "scope") == expected


def test_detached_delta_publishes_every_batch_without_rewriting_legacy(tmp_path, monkeypatch):
    import json
    import time

    path = tmp_path / "archive.json"
    path.write_text('{"legacy":true}')
    key = server._archive_response_cache_key()
    now = time.time()
    old_files = {"remove.jsonl": (1, 1), "historical.jsonl": (1, 1), "edit.jsonl": (1, 1)}
    new_files = dict(old_files, **{"edit.jsonl": (2, 1), **{f"new-{i}.jsonl": (2, 1) for i in range(5)}})
    del new_files["remove.jsonl"]
    historical = {"session_id": "historical", "jsonl_path": "historical.jsonl", "mtime": 1,
                  "first_message": "the cold canonical body"}
    extras = {"ccc-codex-captures": "0" * 64}
    old = {
        "schema_version": server._ARCHIVE_RESPONSE_CACHE_SCHEMA_VERSION,
        "build_id": server._ARCHIVE_RESPONSE_CACHE_BUILD_ID,
        "entries": {key: {"cached_at": now - 10, "signature": "old", "conversations": [
            {"session_id": "remove", "jsonl_path": "remove.jsonl", "mtime": now},
            historical,
            {"session_id": "edit", "jsonl_path": "edit.jsonl", "mtime": now},
        ]}},
        "signature_maps": {"old": {"files": old_files, "extras": extras}},
    }
    archive_store.save(path, old, complete=True, sidebar_key=key,
                       sidebar_pages=(server._ARCHIVE_SIDEBAR_PACKED_VERSION, server._archive_list_pack_static))
    monkeypatch.setattr(server, "_ARCHIVE_RESPONSE_CACHE_FILE", path)
    monkeypatch.setattr(server, "_ARCHIVE_SIG_TTL", 0)
    monkeypatch.setattr(server, "_ARCHIVE_INCR_MAX_FILES", 2)
    monkeypatch.setattr(server, "_ARCHIVE_SERVE_TTL", 0)
    monkeypatch.setattr(server, "_ARCHIVE_STATMAP_BY_SIG", {})
    monkeypatch.setattr(server, "_archive_corpus_signature_parts", lambda: ("new", new_files, extras))
    monkeypatch.setattr(server, "_save_conv_meta_cache", lambda: None)
    monkeypatch.setattr(server, "_rehydrate_archive_hot_rows", lambda rows: rows)
    batches = []

    def parse(**options):
        batch = options["only_jsonl_paths"]
        batches.append(batch)
        return [{"session_id": name.removesuffix(".jsonl"), "jsonl_path": name,
                 "mtime": now, "first_message": "parsed change"} for name in batch]

    monkeypatch.setattr(server, "find_all_conversations", parse)
    def no_full_build(**options):
        raise AssertionError("large transcript delta fell through to a full rebuild")
    monkeypatch.setattr(server, "_build_archive_conversations", no_full_build)
    monkeypatch.setattr(server, "find_codex_conversations", no_full_build)

    for remaining in (4, 2, None):
        monkeypatch.setattr(server, "_ARCHIVE_STATMAP_BY_SIG", {})
        rows, from_cache = server._archive_compute_rows(key, {}, detached=True)
        assert from_cache
        assert server._ARCHIVE_COMPUTE_LAST_PHASES.get("remaining") == remaining
        checkpoint = archive_store.load(path, key=key)["entries"][key]
        assert (checkpoint["signature"] == "new") is (remaining is None)
        assert all(row["session_id"] != "remove" for row in checkpoint["conversations"])
    assert [len(batch) for batch in batches] == [2, 2, 2]
    assert {row["session_id"] for row in rows} == {"edit", *(f"new-{i}" for i in range(5))}
    persisted = archive_store.load(path, key=key)["entries"][key]
    assert persisted["signature"] == "new"
    assert persisted["conversations"] == [historical, *rows]
    assert archive_store.sidebar_pages_available(path, key, server._ARCHIVE_SIDEBAR_PACKED_VERSION)
    assert json.loads(path.read_text()) == {"legacy": True}

    stale = server._archive_response_snapshot({key: dict(persisted, cached_at=time.time())})
    assert archive_store.save(path, stale, complete=True, base_entry=old["entries"][key]) is False
    assert archive_store.load(path, key=key)["entries"][key] == persisted
    server._ARCHIVE_STATMAP_BY_SIG["changed-capture"] = (new_files, {"ccc-codex-captures": "1" * 64})
    assert server._archive_signature_delta("new", "changed-capture") == ([], [], {"codex"})


def test_detached_delta_refreshes_antigravity_when_an_existing_transcript_grows(tmp_path, monkeypatch):
    root = tmp_path / "cli-brain"
    sid = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    transcript = root / sid / ".system_generated" / "logs" / "transcript_full.jsonl"
    transcript.parent.mkdir(parents=True)
    monkeypatch.setattr(server, "ANTIGRAVITY_BRAIN", tmp_path / "desktop-brain")
    monkeypatch.setattr(server, "ANTIGRAVITY_CLI_BRAIN", root)
    monkeypatch.setattr(engines, "_antigravity_cli_log_paths", lambda *_: [])
    monkeypatch.setattr(engines, "_antigravity_spawn_pid_by_session_id", lambda: {})
    monkeypatch.setattr(server, "_load_antigravity_summary_titles", lambda: {})
    monkeypatch.setattr(server, "_ARCHIVE_SIG_TTL", 0)
    monkeypatch.setattr(server, "_ARCHIVE_SERVE_TTL", 0)
    monkeypatch.setattr(server, "_ARCHIVE_STATMAP_BY_SIG", {})
    monkeypatch.setattr(server, "_save_conv_meta_cache", lambda: None)
    monkeypatch.setattr(server, "_rehydrate_archive_hot_rows", lambda rows: rows)
    monkeypatch.setattr(server, "_build_archive_conversations", lambda **_: pytest.fail("full archive rebuilt"))

    # Exercise the real corpus scanner while holding unrelated engines' files
    # constant, so parallel activity on the test machine cannot affect the delta.
    scan = server._archive_corpus_signature_parts

    def scan_antigravity():
        _, _, extras = scan()
        files = {key: extras[key] for key in (str(root), str(transcript)) if key in extras}
        return repr(files), {}, files

    monkeypatch.setattr(server, "_archive_corpus_signature_parts", scan_antigravity)
    now = int(datetime.now(timezone.utc).timestamp())

    def append_reply(text, ts):
        with transcript.open("a") as stream:
            stream.write(json.dumps({
                "type": "PLANNER_RESPONSE", "source": "MODEL", "status": "DONE",
                "created_at": datetime.fromtimestamp(ts, timezone.utc).isoformat(),
                "content": text,
            }) + "\n")
        os.utime(transcript, (ts, ts))

    append_reply("The first turn finished.", now - 60)
    session_dir_mtime = (root / sid).stat().st_mtime_ns
    root_mtime = root.stat().st_mtime_ns
    old_sig = server._archive_corpus_signature()
    assert str(transcript) in server._ARCHIVE_STATMAP_BY_SIG[old_sig][1]
    unrelated = {"session_id": "unrelated", "mtime": 1, "last_assistant_text": "Keep this row."}
    old = server.find_antigravity_conversations(repo_only=False, resolve_worktree_dirty=False)
    assert [row["last_assistant_text"] for row in old] == ["The first turn finished."]
    cache = tmp_path / "archive.json"
    key = server._archive_response_cache_key()
    monkeypatch.setattr(server, "_ARCHIVE_RESPONSE_CACHE_FILE", cache)
    snapshot = server._archive_response_snapshot({
        key: {"cached_at": now - 60, "signature": old_sig, "conversations": [*old, unrelated]},
    })
    assert archive_store.save(cache, snapshot, complete=True)
    monkeypatch.setattr(server, "_ARCHIVE_STATMAP_BY_SIG", {})  # New detached process.

    append_reply("The background turn also finished.", now)
    assert (root / sid).stat().st_mtime_ns == session_dir_mtime
    assert root.stat().st_mtime_ns == root_mtime
    rows, from_cache = server._archive_compute_rows(key, {}, detached=True)
    assert from_cache and server._ARCHIVE_COMPUTE_LAST_PHASES["engines"] == ["antigravity"]
    assert server._ARCHIVE_COMPUTE_LAST_PHASES["changed"] == 0
    assert len(rows) == 1
    assert rows[0]["modified"] == now
    assert rows[0]["last_assistant_text"] == "The background turn also finished."
    projected = server._archive_list_pack_static(rows[0], {})
    assert projected["last_assistant_preview"] == rows[0]["last_assistant_text"]
    persisted = archive_store.load(cache, key=key)["entries"][key]["conversations"]
    assert persisted == [unrelated, rows[0]]


def test_packed_preview_follows_canonical_order_and_backfills(tmp_path):
    path = tmp_path / "archive.json"
    key = "base"
    stamp = 20
    version = server._ARCHIVE_SIDEBAR_PACKED_VERSION
    before = [{"session_id": "first", "mtime": math.nextafter(5, 0)},
              {"session_id": "second", "mtime": 5}]
    archive_store.save(path, {
        "schema_version": 1, "build_id": "test",
        "entries": {key: {"cached_at": stamp, "conversations": before}},
    }, complete=True, sidebar_key=key, sidebar_pages=(version, server._archive_list_pack_static))

    def items(conn):
        return [tuple(row) for row in archive_preview._ordered_rows(conn, key)]

    with archive_store.sidebar_preview_view(path, key, schema_version=1, build_id="test") as view:
        reader, _ = view
        original = items(reader)
        assert isinstance(archive_preview._ordered_rows(reader, key), list)
        assert [row[2] for row in original] == [row["mtime"] for row in before]
        # An old writer can move canonical rows without changing cached_at.
        with sqlite3.connect(archive_store.database_path(path)) as writer:
            writer.execute("UPDATE rows SET position=10 WHERE variant=? AND sid='first'", (key,))
        assert items(reader) == original

    with archive_store.sidebar_preview_view(path, key, schema_version=1, build_id="test") as view:
        reader, _ = view
        assert not archive_preview.packed_current(reader, key)
        assert items(reader) == original[::-1]

    with patch.object(archive_sidebar_pages, "publish", side_effect=AssertionError("already current")):
        assert archive_store.backfill_sidebar_pages(path, key, version, server._archive_list_pack_static)
        assert not archive_store.backfill_sidebar_pages(path, key, version, server._archive_list_pack_static)

    with sqlite3.connect(archive_store.database_path(path)) as writer:
        writer.execute("UPDATE sidebar_preview_packed SET body=? WHERE variant=?", (b"broken", key))
    with archive_store.sidebar_preview_view(path, key, schema_version=1, build_id="test") as view:
        reader, _ = view
        assert items(reader) == original[::-1]


def test_preview_reuses_only_byte_identical_packed_pages(tmp_path, monkeypatch):
    path = tmp_path / "archive.json"
    key = "base"
    stamp = 20
    version = server._ARCHIVE_SIDEBAR_PACKED_VERSION
    rows = [{"session_id": f"session-{index}", "mtime": index + 1}
            for index in range(archive_preview._PACKED_PAGE_SIZE + 1)]

    assert archive_store.save(path, {
        "schema_version": 1, "build_id": "test",
        "entries": {key: {"cached_at": stamp, "conversations": rows}},
    }, complete=True, sidebar_key=key, sidebar_pages=(version, server._archive_list_pack_static))

    def read(reader):
        packed = archive_preview._read_packed_rows(reader, key)
        assert packed is not None
        assert list(map(tuple, packed)) == reader.execute(archive_preview._ORDERED_ROWS, (key,)).fetchall()
        return packed

    monkeypatch.setattr(archive_preview, "_packed_page_memo", {})
    with patch.object(archive_preview, "_decode_packed", wraps=archive_preview._decode_packed) as decode:
        with archive_store.sidebar_preview_view(path, key, schema_version=1, build_id="test") as view:
            reader, _ = view
            before = read(reader)
            assert decode.call_count == 2
            with sqlite3.connect(archive_store.database_path(path)) as writer:
                writer.execute("UPDATE sidebar_preview_rows SET activity=2000 WHERE variant=? AND sid=?",
                               (key, rows[-1]["session_id"]))
                archive_preview.finish_publication(writer, key, stamp)
            assert read(reader) == before
            assert decode.call_count == 2

        with archive_store.sidebar_preview_view(path, key, schema_version=1, build_id="test") as view:
            reader, _ = view
            assert read(reader)[-1][2] == 2000
            assert decode.call_count == 3

        with sqlite3.connect(archive_store.database_path(path)) as writer:
            writer.execute("UPDATE sidebar_preview_pack_pages SET body=? WHERE variant=? AND page=1",
                           (b"broken", key))
        with archive_store.sidebar_preview_view(path, key, schema_version=1, build_id="test") as view:
            reader, _ = view
            assert list(archive_preview._ordered_rows(reader, key)) == reader.execute(
                archive_preview._ORDERED_ROWS, (key,)).fetchall()
            assert decode.call_count == 4
