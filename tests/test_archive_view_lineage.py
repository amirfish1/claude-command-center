"""CCC-748: All-window view tokens survive a restart and the 3-view cache."""

import contextlib
import gzip
import json
import os
import time
from collections import OrderedDict

import pytest

import server
from ccc_server import archive_history_layer as layer, archive_store
from ccc_server import archive_view_lineage as lineage

SCOPE = "scope-a"
FP = "fp-a"


@pytest.fixture(autouse=True)
def _fresh():
    lineage.reset_for_tests()
    yield
    lineage.reset_for_tests()


def inventory(*session_ids, parents=None):
    parents = parents or {}
    return [(sid, archive_store.identity({"session_id": sid}), parents.get(sid, ""), f"digest-{sid}")
            for sid in session_ids]


def make_view(ids, *, overlay, token=None, parents=None, effects=None, working=(), activity=None,
              hot=None):
    hot = hot or {}
    inputs = layer.read_inputs(
        inventory(*ids, parents=parents), {}, {}, [dict(row) for row in hot.values()],
        overlay_maps=(overlay, {"x": 1}), edges=())
    metadata = {"window": "all", "count": len(inputs.order), "queue_health": {"n": len(ids)}}
    return layer.View(inputs, frozenset(working), dict(activity or {}), token or layer.view_token(),
                      metadata, dict(effects or {}))


def normalized(view):
    inputs = view.inputs
    return (inputs.order, list(inputs.sources.items()), inputs.overlays, sorted(set(inputs.edges)),
            view.working, view.activity, view.token, view.metadata, view.effect_rows)


def simulate_restart():
    # A new process has none of the previous one's memory.
    lineage.reset_for_tests()


def test_saved_views_rebuild_exactly_after_a_restart(tmp_path):
    cache = tmp_path / "archive.json"
    first = make_view(["a", "b", "c", "d"], overlay={"a": True, "b": False},
                      parents={"b": "a"}, effects={"a": {"session_id": "a", "title": "A"}},
                      working=["a"], activity={"a": 1.5})
    # Reordered, one row removed, one row added, one overlay changed and
    # one removed, new ancestry, a changed effect row and new hot content.
    second = make_view(["e", "a", "c", "b"], overlay={"a": False, "e": "t"},
                       parents={"e": "c"}, effects={"a": {"session_id": "a", "title": "A2"},
                                                     "e": {"session_id": "e"}},
                       working=["e"], activity={"e": 2.0},
                       hot={"z": {"session_id": "z", "title": "hot row"}})
    lineage.note(cache, SCOPE, FP, first)
    lineage.note(cache, SCOPE, FP, second)
    lineage.flush()
    target = lineage.directory(cache)
    assert len(list(target.glob("*.ckpt"))) == 1, "the second view is a diff, not a checkpoint"

    simulate_restart()
    restored_second = lineage.load(cache, SCOPE, FP, second.token)
    restored_first = lineage.load(cache, SCOPE, FP, first.token)
    assert normalized(restored_second) == normalized(second)
    assert normalized(restored_first) == normalized(first)
    # The rebuilt guards drive change detection exactly like the originals.
    current = make_view(["e", "a", "c", "b"], overlay={"a": True, "e": "t"}, parents={"e": "c"})
    assert (layer.candidates(restored_second.inputs, current.inputs)
            == layer.candidates(second.inputs, current.inputs))


def test_unknown_scope_or_projection_code_gets_no_view(tmp_path):
    cache = tmp_path / "archive.json"
    view = make_view(["a", "b"], overlay={"a": True})
    lineage.note(cache, SCOPE, FP, view)
    lineage.flush()
    simulate_restart()
    assert lineage.load(cache, "other-scope", FP, view.token) is None
    assert lineage.load(cache, SCOPE, "changed-projection", view.token) is None
    assert lineage.load(cache, SCOPE, FP, layer.view_token()) is None
    assert lineage.load(cache, SCOPE, FP, view.token) is not None


