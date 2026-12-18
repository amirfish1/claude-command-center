"""Keep the deployed hook scripts in step with this repo's ``hooks/``.

Claude Code and Codex run CCC's hooks from ``~/.claude/command-center/hooks/``,
a copy of the repo's ``hooks/`` written at dashboard startup. The two copies
can drift apart without anyone noticing (CCC-759):

* the repo moves ahead: a committed hook change is not live until the
  dashboard restarts and copies it over;
* the deployed copy is edited in place: that edit never reaches the repo, so
  new installs never get it, and the next startup used to overwrite it
  without a word.

``sync`` records the SHA-256 of every file it writes in a manifest beside the
scripts. A deployed file whose hash no longer matches the manifest was edited
outside the sync, so ``sync`` saves it to ``hooks-replaced/`` before putting
the repo version back, and says so. ``drift`` reports the same states
read-only for ``ccc doctor`` and the pre-push gate.

Stdlib-only, like server.py.
"""

import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

HOOK_SCRIPT_NAMES = (
    "pre-tool-use.py", "permission-request.py", "post-tool-use.py", "notification.py", "stop.py",
    "pre-compact.py", "post-compact.py", "session-start.py", "_notify.py", "_asks.py",
    # Codex hooks (installed into ~/.codex/hooks.json, not settings.json --
    # see server.ensure_codex_hooks_installed) share this same copy step and
    # the same deployed directory so both engines' scripts stay in sync with
    # the repo from one place.
    "_reorient_shared.py", "post-compact-codex.py", "user-prompt-submit.py",
    "pre-tool-use-codex.py",
)

MANIFEST_NAME = ".ccc-sync.json"
BACKUP_DIR_NAME = "hooks-replaced"
BACKUP_KEEP = 5

# drift() statuses
OK = "ok"                    # deployed copy matches the repo
MISSING = "missing"          # not deployed yet
REPO_AHEAD = "repo-ahead"    # deployed copy is what CCC wrote; the repo changed since
LOCAL_EDIT = "local-edit"    # deployed copy was edited after CCC wrote it
UNRECORDED = "unrecorded"    # differs from the repo and no sync record says why


def default_target_dir():
    return Path.home() / ".claude" / "command-center" / "hooks"


def default_repo_hooks():
    return Path(__file__).resolve().parent.parent / "hooks"


def _digest(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


def load_manifest(target_dir):
    try:
        data = json.loads((Path(target_dir) / MANIFEST_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    files = data.get("files") if isinstance(data, dict) else None
    return {k: v for k, v in (files or {}).items() if isinstance(v, str)}


def _write_manifest(target_dir, files):
    path = Path(target_dir) / MANIFEST_NAME
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({"files": files}, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


def _status(name, src_hash, dst_hash, recorded):
    if dst_hash is None:
        return MISSING
    if dst_hash == src_hash:
        return OK
    if recorded is None:
        return UNRECORDED
    if dst_hash == recorded:
        return REPO_AHEAD
    return LOCAL_EDIT


def drift(repo_hooks=None, target_dir=None, names=HOOK_SCRIPT_NAMES):
    """Per-file status of the deployed copy against the repo. Read-only."""
    repo_hooks = Path(repo_hooks or default_repo_hooks())
    target_dir = Path(target_dir or default_target_dir())
    manifest = load_manifest(target_dir)
    rows = []
    for name in names:
        src_hash = _digest(repo_hooks / name)
        if src_hash is None:
            continue
        status = _status(name, src_hash, _digest(target_dir / name), manifest.get(name))
        rows.append({
            "name": name,
            "status": status,
            "deployed": str(target_dir / name),
            "repo": str(repo_hooks / name),
        })
    return rows


def _backup(dst, backup_dir):
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    dest = backup_dir / f"{dst.name}.{stamp}"
    n = 1
    while dest.exists():
        n += 1
        dest = backup_dir / f"{dst.name}.{stamp}.{n}"
    shutil.copy2(dst, dest)
    old = sorted(backup_dir.glob(dst.name + ".*"), key=lambda p: p.stat().st_mtime)
    for stale in old[:-BACKUP_KEEP]:
        try:
            stale.unlink()
        except OSError:
            pass
    return dest


def sync(repo_hooks=None, target_dir=None, names=HOOK_SCRIPT_NAMES, log=print):
    """Copy the repo's hook scripts over the deployed ones.

    A deployed file that was edited after CCC last wrote it is saved to
    ``<target_dir>/../hooks-replaced/`` first, with a warning naming the repo
    file the edit belongs in. Returns the drift rows seen before the copy.
    """
    repo_hooks = Path(repo_hooks or default_repo_hooks())
    target_dir = Path(target_dir or default_target_dir())
    target_dir.mkdir(parents=True, exist_ok=True)
    backup_dir = target_dir.parent / BACKUP_DIR_NAME
    manifest = load_manifest(target_dir)
    recorded = dict(manifest)
    rows = []
    for name in names:
        src = repo_hooks / name
        try:
            data = src.read_bytes()
        except OSError:
            continue
        src_hash = hashlib.sha256(data).hexdigest()
        dst = target_dir / name
        dst_hash = _digest(dst)
        status = _status(name, src_hash, dst_hash, manifest.get(name))
        rows.append({"name": name, "status": status})
        if status == OK:
            recorded[name] = src_hash
            continue
        try:
            if status in (LOCAL_EDIT, UNRECORDED):
                saved = _backup(dst, backup_dir)
                why = ("was edited in place" if status == LOCAL_EDIT
                       else "differed from the repo")
                log(f"  [hooks] WARNING: deployed {name} {why}; saved it to {saved}. "
                    f"Edits belong in {src} (deployed copies are overwritten at startup).")
            shutil.copy2(src, dst)
            recorded[name] = src_hash
            log(f"  [hooks] Synced {name} -> {dst}")
        except OSError as e:
            log(f"  [hooks] Could not copy {name}: {e}")
    if recorded != manifest:
        try:
            _write_manifest(target_dir, recorded)
        except OSError as e:
            log(f"  [hooks] Could not write {MANIFEST_NAME}: {e}")
    return rows


def describe(rows):
    """Human lines for the rows that need attention (empty when all is well)."""
    lines = []
    for row in rows:
        status, name = row["status"], row["name"]
        if status == LOCAL_EDIT:
            lines.append(f"{name}: deployed copy edited in place; port the edit to "
                         f"{row['repo']} or the next dashboard start replaces it")
        elif status == UNRECORDED:
            lines.append(f"{name}: deployed copy differs from {row['repo']}; "
                         f"the next dashboard start replaces it (a backup is kept)")
        elif status == REPO_AHEAD:
            lines.append(f"{name}: repo has a newer version; `ccc restart dashboard` deploys it")
        elif status == MISSING:
            lines.append(f"{name}: not deployed; `ccc restart dashboard` deploys it")
    return lines


def main(argv=None):
    """``python3 -m ccc_server.hook_sync --check``: print drift, exit 1 if the
    deployed copy has edits the repo doesn't have. No-op when CCC has never
    deployed hooks on this machine."""
    argv = list(sys.argv[1:] if argv is None else argv)
    target = default_target_dir()
    if not target.is_dir():
        return 0
    rows = drift(default_repo_hooks(), target, HOOK_SCRIPT_NAMES)
    local = [r for r in rows if r["status"] in (LOCAL_EDIT, UNRECORDED)]
    if "--quiet-unless-local" in argv:
        rows = local
    for line in describe(rows):
        print(f"hook drift: {line}")
    return 1 if local else 0


if __name__ == "__main__":
    sys.exit(main())
