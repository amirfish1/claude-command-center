"""CCC-745: the All window's newest-rows preview is retained and prebuilt.

The indexed All preview was projected again on every read (reader p50
0.86 s, p90 2.4 s), and the list reader's warm built two All bodies no read
ever used (~7.5 s CPU per warm once anyone opened All).
"""
import json

import pytest

import server
from ccc_server import archive_store, continuation_topics


NOW = 2_000_000_000


@pytest.fixture
def indexed(tmp_path, monkeypatch):
    key = server._archive_response_cache_key()
    path = tmp_path / "archive.json"
    monkeypatch.setattr(server, "_ARCHIVE_RESPONSE_CACHE_FILE", path)
    state = {
        "hot_ver": 3,
        "archived": {"archived"},
        "ideas": {},
        "resumes": {},
        "overlay": [],
        "builds": 0,
    }
    monkeypatch.setattr(server._idea_tickets, "idea_ticket_rows_map", lambda: dict(state["ideas"]))
    monkeypatch.setattr(server, "_archive_list_ticket_updates", lambda *args: None)
    monkeypatch.setattr(server, "_trace_row_flicker", lambda *args, **kwargs: None)
    monkeypatch.setattr(continuation_topics, "attach_topics", lambda *args, **kwargs: None)
    monkeypatch.setattr(continuation_topics, "revision", lambda: 1)
    monkeypatch.setattr(server, "_load_conversation_lifecycle_sets",
                        lambda: (set(state["archived"]), set()))
    monkeypatch.setattr(server, "_codex_deleted_thread_ids", lambda: set())
    monkeypatch.setattr(server, "_load_session_lane_overrides", lambda: {})
    monkeypatch.setattr(server, "_load_usage_limit_resumes", lambda: dict(state["resumes"]))
    monkeypatch.setattr(server, "_archive_list_row_overlays", lambda: {})
    monkeypatch.setattr(server._session_graph, "parent_snapshot", lambda: {})
    monkeypatch.setattr(server, "queued_wait_snapshot", lambda **kwargs: {})
    rows = [{"session_id": f"row-{i}", "mtime": NOW - i} for i in range(520)]
    rows.append({"session_id": "archived", "mtime": NOW - 600})
    schema = server._ARCHIVE_RESPONSE_CACHE_SCHEMA_VERSION
    build = server._ARCHIVE_RESPONSE_CACHE_BUILD_ID
    archive_store.save(path, {"schema_version": schema, "build_id": build, "entries": {
        key: {"cached_at": NOW, "conversations": rows},
    }}, complete=True, sidebar_key=key)
    hot = [{"session_id": "new-hot", "mtime": NOW + 2}]
    monkeypatch.setattr(server, "_archive_serve_hot_rows_versioned",
                        lambda *args, **kwargs: (hot, True, state["hot_ver"]))

    def engine_overlays(rows, ids, phase):
        return list(state["overlay"]), list(state["overlay"])

    monkeypatch.setattr(server, "_archive_list_source_overlays", engine_overlays)
    real_payload = server._archive_list_indexed_initial_payload

    def counted_payload(*args, **kwargs):
        state["builds"] += 1
        return real_payload(*args, **kwargs)

    monkeypatch.setattr(server, "_archive_list_indexed_initial_payload", counted_payload)
    monkeypatch.setattr(server, "_ARCHIVE_LIST_INDEXED_INITIAL", {})
    monkeypatch.setattr(server, "_ARCHIVE_LIST_STALE_OK", None)
    return state


def encoded(now=NOW, **kwargs):
    diag = {}
    out = server._archive_list_indexed_initial_encoded({}, diagnostics=diag, now=now, **kwargs)
    return out, diag


def test_retained_preview_replays_the_same_bytes(indexed):
    first, diag = encoded()
    assert diag["reason"] == "built" and diag["total_count"] == 522
    payload = server._archive_list_indexed_initial_payload({}, phases={})
    assert first[None][0] == json.dumps(payload).encode()
    builds = indexed["builds"]
    again, diag = encoded(now=NOW + 30)
    assert diag == {"hit": True, "reason": "hit", "total_count": 522}
    assert again is first and indexed["builds"] == builds


