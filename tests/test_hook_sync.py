"""Deployed hook copies vs the repo's hooks/ (CCC-759)."""

import contextlib
import io
from pathlib import Path

from ccc_server import hook_sync

NAMES = ("a.py", "b.py")


def _setup(tmp_path):
    repo = tmp_path / "repo" / "hooks"
    repo.mkdir(parents=True)
    for n in NAMES:
        (repo / n).write_text(f"# {n} v1\n")
    target = tmp_path / "home" / "hooks"
    return repo, target


def _sync(repo, target):
    lines = []
    rows = hook_sync.sync(repo, target, NAMES, log=lines.append)
    return {r["name"]: r["status"] for r in rows}, lines


def _drift(repo, target):
    return {r["name"]: r["status"] for r in hook_sync.drift(repo, target, NAMES)}


def test_first_sync_deploys_and_records(tmp_path):
    repo, target = _setup(tmp_path)
    statuses, _ = _sync(repo, target)
    assert statuses == {"a.py": "missing", "b.py": "missing"}
    assert (target / "a.py").read_text() == "# a.py v1\n"
    assert set(hook_sync.load_manifest(target)) == set(NAMES)
    assert _drift(repo, target) == {"a.py": "ok", "b.py": "ok"}


def test_repo_change_is_repo_ahead_and_deploys_without_backup(tmp_path):
    repo, target = _setup(tmp_path)
    _sync(repo, target)
    (repo / "a.py").write_text("# a.py v2\n")
    assert _drift(repo, target)["a.py"] == "repo-ahead"
    _, lines = _sync(repo, target)
    assert (target / "a.py").read_text() == "# a.py v2\n"
    assert not any("WARNING" in line for line in lines)
    assert not (target.parent / hook_sync.BACKUP_DIR_NAME).exists()


def test_in_place_edit_is_flagged_backed_up_then_replaced(tmp_path):
    repo, target = _setup(tmp_path)
    _sync(repo, target)
    (target / "b.py").write_text("# b.py hand edit\n")
    assert _drift(repo, target)["b.py"] == "local-edit"
    statuses, lines = _sync(repo, target)
    assert statuses["b.py"] == "local-edit"
    warning = [line for line in lines if "WARNING" in line]
    assert warning and str(repo / "b.py") in warning[0]
    backups = list((target.parent / hook_sync.BACKUP_DIR_NAME).glob("b.py.*"))
    assert len(backups) == 1 and backups[0].read_text() == "# b.py hand edit\n"
    assert (target / "b.py").read_text() == "# b.py v1\n"
    assert _drift(repo, target)["b.py"] == "ok"


def test_ported_edit_clears_drift_without_backup(tmp_path):
    # The CCC-759 incident: edit deployed copy, then port the same bytes to the repo.
    repo, target = _setup(tmp_path)
    _sync(repo, target)
    (target / "a.py").write_text("# a.py v2\n")
    (repo / "a.py").write_text("# a.py v2\n")
    assert _drift(repo, target)["a.py"] == "ok"
    _, lines = _sync(repo, target)
    assert not any("WARNING" in line for line in lines)
    assert hook_sync.load_manifest(target)["a.py"] == hook_sync._digest(repo / "a.py")


def test_no_manifest_and_differs_is_unrecorded_and_backed_up(tmp_path):
    # Installs from before the manifest existed.
    repo, target = _setup(tmp_path)
    target.mkdir(parents=True)
    (target / "a.py").write_text("# a.py v1\n")
    (target / "b.py").write_text("# old b\n")
    assert _drift(repo, target) == {"a.py": "ok", "b.py": "unrecorded"}
    _sync(repo, target)
    assert list((target.parent / hook_sync.BACKUP_DIR_NAME).glob("b.py.*"))
    assert not list((target.parent / hook_sync.BACKUP_DIR_NAME).glob("a.py.*"))


def test_backups_are_pruned(tmp_path):
    repo, target = _setup(tmp_path)
    _sync(repo, target)
    for i in range(hook_sync.BACKUP_KEEP + 3):
        (target / "a.py").write_text(f"# edit {i}\n")
        _sync(repo, target)
    backups = list((target.parent / hook_sync.BACKUP_DIR_NAME).glob("a.py.*"))
    assert len(backups) == hook_sync.BACKUP_KEEP


def test_describe_only_lists_attention_rows(tmp_path):
    repo, target = _setup(tmp_path)
    _sync(repo, target)
    assert hook_sync.describe(hook_sync.drift(repo, target, NAMES)) == []
    (target / "a.py").write_text("# hand edit\n")
    lines = hook_sync.describe(hook_sync.drift(repo, target, NAMES))
    assert len(lines) == 1 and "edited in place" in lines[0]


def test_check_cli_exits_nonzero_only_on_local_edits(tmp_path, monkeypatch):
    repo, target = _setup(tmp_path)
    monkeypatch.setattr(hook_sync, "default_target_dir", lambda: target)
    monkeypatch.setattr(hook_sync, "default_repo_hooks", lambda: repo)
    monkeypatch.setattr(hook_sync, "HOOK_SCRIPT_NAMES", NAMES)
    assert hook_sync.main(["--quiet-unless-local"]) == 0  # nothing deployed yet
    _sync(repo, target)
    (repo / "a.py").write_text("# a.py v2\n")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert hook_sync.main(["--quiet-unless-local"]) == 0
    assert out.getvalue() == ""
    (target / "b.py").write_text("# hand edit\n")
    with contextlib.redirect_stdout(out):
        assert hook_sync.main(["--quiet-unless-local"]) == 1
    assert "b.py" in out.getvalue()


def test_names_cover_every_settings_hook_script():
    import server
    assert server.CCC_HOOK_SCRIPT_NAMES is hook_sync.HOOK_SCRIPT_NAMES
    repo_hooks = Path(server.CCC_ROOT) / "hooks"
    for name in hook_sync.HOOK_SCRIPT_NAMES:
        assert (repo_hooks / name).is_file(), name
