"""`ccc next-release` / GET /api/next-release: discovery and wording rules.

Git runs for real against temporary repos; only network evidence is passed in.
"""
import json
import subprocess
from datetime import datetime, timezone

import pytest

from ccc_server import next_release as nr
from ccc_server import scheduled_jobs_feed as feed

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc).timestamp()
LATER = "2026-01-15T20:10:00+00:00"


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("CCC_RELEASE_HINTS", str(tmp_path / "hints.json"))
    r = tmp_path / "shop"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    shas = []
    for i in range(4):
        git(r, "commit", "-q", "--allow-empty", "-m", f"c{i}")
        shas.append(git(r, "rev-parse", "HEAD"))
    return r, shas


def hint(repo, **block):
    (repo.parent / "hints.json").write_text(json.dumps({"repos": {"acme/shop": block}}))


def job(repo, name="shop-ship", **over):
    return {"name": name, "host": "hermes", "enabled": True, "repo_path": str(repo), "script_paths": [],
            "description": "", "next_run_at": LATER,
            "timeline": {"kind": "times", "minutes": [1210], "weekdays": []}, **over}


def info(repo, **over):
    return {"repo": str(repo), "slug": "acme/shop", "ticket": None, "commit": None, "environment": None, **over}


def evidence(live=None, head=None, default=None, by="vercel", state="SUCCESS", tested=None, newest=None):
    deploys = [{"environment": "Production", "sha": live, "at": NOW - 3600, "by": by, "state": "SUCCESS"}] if live else []
    if newest:
        deploys.insert(0, {"environment": "Production", "sha": newest, "at": NOW, "by": by, "state": state})
    return {"github": {"default_branch": "main", "default_head": default or live, "source_head": head,
                       "deployments": deploys},
            "deployments": deploys, "live_sha": live, "live_at": NOW - 3600 if live else None, "tested": tested}


def ask(repo, jobs, ev, commit=None, **over):
    return nr.answer(info(repo, **over), jobs, commit=commit, now=NOW, local_host="hermes", evidence=ev)


def test_routine_is_scheduled_and_found_through_symlink_and_worktree(repo, tmp_path):
    r, _ = repo
    (tmp_path / "alias").symlink_to(r)
    git(r, "worktree", "add", "-q", str(tmp_path / "wt"), "-b", "side")
    for path in (r, tmp_path / "alias", tmp_path / "wt"):
        a = ask(r, [job(path)], evidence())
        assert (a["confidence"], a["next_at"], a["routine"]) == ("scheduled", LATER, "shop-ship")


def test_no_routine_and_no_push_deploys_is_unknown(repo):
    r, shas = repo
    other = r.parent / "other"
    other.mkdir()
    git(other, "init", "-q")
    a = ask(r, [job(other, "other-ship")], evidence(shas[0], by="github-actions"))
    assert a["confidence"] == "unknown" and a["next_at"] is None
    assert "No scheduled release routine" in a["reason"]


def test_hints_never_leak_to_another_repo(repo, monkeypatch):
    """An owner/repo key must not resolve as a path relative to the server."""
    r, _ = repo
    hint(r, routine="shop-ship")
    monkeypatch.chdir(r)
    assert nr.load_hint(str(r), "acme/other") == {}
    assert nr.load_hint(str(r), "acme/shop") == {"routine": "shop-ship"}


def test_helper_jobs_and_passing_mentions_are_not_release_routines(repo):
    r, _ = repo
    for name, desc in (("shop-ship-tick", ""), ("shop-release-watch", ""), ("shop-digest", "after each release"),
                       ("township-sync", "")):
        assert not nr.is_release_job(job(r, name, description=desc)), name
    assert nr.is_release_job(job(r, "nightly", script_paths=["/x/scripts/ship-next.sh"]))


