"""Read-only git status probes must never take a worktree's index.lock.

The dirty probes run under a short subprocess timeout, which SIGKILLs git.
A plain `git status` opportunistically refreshes the index while holding
index.lock; killed mid-refresh it leaves a zero-byte lock behind, and every
later commit/checkout in that worktree fails until someone deletes it.
Contract: after a probe on a stat-stale worktree the index is byte-identical
(git did not rewrite it, so it never held the lock).
"""
import os
import subprocess

import server  # noqa: F401
from ccc_server import morning_launch as ml
from ccc_server import repo_paths


def _stat_stale_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    for i in range(20):
        (repo / f"f{i}.txt").write_text(f"{i}\n")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=repo, check=True, env=env)
    for i in range(20):  # same content, new stat data: a plain status would rewrite the index
        os.utime(repo / f"f{i}.txt", (2_000_000_000, 2_000_000_000))
    return repo


def test_dirty_probes_never_rewrite_the_index(tmp_path):
    repo = _stat_stale_repo(tmp_path)
    index = repo / ".git" / "index"
    before = index.read_bytes()

    assert ml._worktree_is_dirty(str(repo)) is False
    rc, out, _err = repo_paths._git(["status", "--porcelain"], repo)
    assert (rc, out) == (0, "")

    assert index.read_bytes() == before
