import subprocess

from ccc_server.repo_paths import ensure_repo_log_dir_ignored, repo_log_dir


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def test_spawn_logs_do_not_show_as_untracked(tmp_path):
    _git(tmp_path, "init", "-q")
    log_dir = ensure_repo_log_dir_ignored(repo_log_dir(tmp_path))
    (log_dir / "spawn-demo-20261218T000000.log").write_text("{}\n")
    assert _git(tmp_path, "status", "--porcelain", "--untracked-files=all") == ""


def test_existing_marker_is_left_alone(tmp_path):
    log_dir = repo_log_dir(tmp_path)
    log_dir.mkdir(parents=True)
    (log_dir / ".gitignore").write_text("custom\n")
    ensure_repo_log_dir_ignored(log_dir)
    assert (log_dir / ".gitignore").read_text() == "custom\n"
