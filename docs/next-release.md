# When is the next release?

[Back to the CLI](cli.md)

```bash
ccc next-release my-app                    # folder name, path or owner/repo
ccc next-release my-app --commit 1a2b3c4   # will this commit be in it?
ccc next-release WEB-12 --json             # a ticket waiting for a release
```

The same answer over HTTP, for [apps](applications.md):
`GET /api/next-release?target=WEB-12` (optional `&commit=SHA`). It is read-only
and cached for about a minute. A ticket uses the repo, commit and target it
recorded with `wt await-release`.

## Reading the answer

| Field | Meaning |
|---|---|
| `next_at` | When the next release **starts**, or null if there is no known time |
| `confidence` | `scheduled`, `in_progress`, `conditional` or `unknown` |
| `reason` | One plain sentence |
| `routine` | The scheduled job the time comes from |
| `last_release_at` | When production last changed |
| `expected_live_at` | `next_at` plus the usual time to go live, when past releases are recorded |
| `next_scheduled_at` | The routine's next start, whatever the commit's state |
| `mechanism` | `routine`, `push` (a push deploys by itself) or null |
| `commit.state` | See below. Null when no commit was asked about |

`commit.state` is `live`, `releasing`, `deploying` (merged, production has not
switched), `deploy_failed`, `tests_passed`, `waiting_on_tests`,
`on_release_branch`, `not_on_release_branch` or `unknown`. Check it first: a
commit that is already live has a null `next_at`. `live`, `on_release_branch`
and `tests_passed` are null when CCC could not find out.

Errors return `{"ok": false, "error", "message"}` with status 400, 404 or 503.

## Where it comes from

1. **Scheduled jobs**, the ones in the Jobs tab. A job counts when it, or the
   script it runs, is named like a release (`ship`, `release`, `deploy`) and its
   folder, script or the script's text belongs to the repo. Jobs that only
   watch or report on a release are skipped.
2. **GitHub production deployments**, through `gh`. If a host such as Vercel
   deploys the repo by itself and no job was found, a push is the release.
3. **Git history**, to see whether a commit is in what is live or about to ship.

If none of these supports an answer, CCC says `unknown` and why.

## Hints

Some facts are not visible from a schedule. Add them in
`~/.claude/command-center/release-hints.json`. Every field is optional:

```json
{
  "timezone": "America/New_York",
  "repos": {
    "acme/my-app": {
      "routine": "my-app-ship",
      "source_branch": "next",
      "condition": "only when the changelog has entries",
      "state_file": "~/.my-app/release.json",
      "waiting_file": "~/.my-app/waiting.json",
      "history_dir": "~/.my-app/history",
      "version_url": "https://example.com/version.json",
      "production_environment": "Production",
      "tests": {
        "workflow": "ci.yml",
        "title": "next {sha}",
        "required_checks": ["build", "test"]
      }
    }
  }
}
```

- The key is `owner/repo`, a folder name or a path.
- `state_file` exists while a release runs: `id`, `state`, `sha`, `merge_sha`,
  `started_at` (epoch seconds). `history_dir` holds finished ones, with
  `ended_at` and `end_reason: "live"`.
- `waiting_file` exists while a due release waits for passing tests.
- `version_url` returns JSON with the full `sha` production serves.
- `tests` names the workflow a commit on `source_branch` must pass to ship.

## Limits

- A release someone starts by hand can happen sooner; CCC cannot predict it.
- Times are when the routine starts, not a promise that it succeeds.
- Only schedules on the hosts in the Jobs tab are visible. A cron inside a
  GitHub Actions workflow is not read.
- Without a `tests` hint, a commit's tests are not checked and the answer
  stays `conditional`.
