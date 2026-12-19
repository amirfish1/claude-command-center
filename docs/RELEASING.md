# Releasing

Short, copy-pasteable checklist for cutting a new version. Not a policy doc — the policy lives in `CLAUDE.md`.

## TL;DR — one command

```bash
./scripts/cut-release.sh X.Y.Z                      # full release: changelog, tag, GH release, DMG, appcast, brew
./scripts/cut-release.sh X.Y.Z --dry-run            # print every step, change nothing (do this first)
./scripts/cut-release.sh X.Y.Z --notes-file notes.md  # hand-written release notes (else uses the CHANGELOG section)
./scripts/cut-release.sh X.Y.Z --skip-dmg           # source/brew only (no notarized DMG / Sparkle update)
./scripts/cut-release.sh --dmg-only vX.Y.Z --dry-run # preview a backfill of an existing release
./scripts/cut-release.sh --dmg-only vX.Y.Z          # on the signing Mac: assets and appcast only
```

Source-only cuts record a durable obligation in the release log directory's
`dmg-pending` JSON file before attempting Homebrew publication. The daily job
retries these obligations before its normal waiver checks. Set
`CCC_RELEASE_SIGNING_HOST` to an SSH alias using the existing forced-command
`scripts/release-trigger.sh` key on the signing Mac. The Mac's release LaunchAgent
must use the updated checkout. No signing keys or credentials are copied.
`CCC_RELEASE_LOG_DIR` optionally overrides the log/state directory.

The forced command accepts `backfill vX.Y.Z` (or an additional 32-character
hexadecimal request token) and forwards it through the LaunchAgent so the login keychain remains
available. Only a matching completion receipt clears a pending tag; unrelated
release verdicts cannot complete it. After 48 hours a deduplicated CCC ticket
records the outstanding tag. `release-daily.sh --dry-run` lists pending work
without SSH, publishing, or modifying pending state.

Backfills keep a detached tag worktree under `dmg-builds/` in the log directory.
Do not remove this directory during signing or recovery. Existing versioned
assets are immutable: retries download and sign those bytes instead of rebuilding
them. Both assets are downloaded and verified before a separate checkout publishes
the matching appcast item and synchronizes the homepage download links in the same
commit. An old backfill is inserted behind newer versions, preserving the latest
update and download target. Failed uploads or pushes keep the build available
for retries. Once both assets and the signed appcast are verified, the publisher
removes the completed worktree if it contains only generated files. A completed
retry makes no new release or version bump.

If a build fails during or after notarization, check
`dmg-notary-failures/<tag>.json` under the release log directory. The signing
Mac keeps the latest failure for each tag, including the submission ID and
status when available. The report omits raw notarytool output.

The scheduled source-only release selects a commit before counting changelog
entries. It tests that commit and tags its version bump in a detached worktree.
If main advances during testing, the job merges the release metadata into
the new tip and pushes main and the tag atomically. The tag excludes later
commits, and their changelog entries stay queued for the next release. A merge
conflict or a competing release aborts before either ref is published.
After CCC ships, the job cuts a WatchTower patch release pinned the same way:
it fetches WatchTower's `origin/main` and passes that SHA as
`--source-commit`, so commits made in the shared WatchTower clone during the
CCC run neither enter that tag nor block its push.

Manual cuts and scheduled cuts that build a DMG test in a temporary checkout
and stop before changing versions or tags if the caller's branch advances
or becomes dirty. The explicit `--allow-dirty` escape hatch tests the working
tree in place.

## 0. Ship WatchTower first

`watchtower.queue` is a hard dependency and users receive WatchTower by pulling
`main` of `github.com/amirfish1/watchtower` into CCC's managed clone — so a CCC
release that needs new WatchTower code only reaches users if WT's `main` is
pushed first.

```bash
cd ~/Apps/WatchTower
git log origin/main..HEAD --oneline     # anything unreleased?
./scripts/cut-release.sh patch --dry-run
./scripts/cut-release.sh patch          # bumps, runs pytest, tags, pushes, GH release
```

Cut a WT tag whenever `main` has pending commits — the tag is bookkeeping, the
`main` push is the actual delivery channel.

## 0.5 Unreleased prose → snippets before the rollup

`release.py` inserts the new `## [X.Y.Z]` block **below** `## [Unreleased]` —
it never moves hand-written prose under that header. Anything typed directly
into `[Unreleased]` stays unreleased forever (the `watchtower.queue` entry sat
there from v5.26.0 through v5.32.0). Before cutting, move each `[Unreleased]`
entry into a `changelog.d/<category>-<slug>-<date>.md` snippet so it rolls into
the release, and leave the `[Unreleased]` header empty.

## 0.7 Marketing surfaces (before or right after the cut)

- **README.md** — add the `## Recent` entry, refresh stale feature copy, fix
  any claims the release invalidates (v5.33.0: the "reduced built-in queue"
  fallback no longer exists).
