"""CCC-742: the newest-rows preview is replayed while its version holds."""
import gzip
import json

import pytest

import server
from ccc_server.bounded_cache import ByteBudgetCache
from ccc_server.list_encoding import snapshot_representation


@pytest.fixture
def env(monkeypatch):
    state = {'ctx': 'c1', 'graph': 1, 'topic': 1, 'builds': 0, 'expires': float('inf')}
    monkeypatch.setattr(server, '_ARCHIVE_LIST_INITIAL_BODY_CACHE', ByteBudgetCache(1 << 20, 8))
    monkeypatch.setattr(server, '_ARCHIVE_LIST_INITIAL_LATEST', {})
    monkeypatch.setattr(server, '_ARCHIVE_LIST_INITIAL_BUILD_LOCKS', {})

    def delta_state(key, rows, window, from_cache, **kwargs):
        if state.get('unversioned'):
            return None
        return {'ctx': state['ctx'], 'graph_revision': state['graph'], 'topic_revision': state['topic']}

    def initial_payload(rows, **kwargs):
        state['builds'] += 1
        state['last_kwargs'] = kwargs
        kwargs['_expiry'].append(state['expires'])
        return {'ok': True, 'initial': True, 'build': state['builds'],
                'conversations': [{'session_id': 'x' * 40, 'i': i} for i in range(60)]}

    monkeypatch.setattr(server, '_archive_list_delta_state', delta_state)
    monkeypatch.setattr(server, '_archive_list_initial_payload', initial_payload)
    return state


def encoded(state, body_ver=1, now=1000.0, window='7d', **kwargs):
    return server._archive_list_initial_encoded('k', [], window, True, body_ver, now=now, **kwargs)


def build_of(enc):
    return json.loads(enc[None][0])['build']


def test_replays_until_version_context_or_graph_changes(env):
    diag = {}
    first = encoded(env, diagnostics=diag)
    assert diag['hit'] is False and build_of(first) == 1
    assert env['last_kwargs']['selection_version'] == ('k', 1)
    assert env['last_kwargs']['_wire_only'] is True
    diag = {}
    assert encoded(env, diagnostics=diag) is first
    assert diag['reason'] == 'hit' and 'delta_ms' in diag
    env['ctx'] = 'c2'
    assert build_of(encoded(env)) == 2
    env['graph'] = 2
    assert build_of(encoded(env)) == 3
    assert build_of(encoded(env, body_ver=2)) == 4
    assert env['builds'] == 4


def test_selection_expiry_forces_a_rebuild(env):
    env['expires'] = 1500.0
    first = encoded(env, now=1000.0)
    assert encoded(env, now=1499.0) is first
    assert build_of(encoded(env, now=1500.0)) == 2


def test_overlay_only_change_serves_the_previous_preview(env):
    first = encoded(env, body_ver=(1, 'ovl-a'))
    diag = {}
    assert encoded(env, body_ver=(1, 'ovl-b'), diagnostics=diag) is first
    assert diag['reason'] == 'stale-overlay'
    # A warm always builds the exact version.
    assert build_of(encoded(env, body_ver=(1, 'ovl-b'), prefill=True)) == 2
    # Context changes and mutations are never covered by an older preview.
    env['ctx'] = 'c2'
    assert build_of(encoded(env, body_ver=(1, 'ovl-c'))) == 3
    server._archive_list_void_latest()
    assert build_of(encoded(env, body_ver=(1, 'ovl-d'))) == 4
    # Too old to stand in.
    assert build_of(encoded(env, body_ver=(1, 'ovl-e'),
                            now=1000.0 + server._ARCHIVE_LIST_INITIAL_STALE_MAX_S + 1)) == 5


def test_unversioned_source_is_not_cached(env):
    assert encoded(env, body_ver=0) is None
    env['unversioned'] = True
    assert encoded(env) is None
    assert env['builds'] == 0


def test_prefill_encodes_for_the_request_path(env):
    enc = encoded(env, prefill=True)
    assert 'gzip' in enc
    body, encoding = snapshot_representation(None, 'gzip', enc)
    assert encoding == 'gzip' and body is enc['gzip'][0]
    assert json.loads(gzip.decompress(body))['build'] == 1
    assert snapshot_representation(None, '', enc)[1] is None


def test_selection_reports_expiry(monkeypatch):
    monkeypatch.setattr(server, '_ARCHIVE_LIST_INITIAL_SELECTION_CACHE', ByteBudgetCache(1 << 20, 8))
    rows = [{'session_id': str(i), 'mtime': 1000 + i} for i in range(10)]
    expiry = []
    server._archive_list_initial_selection(rows, '1d', 2000.0, {}, {}, 7, expiry)
    assert expiry == [1000 + server._ARCHIVE_LIST_WINDOW_SECONDS['1d']]
    again = []
    _, _, hit = server._archive_list_initial_selection(rows, '1d', 2001.0, {}, {}, 7, again)
    assert hit and again == expiry


def test_rebuilding_reader_serves_the_previous_preview(env, monkeypatch):
    first = encoded(env, body_ver=1)
    env['ctx'] = 'c2'  # a publication: new snapshot context
    monkeypatch.setattr(server, '_ARCHIVE_LIST_STALE_OK', lambda reason, slot: reason == 'rebuilding')
    diag = {}
    assert encoded(env, body_ver=2, diagnostics=diag) is first
    assert diag['reason'] == 'stale-while-warming'
    # No warm under way: build the current preview.
    monkeypatch.setattr(server, '_ARCHIVE_LIST_STALE_OK', lambda reason, slot: False)
    assert build_of(encoded(env, body_ver=2)) == 2
    # A mutation is never covered, even mid-rebuild.
    monkeypatch.setattr(server, '_ARCHIVE_LIST_STALE_OK', lambda reason, slot: True)
    server._archive_list_void_latest()
    assert build_of(encoded(env, body_ver=3)) == 3


def test_loading_screen_titles_keep_row_order_and_leave_full_preview_intact():
    payload = {"initial": True, "complete": False, "conversations": [
        {"id": "one", "display_name": "Display name", "ai_title": "AI title",
         "first_message": "Do not send the full prompt", "source": "codex",
         "session_id": "engine-one", "session_cwd": "/example/work"},
        {"id": "hidden", "archived": True},
        {"id": "pr", "source": "github_pr"},
        {"id": "two", "first_message": "Fallback title"},
    ]}
    prepared = {None: (json.dumps(payload).encode(), None)}
    handler = object.__new__(server.CommandCenterHandler)
    handler.headers = {}
    received = []
    handler._write_json_response = lambda _, body, *_args, **_kw: received.append(json.loads(body))

    handler._send_archive_list_preview(None, encoded=prepared, titles=True)
    handler._send_archive_list_preview(None, encoded=prepared)
    handler._send_archive_list_preview(payload, titles=True)
    expected = {"conversations": [
        {"id": "one", "display_name": "Display name", "source": "codex",
         "session_id": "engine-one", "session_cwd": "/example/work"},
        {"id": "two", "display_name": "Fallback title", "source": None,
         "session_id": None, "session_cwd": None},
    ]}
    assert received == [expected, payload, expected]
