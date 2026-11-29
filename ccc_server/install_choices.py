# Copyright (c) 2026 Amir Fish. All rights reserved.
# SPDX-License-Identifier: FSL-1.1-MIT
"""What the person chose to install, decided once before CCC sets anything up.

The Mac app's first-run screen (and a fresh `scripts/install.sh`) writes
~/.claude/command-center/install-choices.json before anything optional lands
on disk. The install scripts and the server read it:

  background_server   CCC's dashboard server as a login item (launchd/systemd)
  queue_watcher       WatchTower's watcher as a login item (ai.watchtower.watcher)
  command_line_tools  ccc, pt and q-next linked into ~/.local/bin
  anonymous_ping      the anonymous once-a-day open beacon (docs/telemetry.md)

Agent skills and hooks are not here: they change files CCC does not own, so
each one keeps its own per-file approval (ccc_server/config_consent.py).

No file means an install that predates this screen: every reader keeps its
old behaviour for it, so an update never turns anything off by surprise.

Shell use (exit 0 = yes, 1 = no, 2 = no file / unknown key):
    python3 -m ccc_server.install_choices get queue_watcher
    python3 -m ccc_server.install_choices write --via installer queue_watcher=0 ...
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

FILE_NAME = "install-choices.json"

# Defaults for a NEW install when a choice was not shown: optional means off,
# except the ping, which carries no identifier and is listed on the screen.
CHOICES = {
    "background_server": False,
    "queue_watcher": False,
    "command_line_tools": False,
    "anonymous_ping": True,
}


def path(home: Optional[Path] = None) -> Path:
    override = os.environ.get("CCC_INSTALL_CHOICES_FILE")
    if override:
        return Path(override)
    return Path(home or Path.home()) / ".claude" / "command-center" / FILE_NAME


def load(home: Optional[Path] = None) -> Optional[dict]:
    """The recorded choices, or None when this install never made them."""
    try:
        data = json.loads(path(home).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("choices"), dict):
        return None
    return data


def exists(home: Optional[Path] = None) -> bool:
    return load(home) is not None


def get(key: str, home: Optional[Path] = None) -> Optional[bool]:
    """True/False when recorded, None for an older install with no choices."""
    data = load(home)
    if data is None:
        return None
    value = data["choices"].get(key)
    if value is None:
        return CHOICES.get(key)
    return bool(value)


def write(choices: dict, via: str, home: Optional[Path] = None) -> Path:
    """Record choices (unknown keys are dropped; missing ones take CHOICES)."""
    current = (load(home) or {}).get("choices") or {}
    merged = dict(CHOICES)
    merged.update({k: bool(v) for k, v in current.items() if k in CHOICES})
    merged.update({k: bool(v) for k, v in choices.items() if k in CHOICES})
    target = path(home)
    target.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "version": 1,
        "via": via,
        "decided_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "choices": merged,
    }
    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, target)
    return target


def _parse_bool(text: str) -> bool:
    return text.strip().lower() in ("1", "true", "yes", "on", "y")


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["get"] and len(argv) == 2:
        value = get(argv[1])
        if value is None:
            return 2
        return 0 if value else 1
    if argv[:1] == ["exists"]:
        return 0 if exists() else 1
    if argv[:1] == ["write"]:
        via = "cli"
        pairs = {}
        rest = argv[1:]
        while rest:
            item = rest.pop(0)
            if item == "--via" and rest:
                via = rest.pop(0)
            elif "=" in item:
                key, value = item.split("=", 1)
                if key not in CHOICES:
                    print(f"install_choices: unknown choice {key}", file=sys.stderr)
                    return 2
                pairs[key] = _parse_bool(value)
            else:
                print(f"install_choices: bad argument {item}", file=sys.stderr)
                return 2
        print(write(pairs, via))
        return 0
    if argv[:1] == ["show"]:
        print(json.dumps(load() or {}, indent=2))
        return 0
    print(__doc__.split("Shell use")[1].strip(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
