import io
import json
import subprocess

import pytest

from ccc_server import session_workspace as sw


@pytest.fixture
def repo(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "a.md").write_bytes(b"first\r\n")
    (tmp_path / "doc").mkdir()
    (tmp_path / "doc" / "nested.txt").write_text("ok")
    subprocess.run(["git", "add", "--", "a.md", "doc/nested.txt"], cwd=tmp_path, check=True)
    return tmp_path


def call(repo, **data):
    class Handler:
        def send_json(self, body, status=200):
            self.answer = (status, body)
    handler = Handler()
    blob = json.dumps(dict({"repo_path": str(repo)}, **data)).encode()
    handler.rfile = io.BytesIO(blob)
    handler.headers = {"Content-Length": len(blob)}
    sw.handle(handler, lambda: [str(repo)])
    return handler.answer


def test_safe_edits(repo):
    assert call(repo, action="files", query="nest")[1]["files"] == ["doc/nested.txt"]
    status, value = call(repo, action="read", file="a.md")
    assert status == 200
    save = dict(action="save", file="a.md", content="second\n", revision=value["revision"])
    assert call(repo, **save)[0] == 200
    assert (repo / "a.md").read_bytes() == b"second\r\n"
    assert call(repo, **save)[0] == 409
    assert (repo / "a.md").read_bytes() == b"second\r\n"


def test_refuse_untracked_hidden_links_and_unknown_repos(repo):
    (repo / "scratch.txt").write_text("private")
    for name in ("scratch.txt", "../a.md", ".git/config", "a.md/../../a.md", "/a.md"):
        assert call(repo, action="read", file=name)[0] == 400
    assert call(repo, action="files", repo_path="/")[0] == 400
    (repo / "a.md").unlink()
    (repo / "a.md").symlink_to(repo / "scratch.txt")
    assert call(repo, action="read", file="a.md")[0] == 400
    (repo / "doc").rename(repo / "other")
    (repo / "doc").symlink_to(repo / "other")
    assert call(repo, action="read", file="doc/nested.txt")[0] == 400


def test_pr_signals(repo, monkeypatch):
    rows = [{"headRefName": "other", "statusCheckRollup": [{"state": "SUCCESS"}]},
            {"headRefName": "topic", "reviewDecision": "CHANGES_REQUESTED",
             "mergeable": "CONFLICTING", "statusCheckRollup": [{"name": "lint", "conclusion": "FAILURE"}]}]
    monkeypatch.setattr(sw, "run", lambda root, tool, *args: b"topic" if tool == "git" else json.dumps(rows))
    current, other = sw.pulls(repo, "")["pulls"]
    assert current["current"] and current["signals"] == ["Merge conflict", "Changes requested", "lint · failure"]
    assert not other["signals"]
    with pytest.raises(ValueError):
        sw.pulls(repo, "--help")


def test_extension_inventory_exposes_names_only(repo, monkeypatch):
    monkeypatch.setenv("HOME", str(repo.parent))
    (repo / ".mcp.json").write_text(json.dumps({"mcpServers": {"sample": {"env": {"key": "private"}}}}))
    data = call(repo, action="extensions")[1]
    assert ("Project", "claude", "MCP", "sample") in data["extensions"]
    assert "private" not in str(data)


def test_simulator_never_accepts_shell_input(repo, monkeypatch):
    monkeypatch.setenv("CCC_SIMULATOR_HOST", "test-device")
    commands = []

    def capture(args, **kwargs):
        from types import SimpleNamespace
        commands.append(args)
        return SimpleNamespace(returncode=0, stdout=b'{"devices":{}}')

    monkeypatch.setattr(sw.subprocess, "run", capture)
    assert call(repo, action="simulator", device="arg --extra")[0] == 400
    assert not commands
    assert call(repo, action="simulator", host="ignored")[1] == {"devices": []}
    assert commands[0][-7:] == ["test-device", "xcrun", "simctl", "list", "devices", "booted", "--json"]
    monkeypatch.setenv("CCC_SIMULATOR_HOST", "-invalid")
    assert call(repo, action="simulator")[0] == 400
