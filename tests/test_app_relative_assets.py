"""CCC-757: an app's relative asset links resolve to its /app-static/ folder."""
import gzip

from ccc_server import conv_reader
from ccc_server.app_relative_assets import rewrite
from tests.test_static_asset_caching import _get, _server

EXT = ('.png', '.jpg', '.css', '.js', '.json', '.svg', '.webp', '.gif')


def _app(tmp_path):
    app = tmp_path / 'demo'
    (app / 'img').mkdir(parents=True)
    (app / 'app.json').write_text('{}')
    (app / 'logo.png').write_bytes(b'\x89PNG fake')
    (app / 'img' / 'hero.webp').write_bytes(b'RIFF fake')
    (app / 'style.css').write_text('body{}')
    (app / 'notes.md').write_text('private')
    (app / 'other.html').write_text('<p>x</p>')
    return app


def test_existing_relative_assets_become_app_static_urls(tmp_path):
    app = _app(tmp_path)
    html = ('<img src="logo.png"><img src=\'./img/hero.webp?v=2#x\'>'
            '<link rel="stylesheet" href="style.css"><video poster="logo.png"></video>')
    out = rewrite(html, 'demo', app, EXT)
    assert '<img src="/app-static/demo/logo.png">' in out
    assert "<img src='/app-static/demo/img/hero.webp?v=2#x'>" in out
    assert 'href="/app-static/demo/style.css"' in out
    assert 'poster="/app-static/demo/logo.png"' in out


def test_everything_else_is_left_alone(tmp_path):
    app = _app(tmp_path)
    (tmp_path / 'secret.png').write_bytes(b'outside')
    untouched = [
        '<img src="missing.png">',            # no such file: keep the author's link
        '<a href="notes.md">',                # extension the asset route won't serve
        '<a href="other.html">',              # pages are not assets
        '<img src="/static/x.png">',          # already absolute
        '<img src="https://e.com/logo.png">', # external
        '<img src="data:image/png;base64,AA">',
        '<a href="#logo.png">',
        '<img src="../secret.png">',          # traversal out of the app
        '<img src="${name}.png">',            # template placeholder
        '<p>src="logo.png"</p>',              # text, not an attribute
    ]
    for html in untouched:
        assert rewrite(html, 'demo', app, EXT) == html, html


def test_symlink_out_of_the_app_is_not_rewritten(tmp_path):
    app = _app(tmp_path)
    (tmp_path / 'outside.png').write_bytes(b'outside')
    (app / 'link.png').symlink_to(tmp_path / 'outside.png')
    html = '<img src="link.png">'
    assert rewrite(html, 'demo', app, EXT) == html


def test_view_page_and_startup_document_load_the_image(tmp_path, monkeypatch):
    server = _server()
    _app(tmp_path)
    (tmp_path / 'demo' / 'index.html').write_text(
        '<head></head><body><img src="logo.png" alt="logo">' + 'x' * 2000 + '</body>')
    (tmp_path / 'demo' / 'PHOTO.JPG').write_bytes(b'jpeg')
    monkeypatch.setattr(server, 'USER_APPS_DIR', tmp_path)
    monkeypatch.setattr(conv_reader, 'forward_page', lambda *_, **__: None)

    status, headers, body = _get(server, '/view/demo', {'Accept-Encoding': 'gzip'})
    assert status == 200
    page = gzip.decompress(body) if headers.get('content-encoding') == 'gzip' else body
    assert b'<img src="/app-static/demo/logo.png" alt="logo">' in page

    status, headers, body = _get(server, '/app-static/demo/logo.png')
    assert (status, headers['content-type'], body) == (200, 'image/png', b'\x89PNG fake')
    status, headers, _ = _get(server, '/app-static/demo/img/hero.webp')
    assert (status, headers['content-type']) == (200, 'image/webp')
    status, headers, _ = _get(server, '/app-static/demo/PHOTO.JPG')
    assert (status, headers['content-type']) == (200, 'image/jpeg')
    assert _get(server, '/app-static/demo/notes.md')[0] == 404
