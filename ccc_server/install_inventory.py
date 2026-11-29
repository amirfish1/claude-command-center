# Copyright (c) 2026 Amir Fish. All rights reserved.
# SPDX-License-Identifier: FSL-1.1-MIT
"""Everything CCC puts on this computer, what each piece is for, and how to
take it all back out.

One list feeds three things: Settings > What's installed (GET
/api/install-inventory), `ccc installed`, and `ccc uninstall` /
scripts/uninstall.sh. A piece CCC adds anywhere must be listed here, or the
uninstaller will leave it behind.

Locations come from ~/.claude/command-center/install-manifest.json (written by
scripts/install.sh) when present, else the defaults the installers use.

Removal never touches what CCC did not create: ~/.claude/projects (your
Claude Code transcripts), other people's skills, PATH commands that point
somewhere else, or settings entries that are not CCC's hooks.

Stdlib-only. Shell use:
    python3 -m ccc_server.install_inventory list [--json]
    python3 -m ccc_server.install_inventory uninstall [--yes] [--purge-data]
        [--remove-app] [--wait-pid PID] [--dry-run]
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional

BUNDLE_ID = "com.github.claude-command-center"
CCC_LAUNCH_LABELS = (
    f"{BUNDLE_ID}.server", f"{BUNDLE_ID}.worker", f"{BUNDLE_ID}.kimi-web", BUNDLE_ID,
)
CCC_SYSTEMD_UNITS = ("ccc.service", "ccc-worker.service", "ccc-kimi-web.service")
WT_LAUNCH_LABEL = "ai.watchtower.watcher"
WT_SYSTEMD_UNIT = "watchtower.service"
WT_PACKAGE = "watchtower-cli"
CLI_NAMES = ("ccc", "pt", "q-next")
APP_NAMES = ("CCC.app", "Command Center for Claude, Codex, Antigravity.app")


@dataclass
class Item:
    id: str
    title: str
    what: str
    required: bool
    paths: List[Path] = field(default_factory=list)
    services: List[str] = field(default_factory=list)
    present: bool = False
    size: int = 0
    removable_here: bool = False   # can be removed alone, from Settings
    data: bool = False             # the person's own CCC data: kept unless purged
    remove: Optional[Callable[[], List[str]]] = None

    def view(self, home: Path) -> dict:
        return {
            "id": self.id, "title": self.title, "what": self.what,
            "required": self.required, "present": self.present, "size": self.size,
            "paths": [_display(p, home) for p in self.paths if p.exists() or p.is_symlink()],
            "services": self.services, "removable_here": self.removable_here,
            "data": self.data,
        }


def _display(path: Path, home: Path) -> str:
    text = str(path)
    return "~" + text[len(str(home)):] if text.startswith(str(home) + os.sep) else text


def _size(path: Path) -> int:
    try:
        if path.is_symlink() or path.is_file():
            return path.lstat().st_size
        total = 0
        for root, dirs, files in os.walk(path, followlinks=False):
            for name in files:
                try:
                    total += os.lstat(os.path.join(root, name)).st_size
                except OSError:
                    pass
        return total
    except OSError:
        return 0


def _exists(path: Path) -> bool:
    return path.exists() or path.is_symlink()


def _rm(path: Path, log: List[str], dry: bool) -> None:
    if not _exists(path):
        return
    log.append(f"remove {path}")
    if dry:
        return
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, ignore_errors=True)
    else:
        try:
            path.unlink()
        except OSError as e:
            log.append(f"  could not remove {path}: {e}")


def _run(cmd: List[str], log: List[str], dry: bool, timeout: int = 60) -> int:
    log.append("run " + " ".join(cmd))
    if dry:
        return 0
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).returncode
    except (OSError, subprocess.SubprocessError) as e:
        log.append(f"  failed: {e}")
        return 1


class Inventory:
    def __init__(self, home: Optional[Path] = None, dry_run: bool = False,
                 platform: Optional[str] = None):
        self.home = Path(home or Path.home())
        self.dry = dry_run
        self.platform = platform or sys.platform
        self.state = self.home / ".claude" / "command-center"
        manifest = self._manifest()
        self.install_dir = Path(manifest.get("install_dir") or os.environ.get("CCC_INSTALL_DIR")
                                or self.home / ".ccc" / "claude-command-center")
        self.wt_dir = Path(manifest.get("watchtower_dir") or self.home / ".ccc" / "watchtower")
        self.python = manifest.get("python") or sys.executable or "python3"
        self.uninstalling = False

    def _manifest(self) -> dict:
        try:
            data = json.loads((self.state / "install-manifest.json").read_text())
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    # ── locations ─────────────────────────────────────────────────────────
    def _agents_dir(self) -> Path:
        return self.home / "Library" / "LaunchAgents"

    def _systemd_dir(self) -> Path:
        return Path(os.environ.get("XDG_CONFIG_HOME") or self.home / ".config") / "systemd" / "user"

    def _service_files(self, labels, units) -> List[Path]:
        if self.platform == "darwin":
            return [self._agents_dir() / f"{label}.plist" for label in labels]
        return [self._systemd_dir() / unit for unit in units]

    def _cli_links(self) -> List[Path]:
        """Our PATH commands only: symlinks into CCC, or q-next's wrapper."""
        bin_dir = self.home / ".local" / "bin"
        ours = []
        roots = (str(self.install_dir), str(self.state))
        for name in CLI_NAMES + ("q-next.cmd",):
            link = bin_dir / name
            if link.is_symlink():
                target = os.readlink(link)
                if target.startswith(roots):
                    ours.append(link)
            elif name.startswith("q-next") and link.is_file():
                try:
                    if str(self.state / "bin" / "q-next.py") in link.read_text(errors="ignore"):
                        ours.append(link)
                except OSError:
                    pass
        return ours

    def _library(self) -> List[Path]:
        lib = self.home / "Library"
        return [
            lib / "Preferences" / f"{BUNDLE_ID}.plist",
            lib / "Caches" / BUNDLE_ID,
            lib / "WebKit" / BUNDLE_ID,
            lib / "HTTPStorages" / BUNDLE_ID,
            lib / "HTTPStorages" / f"{BUNDLE_ID}.binarycookies",
            lib / "Saved Application State" / f"{BUNDLE_ID}.savedState",
            lib / "Application Support" / BUNDLE_ID,
            lib / "Logs" / "CCC",
        ]

    def _apps(self) -> List[Path]:
        return [Path("/Applications") / n for n in APP_NAMES] + \
               [self.home / "Applications" / n for n in APP_NAMES]

    def _wt_installed(self) -> bool:
        try:
            return subprocess.run([self.python, "-m", "pip", "show", "-q", WT_PACKAGE],
                                  capture_output=True, timeout=20).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    # ── the list ──────────────────────────────────────────────────────────
    def items(self, sizes: bool = True) -> List[Item]:
        h = self.home
        items = [
            Item("app", "CCC app", "The Mac app window. Holds no server code; it runs the checkout below.",
                 True, paths=self._apps()),
            Item("checkout", "CCC program files",
                 "The dashboard server and its scripts. CCC runs from this folder and updates it in place.",
                 True, paths=[self.install_dir]),
            Item("watchtower", "WatchTower program files",
                 "CCC's queue engine (tickets, workers). Part of CCC, from the same developer, "
                 "kept as its own project. Imported by the server.",
                 True, paths=[self.wt_dir]),
            Item("watchtower-package", "WatchTower Python package",
                 f"`{WT_PACKAGE}`, WatchTower's package, part of CCC and from the same developer. "
                 f"Installed with pip into {self.python}, outside the app, so the server can import it; "
                 "Uninstall CCC and `ccc uninstall` remove it. Also provides the `wt` command.", True),
            Item("data", "Your CCC data",
                 "Settings, queue, session metadata, logs, hook scripts CCC can install, and backups "
                 "of any agent config it changed. Your Claude Code transcripts in ~/.claude/projects are not here.",
                 True, paths=[self.state, h / ".config" / "claude-command-center", h / ".watchtower"],
                 data=True),
            Item("app-leftovers", "Mac app settings and web data",
                 "Window state, preferences and the web view's cache, made by macOS for the app.",
                 True, paths=self._library() if self.platform == "darwin" else [], data=True),
            Item("background-server", "Background server (login item)",
                 "Keeps the dashboard running when the app is closed and starts it at login.",
                 False, paths=self._service_files(CCC_LAUNCH_LABELS, CCC_SYSTEMD_UNITS),
                 services=list(CCC_LAUNCH_LABELS if self.platform == "darwin" else CCC_SYSTEMD_UNITS),
                 removable_here=False),
            Item("queue-watcher", "WatchTower watcher (login item)",
                 "Drains queues automatically in the background and starts at login. "
                 "Only needed for automatic queue draining.",
                 False, paths=self._service_files((WT_LAUNCH_LABEL,), (WT_SYSTEMD_UNIT,)),
                 services=[WT_LAUNCH_LABEL if self.platform == "darwin" else WT_SYSTEMD_UNIT],
                 removable_here=True),
            Item("command-line-tools", "Command-line tools",
                 "`ccc`, `pt` and `q-next` in ~/.local/bin, so you and your agents can use CCC from a terminal.",
                 False, paths=self._cli_links(), removable_here=True),
            Item("voice", "Browser voice pack",
                 "Text-to-speech model (~65 MB) downloaded when you switch on Browser voice. Runs in the browser.",
                 False, paths=[h / ".ccc" / "browser-voice"], removable_here=True),
            Item("agent-config", "Agent skills and hooks",
                 "Skills and hooks CCC added to Claude Code, Codex and other agents, each only after you "
                 "approved it. Review or remove them under Agent config access.",
                 False, removable_here=False),
        ]
        wt_present = None
        for item in items:
            if item.id == "watchtower-package":
                wt_present = self._wt_installed() if sizes else None
                item.present = bool(wt_present)
            elif item.id == "agent-config":
                item.present = self._agent_config_present()
            else:
                item.present = any(_exists(p) for p in item.paths)
            if sizes and item.present:
                item.size = sum(_size(p) for p in item.paths if _exists(p))
            item.remove = getattr(self, "_remove_" + item.id.replace("-", "_"))
        return items

    def _agent_config_present(self) -> bool:
        try:
            data = json.loads((self.state / "config-consent.json").read_text())
            return any((r or {}).get("decision") == "approved" for r in (data.get("items") or {}).values())
        except (OSError, ValueError, AttributeError):
            return False

    # ── removers (each returns its log lines) ─────────────────────────────
    def _unload(self, labels, units, log):
        uid = os.getuid() if hasattr(os, "getuid") else 0
        if self.platform == "darwin":
            for label in labels:
                plist = self._agents_dir() / f"{label}.plist"
                if not plist.exists():
                    continue
                if _run(["launchctl", "bootout", f"gui/{uid}/{label}"], log, self.dry, 20) != 0:
                    _run(["launchctl", "unload", str(plist)], log, self.dry, 20)
        else:
            for unit in units:
                _run(["systemctl", "--user", "disable", "--now", unit], log, self.dry, 20)

    def _remove_background_server(self) -> List[str]:
        log: List[str] = []
        self._unload(CCC_LAUNCH_LABELS, CCC_SYSTEMD_UNITS, log)
        for p in self._service_files(CCC_LAUNCH_LABELS, CCC_SYSTEMD_UNITS):
            _rm(p, log, self.dry)
        if self.platform != "darwin":
            _run(["systemctl", "--user", "daemon-reload"], log, self.dry, 20)
        return log

    def _remove_queue_watcher(self) -> List[str]:
        log: List[str] = []
        self._unload((WT_LAUNCH_LABEL,), (WT_SYSTEMD_UNIT,), log)
        for p in self._service_files((WT_LAUNCH_LABEL,), (WT_SYSTEMD_UNIT,)):
            _rm(p, log, self.dry)
        pid_file = self.home / ".watchtower" / "daemon.pid"
        try:
            pid = int(pid_file.read_text().strip())
            log.append(f"stop watcher pid {pid}")
            if not self.dry:
                os.kill(pid, signal.SIGTERM)
        except (OSError, ValueError):
            pass
        self._record_choice("queue_watcher", False)
        return log

    def _remove_command_line_tools(self) -> List[str]:
        log: List[str] = []
        for link in self._cli_links():
            _rm(link, log, self.dry)
        self._record_choice("command_line_tools", False)
        return log

    def _remove_voice(self) -> List[str]:
        log: List[str] = []
        _rm(self.home / ".ccc" / "browser-voice", log, self.dry)
        return log

    def _remove_agent_config(self) -> List[str]:
        log: List[str] = []
        # CCC's own hooks and skills: the consent module knows every file.
        code = ("from ccc_server import config_consent as cc; import json; "
                "print(json.dumps(cc.revoke(via='uninstall')))")
        if (self.install_dir / "ccc_server" / "config_consent.py").exists():
            env = dict(os.environ, PYTHONPATH=str(self.install_dir), HOME=str(self.home))
            log.append("revoke CCC hooks and skills (config_consent)")
            if not self.dry:
                try:
                    subprocess.run([sys.executable, "-c", code], env=env, capture_output=True,
                                   text=True, timeout=60, cwd=str(self.install_dir))
                except (OSError, subprocess.SubprocessError) as e:
                    log.append(f"  failed: {e}")
        # WatchTower's skills, whoever linked them.
        _run([self.python, "-m", "watchtower.cli", "skills", "remove"], log, self.dry)
        return log

    def _remove_app(self) -> List[str]:
        log: List[str] = []
        for app in self._apps():
            _rm(app, log, self.dry)
        return log

    def _remove_checkout(self) -> List[str]:
        log: List[str] = []
        for script in ("server.py", "ccc_worker.py"):
            _run(["pkill", "-f", str(self.install_dir / script)], log, self.dry, 10)
        if _exists(self.install_dir) and not (self.install_dir / "server.py").exists():
            log.append(f"left {self.install_dir}: it does not look like a CCC checkout")
            return log
        _rm(self.install_dir, log, self.dry)
        return log

    def _remove_watchtower(self) -> List[str]:
        log: List[str] = []
        if _exists(self.wt_dir) and not (self.wt_dir / "watchtower").is_dir():
            log.append(f"left {self.wt_dir}: it does not look like a WatchTower checkout")
            return log
        _rm(self.wt_dir, log, self.dry)
        return log

    def _remove_watchtower_package(self) -> List[str]:
        log: List[str] = []
        _run([self.python, "-m", "pip", "uninstall", "-y", "-q", WT_PACKAGE], log, self.dry, 120)
        return log

    def _remove_data(self) -> List[str]:
        log: List[str] = []
        for p in (self.state, self.home / ".config" / "claude-command-center", self.home / ".watchtower"):
            _rm(p, log, self.dry)
        return log

    def _remove_app_leftovers(self) -> List[str]:
        log: List[str] = []
        for p in self._library():
            _rm(p, log, self.dry)
        return log

    def _record_choice(self, key: str, value: bool) -> None:
        if self.dry or self.uninstalling:
            return
        try:
            from ccc_server import install_choices
            if install_choices.exists(self.home):
                install_choices.write({key: value}, "settings", self.home)
        except Exception:
            pass

    # ── public ───────────────────────────────────────────────────────────
    def remove_one(self, item_id: str) -> dict:
        for item in self.items(sizes=False):
            if item.id == item_id:
                if not item.removable_here:
                    return {"ok": False, "error": "remove this with Uninstall CCC"}
                return {"ok": True, "log": item.remove()}
        return {"ok": False, "error": "unknown item"}

    def uninstall(self, purge_data: bool = False, remove_app: bool = False) -> List[str]:
        """Order matters: stop services and undo agent config while the code
        that knows how is still on disk, then delete files."""
        order = ["background-server", "queue-watcher", "agent-config", "command-line-tools",
                 "voice", "watchtower-package", "checkout", "watchtower"]
        if remove_app:
            order.append("app")
        if purge_data:
            order += ["data", "app-leftovers"]
        self.uninstalling = True
        by_id = {i.id: i for i in self.items(sizes=False)}
        log: List[str] = []
        for item_id in order:
            log += by_id[item_id].remove()
        parent = self.home / ".ccc"
        if not self.dry and parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()
        return log


