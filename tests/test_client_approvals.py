import json
from ccc_server import client_approvals as watch


def draft(row_id, review="current", approval=True, created=100.0):
    return {
        "id": row_id, "client": "test & demo",
        "created": created,
        "review": review,
        "policy": {"approval_required": approval},
    }


def test_every_waiting_approval_row_needs_owner_attention_whatever_its_check_state():
    result = watch.summarize({"drafts": [
        draft(2, "current", True, 100.0),
        draft(3, "failed", True, 160.0),
        draft(4, "queued", True, 170.0),
    ]}, now=400.0)
    assert result["alert"] is True
    assert result["url"] == "/?clients=test+%26+demo"
    assert result["notify"]["title"] == "3 client replies need approval"
    assert "5m" in result["notify"]["body"]
    assert "relevance" not in result["notify"]["body"]


def test_obsolete_and_auto_release_rows_do_not_create_approval_noise():
    result = watch.summarize({"drafts": [
        draft(2, "obsolete", True, 100.0),
        draft(3, "current", False, 100.0),
    ]}, now=400.0)
    assert result == {
        "summary": "No client replies are waiting for approval",
        "alert": False,
    }


def test_single_reply_uses_singular_copy_and_age_format():
    result = watch.summarize({"drafts": [draft(2, created=100.0)]}, now=100.0 + 2 * 86400 + 3 * 3600)
    assert result["notify"]["title"] == "1 client reply needs approval"
    assert "2d 3h" in result["notify"]["body"]


def test_summarize_output_is_valid_json_envelope():
    result = watch.summarize({"drafts": [draft(2)]}, now=200.0)
    encoded = json.dumps(result)
    decoded = json.loads(encoded)
    assert decoded["alert"] is True
    assert isinstance(decoded["summary"], str)
    assert set(decoded["notify"]) == {"title", "body"}


def test_check_scoped_to_panel_and_reminds_once_per_pending_batch(tmp_path, monkeypatch):
    from io import BytesIO
    from ccc_server import app_routines

    payload = {"drafts": [draft(1)]}
    calls = []

    def post(port, path, body, timeout):
        calls.append((path, body["url"]))
        return {"ok": True}

    monkeypatch.setattr(watch, "urlopen", lambda *args, **kw: BytesIO(json.dumps(payload).encode()))
    monkeypatch.setattr(app_routines, "_post_json", post)
    folder = tmp_path / "clients"
    folder.mkdir()
    watch.check(1, folder)
    assert not calls
    (folder / "panel.html").touch()
    watch.check(1, folder)
    watch.check(1, folder)
    assert calls == [("/api/notify", "/?clients=test+%26+demo")]
    payload["drafts"] = []
    watch.check(1, folder)
    assert not json.loads((folder / "approvals.json").read_text())["alert"]