def test_script_that_mentions_the_repo_matches_only_on_this_host(repo, tmp_path):
    r, _ = repo
    script = tmp_path / "deploy.sh"
    script.write_text("gh workflow run release -R acme/shop\n")
    j = job("/nowhere", "deploy-all", script_paths=[str(script)])
    assert nr.release_routines([j], str(r), "acme/shop", {}, "hermes") == [j]
    assert nr.release_routines([j], str(r), "acme/shop", {}, "laptop") == []
    script.write_text("gh workflow run release -R acme/shop-admin\n")
    assert nr.release_routines([j], str(r), "acme/shop", {}, "hermes") == []


def test_disabled_routine_is_unknown_and_gated_one_is_conditional(repo):
    r, _ = repo
    a = ask(r, [job(r, enabled=False)], evidence())
    assert a["confidence"] == "unknown" and "switched off" in a["reason"]
    a = ask(r, [job(r, description="Daily release (waives unless repos are clean)")], evidence())
    assert a["confidence"] == "conditional" and "waives unless" in a["reason"]


@pytest.mark.parametrize("tested,confidence,state", [
    (0, "conditional", "waiting_on_tests"), (3, "scheduled", "tests_passed")])
def test_commit_depends_on_a_tested_commit_that_contains_it(repo, tested, confidence, state):
    r, shas = repo
    hint(r, source_branch="next", tests={"workflow": "ci.yml"})
    a = ask(r, [job(r)], evidence(shas[0], head=shas[3], tested=[(shas[tested], 1)]), commit=shas[2])
    assert (a["confidence"], a["commit"]["state"], a["next_at"]) == (confidence, state, LATER)


def test_unreadable_evidence_is_never_reported_as_failing_or_ready(repo, monkeypatch):
    r, shas = repo
    hint(r, source_branch="next", tests={"workflow": "ci.yml", "required_checks": ["build"]})
    monkeypatch.setattr(nr, "checks_passed", lambda *a: None)
    c = ask(r, [job(r)], evidence(shas[0], head=shas[3], tested=[(shas[3], 1)]), commit=shas[2])
    assert c["confidence"] == "conditional" and c["commit"]["tests_passed"] is None
    blank = {"github": None, "deployments": [], "live_sha": None, "live_at": None, "tested": None}
    c = ask(r, [job(r)], blank, commit=shas[2])
    assert c["confidence"] == "conditional" and c["commit"]["state"] == "unknown"


def test_live_commit_has_no_next_at_but_keeps_the_schedule(repo):
    r, shas = repo
    a = ask(r, [job(r)], evidence(shas[2]), commit=shas[1])
    assert a["commit"]["state"] == "live" and a["next_at"] is None and a["next_scheduled_at"] == LATER


def test_commit_outside_the_release_branch(repo):
    r, shas = repo
    hint(r, source_branch="next")
    a = ask(r, [job(r)], evidence(shas[0], head=shas[1]), commit=shas[3])
    assert a["confidence"] == "conditional" and "not on next yet" in a["reason"]


def test_release_in_flight(repo, tmp_path):
    r, shas = repo
    state = tmp_path / "release.json"
    hint(r, source_branch="next", state_file=str(state))
    state.write_text(json.dumps({"id": "r1", "state": "DEPLOYING", "sha": shas[2], "started_at": NOW - 60}))
    ev = evidence(shas[0], head=shas[3])
    assert ask(r, [job(r)], ev)["confidence"] == "in_progress"
    assert ask(r, [job(r)], ev, commit=shas[1])["commit"]["state"] == "releasing"
    later = ask(r, [job(r)], ev, commit=shas[3])
    assert later["next_at"] == LATER and later["release_in_progress"]["id"] == "r1"
    state.write_text(json.dumps({"id": "r1", "state": "FIXING", "sha": shas[2], "started_at": NOW - 60}))
    assert "hit a problem" in ask(r, [job(r)], ev)["reason"]


def test_due_release_waiting_for_tests_has_no_time(repo, tmp_path):
    r, _ = repo
    (tmp_path / "preflight.json").write_text("{}")
    hint(r, waiting_file=str(tmp_path / "preflight.json"))
    a = ask(r, [job(r)], evidence())
    assert a["confidence"] == "conditional" and a["next_at"] is None and "as soon as" in a["reason"]


