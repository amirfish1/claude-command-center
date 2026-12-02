"""Optional off-request compaction for the dashboard's native scripts."""

import hashlib
import re
import shutil
import subprocess
from pathlib import Path


class CompactScripts:
    """Publish a bounded batch of immutable script representations."""

    MAX_BYTES = 16 << 20
    MAX_FILES = 160
    FORMAT = "compact-js-v3"
    # These assets are private closures with explicit window exports. Other
    # classic scripts may share top-level bindings with their neighbors.
    SCOPED_SCRIPTS = frozenset((
        "app.js", "dashboard-chrome.js", "conversation-core.js", "conversation-details.js",
        "conversation-chrome.js", "conversation-interactions.js",
        "conversation-views.js", "conversation-services.js",
        "conversation-content.js", "conversation-defaults.js",
    ))

    def __init__(self, compiler):
        found = shutil.which(compiler) if compiler else None
        self.compiler = Path(found).resolve() if found else None
        self.assets = {}
        self.revision = 0

    @staticmethod
    def _identity(info):
        return info.st_mtime_ns, info.st_ctime_ns, info.st_size

    def get(self, asset, info):
        return self.assets.get((str(asset), self._identity(info)))

    def prepare(self, directory, names, disk, precompress):
        if not self.compiler:
            return
        try:
            compiler_key = str(self.compiler), self._identity(self.compiler.stat())
            base = directory.resolve()
        except OSError:
            return
        prepared = {}
        total = 0
        for name in tuple(names)[:self.MAX_FILES]:
            if not name.endswith(".js"):
                continue
            try:
                asset = (base / name).resolve()
                if not asset.is_relative_to(base) or not asset.is_file():
                    continue
                info = asset.stat()
                if not 1024 <= info.st_size <= self.MAX_BYTES:
                    continue
                identity = self._identity(info)
                source_key = self.FORMAT, compiler_key, str(asset), identity
                body = disk.get(source_key)
                if body is None:
                    body = self._compile(asset)
                    if not body or len(body) >= info.st_size:
                        continue
                    disk.put(source_key, body)
                if self._identity(asset.stat()) != identity or total + len(body) > self.MAX_BYTES:
                    continue
            except (OSError, subprocess.SubprocessError):
                continue
            stamp = "js-" + hashlib.sha256(body).hexdigest()[:24]
            key = (str(asset), stamp)
            prepared[(str(asset), identity)] = stamp, key, body
            precompress(key, body)
            total += len(body)
        if prepared or self.assets:
            self.assets = prepared
            self.revision += 1

    def _compile(self, source):
        raw = source.read_bytes()
        options = (("--minify", "--format=iife") if source.name in self.SCOPED_SCRIPTS
                   else ("--minify-whitespace",))
        completed = subprocess.run(
            [self.compiler, "--loader=js", *options, "--charset=utf8",
             "--legal-comments=inline", "--log-level=error"],
            input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=10, check=True,
        )
        # The repo's notices use plain leading comments. They don't all use
        # the compiler's special @license or @preserve tags.
        header = re.match(rb"(?:\s*(?://[^\n]*\n|/\*.*?\*/))+", raw, re.DOTALL)
        if header and re.search(rb"Copyright|SPDX-License-Identifier", header[0], re.I):
            return header[0] + b"\n" + completed.stdout
        return completed.stdout

