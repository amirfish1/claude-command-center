import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap


ROOT = Path(__file__).resolve().parents[1]


def test_full_release_validates_notary_profile_before_mutating_release_state():
    script = (ROOT / "scripts" / "cut-release.sh").read_text(encoding="utf-8")

    profile_check = "notarytool history --keychain-profile ccc-notary"
    first_mutation = "python3 scripts/release.py ${VERSION}"

    assert profile_check in script
    assert script.index(profile_check) < script.index(first_mutation)
    assert 'scripts/macapp/vendor/bin/sign_update' in script
    assert "notarization profile 'ccc-notary' is unavailable" in script


def test_full_release_probes_the_stable_release_site_after_publishing_appcast():
    script = (ROOT / "scripts" / "cut-release.sh").read_text(encoding="utf-8")

    assert '--release-site URL' in script
    assert 'RELEASE_SITE="${CCC_RELEASE_SITE:-https://ccc.amirfish.ai}"' in script
    probe = 'curl --fail --silent --show-error --max-time 20 "$RELEASE_SITE" > /dev/null'

    assert probe in script
    assert script.index('git commit --only docs/appcast.xml') < script.index(probe)
    assert script.index(probe) < script.index('step "Done — v${VERSION} shipped')


def test_release_site_value_is_consumed_as_its_own_argument():
    script = (ROOT / "scripts" / "cut-release.sh").read_text(encoding="utf-8")

    assert 'while [ "$#" -gt 0 ]; do' in script
    assert '--release-site) RELEASE_SITE="${2:-}"; shift 2 ;;' in script


def test_homebrew_publish_syncs_and_verifies_the_remote_formula():
    script = (ROOT / "scripts" / "cut-release.sh").read_text(encoding="utf-8")

    rebase = 'git -C "${BREW_TAP}" pull --rebase origin main'
    formula_update = 'sed_i -E "s#archive/refs/tags/v[0-9.]+\\.tar\\.gz#archive/refs/tags/v${VERSION}.tar.gz#"'

    assert rebase in script
    assert script.index(rebase) < script.index(formula_update)
    assert 'failed to publish Homebrew formula' in script
    assert 'git -C "${BREW_TAP}" fetch origin main' in script
    assert 'git -C "${BREW_TAP}" show FETCH_HEAD:Formula/ccc.rb' in script
    assert 'if [ "$DRY_RUN" = 0 ]; then\n      step "     syncing Homebrew tap"\n      git -C "${BREW_TAP}" pull --rebase origin main' in script


