# The ccc CLI

[Back to the README](../README.md) · [Orchestration API](orchestration.md)

Once CCC is running, `ccc` lets you check sessions, start work, and send replies
without opening the dashboard.

```bash
ccc sessions              # live census: state, age, engine, repo, name
ccc list-sessions --since 5h   # only sessions active in the window
ccc sessions --json       # machine-readable census

ccc models                # every engine's models, effort ladders, cost,
                          # release dates where the id carries one
ccc quota                 # weekly quota left per engine + when it resets
ccc next-release my-app   # when the next release starts, and why CCC thinks so
ccc doctor                # per-engine CLI/auth/BYOK health, dry-run only
ccc vault exec --env VAR=<name> -- <cmd>   # run with a Vault secret, redacted from output
ccc spawn "fix the flaky login test" --engine claude --model opus-5
ccc spawn "drain the queue" --report-to <your-session-id>   # reports back

ccc send queue-drain "also update the changelog"   # fire-and-forget
ccc send <session-id> "stop, wrong branch" --steer # interrupt the turn
ccc ask queue-drain "what's your status?"          # block for the reply

ccc share <session>       # redacted replay page and image, saved locally
ccc share --stats         # this week's stats card; see docs/sharing.md

ccc spawn --continue-from <old session> "keep going"       # new session, not a cold resume
ccc send <old session> "keep going" --new-if-large-and-stale # spawns a continuation only when warranted
```

Conditional sends use indexed routing metadata and a bounded transcript tail
to check current context and activity. If usage is unavailable, the command
reports unknown context and exits without submitting a message or spawning a
session. JSON preflight responses expose this as `context_known: false`;
clients must check that field before acting on the proposed path.

## Find the running server

`ccc` reads `~/.claude/command-center/port.txt`, which holds a full base URL,
not a bare port. Override it with `--server` or `$CCC_SERVER`.

The installer links the repo-root script to `~/.local/bin/ccc`. From a checkout
you can run `./ccc`. With no known subcommand, it launches through `run.sh`,
the same behavior as the Homebrew launcher.

## Get a reminder

`ccc remind` sets one local notification for 9am tomorrow saying what your
Claude sessions did since now, such as how many ended on a question for you. It
fires once and does not repeat. `ccc remind status` shows it; `ccc remind off`
cancels it. CCC has to be running then, and the computer needs desktop
notifications (`notify-send` on Linux).

## Install or share an app

`ccc app install <folder | git URL | owner/repo>` copies an app into your apps
folder. Add `--focus` to make it the only thing on screen; `ccc app focus <id>`
and `ccc app unlock` switch that later. See
[Sharing an app](applications.md#sharing-an-app).

`ccc app speed` shows how long each app page took to become fully ready
against the one-second budget. See
[Load time](applications.md#load-time-one-second-to-fully-ready).

## Choose a session or model

`ccc sessions` shows live sessions, including spawned children under their
parent and sessions without a dashboard conversation row. `ccc send` and
`ccc ask` accept a session id, a unique id prefix, or a unique fragment of
its displayed name.

`ccc spawn` posts to `/api/sessions/spawn` using your current directory as the
repo context. Override it with `--cwd`. Run `ccc models` before choosing a
model id; it lists the live catalog and each engine's reasoning-effort ladder.

`ccc doctor` checks CLI presence, auth where a probe exists, BYOK profiles, and
whether a CLI binary resolves. It does not launch an agent or spend tokens.
It also compares the deployed hook scripts in `~/.claude/command-center/hooks/`
with this checkout's `hooks/` and warns when the repo is ahead (restart the
dashboard) or the deployed copy was edited in place. Dashboard start replaces
an edited copy after saving it to `~/.claude/command-center/hooks-replaced/`.

For provider keys and other secrets, see [BYOK and Vault](byok-and-vault.md).
For masked dashboard prompts and one-shot delivery, see
[`ccc secret request` and `ccc secret forget`](credential-broker.md).
For bug reports, alerts and replies from your phone, see
[`ccc oncall`](oncall.md) (preview).
For local memory and recent-work tools, see [the release history](../CHANGELOG.md).