- **docs/index.html** (ccc.amirfish.ai) — bump the nav badge, hero badge,
  release meta line, compare-table header, and the `#whats-new` strip; swap the
  hero frame image; keep engine counts honest ("nine engines", not eight).
  The GET CCC button links `releases/latest` so it never pins an old tag.
- **Screenshots** — never capture the live dashboard (real session titles =
  PII). Use the seeded fixtures via `scripts/story-capture`:
  `python3 -m http.server 8877` at the repo root, then
  `node scripts/story-capture/shot.js --flow scripts/story-capture/flows/<flow>.js --out docs/images/ccc-vX-Y-Z-<name>.png --scale 2`.
  The flows run today's `static/` against `docs/demo/api/*.json` fakes. Stale
  flows happen — e.g. `queue-workers.js` still targets the Queues-tab strip
  that moved into Workers in v5.33.
- **Release notes** — pass `--notes-file` with a short highlight reel above
  the full changelog section; the GH release page is what social posts link to.

## 0.9 Announce

Post directly, don't just hand text to the maintainer:

- **Discord #ship-log** — `cut-release.sh` posts it when
  `~/.claude/command-center/discord.json` exists on the machine cutting the
  release, and now prints `FAILED` or `NOT announced` instead of a false
  "announced". To post by hand from a machine that has the config:
  `python3 scripts/discord_community.py ship "🚀 **CCC vX.Y.Z shipped!** Release notes & download: <release URL>"`
  (prints `Posted to #ship-log (HTTP 204)`). There is no read-back command, so
  glance at the channel before re-posting to avoid a duplicate.
- **"CCC Updates" WhatsApp group** — the maintainer's FishClaw WhatsApp
  bridge lives on the Hermes VM at loopback `:3000` (`ssh <bridge-host>`).
  **Always post with a screenshot of the new functionality** — reuse the
  release hero (`docs/images/ccc-vX-Y-Z-hero.png` from `scripts/story-capture`)
  or capture a feature-specific shot if one screen tells the story better.
  ```bash
  # image posts go through /send-media; filePath resolves on the VM, so scp first
  scp docs/images/ccc-vX-Y-Z-hero.png <bridge-host>:/tmp/ccc-vX-Y-Z-hero.png
  ssh <bridge-host> 'curl -s -X POST http://127.0.0.1:3000/send-media \
    -H "Content-Type: application/json" \
    -d "{\"chatId\":\"<group-jid>@g.us\",\"filePath\":\"/tmp/ccc-vX-Y-Z-hero.png\",\"mediaType\":\"image\",\"caption\":\"<blurb>\"}"'
  ```
  Plain text uses the same shape against `/send` (`{chatId, message}`).
  Check the bridge is up with `curl -s 127.0.0.1:3000/health` (expect
  `"status":"connected"`), not by reading an old `bridge.log`, which can end
  in a stale "Logged out". A bridge that exposes `GET /groups` lists
  `{jid, subject, size}` for every group it is in. If a bridge is really
  logged out it needs a one-time QR scan or pairing code by the account owner.
  To resolve the group JID, ask a bridge that exposes `GET /groups` (see above).
  When the release is
  cut *on* the bridge host this all runs locally — no ssh hop.
- **Blurb style** — short, casual, top 3 features + link. WhatsApp uses
  single-asterisk `*bold*` (not markdown `**`). The GH release URL
  (`releases/tag/vX.Y.Z`) is the link to share.
- **Reddit** — name the actual new features, never "there's a new version".
  Threads that worked: r/ClaudeAI, r/codex, r/LocalLLaMA for the
  multi-engine angle.

`cut-release.sh` orchestrates the whole sequence below, fails loud on the first error, auto-computes the Homebrew sha256, and verifies at the end. **Always `--dry-run` first.** Prereqs are the same as the manual steps (Developer ID cert, `ccc-notary` notarytool profile, Sparkle EdDSA key in login keychain, `gh` logged in, Homebrew tap at `~/Apps/homebrew-tap` (or the older `~/Apps/homebrew-ccc` checkout) or `$CCC_BREW_TAP`).

The manual steps below are the fallback / reference for what the wrapper does.

---

## Pick a version

SemVer. Look at what's under `## [Unreleased]` in `CHANGELOG.md`:

- Any `### Removed` or breaking API change → **major** bump (`0.1.0` → `1.0.0`)
- Any `### Added` for a user-visible feature → **minor** (`0.1.0` → `0.2.0`)
- Only `### Fixed` / `### Security` → **patch** (`0.1.0` → `0.1.1`)

Pre-1.0 is a grey area — breaking changes at 0.x can bump minor instead of major. Use judgment.

## Worker restart on upgrade (automatic since v5.14.0)

The persistent execution worker owns live agent turns, so upgrades never
restart it just because the dashboard restarted — but that also meant fixes
in worker-owned code never took effect. Since v5.14.0, `run.sh` compares the
worker's loaded `server.py` version (`server_version` in the worker health
response) against the repo on every launch and kickstarts the worker when
they differ. Every install path (curl, brew, DMG/Sparkle) funnels through
`run.sh`, so no release-time action is needed — just note in the release
notes that queued work may show as "needs reconciliation" once after the
upgrade (one click on Reconcile in Settings → Maintenance).

