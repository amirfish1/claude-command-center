#!/usr/bin/env bash
# cut-release.sh — one command to ship a full CCC release.
#
# Orchestrates the whole sequence that used to be ~8 manual steps across two
# repos. Each step is the same command docs/RELEASING.md documents by hand;
# this just chains them, fails loud on the first error, and verifies at the end.
#
# Usage:
#   ./scripts/cut-release.sh X.Y.Z              # full release (DMG + brew)
#   ./scripts/cut-release.sh X.Y.Z --notes-file path/to/notes.md
#   ./scripts/cut-release.sh X.Y.Z --dry-run    # print steps, change nothing
#   ./scripts/cut-release.sh X.Y.Z --skip-dmg   # source/brew only, no DMG
#   ./scripts/cut-release.sh X.Y.Z --allow-dirty  # cut anyway with a dirty tree
#   ./scripts/cut-release.sh X.Y.Z --release-site URL  # verify public release page
#
# Set CCC_RELEASE_ANNOUNCE=0 to omit the optional community announcement.
#
# A dirty working tree is refused by default: this script stages a fixed file
# list, so uncommitted work in static/ (or anywhere outside that list) would be
# left out and the release would ship a half-finished feature. See the preflight.
#
# Prereqs (see docs/RELEASING.md): Developer ID cert, notarytool profile
# 'ccc-notary', Sparkle EdDSA key in login keychain, gh logged in, and the
# Homebrew tap checked out at $BREW_TAP (default ~/Apps/homebrew-tap, or the
# older ~/Apps/homebrew-ccc checkout if that is what exists).
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

# Backfills never roll versions, create releases or change the caller's checkout.
if [ "${1:-}" = "--dmg-only" ]; then
  shift
  exec python3 "$REPO_ROOT/scripts/release_backfill.py" publish "$@"
fi

VERSION=""
NOTES_FILE=""
DRY_RUN=0
SKIP_DMG=0
SKIP_BREW=0
ALLOW_DIRTY=0
SOURCE_COMMIT=""
RELEASE_SITE="${CCC_RELEASE_SITE:-https://ccc.amirfish.ai}"
BREW_TAP="${CCC_BREW_TAP:-$HOME/Apps/homebrew-tap}"
if [ -z "${CCC_BREW_TAP:-}" ] && [ ! -d "$BREW_TAP" ] && [ -d "$HOME/Apps/homebrew-ccc" ]; then
  BREW_TAP="$HOME/Apps/homebrew-ccc"
fi
BREW_FORMULA_UPDATED=0
BREW_FORMULA_SHA=""

while [ "$#" -gt 0 ]; do
  case "$1" in
    --dry-run) DRY_RUN=1; shift ;;
    --skip-dmg) SKIP_DMG=1; shift ;;
    --skip-brew) SKIP_BREW=1; shift ;;
    --allow-dirty) ALLOW_DIRTY=1; shift ;;
    --source-commit) SOURCE_COMMIT="${2:?missing source commit}"; shift 2 ;;
    --release-site=*) RELEASE_SITE="${1#*=}"; shift ;;
    --release-site) RELEASE_SITE="${2:-}"; shift 2 ;;
    --notes-file=*) NOTES_FILE="${1#*=}"; shift ;;
    --notes-file) NOTES_FILE="${2:-}"; shift 2 ;;
    -*) echo "cut-release: unknown flag $1" >&2; exit 2 ;;
    *) [ -z "$VERSION" ] && VERSION="$1"; shift ;;
  esac
done

if ! printf '%s' "$VERSION" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$'; then
  echo "cut-release: version must be X.Y.Z, got '${VERSION:-<none>}'" >&2
  echo "usage: ./scripts/cut-release.sh X.Y.Z [--skip-dmg] [--skip-brew] [--allow-dirty] [--dry-run] [--release-site URL] [--notes-file F]" >&2
  exit 2
fi

GREEN=$'\033[32m'; YEL=$'\033[33m'; RED=$'\033[31m'; NC=$'\033[0m'
if [ -n "$SOURCE_COMMIT" ] && {
  [[ ! "$SOURCE_COMMIT" =~ ^[a-f0-9]{40}$ ]] ||
    [ "$SKIP_DMG" != 1 ] || [ "$ALLOW_DIRTY" != 0 ] || [ "$DRY_RUN" != 0 ];
}; then
  echo "A pinned source release requires a full commit SHA, --skip-dmg, and a clean, live cut." >&2
  exit 2