def test_a_large_diff_starts_a_new_checkpoint(tmp_path, monkeypatch):
    cache = tmp_path / "archive.json"
    monkeypatch.setattr(lineage, "MAX_DIFF_BYTES", 200)
    first = make_view(["a", "b"], overlay={})
    second = make_view([f"s{i}" for i in range(40)], overlay={})
    lineage.note(cache, SCOPE, FP, first)
    lineage.note(cache, SCOPE, FP, second)
    lineage.flush()
    assert len(list(lineage.directory(cache).glob("*.ckpt"))) == 2
    simulate_restart()
    assert normalized(lineage.load(cache, SCOPE, FP, second.token)) == normalized(second)
    assert normalized(lineage.load(cache, SCOPE, FP, first.token)) == normalized(first)


def test_damaged_records_and_unfinished_appends_are_ignored(tmp_path):
    cache = tmp_path / "archive.json"
    first = make_view(["a", "b"], overlay={"a": True})
    second = make_view(["b", "a"], overlay={"a": True})
    lineage.note(cache, SCOPE, FP, first)
    lineage.note(cache, SCOPE, FP, second)
    lineage.flush()
    log = next(lineage.directory(cache).glob("*.log"))
    with open(log, "ab") as stream:
        stream.write(b'{"t":"layer-view.unfinished","d":{')
    simulate_restart()
    assert lineage.load(cache, SCOPE, FP, "layer-view.unfinished") is None
    assert lineage.load(cache, SCOPE, FP, second.token) is not None
    checkpoint = next(lineage.directory(cache).glob("*.ckpt"))
    checkpoint.write_bytes(b"not zlib")
    simulate_restart()
    assert lineage.load(cache, SCOPE, FP, second.token) is None


def test_prune_drops_old_and_oversized_checkpoints_but_keeps_the_current_one(tmp_path, monkeypatch):
    cache = tmp_path / "archive.json"
    monkeypatch.setattr(lineage, "MAX_DIFF_BYTES", 1)
    views = [make_view([f"r{i}", "a"], overlay={}) for i in range(3)]
    for view in views:
        lineage.note(cache, SCOPE, FP, view)
    lineage.flush()
    target = lineage.directory(cache)
    stems = sorted(path.stem for path in target.glob("*.ckpt"))
    assert len(stems) == 3
    old = time.time() - lineage.MAX_AGE_S - 60
    current = lineage._state["checkpoint"]["path"].stem
    for path in target.iterdir():
        os.utime(path, (old, old))
    lineage.prune(target)
    assert sorted(path.stem for path in target.glob("*.ckpt")) == [current]


def _history_state(monkeypatch, tmp_path, after):
    archive = tmp_path / "archive.json"
    state = {"views": OrderedDict(), "loaded": False}
    monkeypatch.setattr(server, "_ARCHIVE_RESPONSE_CACHE_FILE", archive)
    monkeypatch.setattr(server, "_ARCHIVE_HISTORY_STATE", state)
    monkeypatch.setattr(server, "_archive_history_read_cut",
                        lambda *args, **kwargs: contextlib.nullcontext((after, {"tickets": None})))
    monkeypatch.setattr(server, "_trace_row_flicker", lambda *args, **kwargs: None)
    monkeypatch.setattr(server, "_archive_list_ticket_effects", lambda *args, **kwargs: None)
    return archive, state