def _run_release_with_formula_outcome(
    *, push_status, published_formula, test_status=0, github_replies="ok ok",
):
    with tempfile.TemporaryDirectory() as temp_dir:
        workspace = Path(temp_dir)
        repo = workspace / "repo"
        tap = workspace / "tap"
        bin_dir = workspace / "bin"
        (repo / "scripts").mkdir(parents=True)
        (tap / "Formula").mkdir(parents=True)
        bin_dir.mkdir()

        script = repo / "scripts" / "cut-release.sh"
        shutil.copy2(ROOT / "scripts" / "cut-release.sh", script)
        shutil.copy2(ROOT / "scripts" / "release_backfill.py", repo / "scripts" / "release_backfill.py")
        (repo / "scripts" / "test-release-source.sh").write_text(
            '#!/usr/bin/env bash\nexit "$FAKE_TEST_STATUS"\n', encoding="utf-8",
        )
        (repo / "scripts" / "test-release-source.sh").chmod(0o755)
        (repo / "pyproject.toml").write_text('version = "0.0.0"\n', encoding="utf-8")
        (repo / "server.py").write_text('__version__ = "0.0.0"\n', encoding="utf-8")
        (repo / "CHANGELOG.md").write_text("[Unreleased]: test\n", encoding="utf-8")
        (repo / "changelog.d").mkdir()
        (tap / "Formula" / "ccc.rb").write_text(
            'url "https://github.com/amirfish1/claude-command-center/archive/refs/tags/v0.0.0.tar.gz"\n'
            'sha256 "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"\n',
            encoding="utf-8",
        )
        published = workspace / "published.rb"
        published.write_text(published_formula, encoding="utf-8")

        def executable(name, content):
            executable_path = bin_dir / name
            executable_path.write_text(textwrap.dedent(content), encoding="utf-8")
            executable_path.chmod(0o755)

        executable(
            "git",
            """\
            #!/usr/bin/env bash
            if [ "$1" = "-C" ]; then
              case "$3" in
                pull|fetch) exit 0 ;;
                show) cat "$FAKE_PUBLISHED_FORMULA"; exit 0 ;;
              esac
            fi
            if [ "$PWD" = "$FAKE_BREW_TAP" ] && [ "$1" = "push" ]; then
              echo "formula push rejected" >&2
              exit "$FAKE_BREW_PUSH_STATUS"
            fi
            if [ "$1" = "describe" ]; then echo v0.0.0; fi
            if [ "$1" = "rev-parse" ]; then exit 1; fi
            exit 0
            """,
        )
        executable(
            "gh",
            """\
            #!/usr/bin/env bash
            if [ "$1" != api ]; then exit 0; fi
            read -r reply rest < "$FAKE_GITHUB_REPLIES"
            printf '%s\\n' "$rest" > "$FAKE_GITHUB_REPLIES"
            case "$reply" in
              limited|long_limit|hour_limit)
                seconds=242
                if [ "$reply" = hour_limit ]; then seconds=3600; fi
                if [ "$reply" = long_limit ]; then seconds=7200; fi
                printf 'HTTP/2.0 403 Forbidden\\nX-Ratelimit-Remaining: 0\\r\\nX-Ratelimit-Reset: %s\\r\\n\\n' "$(( $(date +%s) + seconds ))"
                exit 1 ;;
              denied) printf 'HTTP/2.0 200 OK\\n\\nfalse\\n' ;;
              ok) printf 'HTTP/2.0 200 OK\\n\\ntrue\\n' ;;
              *) exit 2 ;;
            esac
            """,
        )
        executable("sleep", "#!/usr/bin/env bash\nprintf '%s\\n' \"$1\" >> \"$FAKE_SLEEP_LOG\"\n")
        executable("curl", "#!/usr/bin/env bash\nprintf 'release fixture\\n'\n")
        executable("python3", '#!/usr/bin/env bash\nif [[ "$1" = */release_backfill.py ]]; then exec "$FAKE_REAL_PYTHON" "$@"; fi\nif [ "$1" = "-m" ] && [ "$2" = "pytest" ]; then exit "$FAKE_TEST_STATUS"; fi\nexit 0\n')

        replies = workspace / "github-replies"
        replies.write_text(github_replies + "\n", encoding="utf-8")
        sleep_log = workspace / "sleep-log"
        env = os.environ | {
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "CCC_BREW_TAP": str(tap),
            "FAKE_BREW_TAP": str(tap),
            "FAKE_BREW_PUSH_STATUS": str(push_status),
            "FAKE_PUBLISHED_FORMULA": str(published),
            "FAKE_TEST_STATUS": str(test_status),
            "FAKE_REAL_PYTHON": sys.executable,
            "FAKE_GITHUB_REPLIES": str(replies),
            "FAKE_SLEEP_LOG": str(sleep_log),
            "CCC_RELEASE_LOG_DIR": str(workspace / "release-state"),
        }
        result = subprocess.run(
            [str(script), "9.9.9", "--skip-dmg"],
            cwd=repo,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        pending = workspace / "release-state/dmg-pending"
        result.pending_dmgs = json.loads(pending.read_text()) if pending.exists() else {}
        result.preflight_sleeps = sleep_log.read_text().splitlines() if sleep_log.exists() else []
        return result


def test_skip_dmg_records_obligation_before_later_release_steps():
    result = _run_release_with_formula_outcome(push_status=1, published_formula="")
    assert result.returncode != 0
    assert "v9.9.9" in result.pending_dmgs
    assert "release_backfill.py" not in result.stderr


def test_homebrew_push_rejection_aborts_before_release_success_banner():
    result = _run_release_with_formula_outcome(push_status=1, published_formula="")

    assert result.returncode != 0
    assert "failed to publish Homebrew formula" in result.stderr
    assert "Done — v9.9.9 shipped" not in result.stdout


def test_remote_formula_mismatch_aborts_before_release_success_banner():
    result = _run_release_with_formula_outcome(
        push_status=0,
        published_formula='url "https://example.invalid/not-v9.9.9.tar.gz"\nsha256 "wrong"\n',
    )

    assert result.returncode != 0
    assert "published Homebrew formula does not match v9.9.9" in result.stderr
    assert "Done — v9.9.9 shipped" not in result.stdout


def test_failing_suite_aborts_before_version_changelog_or_tag_changes():
    result = _run_release_with_formula_outcome(
        push_status=0, published_formula="", test_status=1)

    assert result.returncode != 0
    assert "Verify source test suite" in result.stdout
    assert "1/9" not in result.stdout
    assert "4/9" not in result.stdout
    assert "Done — v9.9.9 shipped" not in result.stdout


def test_release_recovers_at_a_nearby_github_quota_reset():
    result = _run_release_with_formula_outcome(
        push_status=0,
        published_formula='url "https://example.invalid/v9.9.9.tar.gz"\nsha256 "wrong"\n',
        github_replies="limited ok ok",
    )

    assert len(result.preflight_sleeps) == 1
    assert 230 <= int(result.preflight_sleeps[0]) <= 243
    assert "REST quota exhausted" in result.stdout
    assert "v9.9.9" in result.pending_dmgs


def test_release_waits_out_a_full_hour_quota_window():
    result = _run_release_with_formula_outcome(
        push_status=0,
        published_formula='url "https://example.invalid/v9.9.9.tar.gz"\nsha256 "wrong"\n',
        github_replies="hour_limit ok ok",
    )

    assert len(result.preflight_sleeps) == 1
    assert 3500 <= int(result.preflight_sleeps[0]) <= 3601
    assert "v9.9.9" in result.pending_dmgs


def test_release_rechecks_github_access_after_tests_before_mutating():
    for unavailable in ("denied", "long_limit"):
        result = _run_release_with_formula_outcome(
            push_status=0, published_formula="", github_replies=f"ok {unavailable}",
        )

        assert result.returncode != 0
        assert "Verify source test suite" in result.stdout
        assert "1/9" not in result.stdout
        assert not result.pending_dmgs
        assert not result.preflight_sleeps