fi

step() { echo "${GREEN}==> $*${NC}"; }
warn() { echo "${YEL}!  $*${NC}"; }
# In-place sed that works with both BSD (macOS) and GNU sed.
sed_i() { if sed --version >/dev/null 2>&1; then sed -i "$@"; else sed -i '' "$@"; fi; }
run()  { if [ "$DRY_RUN" = 1 ]; then echo "   ${YEL}[dry-run]${NC} $*"; else eval "$@"; fi; }

# Release creation uses REST. Probe that API with the active repo credentials
# and wait once for the primary quota reset before declaring it unavailable.
# The primary window is one hour, so any honest reset is at most ~3600s away;
# the scheduled job has hours of headroom, so waiting beats losing the day.
check_github_release_access() {
  local response reset delay attempt max_wait="${CCC_RELEASE_QUOTA_MAX_WAIT:-3660}"
  for attempt in 1 2; do
    if response="$(gh api --include 'repos/{owner}/{repo}' --jq '.permissions.push')"; then
      if [ "$DRY_RUN" = 1 ] || [ "${response##*$'\n'}" = true ]; then
        return 0
      fi
      echo "${RED}GitHub release preflight requires write access to this repository.${NC}" >&2
      return 1
    fi
    reset="$(awk '
      NR == 1 { status = $2 }
      { sub(/\r$/, "") }
      !NF { exit }
      tolower($1) == "x-ratelimit-remaining:" { remaining = $2 }
      tolower($1) == "x-ratelimit-reset:" { reset = $2 }
      END { if ((status == 403 || status == 429) && remaining == "0") print reset }
    ' <<< "$response")"
    if [[ ! "$reset" =~ ^[1-9][0-9]{0,11}$ ]]; then
      echo "${RED}GitHub release preflight could not query this repository.${NC}" >&2
      return 1
    fi
    delay=$((reset - $(date +%s) + 1))
    if [ "$attempt" = 2 ] || [ "$delay" -gt "$max_wait" ]; then
      echo "${RED}GitHub REST quota exhausted (reset epoch $reset).${NC}" >&2
      return 1
    fi
    [ "$delay" -gt 0 ] || delay=1
    warn "GitHub REST quota exhausted; retrying release preflight in ${delay}s"
    sleep "$delay" || return 1
  done
}

PREV_TAG="$(git describe --tags --abbrev=0 2>/dev/null || echo '')"
step "Cutting v${VERSION}  (prev tag: ${PREV_TAG:-none})  dry-run=${DRY_RUN}"

# ── Preflight ───────────────────────────────────────────────────────────────
step "Preflight checks"
# A dirty tree is a HARD STOP, not a warning.
#
# Step 4 stages a fixed list (CHANGELOG.md pyproject.toml server.py
# changelog.d) because that is where the version bump lives. Two ways that
# silently corrupts a release when other files are modified:
#
#   1. Uncommitted server.py work rides along into the release commit and
#      gets tagged, notarized and published under someone else's name.
#   2. Worse, a feature whose backend is in server.py and whose UI is in
#      static/ ships BACKEND ONLY, because static/ is never staged. The
#      release then advertises a feature it does not contain.
#
# Both happened on v5.17.0 (2026-07-28): the server-status endpoint shipped
# without the chip that renders it, and 5.17.1 had to follow immediately.
# The old behaviour here was warn-and-continue, which is how it got missed.
DIRTY="$(git status --porcelain --untracked-files=all | grep -vE 'README.md|docs/images' || true)"
if [ -n "$DIRTY" ]; then
  if [ "$ALLOW_DIRTY" = 1 ]; then
    warn "working tree is dirty and --allow-dirty was passed; these files ride along:"
    echo "$DIRTY" | sed 's/^/     /'
    warn "anything outside CHANGELOG.md/pyproject.toml/server.py/changelog.d will NOT be staged"
  else
    echo "${RED}working tree has uncommitted or untracked changes; refusing to cut a release${NC}" >&2
    echo "$DIRTY" | sed 's/^/     /' >&2
    echo "" >&2
    echo "Commit them first. Only CHANGELOG.md, pyproject.toml, server.py and" >&2
    echo "changelog.d/ get staged by this script, so a change in static/ (or" >&2
    echo "anywhere else) would be left out and the release would ship a" >&2
    echo "half-finished feature. Re-run with --allow-dirty to override." >&2
    exit 1
  fi
