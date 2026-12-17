# Copyright (c) 2026 Amir Fish. All rights reserved.
# SPDX-License-Identifier: FSL-1.1-MIT
"""When is the next release of X? (GET /api/next-release, `ccc next-release`)

X is a repo path, a repo name, or a WatchTower ticket ref. The answer comes
from what already exists: the scheduled jobs behind the Jobs tab, GitHub's
production deployments, and git ancestry. Strictly read-only: nothing here
starts, advances or alters a release, and no routine's script is executed.

A routine belongs to a repo when its working directory or script lives in that
repo (worktrees and symlinks count), or when its script mentions the repo.
A repo can add facts a scheduler cannot show (where the release state file is,
which branch ships) in ``~/.claude/command-center/release-hints.json``; see
docs/next-release.md. When nothing supports an answer the answer is "unknown".
"""

from __future__ import annotations

import json
import os
import re
import statistics
import subprocess
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ccc_server import swr_cache as _swr

FRESH_S = 60.0
MAX_STALE_S = 300.0
_CMD_TIMEOUT_S = 15
_SCRIPT_MAX_BYTES = 300_000

_TICKET_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z][A-Za-z0-9]*)*-\d+$")
_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")
_SLUG_RE = re.compile(r"github\.com[:/]+([\w.-]+/[\w.-]+?)(?:\.git)?/?$")
_WT_TARGET_RE = re.compile(r"^github:([\w.-]+/[\w.-]+):([^:\r\n]+)$")
_RELEASE_WORD_RE = re.compile(r"(?<![a-z])(?:ship|release|deploy)(?:s|ing|ment)?(?![a-z])", re.I)
# Jobs that sit around a release without starting one.
_HELPER_WORD_RE = re.compile(
    r"(?<![a-z])(?:tick|watch|watchdog|monitor|report|digest|check|audit|notify|announce|"
    r"verify|health|status|cleanup|notes|kick)(?![a-z])", re.I)
_GATED_RE = re.compile(r"\b(?:unless|only if|only when|waives?|refuses?|gated?)\b", re.I)
_PUSH_DEPLOYERS = {"vercel", "netlify", "cloudflare-pages", "cloudflare-workers-and-pages", "render"}
_PENDING_STATES = {"PENDING", "QUEUED", "IN_PROGRESS", "WAITING"}
_FAILED_STATES = {"FAILURE", "ERROR"}


class NextReleaseError(ValueError):
    def __init__(self, code, message, status=404):
        super().__init__(message)
        self.code, self.status = code, status

    def as_payload(self):
        return {"ok": False, "error": self.code, "message": str(self)}


# ── small I/O helpers ───────────────────────────────────────────────────────

def _run(argv, cwd=None):
    """(returncode, stdout); returncode None when the command could not run."""
    try:
        p = subprocess.run(argv, cwd=cwd, capture_output=True, text=True,
                           timeout=_CMD_TIMEOUT_S, check=False)
        return p.returncode, p.stdout
    except (OSError, subprocess.SubprocessError):
        return None, ""


def _gh_json(*args):
    rc, out = _run(["gh", "api", *args])
    if rc != 0:
        return None
    try:
        return json.loads(out)
    except ValueError:
        return None


def _read_json(path):
    try:
        data = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def _iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat() if epoch else None


