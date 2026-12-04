import subprocess
from unittest.mock import Mock

import pytest

import server
from ccc_server import fleet


@pytest.fixture
def finder(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(fleet.sys, "platform", "darwin")
    run = Mock()
    monkeypatch.setattr(fleet.subprocess, "run", run)
    return tmp_path, run


@pytest.mark.parametrize("directory", [False, True])
def test_reveal_uses_receiving_macs_downloads_and_never_launches(finder, directory):
    home, run = finder
    target = home / "Downloads" / "Example folder"
    target.mkdir(parents=True)
    if not directory:
        target /= "example.pdf"
        target.touch()

    for path in (str(target), "~/" + str(target.relative_to(home))):
        assert fleet._reveal_download_in_finder(path) == {"ok": True}
    assert [call.args[0] for call in run.call_args_list] == [["/usr/bin/open", "-R", str(target)]] * 2
    assert run.call_args.kwargs["check"] is True


def test_reveal_refuses_paths_outside_downloads_and_reports_missing_target(finder):
    home, run = finder
    downloads = home / "Downloads"
    downloads.mkdir()
    document = home / "document.pdf"
    document.touch()
    (downloads / "alias.pdf").symlink_to(document)

    for path in ("~/Downloads/../document.pdf", str(document), "~/Downloads/alias.pdf"):
        assert not fleet._reveal_download_in_finder(path)["ok"]
    assert fleet._reveal_download_in_finder("~/Downloads/missing.pdf")["status"] == 404
    run.assert_not_called()


def test_finder_failure_is_returned(finder):
    home, run = finder
    (home / "Downloads").mkdir()
    run.side_effect = subprocess.CalledProcessError(1, ["open"])
    assert fleet._reveal_download_in_finder("~/Downloads/")["status"] == 503


def test_memory_only_peer_cannot_reveal_a_download(monkeypatch):
    reveal = Mock()
    monkeypatch.setattr(fleet, "_reveal_download_in_finder", reveal)
    result, status = fleet._federation_execute_route(
        {"action": "reveal_download", "args": {"path": "~/Downloads/"}, "hops": 1},
        peer={"scopes": ["memory:read"]},
    )
    assert status == 403 and result["error"] == "scope_forbidden"
    reveal.assert_not_called()