def overview(home: Optional[Path] = None) -> dict:
    inv = Inventory(home)
    items = [i.view(inv.home) for i in inv.items()]
    return {
        "ok": True,
        "items": items,
        "total_size": sum(i["size"] for i in items if i["present"]),
        "uninstall_command": "ccc uninstall",
        "network": NETWORK,
    }


# What CCC sends or fetches over the network. Keep in step with the code.
NETWORK = [
    "Anonymous daily ping: CCC version, OS name and two yes/no flags (first open this week, "
    "first open this month), at most once a day, with no ID. The server keeps only country and "
    "region, worked out from the connection, never the IP address. Nothing from your sessions or "
    "projects is in it (docs/telemetry.md). Off with the first-run box or CCC_TELEMETRY_DISABLED=1.",
    "Updates: git fetch from github.com for CCC and WatchTower, and the Mac app's update "
    "check at ccc.amirfish.ai.",
    "Browser voice, only when you switch it on: the voice pack from registry.npmjs.org and huggingface.co.",
    "Your agents (Claude Code, Codex, ...) talk to their own services as they always do; CCC does not "
    "send your sessions anywhere.",
]


def _pid_alive(pid: int) -> bool:
    """Whether the app we wait for is still running. Uses the shared
    ccc_server.paths._is_pid_alive when the checkout is importable; the
    uninstaller also runs as a standalone copy after the checkout is gone,
    and then asks ps (it only waits on the Mac app)."""
    try:
        from ccc_server.paths import _is_pid_alive
    except Exception:
        _is_pid_alive = None
    if _is_pid_alive is not None:
        return bool(_is_pid_alive(pid))
    if sys.platform == "win32":
        return False
    try:
        return subprocess.run(["ps", "-p", str(int(pid))], capture_output=True).returncode == 0
    except (OSError, ValueError):
        return False


