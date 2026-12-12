"""Preview committed PDFs from local GitHub clones without a browser login."""

import os
from pathlib import Path
import re
import subprocess
from urllib.parse import parse_qs, unquote, urlsplit


def _git(root, *args):
    return subprocess.check_output(
        ["git", "-C", str(root), *args], stderr=subprocess.DEVNULL, timeout=3,
        env=dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1",
                 GIT_TERMINAL_PROMPT="0"),
    )


def lookup(url, known):
    """Only use origin tracking refs. Never serve working files or follow symlinks."""
    try:
        u = urlsplit(url)
        path = unquote(u.path, errors="strict")
    except ValueError:
        return None
    if u.scheme != "https" or u.netloc.lower() != "github.com":
        return None
    match = re.fullmatch(r"/([\w.-]+)/([\w.-]+)/blob/([\w.-]+)/(.+\.pdf)", path, re.I)
    if not match or any(p in ("", ".", "..") or ".." in p for p in path[1:].split("/")):
        return None
    owner, name, branch, filename = match.groups()
    if "\x00" in filename or "\\" in filename:
        return None
    remote = re.compile(r"(?:https://|git@|ssh://git@)github\.com[:/]"
                        + re.escape(f"{owner}/{name}") + r"(?:\.git)?/?", re.I)
    seen = set()
    for item in known:
        # A known project can be a subdirectory of the requested checkout.
        folder = Path(item)
        for root in (folder, *folder.parents):
            if root in seen or root.name.lower() != name.lower():
                continue
            seen.add(root)
            if not (root / ".git").exists():
                continue
            try:
                origin = _git(root, "config", "--local", "--get", "remote.origin.url")
                if not remote.fullmatch(origin.decode().strip()):
                    continue
                tree = _git(root, "--literal-pathspecs", "ls-tree", "-lz",
                            f"refs/remotes/origin/{branch}", "--", filename)
                mode, kind, oid, size = tree.split(b"\t", 1)[0].split()
                if mode not in (b"100644", b"100755") or kind != b"blob" or int(size) > 32 << 20:
                    continue
                data = _git(root, "cat-file", "blob", oid.decode())
                if data.startswith(b"%PDF-"):
                    return data
            except (OSError, ValueError, subprocess.SubprocessError):
                continue
    return None


def serve(handler, known):
    query = parse_qs(urlsplit(handler.path).query)
    data = lookup(query.get("url", [""])[0], known)
    if "probe" in query:
        handler.send_json({"available": data is not None})
    elif data is None:
        handler.send_json({"error": "PDF unavailable locally"}, 404)
    else:
        handler.send_response(200)
        handler.send_header("Content-Type", "application/pdf")
        handler.send_header("Content-Disposition", "inline")
        handler.send_header("Content-Length", str(len(data)))
        handler.send_header("Cache-Control", "private, no-store")
        handler.send_header("X-Content-Type-Options", "nosniff")
        handler.send_header("X-Frame-Options", "SAMEORIGIN")
        handler.send_header("Cross-Origin-Resource-Policy", "same-origin")
        handler.end_headers()
        handler.wfile.write(data)
