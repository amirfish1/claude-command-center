"""CCC-741: cached /static/ path resolution must keep traversal protection."""
import os

import server


def _fresh(monkeypatch):
    monkeypatch.setattr(server, "_STATIC_RESOLVE_CACHE", {})


def test_resolves_files_inside_base(monkeypatch, tmp_path):
    _fresh(monkeypatch)
    base = tmp_path / "static"
    (base / "sub").mkdir(parents=True)
    (base / "sub" / "a.js").write_text("x")
    got = server._resolve_static_path(base, "sub/a.js")
    assert got == (base / "sub" / "a.js").resolve()


def test_refuses_dotdot_and_symlink_escape(monkeypatch, tmp_path):
    _fresh(monkeypatch)
    base = tmp_path / "static"
    base.mkdir()
    (tmp_path / "secret.py").write_text("s")
    os.symlink(tmp_path / "secret.py", base / "link.js")
    assert server._resolve_static_path(base, "../secret.py") is None
    assert server._resolve_static_path(base, "link.js") is None
    # Served from cache, still refused.
    assert server._resolve_static_path(base, "../secret.py") is None
    assert server._resolve_static_path(base, "link.js") is None


def test_symlink_change_takes_effect_after_ttl(monkeypatch, tmp_path):
    _fresh(monkeypatch)
    base = tmp_path / "static"
    base.mkdir()
    (base / "real.js").write_text("r")
    (tmp_path / "out.js").write_text("o")
    os.symlink(base / "real.js", base / "l.js")
    assert server._resolve_static_path(base, "l.js") == (base / "real.js").resolve()
    os.unlink(base / "l.js")
    os.symlink(tmp_path / "out.js", base / "l.js")
    now = [1000.0]
    monkeypatch.setattr(server.time, "monotonic", lambda: now[0])
    server._STATIC_RESOLVE_CACHE.clear()
    assert server._resolve_static_path(base, "l.js") is None
    os.unlink(base / "l.js")
    os.symlink(base / "real.js", base / "l.js")
    assert server._resolve_static_path(base, "l.js") is None  # cached
    now[0] += server._STATIC_RESOLVE_TTL_S + 0.1
    assert server._resolve_static_path(base, "l.js") == (base / "real.js").resolve()


def test_cache_is_bounded(monkeypatch, tmp_path):
    _fresh(monkeypatch)
    monkeypatch.setattr(server, "_STATIC_RESOLVE_MAX", 8)
    base = tmp_path / "static"
    base.mkdir()
    for i in range(20):
        server._resolve_static_path(base, f"f{i}.js")
    assert len(server._STATIC_RESOLVE_CACHE) <= 8
