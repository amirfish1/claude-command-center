"""On-demand repository tools for a session. Never stage, commit or merge."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import stat
import subprocess
import sys
import threading

LIMIT = 512 * 1024
_SAVE = threading.Lock()
TEXT = set("md mdx txt rst py js jsx ts tsx mjs cjs css scss html htm svg json yaml yml toml go rs java rb php swift kt c cpp h hpp sh sql vue svelte csv".split())


def run(root, *args):
    try:
        proc = subprocess.run(args, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=15, check=False, env=dict(os.environ, GH_PROMPT_DISABLED="1",
                              GIT_OPTIONAL_LOCKS="0", GIT_LITERAL_PATHSPECS="1"))
    except FileNotFoundError:
        raise ValueError(f"Install {args[0]} to use this action.") from None
    if proc.returncode:
        raise ValueError("Check GitHub CLI access and the selected pull request." if args[0] == "gh"
                         else "Select a Git repository and a tracked text file.")
    return proc.stdout


def editable(name):
    return (isinstance(name, str) and len(name) <= 1024 and "\\" not in name
            and not any(not p or p.startswith(".") for p in name.split("/"))
            and not any(ord(c) < 32 for c in name)
            and Path(name).suffix.lower()[1:] in TEXT)


def edit(root, data):
    name = data.get("file")
    if not editable(name) or not hasattr(os, "O_NOFOLLOW"):
        raise ValueError("Only ordinary tracked text files are supported.")
    run(root, "git", "ls-files", "--error-unmatch", "--", name)
    *parents, leaf = name.split("/")
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    fd = os.open(root, flags)
    try:
        for part in parents:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        with os.fdopen(os.open(leaf, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd), "rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
                raise ValueError("Choose a regular file without hard links.")
            raw = stream.read(LIMIT + 1)
        if len(raw) > LIMIT or b"\0" in raw:
            raise ValueError("Use UTF-8 files up to 512 KiB.")
        content = raw.decode()
        if data["action"] == "save":
            if data.get("revision") != hashlib.sha256(raw).hexdigest():
                raise FileExistsError
            content = data.get("content")
            if not isinstance(content, str) or "\0" in content:
                raise ValueError("Invalid text.")
            if b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b""):
                content = content.replace("\r\n", "\n").replace("\n", "\r\n")
            raw = content.encode()
            if len(raw) > LIMIT:
                raise ValueError("File exceeds 512 KiB.")
            tmp = ".ccc-edit-" + secrets.token_hex(12)
            out = os.open(tmp, os.O_EXCL | os.O_CREAT | os.O_WRONLY, 0o600, dir_fd=fd)
            try:
                with os.fdopen(out, "wb") as target:
                    target.write(raw)
                    os.fchmod(target.fileno(), before.st_mode & 0o777)
                now = os.stat(leaf, dir_fd=fd, follow_symlinks=False)
                if (now.st_ino, now.st_ctime_ns) != (before.st_ino, before.st_ctime_ns):
                    raise FileExistsError
                os.replace(tmp, leaf, src_dir_fd=fd, dst_dir_fd=fd)
            finally:
                try:
                    os.unlink(tmp, dir_fd=fd)
                except FileNotFoundError:
                    pass
        return {"content": content, "revision": hashlib.sha256(raw).hexdigest()}
    finally:
        os.close(fd)


def pulls(root, number):
    fields = "number,title,url,headRefName,isDraft,mergeable,reviewDecision,statusCheckRollup,state"
    if number:
        if not re.fullmatch(r"[1-9][0-9]{0,9}", str(number)):
            raise ValueError("Enter a PR number.")
        rows = [json.loads(run(root, "gh", "pr", "view", str(number), "--json", fields))]
    else:
        rows = json.loads(run(root, "gh", "pr", "list", "--limit", "30", "--json", fields))
    branch = run(root, "git", "branch", "--show-current").decode().strip()
    for row in rows:
        row["current"] = row.get("headRefName") == branch
        checks = row.pop("statusCheckRollup", None) or []
        blockers = []
        if row.get("isDraft"):
            blockers.append("Draft")
        if row.get("mergeable") == "CONFLICTING":
            blockers.append("Merge conflict")
        if row.get("reviewDecision") in ("CHANGES_REQUESTED", "REVIEW_REQUIRED"):
            blockers.append(row["reviewDecision"].replace("_", " ").capitalize())
        for check in checks:
            result = check.get("conclusion") or check.get("state") or check.get("status") or "UNKNOWN"
            if result not in ("SUCCESS", "SKIPPED", "NEUTRAL"):
                blockers.append(f"{check.get('name') or check.get('context') or 'Check'} · {result.lower()}")
        row["signals"] = blockers
        row["checks"] = len(checks)
    return {"pulls": sorted(rows, key=lambda r: (not r["current"], not r["signals"]))}


def config_entries(folder, extra):
    configs = [folder / "settings.json", folder / "installed_plugins.json",
               folder / "plugins/installed_plugins.json", *extra]
    for config in configs:
        if config.is_symlink() or not config.is_file() or config.stat().st_size > 2_000_000:
            continue
        try:
            obj = json.loads(config.read_text())
        except (ValueError, OSError):
            continue
        if isinstance(obj, dict):
            for key, kind in (("mcpServers", "MCP"), ("plugins", "Plugin"), ("enabledPlugins", "Plugin")):
                if isinstance(obj.get(key), dict):
                    for name, value in obj[key].items():
                        if value is not False:
                            yield kind, name
    config = folder / "config.toml"
    if config.is_file() and not config.is_symlink() and config.stat().st_size <= 2_000_000:
        try:
            import tomllib
            obj = tomllib.loads(config.read_text())
        except (ImportError, ValueError, OSError):
            return
        for key, kind in (("mcp_servers", "MCP"), ("plugins", "Plugin")):
            if isinstance(obj.get(key), dict):
                for name in obj[key]:
                    yield kind, name


def extensions(root):
    items = []
    for engine in (".claude", ".codex", ".agents"):
        for base, scope in ((Path.home(), "User"), (root, "Project")):
            folder = base / engine
            for skill in (folder / "skills").glob("*/SKILL.md"):
                items.append([scope, engine[1:], "Skill", skill.parent.name])
            extra = []
            if engine == ".claude":
                extra.append(base / (".mcp.json" if scope == "Project" else ".claude.json"))
            for kind, name in config_entries(folder, extra):
                items.append([scope, engine[1:], kind, name])
    return {"extensions": sorted(set(tuple(item) for item in items))}


def simulator(device):
    # Only an operator-set SSH alias can select a remote host. Never accept a
    # hostname, app identifier, path, or simulator command from the client.
    alias = os.environ.get("CCC_SIMULATOR_HOST", "")
    command = []
    if alias:
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", alias):
            raise ValueError("Configure a valid SSH alias for the simulator.")
        command = ["ssh", "-T", "-oBatchMode=yes", "-oConnectTimeout=5", alias]
    elif sys.platform != "darwin":
        raise ValueError("Use CCC on a Mac with Xcode or set CCC_SIMULATOR_HOST to its SSH alias.")
    def read(*args):
        argv = [*command, "xcrun", "simctl", *args]
        if not args:
            # Some Xcode versions write a literal file named "-" for stdout.
            # Keep the temporary file on the simulator host, even over SSH.
            capture = """set -eu