@pytest.mark.parametrize("change", ["hot_ver", "lifecycle", "ideas", "resumes", "mutation", "age"])
def test_any_projection_input_change_rebuilds(indexed, change):
    first, _ = encoded()
    now = NOW + 10
    if change == "hot_ver":
        indexed["hot_ver"] = 4
    elif change == "lifecycle":
        indexed["archived"] = {"archived", "row-1"}
    elif change == "ideas":
        indexed["ideas"] = {"row-2": {"explicitly_archived": True}}
    elif change == "resumes":
        indexed["resumes"] = {"row-3": {"resume_at": NOW + 99}}
    elif change == "mutation":
        server._archive_list_void_latest()
    else:
        now = NOW + server._ARCHIVE_LIST_INITIAL_STALE_MAX_S + 1
    second, diag = encoded(now=now)
    assert diag["reason"] == "built"
    assert second is not first
    if change == "lifecycle":
        row = next(r for r in json.loads(second[None][0])["conversations"] if r["session_id"] == "row-1")
        assert row["archived"] is True


def test_live_engine_overlay_rows_may_lag_like_the_7d_preview(indexed):
    first, _ = encoded()
    indexed["overlay"] = [{"session_id": "acp-live", "mtime": NOW + 5}]
    again, diag = encoded(now=NOW + 60)
    assert diag["reason"] == "hit" and again is first
    # The next publication (new hot snapshot) brings the live row in.
    indexed["hot_ver"] = 4
    rebuilt, diag = encoded(now=NOW + 61)
    assert diag["reason"] == "built"
    assert any(r["session_id"] == "acp-live" for r in json.loads(rebuilt[None][0])["conversations"])


def test_rebuilding_reader_serves_the_previous_preview(indexed, monkeypatch):
    first, _ = encoded()
    calls = []

    def stale_ok(reason, slot):
        calls.append((reason, slot[1]))
        return reason == "rebuilding"

    monkeypatch.setattr(server, "_ARCHIVE_LIST_STALE_OK", stale_ok)
    indexed["hot_ver"] = 4
    builds = indexed["builds"]
    stale, diag = encoded(now=NOW + 5)
    assert stale is first and diag["reason"] == "stale-while-warming"
    assert calls == [("rebuilding", "all")] and indexed["builds"] == builds
    # A mutation (archive, trash, lane) must never be painted over.
    server._archive_list_void_latest()
    first2, diag = encoded(now=NOW + 6)
    assert diag["reason"] == "built"
    indexed["hot_ver"] = 5
    monkeypatch.setattr(server, "_ARCHIVE_LIST_MUT_GEN", server._ARCHIVE_LIST_MUT_GEN + 1)
    _, diag = encoded(now=NOW + 7)
    assert diag["reason"] == "built"


def test_unversioned_hot_rows_are_never_retained(indexed):
    indexed["hot_ver"] = 0
    first, diag = encoded()
    assert diag["reason"] == "uncacheable"
    second, diag = encoded(now=NOW + 1)
    assert diag["reason"] == "uncacheable" and second is not first


def test_reader_warm_prebuilds_the_indexed_all_preview(indexed, monkeypatch):
    def unused_source(*args, **kwargs):
        raise AssertionError("the projected All preview is never read")

    monkeypatch.setattr(server, "_archive_list_source_rows_cached", unused_source)
    server._archive_list_warm_initial({}, "all")
    entry = server._ARCHIVE_LIST_INDEXED_INITIAL[server._archive_response_cache_key()]
    # Prefilled like the 7d preview, so a read only replays bytes.
    assert {None, "zstd", "gzip"} <= set(entry[2])
    builds = indexed["builds"]
    server._archive_list_warm_initial({}, "all")
    assert indexed["builds"] == builds


def test_warm_skips_a_body_it_could_never_store(monkeypatch):
    monkeypatch.setattr(server, "_archive_list_source_rows_cached",
                        lambda *args, **kwargs: ([{"session_id": "a"}], True, 0))

    def never(*args, **kwargs):
        raise AssertionError("an unversioned body is not cached; building it is waste")

    monkeypatch.setattr(server, "_archive_list_body_get_or_build", never)
    monkeypatch.setattr(server, "_archive_list_replay_payload", never)
    server._archive_list_warm({}, "all", True)
