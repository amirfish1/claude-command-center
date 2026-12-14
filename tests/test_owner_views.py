"""Opened sessions are stored server-side so Workers rows can join My work."""

from ccc_server import owner_views


def test_mark_and_load(tmp_path):
    path = tmp_path / "owner-views.json"
    assert owner_views.load(path) == {}
    assert owner_views.mark(path, "s1", now=10.0) == {"s1": 10.0}
    owner_views.mark(path, "s2", now=20.0)
    assert owner_views.load(path) == {"s1": 10.0, "s2": 20.0}


def test_oldest_views_drop_past_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(owner_views, "MAX_VIEWS", 2)
    path = tmp_path / "owner-views.json"
    for ts, sid in enumerate(("old", "mid", "new"), start=1):
        owner_views.mark(path, sid, now=float(ts))
    assert set(owner_views.load(path)) == {"mid", "new"}


def test_blank_id_rejected(tmp_path):
    try:
        owner_views.mark(tmp_path / "v.json", "  ")
    except ValueError:
        return
    raise AssertionError("blank session id accepted")