def _fmt_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n} B"


def main(argv=None) -> int:
    import argparse
    parser = argparse.ArgumentParser(prog="install_inventory")
    sub = parser.add_subparsers(dest="cmd")
    ls = sub.add_parser("list")
    ls.add_argument("--json", action="store_true")
    un = sub.add_parser("uninstall")
    un.add_argument("--yes", "-y", action="store_true")
    un.add_argument("--purge-data", action="store_true")
    un.add_argument("--remove-app", action="store_true")
    un.add_argument("--wait-pid", type=int, default=0)
    un.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    if args.cmd == "list":
        data = overview()
        if args.json:
            print(json.dumps(data, indent=2))
            return 0
        for item in data["items"]:
            if not item["present"]:
                continue
            tag = "required" if item["required"] else "optional"
            print(f"{item['title']:<34} {tag:<9} {_fmt_size(item['size']):>9}")
            for p in item["paths"]:
                print(f"    {p}")
        print(f"\nTotal: {_fmt_size(data['total_size'])}. Remove everything: ccc uninstall")
        return 0

    if args.cmd == "uninstall":
        inv = Inventory(dry_run=args.dry_run)
        print("This removes CCC from this computer:")
        print("  login items, agent skills and hooks CCC added, PATH commands, the voice pack,")
        print(f"  the WatchTower package, and the program folders {_display(inv.install_dir, inv.home)}"
              f" and {_display(inv.wt_dir, inv.home)}.")
        if args.purge_data:
            print("  Also your CCC data (~/.claude/command-center) and the app's settings.")
        else:
            print("  Keeps your CCC data in ~/.claude/command-center (add --purge-data to delete it).")
        print("  Never touches ~/.claude/projects (your Claude Code transcripts).")
        if not args.yes and not args.dry_run:
            if not sys.stdin.isatty():
                print("uninstall: not a terminal; re-run with --yes to confirm.", file=sys.stderr)
                return 1
            if input("Continue? [y/N] ").strip().lower() not in ("y", "yes"):
                print("Cancelled.")
                return 1
        if args.wait_pid:
            for _ in range(600):
                if not _pid_alive(args.wait_pid):
                    break
                time.sleep(0.1)
        for line in inv.uninstall(purge_data=args.purge_data, remove_app=args.remove_app):
            print(("(dry run) " if args.dry_run else "") + line)
        print("CCC is uninstalled." if not args.dry_run else "Dry run: nothing was changed.")
        return 0

    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
