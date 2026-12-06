"""Slim mode for /api/queue/list (?slim=1).

The board polls the whole ticket list, and closed tickets dominate it with
prose only a ticket's detail view reads. Slim mode trims that prose on closed
rows and must leave everything the list rows compute from untouched: open
rows whole, history event/at/by, resolution.unresolved and its acks.

Synthetic rows only — no network, no private data.
"""
import importlib
import sys


def _load_server():
    sys.modules.pop("server", None)
    return importlib.import_module("server")


_LONG = "x" * 5000


def _closed_row():
    return {
        "ref": "DEMO-1", "project": "DEMO", "status": "closed",
        "title": "synthetic closed ticket", "text": _LONG, "note": _LONG,
        "_github_body": _LONG, "closed_at": "2026-07-26T15:00:00Z",
        "resolution": {
            "summary": _LONG, "unresolved": ["still open thing"],
            "unresolved_ack": {"0": {"by": "dashboard"}}, "commit": "abc1234",
        },
        "history": [
            {"event": "claim", "at": "2026-07-26T14:00:00Z",
             "by": {"worker": "w1", "session_id": "s1"}},
            {"event": "close", "at": "2026-07-26T15:00:00Z", "by": "w1",
             "text": _LONG, "resolution": {"summary": _LONG}},
        ],
    }


def _open_row():
    return {
        "ref": "DEMO-2", "project": "DEMO", "status": "open",
        "text": _LONG, "_github_body": _LONG,
        "history": [{"event": "progress", "text": _LONG}],
    }


def test_closed_rows_lose_prose_but_keep_list_fields():
    server = _load_server()
    src = _closed_row()
    slim = server._ux_fixes_slim_items([src])[0]

    assert slim["_slim"] is True
    assert "_github_body" not in slim
    assert len(slim["text"]) <= server._SLIM_TEXT_MAX + 1
    assert len(slim["note"]) <= server._SLIM_TEXT_MAX + 1
    assert len(slim["resolution"]["summary"]) <= server._SLIM_TEXT_MAX + 1
    # Row markers and session crediting read these.
    assert slim["resolution"]["unresolved"] == ["still open thing"]
    assert slim["resolution"]["unresolved_ack"] == {"0": {"by": "dashboard"}}
    assert slim["resolution"]["commit"] == "abc1234"
    assert [(e["event"], e["at"]) for e in slim["history"]] == [
        ("claim", "2026-07-26T14:00:00Z"), ("close", "2026-07-26T15:00:00Z"),
    ]
    assert slim["history"][0]["by"] == {"worker": "w1", "session_id": "s1"}
    assert "resolution" not in slim["history"][1]
    assert len(slim["history"][1]["text"]) <= server._SLIM_EVENT_TEXT_MAX + 1


def test_closed_rows_drop_detail_only_records_open_rows_keep_them():
    # CCC-697: token accounting, claim process records, the plan and the
    # release record only feed the detail view, which hydrates slim rows.
    server = _load_server()
    heavy = {"token_usage": {"attempts": [{"id": "a"}]}, "prior_claim_proc": [{"pid": 1}],
             "claim_proc": {"pid": 2}, "plan": {"text": _LONG}, "release_event": {"at": "x"}}
    closed, opened = dict(_closed_row(), **heavy), dict(_open_row(), **heavy)
    slim_closed, slim_open = server._ux_fixes_slim_items([closed, opened])
    for key in heavy:
        assert key not in slim_closed, key
        assert slim_open[key] == heavy[key], key
        assert closed[key] == heavy[key], key  # source memo untouched


def test_source_rows_are_never_mutated():
    # The untrimmed memo is what /api/ux-fixes/item falls back to.
    server = _load_server()
    src = _closed_row()
    server._ux_fixes_slim_items([src])
    assert src["_github_body"] == _LONG
    assert src["resolution"]["summary"] == _LONG
    assert src["history"][1]["resolution"] == {"summary": _LONG}
    assert "_slim" not in src


def test_open_rows_ship_whole():
    server = _load_server()
    src = _open_row()
    out = server._ux_fixes_slim_items([src])[0]
    assert out is src


def test_slim_copy_is_memoized_per_snapshot():
    server = _load_server()
    snapshot = [_closed_row(), _open_row()]
    first = server._ux_fixes_slim_items(snapshot)
    assert server._ux_fixes_slim_items(snapshot) is first
    second = server._ux_fixes_slim_items(list(snapshot))
    assert second is not first
    assert second[0] is first[0]


def test_slim_memo_does_not_thrash_across_concurrent_scopes():
    server = _load_server()
    snapshot_a = [_closed_row(), _open_row()]
    snapshot_b = [_closed_row()]
    scope_a = (None, None)
    scope_b = ("closed", None)
    first_a = server._ux_fixes_slim_items(snapshot_a, scope=scope_a)
    first_b = server._ux_fixes_slim_items(snapshot_b, scope=scope_b)
    assert first_a is not first_b
    assert server._ux_fixes_slim_items(snapshot_a, scope=scope_a) is first_a
    assert server._ux_fixes_slim_items(snapshot_b, scope=scope_b) is first_b


def test_queue_list_version_reuses_unchanged_digests_and_detects_mutations(monkeypatch):
    from ccc_server import queue_events

    server = _load_server()
    scope = ("", "", True)
    r1 = _closed_row()
    r1["ref"] = "DEMO-1"
    r2 = _open_row()
    r2["ref"] = "DEMO-2"
    v1_rows = [r1, r2]
    v1_slim = server._ux_fixes_slim_items(v1_rows)

    real_dumps = queue_events.json.dumps
    dumps_calls = []

    def counting_dumps(obj, *args, **kwargs):
        dumps_calls.append(obj)
        return real_dumps(obj, *args, **kwargs)

    monkeypatch.setattr(queue_events.json, "dumps", counting_dumps)
    v1, keys1, d1 = server._queue_list_version(scope, v1_rows, v1_slim)
    assert len(dumps_calls) == 2

    dumps_calls.clear()
    r2_mutated = dict(r2, title="updated title")
    v2_rows = [r1, r2_mutated]
    v2_slim = server._ux_fixes_slim_items(v2_rows)
    v2, keys2, d2 = server._queue_list_version(scope, v2_rows, v2_slim)

    assert len(dumps_calls) == 1
    assert dumps_calls[0] is r2_mutated
    assert d2["DEMO-1"] == d1["DEMO-1"]
    assert d2["DEMO-2"] != d1["DEMO-2"]

    delta = server._queue_list_delta(scope, v1, v2_slim, v2, keys2, d2)
    assert delta["delta"] is True
    assert list(delta["changed"].keys()) == ["DEMO-2"]
    assert delta["changed"]["DEMO-2"]["title"] == "updated title"
