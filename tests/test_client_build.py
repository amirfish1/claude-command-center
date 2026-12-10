"""CCC-738: long-open tabs learn that the dashboard's client code changed.

The main page carries a content digest of itself (window.__CCC_BUILD__) and
GET /api/client-build serves the current one; static/client-build.js reloads
a stale tab when it is unused. The digest must change with any asset stamp
or template edit and must equal what the page was served with.
"""
import json
import os
import re

from tests.test_static_asset_caching import _get, _server


def _page(server):
    status, headers, body = _get(server, '/?ccc_app=sessions')
    assert status == 200
    return body.decode()


def _served_build(html):
    match = re.search(r'window\.__CCC_BUILD__="([0-9a-f]{16})";', html)
    return match and match.group(1)


def _endpoint_build(server):
    status, _, body = _get(server, '/api/client-build')
    assert status == 200
    return json.loads(body)['build']


def test_page_build_matches_endpoint_and_follows_asset_edits(tmp_path, monkeypatch):
    server = _server()
    source = tmp_path / 'index.html'
    source.write_text('<html><head><meta charset="utf-8">'
                      '<script src="/static/demo.js"></script></head><body></body></html>')
    asset = tmp_path / 'demo.js'
    asset.write_text('first')
    monkeypatch.setattr(server, '_INDEX_HTML_PATH', source)
    monkeypatch.setattr(server, 'STATIC_DIR', tmp_path)

    first = _served_build(_page(server))
    assert first and first == _endpoint_build(server)
    # Unchanged files keep the same build, so open tabs never reload for nothing.
    assert _endpoint_build(server) == first

    stamp = int(asset.stat().st_mtime) + 5
    os.utime(asset, (stamp, stamp))
    after_asset = _endpoint_build(server)
    assert after_asset != first
    assert _served_build(_page(server)) == after_asset

    source.write_text(source.read_text().replace('<body>', '<body class="edited">'))
    after_template = _endpoint_build(server)
    assert after_template not in (first, after_asset)
    assert _served_build(_page(server)) == after_template


def test_build_is_hashed_once_per_page(monkeypatch):
    server = _server()
    calls = []
    real = server.hashlib.sha256
    monkeypatch.setattr(server.hashlib, 'sha256', lambda data: (calls.append(1), real(data))[1])
    monkeypatch.setattr(server, '_CLIENT_BUILD', (None, ''))
    page = '<html>page</html>'
    first = server._client_build_id(page)
    assert server._client_build_id(page) == first
    assert len(calls) == 1


def test_app_frames_carry_no_build_and_no_reload_script(monkeypatch):
    server = _server()
    html = server._inject_runtime_globals('<html><head></head></html>', 8091)
    assert '__CCC_BUILD__' not in html
    embed = server._load_index_html(app_embed=True)
    assert 'client-build.js' not in embed
    main = server._load_index_html()
    assert re.search(r'<script src="/static/client-build\.js\?v=\d+" defer></script>', main)


def test_assets_query_lists_stamped_urls_of_the_same_build(tmp_path, monkeypatch):
    """CCC-741: a tab that saw a new build pre-caches its changed assets."""
    server = _server()
    source = tmp_path / 'index.html'
    source.write_text('<html><head><script src="/static/demo.js"></script>'
                      '<link rel="stylesheet" href="/static/demo.css">'
                      '<script src="/static/demo.js"></script></head><body></body></html>')
    (tmp_path / 'demo.js').write_text('x')
    (tmp_path / 'demo.css').write_text('y')
    monkeypatch.setattr(server, '_INDEX_HTML_PATH', source)
    monkeypatch.setattr(server, 'STATIC_DIR', tmp_path)
    status, _, body = _get(server, '/api/client-build?assets=1')
    assert status == 200
    data = json.loads(body)
    assert data['build'] == _endpoint_build(server) == _served_build(_page(server))
    assert [re.sub(r'\?v=\d+$', '', u) for u in data['assets']] == ['/static/demo.js', '/static/demo.css']
    assert all(re.search(r'\?v=\d+$', u) for u in data['assets'])
    assert 'assets' not in json.loads(_get(server, '/api/client-build')[2])


def test_frameable_hosts_global_is_validated(monkeypatch, tmp_path):
    server = _server()
    monkeypatch.setattr(server, '_FRAMEABLE_HOSTS_FILE', tmp_path / 'frameable-hosts')
    monkeypatch.setenv('CCC_FRAMEABLE_HOSTS', 'Files.Example.dev, bad host javascript:x localhost')
    html = server._inject_runtime_globals('<html><head></head></html>', 8091)
    assert 'window.__CCC_FRAMEABLE_HOSTS__=["files.example.dev"]' in html
    monkeypatch.delenv('CCC_FRAMEABLE_HOSTS')
    assert 'window.__CCC_FRAMEABLE_HOSTS__=[]' in server._inject_runtime_globals('<html><head></head></html>', 8091)


def test_frameable_hosts_file_is_read_live(monkeypatch, tmp_path):
    server = _server()
    path = tmp_path / 'frameable-hosts'
    monkeypatch.setattr(server, '_FRAMEABLE_HOSTS_FILE', path)
    monkeypatch.delenv('CCC_FRAMEABLE_HOSTS', raising=False)
    assert server._frameable_hosts() == []
    path.write_text('files.example.dev\n# comment\nfiles.example.dev\n')
    assert server._frameable_hosts() == ['files.example.dev']
    path.write_text('other.example.dev\n')
    os.utime(path, ns=(1, 1))
    assert server._frameable_hosts() == ['other.example.dev']
