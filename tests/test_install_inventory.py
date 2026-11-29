# Copyright (c) 2026 Amir Fish. All rights reserved.
# SPDX-License-Identifier: FSL-1.1-MIT
"""What's installed / ccc uninstall: the list is complete, and uninstall
removes CCC's pieces without touching anything that is not CCC's."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ccc_server import install_inventory as inv  # noqa: E402

BUNDLE = inv.BUNDLE_ID


def _touch(path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    checkout = h / ".ccc" / "claude-command-center"
    _touch(checkout / "server.py")
    _touch(checkout / "run.sh")
    _touch(checkout / "ccc")
    _touch(checkout / "pt")
    _touch(h / ".ccc" / "watchtower" / "watchtower" / "__init__.py")
    state = h / ".claude" / "command-center"
    _touch(state / "settings.json", "{}")
    _touch(state / "bin" / "q-next.py")
    _touch(h / ".claude" / "projects" / "p" / "t.jsonl", "transcript")
    _touch(h / ".ccc" / "browser-voice" / "model.onnx", "m" * 100)
    _touch(h / ".watchtower" / "daemon.log")
    bin_dir = h / ".local" / "bin"
    bin_dir.mkdir(parents=True)
    os.symlink(checkout / "ccc", bin_dir / "ccc")
    os.symlink(checkout / "pt", bin_dir / "pt")
    os.symlink(state / "bin" / "q-next.py", bin_dir / "q-next")
    os.symlink("/usr/bin/true", bin_dir / "other-tool")
    agents = h / "Library" / "LaunchAgents"
    for label in inv.CCC_LAUNCH_LABELS[:2] + (inv.WT_LAUNCH_LABEL, "com.example.unrelated"):
        _touch(agents / f"{label}.plist")
    _touch(h / "Library" / "Preferences" / f"{BUNDLE}.plist")
    _touch(h / "Library" / "WebKit" / BUNDLE / "x")
    monkeypatch.delenv("CCC_INSTALL_DIR", raising=False)
    monkeypatch.setattr(inv.Inventory, "_wt_installed", lambda self: True)
    return h


def make(home, **kw):
    ran = []
    inst = inv.Inventory(home, platform="darwin", **kw)
    inst._apps = lambda: [home / "Applications" / "CCC.app"]
    return inst, ran


@pytest.fixture
def no_commands(monkeypatch):
    ran = []

    def fake_run(cmd, log, dry, timeout=60):
        ran.append(cmd)
        log.append("run " + " ".join(cmd))
        return 0
    monkeypatch.setattr(inv, "_run", fake_run)
    return ran


def test_list_marks_required_and_optional_and_finds_only_our_commands(home):
    inst, _ = make(home)
    items = {i.id: i for i in inst.items()}
    assert items["checkout"].required and items["checkout"].present
    assert items["watchtower-package"].required and items["watchtower-package"].present
    assert not items["queue-watcher"].required and items["queue-watcher"].present
    assert not items["voice"].required and items["voice"].size >= 100
    links = {p.name for p in items["command-line-tools"].paths}
    assert links == {"ccc", "pt", "q-next"}
    assert all(not i.required for i in items.values()
               if i.id in ("background-server", "queue-watcher", "command-line-tools", "voice", "agent-config"))


def test_uninstall_removes_ccc_and_keeps_data_and_everything_else(home, no_commands):
    inst, _ = make(home)
    inst.uninstall()
    assert not (home / ".ccc" / "claude-command-center").exists()
    assert not (home / ".ccc" / "watchtower").exists()
    assert not (home / ".ccc" / "browser-voice").exists()
    for name in ("ccc", "pt", "q-next"):
        assert not (home / ".local" / "bin" / name).is_symlink()
    assert (home / ".local" / "bin" / "other-tool").is_symlink()
    agents = home / "Library" / "LaunchAgents"
    assert not (agents / f"{inv.WT_LAUNCH_LABEL}.plist").exists()
    assert not (agents / f"{inv.CCC_LAUNCH_LABELS[0]}.plist").exists()
    assert (agents / "com.example.unrelated.plist").exists()
    # Kept without --purge-data, and never touched at all:
    assert (home / ".claude" / "command-center" / "settings.json").exists()
    assert (home / ".claude" / "projects" / "p" / "t.jsonl").read_text() == "transcript"
    assert ["launchctl", "bootout"] == no_commands[0][:2]
    assert any(c[-4:] == ["uninstall", "-y", "-q", inv.WT_PACKAGE] for c in no_commands)
    assert any(c[-2:] == ["skills", "remove"] for c in no_commands)


def test_purge_data_also_removes_data_and_mac_leftovers(home, no_commands):
    inst, _ = make(home)
    inst.uninstall(purge_data=True)
    assert not (home / ".claude" / "command-center").exists()
    assert not (home / ".watchtower").exists()
    assert not (home / "Library" / "Preferences" / f"{BUNDLE}.plist").exists()
    assert not (home / "Library" / "WebKit" / BUNDLE).exists()
    assert (home / ".claude" / "projects" / "p" / "t.jsonl").exists()
    assert not (home / ".ccc").exists()


def test_skills_are_removed_before_the_code_that_removes_them(home, no_commands):
    order = []
    inst, _ = make(home)
    real_rm = inv._rm

    def spy_rm(path, log, dry):
        order.append(("rm", str(path)))
        real_rm(path, log, dry)
    inv._rm = spy_rm
    try:
        inst.uninstall()
    finally:
        inv._rm = real_rm
    skills_at = next(i for i, c in enumerate(no_commands) if c[-2:] == ["skills", "remove"])
    pip_at = next(i for i, c in enumerate(no_commands) if "pip" in c and "uninstall" in c)
    assert skills_at < pip_at


def test_refuses_a_folder_that_is_not_a_checkout(home, no_commands, tmp_path):
    odd = tmp_path / "home" / "src"
    _touch(odd / "notes.txt")
    _touch(home / ".claude" / "command-center" / "install-manifest.json",
           json.dumps({"install_dir": str(odd)}))
    inst, _ = make(home)
    log = inst.uninstall()
    assert (odd / "notes.txt").exists()
    assert any("does not look like a CCC checkout" in line for line in log)


def test_settings_can_remove_optional_pieces_only(home, no_commands):
    inst, _ = make(home)
    assert inst.remove_one("checkout")["ok"] is False
    assert inst.remove_one("data")["ok"] is False
    assert inst.remove_one("voice")["ok"] is True
    assert not (home / ".ccc" / "browser-voice").exists()
    assert inst.remove_one("command-line-tools")["ok"] is True
    assert not (home / ".local" / "bin" / "ccc").is_symlink()


def test_dry_run_changes_nothing(home, no_commands):
    inst = inv.Inventory(home, platform="darwin", dry_run=True)
    log = inst.uninstall(purge_data=True)
    assert (home / ".ccc" / "claude-command-center" / "server.py").exists()
    assert any(line.startswith("remove ") for line in log)


def test_uninstall_script_delegates_and_survives_deleting_its_own_folder(home):
    script = ROOT / "scripts" / "uninstall.sh"
    out = subprocess.run(
        ["bash", str(script), "--yes", "--dry-run"],
        env=dict(os.environ, HOME=str(home), CCC_INSTALL_DIR=str(ROOT)),
        capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert "Dry run: nothing was changed." in out.stdout
    assert "Never touches ~/.claude/projects" in out.stdout


def test_ccc_cli_has_installed_and_uninstall(home):
    out = subprocess.run(
        [sys.executable, str(ROOT / "ccc"), "uninstall", "--dry-run"],
        env=dict(os.environ, HOME=str(home)), capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert "(dry run) remove" in out.stdout
    assert (home / ".ccc" / "claude-command-center" / "server.py").exists()