def test_all_window_answers_a_previous_process_view_with_a_delta(tmp_path, monkeypatch):
    monkeypatch.setattr(layer.list_encoding, "_zstd", lambda raw: None)
    after = layer.read_inputs(inventory("a", "b"), {}, {}, (), overlay_maps=({"a": True},), edges=())
    metadata = {"window": "all", "count": 2}
    rows = [{"session_id": "a", "archived": True}, {"session_id": "b"}]
    rebased = layer.make_basis(after, (), {}, dict(metadata, conversations=rows), rebased=True)
    archive, state = _history_state(monkeypatch, tmp_path, after)
    key = server._archive_response_cache_key()
    scope = server._archive_history_scope(key)
    assert layer.write_basis(layer.rebased_path(archive), scope, rebased)

    # The old process minted and saved this view, then restarted.
    before = layer.read_inputs(inventory("a", "b"), {}, {}, (), overlay_maps=({"a": False},), edges=())
    old_view = layer.View(before, frozenset(), {}, layer.view_token(), metadata, {})
    server._archive_history_note_view(key, old_view)
    lineage.flush()
    simulate_restart()

    seen = []

    def project(cut, basis, *, max_rows, phases, **kwargs):
        seen.append((basis.token, max_rows))
        if basis.token == old_view.token:
            assert normalized(basis) == normalized(old_view)
            return layer.View(after, frozenset(), {}, layer.view_token(), metadata, {}), [rows[0]], []
        phases["scope_rejected"] = 9999
        return None

    monkeypatch.setattr(server, "_archive_history_project_cut", project)
    phases = {}
    body, encoding, validator = server._archive_history_response(
        key, {}, old_view.token, layer.order_token(before.order), ("gzip",),
        phases=phases, check_client=None)
    assert phases["saved_view"] is True
    assert seen == [(old_view.token, server._ARCHIVE_HISTORY_SAVED_VIEW_MAX_ROWS)]
    patch = json.loads(gzip.decompress(body))
    assert patch["delta"] is True and patch["since"] == old_view.token
    assert patch["same_order"] is True
    assert patch["conversations"] == [rows[0]]

    # The new view was queued too, so the next restart can answer it.
    new_token = validator.strip('"')[2:]
    lineage.flush()
    simulate_restart()
    assert lineage.load(archive, scope, server._archive_history_view_fingerprint(), new_token) is not None


def test_saved_view_too_far_behind_falls_back_to_the_full_layer(tmp_path, monkeypatch):
    monkeypatch.setattr(layer.list_encoding, "_zstd", lambda raw: None)
    after = layer.read_inputs(inventory("a"), {}, {}, (), overlay_maps=({"a": True},), edges=())
    metadata = {"window": "all", "count": 1}
    row = {"session_id": "a"}
    rebased = layer.make_basis(after, (), {}, dict(metadata, conversations=[row]), rebased=True)
    archive, state = _history_state(monkeypatch, tmp_path, after)
    key = server._archive_response_cache_key()
    assert layer.write_basis(layer.rebased_path(archive), server._archive_history_scope(key), rebased)
    old_view = layer.View(after, frozenset(), {}, layer.view_token(), metadata, {})
    server._archive_history_note_view(key, old_view)
    lineage.flush()
    simulate_restart()

    def project(cut, basis, *, max_rows, phases, **kwargs):
        if basis.token == old_view.token:
            phases["scope_rejected"] = max_rows + 1
            return None
        assert basis.token == rebased.token
        return rebased.view(), [], []

    monkeypatch.setattr(server, "_archive_history_project_cut", project)
    phases = {}
    body, encoding, validator = server._archive_history_response(
        key, {}, old_view.token, "", ("gzip",), phases=phases, check_client=None)
    assert phases["saved_view_fallback"]["scope_rejected"] > server._ARCHIVE_HISTORY_SAVED_VIEW_MAX_ROWS
    document = json.loads(gzip.decompress(body))
    assert document["history_layer"] == 1
    assert document["base"]["delta_token"] == rebased.token


def test_unsaved_view_token_keeps_the_old_full_answer(tmp_path, monkeypatch):
    monkeypatch.setattr(layer.list_encoding, "_zstd", lambda raw: None)
    after = layer.read_inputs(inventory("a"), {}, {}, (), overlay_maps=({"a": True},), edges=())
    metadata = {"window": "all", "count": 1}
    rebased = layer.make_basis(after, (), {}, dict(metadata, conversations=[{"session_id": "a"}]),
                               rebased=True)
    archive, state = _history_state(monkeypatch, tmp_path, after)
    key = server._archive_response_cache_key()
    assert layer.write_basis(layer.rebased_path(archive), server._archive_history_scope(key), rebased)

    def project(cut, basis, *, max_rows, **kwargs):
        assert basis.token == rebased.token
        return rebased.view(), [], []

    monkeypatch.setattr(server, "_archive_history_project_cut", project)
    phases = {}
    body, encoding, validator = server._archive_history_response(
        key, {}, layer.view_token(), "", ("gzip",), phases=phases, check_client=None)
    assert phases["saved_view"] is False
    assert json.loads(gzip.decompress(body))["history_layer"] == 1