fi
# Optional machine-local preflight (e.g. confirm work on other hosts is committed
# and pushed). Any non-zero exit aborts the release. Not shipped; lives in the
# user's own config dir.
RELEASE_PREFLIGHT="${CCC_RELEASE_PREFLIGHT:-$HOME/.claude/command-center/release-preflight.sh}"
if [ -x "$RELEASE_PREFLIGHT" ]; then
  step "     running $RELEASE_PREFLIGHT"
  "$RELEASE_PREFLIGHT" || { echo "${RED}release preflight failed; refusing to cut a release${NC}" >&2; exit 1; }
fi
git rev-parse "v${VERSION}" >/dev/null 2>&1 && { echo "${RED}tag v${VERSION} already exists${NC}" >&2; exit 1; } || true
# Sync with origin BEFORE bumping anything. Step 4 pushes main, and a rejected
# push there leaves the release commit + tag local-only with no resume path
# (bit v5.26.0: a bot "update star history" commit landed on origin mid-day).
# Fast-forward if we're simply behind; refuse if histories diverged.
step "     syncing with origin/main"
git fetch --quiet origin main || { echo "${RED}git fetch origin main failed${NC}" >&2; exit 1; }
if [ -n "$SOURCE_COMMIT" ]; then
  if ! git merge-base --is-ancestor "$SOURCE_COMMIT" FETCH_HEAD; then
    echo "Pinned release source is not on origin/main: $SOURCE_COMMIT" >&2
    exit 1
  fi
  PREV_TAG="$(git describe --tags --abbrev=0 --match 'v[0-9]*' "$SOURCE_COMMIT" 2>/dev/null || true)"
  case "$NOTES_FILE" in
    ""|/*) ;;
    *) NOTES_FILE="$REPO_ROOT/$NOTES_FILE" ;;
  esac
  SHARED_REPO="$REPO_ROOT"
  RELEASE_WORKDIR="$(mktemp -d "${TMPDIR:-/tmp}/ccc-release-cut.XXXXXX")"
  cleanup_release_worktree() {
    cd "$SHARED_REPO"
    if [ -f "$RELEASE_WORKDIR/source/.git" ]; then
      git worktree remove --force "$RELEASE_WORKDIR/source"
    fi
    rmdir "$RELEASE_WORKDIR"
  }
  trap cleanup_release_worktree EXIT
  REPO_ROOT="$RELEASE_WORKDIR/source"
  git worktree add --quiet --detach "$REPO_ROOT" "$SOURCE_COMMIT"
  cd "$REPO_ROOT"
else
  BEHIND=$(git rev-list --count HEAD..origin/main)
  if [ "$BEHIND" != 0 ]; then
    if [ "$DRY_RUN" = 1 ]; then
      warn "local main is ${BEHIND} commit(s) behind origin/main; the real run will git pull --ff-only first"
    elif ! git pull --ff-only --quiet origin main; then
      echo "${RED}local main is behind origin/main and cannot fast-forward; rebase first${NC}" >&2
      exit 1
    else
      echo "   fast-forwarded ${BEHIND} commit(s) from origin/main"
    fi
  fi
fi
command -v gh >/dev/null || { echo "${RED}gh not found${NC}" >&2; exit 1; }
check_github_release_access || exit 1
if [ "$SKIP_DMG" = 0 ] && [ "$DRY_RUN" = 0 ]; then
  command -v xcrun >/dev/null || {
    echo "${RED}xcrun not found; Xcode command-line tools are required for a DMG release${NC}" >&2
    exit 1
  }
  security find-identity -v -p codesigning 2>/dev/null \
    | grep -q "Developer ID Application" || {
      echo "${RED}no Developer ID Application signing identity is available${NC}" >&2
      exit 1
    }
  [ -x "scripts/macapp/vendor/bin/sign_update" ] || {
    echo "${RED}Sparkle sign_update is missing; restore the vendored Sparkle framework${NC}" >&2
    exit 1
  }
  xcrun notarytool history --keychain-profile ccc-notary \
    --output-format json >/dev/null || {
      echo "${RED}notarization profile 'ccc-notary' is unavailable; restore it before cutting the release${NC}" >&2
      exit 1
    }
fi

# Run against the source version before bumping or consuming snippets. The
# pre-push performance gate alone does not cover the full release surface.
step "Verify source test suite before changing release state"
if [ "$ALLOW_DIRTY" = 1 ]; then
  run "python3 -m pytest -q --tb=short tests/"
else
  run "./scripts/test-release-source.sh"
fi
# The test suite can outlast the API quota window. Recheck before changing git
# state so a known API outage cannot strand a release tag.
if [ "$DRY_RUN" = 0 ]; then
  check_github_release_access || exit 1
fi

# ── 1. Changelog rollup ─────────────────────────────────────────────────────
step "1/9  Roll up changelog.d → CHANGELOG.md [${VERSION}]"
# Warn about snippets release.py will silently skip (bad category prefix).
BAD=$(ls changelog.d/ 2>/dev/null | grep -vE '^(added|changed|deprecated|removed|fixed|security|README)' || true)
[ -z "$BAD" ] || warn "these snippets have non-standard prefixes and will be SKIPPED:"$'\n'"$BAD"
run "python3 scripts/release.py ${VERSION}"

# ── 2. Changelog compare-links ──────────────────────────────────────────────
step "2/9  Update CHANGELOG compare-links"
if [ "$DRY_RUN" = 0 ]; then
  python3 - "$VERSION" "$PREV_TAG" <<'PY'
import re, sys
ver, prev = sys.argv[1], sys.argv[2].lstrip('v') or '0.0.0'
p = "CHANGELOG.md"; t = open(p).read()
base = "https://github.com/amirfish1/claude-command-center"
t = re.sub(r'^\[Unreleased\]:.*$',
           f'[Unreleased]: {base}/compare/v{ver}...HEAD\n[{ver}]: {base}/releases/tag/v{ver}',
           t, count=1, flags=re.M)
open(p, "w").write(t)
print(f"   linked [Unreleased]->v{ver} and [{ver}] tag")
PY
fi

# ── 3. Version bump (lockstep) ──────────────────────────────────────────────
step "3/9  Bump version in pyproject.toml + server.py"
run "sed_i 's/^version = \".*\"/version = \"${VERSION}\"/' pyproject.toml"
run "sed_i 's/^__version__ = \".*\"/__version__ = \"${VERSION}\"/' server.py"
[ ! -f scripts/update-release-page.py ] || run "python3 scripts/update-release-page.py ${VERSION}"
# plugin/ is generated from skills/*.md + the pyproject version.
PLUGIN_MANIFEST=""
[ -f scripts/build-plugin.py ] && PLUGIN_MANIFEST=plugin
[ -n "$PLUGIN_MANIFEST" ] && run "python3 scripts/build-plugin.py"
if [ "$DRY_RUN" = 0 ]; then
  grep -q "version = \"${VERSION}\"" pyproject.toml && grep -q "__version__ = \"${VERSION}\"" server.py \
    && { [ -z "$PLUGIN_MANIFEST" ] || grep -q "\"version\": \"${VERSION}\"" plugin/.claude-plugin/plugin.json; } \
    || { echo "${RED}version bump verification failed${NC}" >&2; exit 1; }
fi

# Release labels and stable download links are refreshed above. Release
# highlights and the captured hero screenshot remain editorial updates.

# ── 4. Commit + tag + push ──────────────────────────────────────────────────
step "4/9  Commit, tag, push main + tag"
run "git add CHANGELOG.md pyproject.toml server.py $PLUGIN_MANIFEST changelog.d docs/index.html"
run "git commit --only CHANGELOG.md pyproject.toml server.py $PLUGIN_MANIFEST changelog.d docs/index.html -m 'chore(release): v${VERSION}'"
if [ -n "$SOURCE_COMMIT" ]; then
  RELEASE_COMMIT="$(git rev-parse HEAD)"
  # Creating only the tag object leaves the shared tag namespace untouched.
  RELEASE_TAG="refs/tags/v${VERSION}"
  TAG_OBJECT="$(printf 'object %s\ntype commit\ntag v%s\ntagger %s\n\nv%s\n' \
    "$RELEASE_COMMIT" "$VERSION" "$(git var GIT_COMMITTER_IDENT)" "$VERSION" | git mktag)"
  LAST_MAIN=""
  PUSHED=0
  for attempt in 1 2 3; do
    git fetch --quiet origin main
    UPSTREAM="$(git rev-parse FETCH_HEAD)"
    [ "$UPSTREAM" != "$LAST_MAIN" ] || break
    if ! git merge-base --is-ancestor "$SOURCE_COMMIT" "$UPSTREAM" ||
      [ -n "$(git tag --list 'v[0-9]*' --merged "$UPSTREAM" --no-merged "$SOURCE_COMMIT")" ]; then
      echo "Origin main left the tested release lineage or already advanced to another release." >&2
      exit 1
    fi
    git checkout --quiet --detach "$UPSTREAM"
    # Main receives the release metadata. The tag contains the tested source
    # plus that metadata, excluding later untested code and changelog entries.
    git merge --ff --no-edit "$RELEASE_COMMIT"
    if git push --atomic origin HEAD:refs/heads/main "$TAG_OBJECT:$RELEASE_TAG"; then
      PUSHED=1
      break
    fi
    LAST_MAIN="$UPSTREAM"
  done
  if [ "$PUSHED" = 0 ]; then
    echo "Failed to publish pinned release v${VERSION} and main atomically." >&2
    exit 1
  fi
  git checkout --quiet --detach "$RELEASE_COMMIT"
else
  run "git tag -a v${VERSION} -m 'v${VERSION}'"
  run "git push origin main"
  run "git push origin v${VERSION}"
fi

# ── 5. GitHub release ───────────────────────────────────────────────────────
step "5/9  Create GitHub release"
if [ -n "$NOTES_FILE" ] && [ -f "$NOTES_FILE" ]; then
  run "gh release create v${VERSION} --verify-tag --title 'v${VERSION}' --notes-file '${NOTES_FILE}'"
else
  warn "no --notes-file given; using the [${VERSION}] CHANGELOG section as notes"
  if [ "$DRY_RUN" = 0 ]; then
    awk "/^## \[${VERSION}\]/{f=1;next} /^## \[/{f=0} f" CHANGELOG.md |
      gh release create "v${VERSION}" --verify-tag --title "v${VERSION}" --notes-file -
  fi
fi

# Record the obligation before Homebrew or sibling release steps can fail.
if [ "$SKIP_DMG" = 1 ] && [ "$DRY_RUN" = 0 ]; then
  python3 "$REPO_ROOT/scripts/release_backfill.py" enqueue "v${VERSION}"
fi

# ── 6. DMG: build, sign, notarize, appcast ──────────────────────────────────
if [ "$SKIP_DMG" = 0 ]; then
  step "6/9  Build + notarize + EdDSA-sign DMG, update appcast"
  run "./scripts/release-dmg.sh ${VERSION}"
  step "7/9  Upload DMG + publish appcast"
  run "gh release upload v${VERSION} ccc-v${VERSION}.dmg"
  # Stable-named copy so the website's permanent link
  # (releases/latest/download/ccc.dmg) always resolves — Sparkle/appcast keep
  # the versioned name. This is what lets the landing page never need a bump.
  run "cp ccc-v${VERSION}.dmg ccc.dmg && gh release upload v${VERSION} ccc.dmg --clobber && rm -f ccc.dmg"
  [ ! -f scripts/update-release-page.py ] || run "python3 scripts/update-release-page.py ${VERSION}"
  run "git commit --only docs/appcast.xml docs/index.html -m 'chore(release): publish v${VERSION} appcast'"
  run "git push origin main"
  if [ "$DRY_RUN" = 0 ]; then
    step "     Verify release site: ${RELEASE_SITE}"
    curl --fail --silent --show-error --max-time 20 "$RELEASE_SITE" > /dev/null
  fi
else
  warn "6-7/9  --skip-dmg: no DMG, no appcast (DMG users will NOT get this update)"
fi

# ── 8. Homebrew formula ─────────────────────────────────────────────────────
if [ "$SKIP_BREW" = 0 ]; then
  step "8/9  Update Homebrew formula at ${BREW_TAP}"
  if [ ! -f "${BREW_TAP}/Formula/ccc.rb" ]; then
    warn "no formula at ${BREW_TAP}/Formula/ccc.rb — skipping brew (set CCC_BREW_TAP)"
  else
    TARBALL="https://github.com/amirfish1/claude-command-center/archive/refs/tags/v${VERSION}.tar.gz"
    if [ "$DRY_RUN" = 0 ]; then
      step "     syncing Homebrew tap"
      git -C "${BREW_TAP}" pull --rebase origin main
      step "     computing sha256 of release tarball (waiting for GitHub to publish it)"
      SHA=""
      for i in 1 2 3 4 5 6; do
        SHA="$(curl -fsSL "$TARBALL" | shasum -a 256 | cut -d' ' -f1 || true)"
        [ -n "$SHA" ] && [ ${#SHA} -eq 64 ] && break
        warn "tarball not ready yet (attempt $i); retrying in 5s"; sleep 5
      done
      [ ${#SHA} -eq 64 ] || { echo "${RED}could not fetch tarball sha256${NC}" >&2; exit 1; }
      sed_i -E "s#archive/refs/tags/v[0-9.]+\.tar\.gz#archive/refs/tags/v${VERSION}.tar.gz#" "${BREW_TAP}/Formula/ccc.rb"
      sed_i -E "s/^([[:space:]]*sha256 \")[a-f0-9]{64}(\")/\1${SHA}\2/" "${BREW_TAP}/Formula/ccc.rb"
      grep -q "$SHA" "${BREW_TAP}/Formula/ccc.rb" || { echo "${RED}brew sha256 update failed${NC}" >&2; exit 1; }
      if ! ( cd "$BREW_TAP" && git add Formula/ccc.rb && git commit -q -m "ccc ${VERSION}" && git push origin HEAD ); then
        echo "${RED}failed to publish Homebrew formula; release is incomplete${NC}" >&2
        exit 1
      fi
      BREW_FORMULA_UPDATED=1
      BREW_FORMULA_SHA="$SHA"
      echo "   brew formula → ${VERSION} (sha ${SHA:0:12}…) pushed"
    else
      echo "   ${YEL}[dry-run]${NC} would bump ${BREW_TAP}/Formula/ccc.rb to v${VERSION} + push"
    fi
  fi
else
  warn "8/9  --skip-brew: formula not updated"
fi

# ── 9. Verify ───────────────────────────────────────────────────────────────
step "9/9  Verify"
if [ "$DRY_RUN" = 0 ]; then
  echo "   release:  $(gh release view v${VERSION} --json url --jq .url 2>/dev/null || echo '?')"
  echo "   assets:   $(gh release view v${VERSION} --json assets --jq '[.assets[].name]|join(\", \")' 2>/dev/null || echo '?')"
  echo "   appcast:  $(grep -o 'sparkle:version>[0-9.]*' docs/appcast.xml | head -1)"
  echo "   /api/version: $(curl -fsS http://127.0.0.1:8090/api/version 2>/dev/null || echo '(server not running)')"
  echo "   CI:       run 'gh run list --limit 2' to confirm green"
  if [ "$BREW_FORMULA_UPDATED" = 1 ]; then
    git -C "${BREW_TAP}" fetch origin main
    PUBLISHED_FORMULA="$(git -C "${BREW_TAP}" show FETCH_HEAD:Formula/ccc.rb)"
    printf '%s\n' "$PUBLISHED_FORMULA" | grep -Fq "v${VERSION}.tar.gz" \
      && printf '%s\n' "$PUBLISHED_FORMULA" | grep -Fq "$BREW_FORMULA_SHA" \
      || { echo "${RED}published Homebrew formula does not match v${VERSION}${NC}" >&2; exit 1; }
    echo "   brew formula: v${VERSION} published"
  fi
  if [ "${CCC_RELEASE_ANNOUNCE:-1}" != 0 ]; then
    if [ -f "${HOME}/.claude/command-center/discord.json" ]; then
      REL_URL="$(gh release view v${VERSION} --json url --jq .url 2>/dev/null || echo "https://github.com/amirfish1/claude-command-center/releases/tag/v${VERSION}")"
      # Report the real outcome: a failed post must not read as "announced".
      if DISCORD_OUT="$(python3 ./scripts/discord_community.py ship "🚀 **CCC v${VERSION} shipped!** Release notes & download: ${REL_URL}" 2>&1)"; then
        echo "   discord:  announced v${VERSION} in #ship-log"
      else
        echo "${RED}   discord:  announce FAILED: ${DISCORD_OUT}${NC}" >&2
      fi
    else
      echo "   discord:  NOT announced (no ~/.claude/command-center/discord.json on this machine); post it from one that has it"
    fi
    # WhatsApp is a manual step (docs/RELEASING.md 0.9); keep it from being forgotten.
    echo "   whatsapp: not automated; post the release blurb + hero screenshot per docs/RELEASING.md 0.9"
  fi
fi
step "Done — v${VERSION} shipped. 🚀"