def _epoch(iso):
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def when_text(epoch, tzname=None):
    """'Thu Dec 17, 7:10 PM PST' in the hint's timezone, else this machine's."""
    dt = datetime.fromtimestamp(epoch, timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        dt = dt.astimezone(ZoneInfo(tzname)) if tzname else dt.astimezone()
    except Exception:
        dt = dt.astimezone()
    return f"{dt:%a %b} {dt.day}, {dt.hour % 12 or 12}:{dt:%M %p %Z}".rstrip()


# ── repos, hints and tickets ────────────────────────────────────────────────

def main_checkout(path):
    """Real path of the repo holding `path`; a linked worktree maps to its
    main checkout. File reads only, so it is cheap enough to run per job."""
    try:
        p = Path(path).expanduser().resolve()
    except (OSError, RuntimeError, TypeError):
        return None
    for d in (p, *p.parents):
        git = d / ".git"
        if git.is_dir():
            return str(d)
        if git.is_file():
            try:
                m = re.match(r"gitdir:\s*(.+?)/\.git/worktrees/", git.read_text())
            except OSError:
                m = None
            return str(Path(m.group(1)).resolve()) if m else str(d)
    return None


def repo_slug(repo):
    rc, out = _run(["git", "-C", repo, "config", "--get", "remote.origin.url"])
    m = _SLUG_RE.search(out.strip()) if rc == 0 else None
    return m.group(1) if m else None


def hints_path():
    return Path(os.environ.get("CCC_RELEASE_HINTS")
                or Path.home() / ".claude" / "command-center" / "release-hints.json")


def load_hint(repo, slug):
    """The optional hint block for one repo, keyed by owner/repo, path or folder name."""
    data = _read_json(hints_path()) or {}
    base = {"timezone": data["timezone"]} if data.get("timezone") else {}
    for key, value in (data.get("repos") or {}).items():
        if not isinstance(value, dict):
            continue
        if key in (slug, os.path.basename(repo)) or (key.startswith(("/", "~")) and main_checkout(key) == repo):
            return {**base, **value}
    return base


def _repo_by_name(name, known_paths):
    """A known repo by folder name, owner/repo, or a symlink beside a known repo."""
    low = name.lower()
    if "/" in name:
        for p in known_paths:
            if os.path.basename(p).lower() == low.split("/")[-1] and (repo_slug(p) or "").lower() == low:
                return p
        return next((p for p in known_paths if (repo_slug(p) or "").lower() == low), None)
    for p in known_paths:
        if os.path.basename(p.rstrip("/")).lower() == low:
            return p
    if name in (".", ".."):
        return None
    for parent in sorted({os.path.dirname(p.rstrip("/")) for p in known_paths}):
        hit = main_checkout(os.path.join(parent, name)) if os.path.isdir(os.path.join(parent, name)) else None
        if hit and hit == os.path.realpath(os.path.join(parent, name)):
            return hit
    return None


def find_ticket(ref, wt):
    """One ticket through the `wt` CLI at path `wt`, or None."""
    if not wt:
        return None
    rc, out = _run([wt, "find", ref.upper(), "--json"])
    try:
        data = json.loads(out) if rc == 0 else None
    except ValueError:
        return None
    if isinstance(data, list):
        data = data[0] if data else None
    return data if isinstance(data, dict) and data.get("ref") else None


def resolve_target(target, *, known_paths, resolve_path, ticket):
    """{repo, slug, ticket, commit, environment} for a path, name or ticket ref."""
    raw = str(target or "").strip()
    if not raw or len(raw) > 500:
        raise NextReleaseError("target_required", "Give a repo path, repo name or ticket ref.", 400)
    out = {"ticket": None, "commit": None, "environment": None, "slug": None}
    if raw.startswith(("/", "~")):
        repo = main_checkout(resolve_path(raw))
    else:
        repo = _repo_by_name(raw, known_paths)
        if repo is None and _TICKET_RE.match(raw):
            t = ticket(raw)
            if not t:
                raise NextReleaseError("ticket_not_found", f"No repo or WatchTower ticket called {raw}.")
            wait = t.get("release_wait") or {}
            out.update(ticket=t["ref"], commit=wait.get("commit") or None)
            m = _WT_TARGET_RE.match(wait.get("target") or "")
            if m:
                out.update(slug=m.group(1), environment=m.group(2))
            for path in (wait.get("repo"), t.get("repo_path")):
                # A worktree may be gone by now; its repo is still found by slug.
                repo = main_checkout(path) if path and os.path.isdir(path) else None
                if repo:
                    break
            if repo is None and out["slug"]:
                repo = _repo_by_name(out["slug"], known_paths)
            if repo is None:
                raise NextReleaseError("ticket_has_no_repo", f"{t['ref']} does not record a repo on this machine.")
    if repo is None:
        raise NextReleaseError("repo_not_found", f"No repo called {raw} is known to CCC on this machine.")
    out["repo"] = repo
    out["slug"] = out["slug"] or repo_slug(repo)
    return out


# ── routines ────────────────────────────────────────────────────────────────

def _script_mentions(job, repo, slug):
    for path in job.get("script_paths") or []:
        try:
            if not os.path.isfile(path) or os.path.getsize(path) > _SCRIPT_MAX_BYTES:
                continue
            text = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if slug and re.search(rf"(?<![\w./-]){re.escape(slug)}(?![\w-])", text):
            return True
        if re.search(rf"{re.escape(repo)}(?![\w+.-])", text):
            return True
    return False


def is_release_job(job):
    """Named like something that starts a release, not like something around it.

    The description alone is not enough: plenty of jobs mention releases."""
    name = str(job.get("name") or "")
    scripts = " ".join(os.path.basename(p) for p in job.get("script_paths") or [])
    return bool(_RELEASE_WORD_RE.search(f"{name} {scripts}")) and not _HELPER_WORD_RE.search(name)


def release_routines(jobs, repo, slug, hint, local_host=None):
    """Jobs that start a release of this repo: enabled and soonest first."""
    wanted = hint.get("routine")
    out = []
    for job in jobs:
        if wanted:
            if job.get("name") == wanted:
                out.append(job)
            continue
        if not is_release_job(job):
            continue
        # Another host's paths say nothing about this machine's files.
        local = local_host is None or job.get("host") == local_host
        if (job.get("repo_path") and main_checkout(job["repo_path"]) == repo) or (
                local and _script_mentions(job, repo, slug)):
            out.append(job)
    return sorted(out, key=lambda j: (
        not j.get("enabled"), (j.get("timeline") or {}).get("kind") == "interval",
        j.get("next_run_at") or "9999"))


def next_start(job, now):
    """Epoch of the routine's next start, or None. The feed's value can be a few
    minutes old, so a time already past is recomputed from the schedule."""
    if not job.get("enabled"):
        return None
    at = _epoch(job.get("next_run_at")) if job.get("next_run_at") else None
    if at and at > now:
        return at
    tl = job.get("timeline") or {}
    if tl.get("kind") == "interval" and at and tl.get("interval_s"):
        step = tl["interval_s"]
        return at + (int((now - at) // step) + 1) * step
    if tl.get("kind") == "times" and tl.get("minutes") and not tl.get("weekdays"):
        # Timeline minutes are this machine's local wall clock.
        today = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0)
        slots = [(today + timedelta(days=d, minutes=m)).timestamp() for d in (0, 1) for m in tl["minutes"]]
        return min((s for s in slots if s > now), default=None)
    return None


def release_state(hint):
    """The in-flight release a repo's own state file records, or None."""
    data = _read_json(hint["state_file"]) if hint.get("state_file") else None
    if not data or not data.get("state") or data.get("ended_at"):
        return None
    return {k: data.get(k) for k in ("id", "state", "sha", "merge_sha", "pr", "started_at")}


def release_history(hint, limit=20):
    """(last live epoch, median seconds from start to live) from archived releases."""
    if not hint.get("history_dir"):
        return None, None
    try:
        files = sorted(Path(hint["history_dir"]).expanduser().glob("*.json"), reverse=True)[:limit]
    except OSError:
        return None, None
    ended, took = [], []
    for f in files:
        d = _read_json(f) or {}
        if d.get("end_reason") == "live" and isinstance(d.get("ended_at"), (int, float)):
            ended.append(d["ended_at"])
            if isinstance(d.get("started_at"), (int, float)):
                took.append(d["ended_at"] - d["started_at"])
    return max(ended, default=None), (round(statistics.median(took)) if took else None)


# ── GitHub and git evidence ─────────────────────────────────────────────────

_GRAPHQL = """query($o:String!,$n:String!,$b:String!){repository(owner:$o,name:$n){
defaultBranchRef{name target{oid}} ref(qualifiedName:$b){target{oid}}
deployments(last:30){nodes{environment commitOid createdAt creator{login} latestStatus{state}}}}}"""


def github_evidence(slug, source_branch):
    """Branch heads and recent deployments in one GraphQL call; None if unreadable."""
    owner, name = slug.split("/", 1)
    data = _gh_json("graphql", "-f", f"query={_GRAPHQL}", "-f", f"o={owner}", "-f", f"n={name}",
                    "-f", f"b=refs/heads/{source_branch or 'main'}")
    repo = ((data or {}).get("data") or {}).get("repository")
    if not repo:
        return None
    default = repo.get("defaultBranchRef") or {}
    return {
        "default_branch": default.get("name"),
        "default_head": (default.get("target") or {}).get("oid"),
        "source_head": ((repo.get("ref") or {}).get("target") or {}).get("oid"),
        "deployments": [{
            "environment": d.get("environment") or "", "sha": d.get("commitOid"),
            "at": _epoch(d.get("createdAt")), "by": (d.get("creator") or {}).get("login"),
            "state": (d.get("latestStatus") or {}).get("state") or "PENDING",
        } for d in (repo.get("deployments") or {}).get("nodes") or []],
    }


def production_deployments(gh, environment=None):
    """Newest-first production deployments, or [] when which environment is
    production is ambiguous (several projects deploying from one repo)."""
    rows = [d for d in gh["deployments"]
            if (d["environment"] == environment if environment
                else d["environment"].lower().startswith("production"))]
    if len({d["environment"] for d in rows}) > 1:
        return []
    return sorted(rows, key=lambda d: d["at"] or 0, reverse=True)


def served_sha(url):
    """The commit production reports serving, from a hinted version endpoint."""
    if urllib.parse.urlsplit(url).scheme not in ("http", "https"):
        return None
    try:
        req = urllib.request.Request(url, headers={"Cache-Control": "no-cache", "User-Agent": "ccc"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read(65536))
    except (OSError, ValueError):
        return None
    sha = str(data.get("sha") or data.get("commit") or "") if isinstance(data, dict) else ""
    return sha if re.fullmatch(r"[0-9a-f]{40}", sha) else None


def tested_commits(slug, branch, tests):
    """Newest-first commits on `branch` whose hinted test workflow passed, or
    None when that cannot be read. Job-level checks are in `checks_passed`."""
    query = urllib.parse.urlencode({"branch": branch, "status": "success", "per_page": 30})
    workflow = urllib.parse.quote(str(tests["workflow"]), safe="")
    data = _gh_json(f"repos/{slug}/actions/workflows/{workflow}/runs?{query}")
    if data is None:
        return None
    title = tests.get("title")
    return [(r["head_sha"], r["id"]) for r in data.get("workflow_runs") or []
            if not title or r.get("display_title") == title.replace("{sha}", r["head_sha"])]


def checks_passed(slug, run_id, required):
    if not required:
        return True
    data = _gh_json(f"repos/{slug}/actions/runs/{run_id}/jobs?per_page=100")
    if data is None:
        return None
    passed = {j.get("name") for j in data.get("jobs") or [] if j.get("conclusion") == "success"}
    return set(required) <= passed


def contains(repo, slug, commit, head):
    """Is `commit` in the history of `head`? True, False, or None if unknown."""
    if not commit or not head:
        return None
    if commit == head:
        return True
    rc, _ = _run(["git", "-C", repo, "merge-base", "--is-ancestor", commit, head])
    if rc == 0:
        return True
    # A shallow clone can wrongly say "no"; objects not fetched yet exit 128.
    if rc == 1 and not os.path.exists(os.path.join(repo, ".git", "shallow")):
        return False
    status = (_gh_json(f"repos/{slug}/compare/{commit}...{head}?per_page=1") or {}).get("status") if slug else None
    return None if status is None else status in ("ahead", "identical")


def full_sha(repo, slug, commit):
    if not _SHA_RE.match(commit or ""):
        raise NextReleaseError("invalid_commit", "commit must be a 7 to 40 character git SHA.", 400)
    rc, out = _run(["git", "-C", repo, "rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}"])
    if rc == 0 and out.strip():
        return out.strip()
    sha = (_gh_json(f"repos/{slug}/commits/{commit}") or {}).get("sha") if slug else None
    if not sha:
        raise NextReleaseError("commit_not_found", f"Commit {commit} was not found in {os.path.basename(repo)}.")
    return sha


def gather(repo, slug, hint, environment=None):
    """Everything slow that does not depend on the commit. Cached per repo."""
    source = hint.get("source_branch")
    gh = github_evidence(slug, source) if slug else None
    ev = {"github": gh, "deployments": [], "live_sha": None, "live_at": None, "tested": None}
    if gh:
        ev["deployments"] = production_deployments(gh, environment or hint.get("production_environment"))
        if source and (hint.get("tests") or {}).get("workflow"):
            ev["tested"] = tested_commits(slug, source, hint["tests"])
    good = next((d for d in ev["deployments"] if d["state"] == "SUCCESS"), None)
    if hint.get("version_url"):
        # A deployment can be built but not yet serving, so never fall back
        # from an unreadable version endpoint to the deployment record.
        ev["live_sha"] = served_sha(hint["version_url"])
        good = next((d for d in ev["deployments"] if d["sha"] == ev["live_sha"]), None)
    elif good:
        ev["live_sha"] = good["sha"]
    ev["live_at"] = good["at"] if good else None
    return ev


# ── the answer ──────────────────────────────────────────────────────────────

def commit_status(repo, slug, sha, hint, ev, flight, pushes):
    """Where one commit stands. `state` is the field to branch on."""
    gh = ev["github"] or {}
    branch = hint.get("source_branch") or gh.get("default_branch")
    head = gh.get("source_head") if hint.get("source_branch") else gh.get("default_head")
    live = contains(repo, slug, sha, ev["live_sha"])
    out = {"sha": sha, "state": "unknown", "live": live, "release_branch": branch,
           "on_release_branch": True if live else contains(repo, slug, sha, head),
           "tests_passed": None, "tested_commit": None}
    if live:
        out["state"] = "live"
        return out
    if flight and contains(repo, slug, sha, flight.get("merge_sha") or flight.get("sha")):
        out["state"] = "releasing"
        return out
    newest = ev["deployments"][0] if ev["deployments"] else None
    merged = contains(repo, slug, sha, gh.get("default_head")) if (hint.get("source_branch") or pushes) else None
    if live is False and merged:
        carried = newest and contains(repo, slug, sha, newest["sha"])
        out["state"] = "deploy_failed" if carried and newest["state"] in _FAILED_STATES else "deploying"
        return out
    if out["on_release_branch"] is False:
        out["state"] = "not_on_release_branch"
        return out
    if out["on_release_branch"] and ev["tested"] is not None:
        out["tests_passed"] = False
        for tested_sha, run_id in ev["tested"]:
            has = contains(repo, slug, sha, tested_sha)
            if has:
                ok = checks_passed(slug, run_id, hint["tests"].get("required_checks"))
                if ok:
                    out.update(tests_passed=True, tested_commit=tested_sha)
                    break
                has = None if ok is None else False
            if has is None:
                out["tests_passed"] = None
        if out["tests_passed"] is not None:
            out["state"] = "tests_passed" if out["tests_passed"] else "waiting_on_tests"
            return out
    if out["on_release_branch"]:
        out["state"] = "on_release_branch"
    return out


def answer(info, jobs, *, commit=None, now=None, local_host=None, evidence=None):
    """Build the payload. `info` comes from resolve_target()."""
    now = now if now is not None else time.time()
    repo, slug = info["repo"], info["slug"]
    hint = load_hint(repo, slug)
    tz = hint.get("timezone")
    commit = commit or info.get("commit")
    ev = evidence if evidence is not None else gather(repo, slug, hint, info.get("environment"))
    gh = ev["github"] or {}
    routines = release_routines(jobs, repo, slug, hint, local_host)
    job = routines[0] if routines else None
    start = next_start(job, now) if job else None
    flight = release_state(hint)
    waiting = bool(hint.get("waiting_file") and os.path.exists(os.path.expanduser(hint["waiting_file"])))
    last_live, typical = release_history(hint)
    live_at = max((t for t in (last_live, ev["live_at"]) if t), default=None)
    by = {d["by"] for d in ev["deployments"]}
    # The host records a deployment itself when it builds on push; a workflow's
    # deployments are made by github-actions and prove no such thing.
    pushes = not job and bool(by & _PUSH_DEPLOYERS)
    name = job["name"] if job else None
    branch = hint.get("source_branch") or gh.get("default_branch") or "the release branch"
    at = when_text(start, tz) if start else None

    c = commit_status(repo, slug, full_sha(repo, slug, commit), hint, ev, flight, pushes) if commit else None
    state = c["state"] if c else None
    short = c["sha"][:9] if c else None
    next_at, confidence = None, "unknown"
    stuck = flight and str(flight["state"]).upper() in ("FIXING", "ESCALATED", "HELD", "BLOCKED", "FAILED")

    if state == "live":
        confidence = "scheduled" if start else ("conditional" if pushes else "unknown")
        reason = f"Commit {short} is already live" + (
            f"; the latest release went live {when_text(live_at, tz)}." if live_at else ".")
    elif flight and (not c or state == "releasing"):
        confidence = "in_progress"
        what = f"a release containing commit {short}" if c else "a release"
        reason = f"{what[0].upper()}{what[1:]} is under way now (step: {flight['state']})" + (
            ", but it hit a problem and has no finish time." if stuck else ".")
    elif state == "deploying":
        confidence = "in_progress"
        reason = f"Commit {short} is merged to {gh.get('default_branch')} and production has not switched to it yet."
    elif state == "deploy_failed":
        confidence = "conditional"
        reason = f"Commit {short} is merged, but its production deploy failed; it goes live with the next successful one."
    elif waiting:
        confidence = "conditional"
        reason = f"A release is due and starts as soon as a commit on {branch} passes its tests."
        if state == "not_on_release_branch":
            reason = f"Commit {short} is not on {branch} yet, so the release that is due now cannot include it."
    elif start:
        next_at = start
        gate = hint.get("condition") or (
            str(job.get("description") or "") if _GATED_RE.search(str(job.get("description") or "")) else "")
        confidence = "conditional" if gate else "scheduled"
        if state == "tests_passed":
            reason = f"{name} starts the next release {at}, and commit {short} has already passed its tests."
        elif state == "waiting_on_tests":
            confidence = "conditional"
            reason = (f"{name} starts the next release {at}; commit {short} goes out then only if a commit on "
                      f"{branch} containing it has passed its tests by that time.")
        elif state == "not_on_release_branch":
            confidence = "conditional"
            reason = f"{name} starts the next release {at}, but commit {short} is not on {branch} yet."
        elif c:
            confidence = "conditional"
            reason = (f"{name} starts the next release {at}, but CCC could not confirm that commit {short} "
                      "is ready to be included.")
        elif not gate and gh.get("source_head") and contains(repo, slug, gh["source_head"], ev["live_sha"]):
            confidence = "conditional"
            reason = f"{name} starts {at}, but {branch} has nothing that is not already live."
        else:
            reason = f"{name} is scheduled to start the next release {at}."
        if gate and state != "not_on_release_branch":
            reason = reason[:-1] + f" (condition: {gate.rstrip('.')})."
    elif pushes:
        confidence = "conditional"
        main = gh.get("default_branch")
        reason = (f"There is no schedule: a push to {main} deploys to production by itself"
                  + (f", and commit {short} is not on {main} yet." if state == "not_on_release_branch" else "."))
    elif job:
        reason = f"{name} releases this repo, but " + (
            "it is switched off." if not job.get("enabled") else "CCC cannot tell when it runs next.")
    else:
        reason = ("No scheduled release routine for this repo was found on the hosts CCC can see, "
                  "and nothing shows that a push releases it.")

    return {
        "ok": True,
        "next_at": _iso(next_at),
        "confidence": confidence,
        "reason": reason,
        "routine": name,
        "last_release_at": _iso(live_at),
        # next_at is when the release STARTS; this adds the usual time to go live.
        "expected_live_at": _iso(next_at + typical) if next_at and typical else None,
        "next_scheduled_at": _iso(start),
        "mechanism": "routine" if job else ("push" if pushes else None),
        "commit": c,
        "release_in_progress": {**flight, "started_at": _iso(flight["started_at"])} if flight else None,
        "target": {"repo": repo, "github": slug, "ticket": info.get("ticket")},
        "other_routines": [j["name"] for j in routines[1:]],
        "checked_at": _iso(now),
    }


def _compute(target, commit):
    from ccc_server import core as _core
    from ccc_server.repo_paths import RepoContextError
    from ccc_server.scheduled_jobs_feed import get_jobs_feed
    try:
        info = resolve_target(target, known_paths=_core._known_repo_paths(),
                              resolve_path=_core.resolve_repo_path,
                              ticket=lambda ref: find_ticket(ref, _core._wt_cli_path()))
        feed = get_jobs_feed()
        if not feed["jobs"] and any(h["status"] == "loading" for h in feed["hosts"].values()):
            raise NextReleaseError("jobs_loading", "CCC is still reading the scheduled jobs; try again shortly.", 503)
        repo, slug, env = info["repo"], info["slug"], info["environment"]
        # Shared across tickets, so a page asking about ten tickets reads GitHub once.
        evidence = _swr.cached(("next-release-repo", repo, env),
                               lambda: gather(repo, slug, load_hint(repo, slug), env),
                               fresh_s=FRESH_S, max_stale_s=FRESH_S)
        return answer(info, feed["jobs"], commit=commit or None,
                      local_host=feed["local_host"], evidence=evidence), 200
    except NextReleaseError as e:
        return e.as_payload(), e.status
    except RepoContextError as e:
        return e.as_payload(), e.status


def next_release(target, commit=""):
    """(payload, status), cached about a minute per target and commit."""
    target, commit = str(target or "").strip(), str(commit or "").strip()
    key = ("next-release", target, commit)
    payload, status = _swr.cached(key, lambda: _compute(target, commit),
                                  fresh_s=FRESH_S, max_stale_s=MAX_STALE_S)
    due = _epoch(payload.get("next_at")) if payload.get("next_at") else None
    if due and due <= time.time():  # never serve a start time that has passed
        payload, status = _swr.cached(key, lambda: _compute(target, commit), fresh_s=0, bypass=True)
    return payload, status