dir=$(mktemp -d)
trap 'rm -f "$dir/frame.png"; rmdir "$dir"' EXIT
xcrun simctl io "$1" screenshot --type=png "$dir/frame.png"
cat "$dir/frame.png"
"""
            shell = ["/bin/sh", "-c", capture, "capture", str(device)]
            argv = [*command, shlex.join(shell)] if command else shell
        result = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                stdin=subprocess.DEVNULL, timeout=15, check=False)
        if result.returncode:
            raise ValueError("Check Xcode and the booted simulator on the selected Mac.")
        return result.stdout

    if not device:
        rows = json.loads(read("list", "devices", "booted", "--json")).get("devices", {})
        return {"devices": [{"name": item["name"], "id": item["udid"]}
                            for runtime, devices in rows.items() if ".iOS-" in runtime
                            for item in devices if item.get("state") == "Booted"]}
    if not re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", str(device)):
        raise ValueError("Choose a booted iOS simulator.")
    png = read()
    if not png.startswith(b"\x89PNG\r\n\x1a\n") or len(png) > 16 * 1024 * 1024:
        raise ValueError("The simulator did not provide a usable PNG.")
    return {"image": "data:image/png;base64," + base64.b64encode(png).decode("ascii")}


def handle(handler, known):
    try:
        length = int(handler.headers.get("Content-Length", 0))
        if not 0 < length < 4 * 1024 * 1024:
            raise ValueError("Invalid request size.")
        data = json.loads(handler.rfile.read(length))
        if not isinstance(data, dict) or not isinstance(data.get("repo_path"), str) or data["repo_path"] not in known():
            raise ValueError("Select a known local repository.")
        root = Path(data["repo_path"])
        action = data.get("action")
        if action == "simulator":
            result = simulator(data.get("device"))
        elif action == "extensions":
            result = extensions(root)
        elif action == "pulls":
            result = pulls(root, data.get("number"))
        elif action == "files":
            term = str(data.get("query", "")).casefold()
            files = run(root, "git", "ls-files", "-z").decode(errors="replace").split("\0")
            result = {"files": [f for f in files if term in f.casefold() and editable(f)][:100]}
        elif action in ("read", "save"):
            with _SAVE:
                result = edit(root, data)
        else:
            raise ValueError("Unknown workspace action.")
        handler.send_json(result)
    except FileExistsError:
        handler.send_json({"error": "File changed on disk. Copy your edits before reloading."}, 409)
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        handler.send_json({"error": "Could not access the repository or file. Check permissions and encoding."}, 400)
    except ValueError as exc:
        handler.send_json({"error": str(exc)}, 400)
