import gzip
import sys
from types import SimpleNamespace

import pytest

from ccc_server.js_delivery import CompactScripts
from tests.test_static_asset_caching import _get, _server, _static_dir


def test_compact_scripts_are_independently_versioned_and_revalidated(tmp_path, monkeypatch):
    server = _server()
    asset = _static_dir(server, tmp_path, monkeypatch)
    source = tmp_path / "index.html"
    source.write_text('<script src="/static/x.js"></script>')
    monkeypatch.setattr(server, "_INDEX_HTML_PATH", source)
    delivery = CompactScripts(sys.executable)
    monkeypatch.setattr(server, "_COMPACT_SCRIPTS", delivery)
    compact = b'window.title="compact";' * 64
    monkeypatch.setattr(delivery, "_compile", lambda _: compact)
    raw = server._load_index_html()
    raw_url = server._static_asset_url("x.js")

    encoded = []
    delivery.prepare(tmp_path, ("x.js",), server._STATIC_ENCODING_DISK_CACHE,
                     lambda key, body: encoded.append((key, body)))
    url = server._static_asset_url("x.js")
    assert url != raw_url
    assert url in server._load_index_html() and url not in raw
    assert encoded[0][1] == compact

    _, original, body = _get(server, raw_url)
    assert body == asset.read_bytes()
    status, info, body = _get(server, url, {"Accept-Encoding": "gzip"})
    assert status == 200 and gzip.decompress(body) == compact
    assert "immutable" in info["cache-control"] and info["etag"] != original["etag"]
    assert _get(server, url, {"If-None-Match": info["etag"]})[0] == 304

    asset.write_bytes(asset.read_bytes() + b"\n// changed")
    status, headers, body = _get(server, url, {"If-None-Match": info["etag"]})
    assert status == 200 and body == asset.read_bytes()
    assert "no-cache" in headers["cache-control"]
    assert url not in server._load_index_html()


@pytest.mark.parametrize("app_embed", [False, True])
def test_reprepares_compact_startup_bundle_after_an_edit(tmp_path, monkeypatch, app_embed):
    from ccc_server.conversation_assets import DASHBOARD_APP, DASHBOARD_PRELOADS, DASHBOARD_SOURCES, SCRIPT_NAME, SCRIPTS

    server = _server()
    _static_dir(server, tmp_path, monkeypatch)
    source = tmp_path / "index.html"
    source.write_text("\n".join(
        f'<script src="/static/{name}"></script>' for name in DASHBOARD_SOURCES
    ))
    # The app entry comes from the pane manifest, not from the HTML.
    for name in {*DASHBOARD_SOURCES, *SCRIPTS}:
        (tmp_path / name).write_bytes(b"// unchanged\n")
    asset = tmp_path / ("conversation-entry.js" if app_embed else "app.js")
    delivered = SCRIPT_NAME if app_embed else DASHBOARD_APP

    def write_source(version):
        asset.write_bytes(b"// " + b"." * 2048 + b"\n" + version)

    original = b"window.readyVersion=1;"
    updated = b"window.readyVersion=2;"
    write_source(original)
    delivery = CompactScripts(sys.executable)
    compiled = []
    queued = []
    monkeypatch.setattr(server, "_INDEX_HTML_PATH", source)
    monkeypatch.setattr(server, "_COMPACT_SCRIPTS", delivery)
    monkeypatch.setattr(server, "_static_br_schedule", lambda key, *args, **kwargs: queued.append(key))

    def compile_script(script):
        compiled.append(script.name)
        return script.read_bytes().splitlines()[-1] + b"\n"

    monkeypatch.setattr(delivery, "_compile", compile_script)
    urls = []
    sibling_urls = []

    class EndRefresh(Exception):
        pass

    def tick(_):
        url = server._static_asset_url(delivered)
        html = server._load_index_html(app_embed=app_embed)
        assert url in html
        if not app_embed:
            siblings = [server._static_asset_url(name) for name in DASHBOARD_PRELOADS if name != delivered]
            assert all(sibling in html for sibling in siblings)
            sibling_urls.append(siblings)
        status, headers, body = _get(server, url)
        assert status == 200 and "immutable" in headers["cache-control"]
        assert b"." * 40 not in body
        assert (server._static_asset_bundle(delivered).metadata()[1], "br") in queued
        urls.append(url)
        if len(urls) == 1:
            assert original in body
            write_source(updated)
        elif len(urls) == 2:
            assert updated in body and original not in body
        else:
            raise EndRefresh

    monkeypatch.setattr(server, "time", SimpleNamespace(**vars(server.time)))
    monkeypatch.setattr(server.time, "sleep", tick)
    with pytest.raises(EndRefresh):
        server._maintain_browser_assets()
    assert urls[0] != urls[1] == urls[2]
    if not app_embed:
        assert sibling_urls[0] == sibling_urls[1] == sibling_urls[2]
    assert compiled == [asset.name, asset.name]


def test_compiler_failure_keeps_source_urls(tmp_path, monkeypatch):
    server = _server()
    asset = _static_dir(server, tmp_path, monkeypatch)
    delivery = CompactScripts(sys.executable)
    monkeypatch.setattr(server, "_COMPACT_SCRIPTS", delivery)

    def fail(_):
        raise OSError("compiler unavailable")

    monkeypatch.setattr(delivery, "_compile", fail)
    url = server._static_asset_url("x.js")
    delivery.prepare(tmp_path, ("x.js",), server._STATIC_ENCODING_DISK_CACHE,
                     lambda *_: None)
    assert server._static_asset_url("x.js") == url
    assert _get(server, url)[2] == asset.read_bytes()


def test_compaction_preserves_a_plain_license_header(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from ccc_server import js_delivery

    asset = tmp_path / "sample.js"
    header = b"// Copyright Example\n// SPDX-License-Identifier: MIT\n"
    asset.write_bytes(header + b"\nwindow.title = 'example';")
    compiled = b"window.title='example';\n"

    def compile_script(args, **kwargs):
        assert "--legal-comments=inline" in args
        assert "--minify-whitespace" in args
        assert "--format=iife" not in args
        assert kwargs["input"] == asset.read_bytes()
        return SimpleNamespace(stdout=compiled)

    monkeypatch.setattr(js_delivery.subprocess, "run", compile_script)
    assert CompactScripts(sys.executable)._compile(asset) == header + b"\n" + compiled


def test_private_dashboard_closures_are_compacted_in_isolated_scopes(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from ccc_server import js_delivery

    asset = tmp_path / "app.js"
    asset.write_text("(function () { window.dashboardReady = true; })();")

    def compile_script(args, **kwargs):
        assert "--minify" in args
        assert "--format=iife" in args
        return SimpleNamespace(stdout=kwargs["input"])

    monkeypatch.setattr(js_delivery.subprocess, "run", compile_script)
    assert CompactScripts(sys.executable)._compile(asset) == asset.read_bytes()