def test_push_deployed_repo(repo):
    r, shas = repo
    a = ask(r, [], evidence(shas[1], default=shas[1]))
    assert (a["mechanism"], a["confidence"], a["next_at"]) == ("push", "conditional", None)
    a = ask(r, [], evidence(shas[1], default=shas[1]), commit=shas[3])
    assert a["commit"]["state"] == "not_on_release_branch"
    for state, want in (("IN_PROGRESS", "deploying"), ("FAILURE", "deploy_failed")):
        a = ask(r, [], evidence(shas[1], default=shas[3], newest=shas[3], state=state), commit=shas[3])
        assert a["commit"]["state"] == want


def test_typical_duration_and_last_release_from_history(repo, tmp_path):
    r, _ = repo
    hist = tmp_path / "history"
    hist.mkdir()
    for i, (took, reason) in enumerate(((300, "live"), (600, "live"), (9000, "abandoned"), (900, "live"))):
        (hist / f"{i}.json").write_text(json.dumps(
            {"started_at": NOW - 10000, "ended_at": NOW - 10000 + took, "end_reason": reason}))
    hint(r, history_dir=str(hist))
    a = ask(r, [job(r)], evidence())
    assert a["expected_live_at"] == "2026-01-15T20:20:00+00:00"
    assert a["last_release_at"] == nr._iso(NOW - 9100)


def test_several_production_environments_are_ambiguous():
    rows = [{"environment": f"Production {n}", "sha": "a", "at": 1, "by": "vercel", "state": "SUCCESS"} for n in "ab"]
    assert nr.production_deployments({"deployments": rows}) == []
    assert len(nr.production_deployments({"deployments": rows}, "Production a")) == 1


def test_past_feed_time_is_rolled_forward():
    j = {"enabled": True, "next_run_at": nr._iso(NOW - 400), "timeline": {"kind": "interval", "interval_s": 300}}
    assert nr.next_start(j, NOW) == NOW + 200
    local = datetime.fromtimestamp(NOW)
    j = {"enabled": True, "next_run_at": nr._iso(NOW - 60),
         "timeline": {"kind": "times", "minutes": [local.hour * 60 + local.minute], "weekdays": []}}
    assert NOW < nr.next_start(j, NOW) <= NOW + 86400


def test_resolve_target(repo, tmp_path):
    r, shas = repo
    git(r, "remote", "add", "origin", "https://github.com/acme/shop.git")
    (tmp_path / "alias").symlink_to(r)
    ticket = {"ref": "WEB-7", "release_wait": {
        "repo": str(tmp_path / "removed-worktree"), "commit": shas[1], "target": "github:acme/shop:Production"}}

    def resolve(target):
        return nr.resolve_target(target, known_paths=[str(r)], resolve_path=lambda p: p,
                                 ticket=lambda ref: ticket if ref == "WEB-7" else None)

    for target in (str(r), "shop", "Shop", "acme/shop", "alias", "WEB-7"):
        assert resolve(target)["repo"] == str(r), target
    got = resolve("WEB-7")
    assert (got["commit"], got["environment"], got["ticket"]) == (shas[1], "Production", "WEB-7")
    for bad in ("nope", "WEB-8", "..", "acme/nope"):
        with pytest.raises(nr.NextReleaseError):
            resolve(bad)


def test_bad_commit_is_refused(repo):
    r, _ = repo
    with pytest.raises(nr.NextReleaseError) as e:
        nr.full_sha(str(r), None, "--upload-pack=x")
    assert e.value.status == 400


def test_feed_script_paths_keep_paths_only():
    cmd = "{ path=/bin/bash ; argv[]=/bin/bash -c git show origin/next:scripts/ship.sh --token=sk-ant-test-XXXX }"
    assert feed.script_paths(cmd, "/srv/shop") == ["/srv/shop/scripts/ship.sh"]