## 1. Update the CHANGELOG

Rename the `[Unreleased]` header and add a fresh empty one above it. At the bottom of the file, add the new compare link and update the `[Unreleased]` link.

```diff
 ## [Unreleased]

+## [X.Y.Z] - YYYY-MM-DD
+
+### Fixed
+- ...
+
+### Added
+- ...

 ## [prev] - ...
```

```diff
-[Unreleased]: https://github.com/amirfish1/ccc/compare/vPREV...HEAD
+[Unreleased]: https://github.com/amirfish1/ccc/compare/vX.Y.Z...HEAD
+[X.Y.Z]: https://github.com/amirfish1/ccc/releases/tag/vX.Y.Z
 [prev]: https://github.com/amirfish1/ccc/releases/tag/vPREV
```

## 2. Bump the version in two places

Keep these in lockstep — the smoke test doesn't catch divergence yet.

```bash
# pyproject.toml
sed -i '' 's/^version = ".*"/version = "X.Y.Z"/' pyproject.toml
# server.py
sed -i '' 's/^__version__ = ".*"/__version__ = "X.Y.Z"/' server.py

# Verify
grep -n '__version__\|^version = ' server.py pyproject.toml
```

## 3. Commit

```bash
git add CHANGELOG.md pyproject.toml server.py
git commit -m "chore(release): vX.Y.Z"
```

## 4. Tag + push

```bash
git tag -a vX.Y.Z -m "vX.Y.Z — one-line summary"
git push origin main
git push origin vX.Y.Z
```

## 5. Create the GitHub release

Paste the CHANGELOG section as the release notes.

```bash
gh release create vX.Y.Z --title "vX.Y.Z" --notes "$(cat <<'EOF'
## Fixed
- ...

## Added
- ...

**Full changelog:** https://github.com/amirfish1/ccc/compare/vPREV...vX.Y.Z
EOF
)"
```

## 6. Build + ship the macOS DMG (Sparkle auto-update)

```bash
# Builds, codesigns with Developer ID, notarizes, then EdDSA-signs the
# DMG and updates docs/appcast.xml in one shot:
./scripts/release-dmg.sh X.Y.Z

# Upload to the GitHub release:
gh release upload vX.Y.Z ccc-vX.Y.Z.dmg

# Publish the appcast so users on older versions see the update:
git commit --only docs/appcast.xml -m "chore(release): publish vX.Y.Z appcast"
git push origin main
```

For local iteration without notarization (~10s build):

```bash
./scripts/build-dmg.sh --fast X.Y.Z
```

The Sparkle EdDSA private key lives in the maintainer's macOS login
keychain (account = `+oU5VeStRaidpogMHUktYpr/JxKuSn9wY1xEgN106lY=`, label
"Private key for signing Sparkle updates"). Lose that keychain entry and
you lose the ability to ship auto-updates to users on the current public
key — they'll have to download a fresh DMG with a new `SUPublicEDKey`.

## 7. Verify

- CI is green: `gh run list --limit 3`
- Release page looks right: `gh release view vX.Y.Z --web`
- `/api/version` reports the new number: `curl -s localhost:$PORT/api/version`
- Appcast is live: `curl -s https://amirfish1.github.io/claude-command-center/appcast.xml | grep sparkle:version`

### Clean macOS install checks

- [ ] **Phonon read-aloud.** Install CCC from the DMG in a clean macOS user
  account with no CCC settings or cached voice model. Open the CCC desktop app
  and confirm **Settings → Browser voice** is on by default. Let the voice
  model finish downloading, then use **Read aloud** on an English assistant
  reply. Confirm the playback voice shows **Browser: Phonon** and listen for
  audible speech through the end of the passage. Audio from a fallback voice
  does not pass this check. Relaunch CCC and confirm Phonon still plays.

## 8. If something goes wrong

- **Wrong tag pushed:** delete locally and remotely, then redo.
  ```bash
  git tag -d vX.Y.Z
  git push origin :refs/tags/vX.Y.Z
  gh release delete vX.Y.Z --yes   # if the release was already created
  ```
- **Forgot a CHANGELOG entry:** amend the release commit before pushing the tag. Once the tag is pushed, don't amend — ship a follow-up patch.

### Read-only scheduled publication check

On a Linux user-service host, `python3 scripts/release_daily_watch.py --since
2026-01-01T00:00:00Z --required-commit <full-fix-SHA>` emits a permanent-watch
JSON receipt. It only reads systemd properties, the daily release log, and
GitHub release/tag ancestry. It never starts the publisher or clears failures.
A pre-fix run, waiver, running service, missing evidence, or unmatched timer
stays pending. A completed post-fix unit failure reports fail. Pass requires
a successful natural timer run and a matching non-draft published release
containing the fix. Use `--log-dir`, `--unit`, and `--repo` for other installs.
The host must log release timestamps in UTC. No server restart is required.
