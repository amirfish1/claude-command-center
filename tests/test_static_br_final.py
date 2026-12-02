"""CCC-741: immutable scripts are upgraded to quality-11 Brotli off-request."""
import time
from collections import OrderedDict
from types import SimpleNamespace

import pytest

from tests.test_static_asset_caching import _get, _server, _static_dir
from tests.test_static_encoding import decode


def _setup(tmp_path, monkeypatch):
    from ccc_server import static_encoding
    if static_encoding._encoder() is None:
        pytest.skip("optional system Brotli encoder unavailable")
    server = _server()
    asset = _static_dir(server, tmp_path, monkeypatch)
    # Repetitive but not trivial text, so quality 11 beats quality 6.
    asset.write_bytes(b"".join(b"function f%d(a){return a*%d+'%s';}\n" % (i, i * 7, b"k" * (i % 13))
                               for i in range(3000)))
    monkeypatch.setattr(server, "_STATIC_BR_FINAL", set())
    monkeypatch.setattr(server, "_STATIC_BR_PENDING", OrderedDict())
    return server, asset


def _drain(server, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        with server._STATIC_BR_COND:
            if not server._STATIC_BR_PENDING:
                return
        time.sleep(0.02)
    raise AssertionError("final encoding did not finish")


def test_stamped_br_is_upgraded_and_reused_after_restart(tmp_path, monkeypatch):
    from ccc_server import static_encoding
    server, asset = _setup(tmp_path, monkeypatch)
    url = f"/static/x.js?v={int(asset.stat().st_mtime)}"
    raw = asset.read_bytes()

    status, headers, first = _get(server, url, {"Accept-Encoding": "br"})
    assert status == 200 and headers["content-encoding"] == "br"
    assert decode(first, len(raw)) == raw
    _drain(server)

    _, headers, final = _get(server, url, {"Accept-Encoding": "br"})
    assert 'cache;desc="hit"' in headers["server-timing"]
    assert decode(final, len(raw)) == raw
    assert len(final) < len(first)

    # A restart: empty memory, same disk. The final body is served, not rebuilt.
    server._STATIC_GZIP_CACHE.clear()
    server._STATIC_BR_FINAL.clear()
    monkeypatch.setattr(static_encoding, "brotli",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("re-encoded")))
    _, headers, again = _get(server, url, {"Accept-Encoding": "br"})
    assert again == final
    assert 'cache;desc="hit"' in headers["server-timing"]
    assert not server._STATIC_BR_PENDING


def test_unstamped_url_is_not_upgraded(tmp_path, monkeypatch):
    server, asset = _setup(tmp_path, monkeypatch)
    _get(server, "/static/x.js", {"Accept-Encoding": "br"})
    assert not server._STATIC_BR_PENDING and not server._STATIC_BR_FINAL


def test_edit_while_encoding_does_not_publish_old_key(tmp_path, monkeypatch):
    from ccc_server import static_encoding
    server, asset = _setup(tmp_path, monkeypatch)
    st = asset.stat()
    key = (server._static_file_encoding_key(asset.resolve(), st), "br")

    def edit_during_encoding(body, **kwargs):
        asset.write_bytes(body + b"// edited\n")
        return b"encoded"

    monkeypatch.setattr(static_encoding, "brotli", edit_during_encoding)
    server._static_br_upgrade_one(key, asset.read_bytes,
                                  lambda: server._static_file_encoding_key(asset.resolve(), asset.stat()))
    assert server._STATIC_ENCODING_DISK_CACHE.get(server._static_br_final_key(key)) is None
    assert server._STATIC_GZIP_CACHE.get(key) is None


def test_startup_queues_the_page_scripts(tmp_path, monkeypatch):
    server, asset = _setup(tmp_path, monkeypatch)
    (tmp_path / "index.html").write_text('<script src="/static/x.js"></script>'
                                         '<script src="/static/missing.js"></script>')
    queued = []
    monkeypatch.setattr(server, "_static_br_schedule", lambda key, *args, **kwargs: queued.append(key))
    server._static_br_schedule_page_assets()
    assert (server._static_file_encoding_key(asset.resolve(), asset.stat()), "br") in queued

def test_dashboard_refresh_can_move_pending_encoding_ahead_of_background_assets(monkeypatch):
    server = _server()
    monkeypatch.setattr(server, "_STATIC_BR_PENDING", OrderedDict())
    monkeypatch.setattr(server, "_STATIC_BR_FINAL", set())
    monkeypatch.setattr(server, "_STATIC_BR_WORKER", [SimpleNamespace(is_alive=lambda: True)])

    def queue(key, *, prioritize=False):
        server._static_br_schedule(key, lambda: b"script", lambda: key, prioritize=prioritize)

    queue("other")
    queue("dashboard")
    queue("dashboard", prioritize=True)
    assert list(server._STATIC_BR_PENDING) == ["dashboard", "other"]
