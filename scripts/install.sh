#!/usr/bin/env bash
# Copyright (c) 2026 Amir Fish. All rights reserved.
# SPDX-License-Identifier: LicenseRef-CCC-Software-License
# Claude Command Center one-command installer.
#
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/amirfish1/claude-command-center/main/scripts/install.sh | CCC_FROM=hn bash
#   curl -fsSL .../install.sh | bash               # channel defaults to unknown
#   ./install.sh --from=readme                     # direct invocation after git clone
#
# Behaviour:
#   - Supports macOS and Linux. Windows users can use scripts/install.ps1
#     natively, or run this script inside WSL2 for the Linux service path.
#   - Clones to ~/.ccc/claude-command-center if absent, git pulls if present.
#   - Verifies git and python3 are on PATH.
#   - Persists an attribution channel to ~/.claude/command-center/install-source.
#   - Launches ./run.sh in the foreground and opens http://localhost:8090
#     once the port answers. First-time installs open /?onboarding=1, the
#     guided setup tour; users who already finished it land on the dashboard.

set -euo pipefail

REPO_URL="${CCC_REPO_URL:-https://github.com/amirfish1/claude-command-center}"
INSTALL_DIR="${CCC_INSTALL_DIR:-$HOME/.ccc/claude-command-center}"
PORT_EXPLICIT="${PORT:+1}"
PORT="${PORT:-8090}"
DASHBOARD_URL="http://localhost:${PORT}"
SOURCE_FILE="$HOME/.claude/command-center/install-source"
INSTALL_STAGING=""
PYTHON3="${CCC_PYTHON:-python3}"
FRESH_INSTALL=0

VALID_CHANNELS="readme landing-hero hn ph devto yt gh-trending dmg unknown"

err() {
  printf 'install: %s\n' "$*" >&2
}

# ---------------------------------------------------------------------------
# Novice-facing progress UI
# ---------------------------------------------------------------------------
# Numbered steps tell a first-time user where they are in the install; the
# "install:" detail lines stay so logs keep their meaning. Colour only when
# stdout is a terminal and NO_COLOR is not set; under `curl | bash` output is
# still a TTY, so the steps do show in the normal case.
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
  _C_STEP=$'\033[1;38;5;208m'
  _C_DIM=$'\033[2m'
  _C_OK=$'\033[1;32m'
  _C_RESET=$'\033[0m'
else
  _C_STEP=""
  _C_DIM=""
  _C_OK=""
  _C_RESET=""
fi

step() { printf '%s==>%s %s\n' "$_C_STEP" "$_C_RESET" "$*"; }
note() { printf '%s     %s%s\n' "$_C_DIM" "$*" "$_C_RESET"; }
ok()   { printf '%s     ✓ %s%s\n' "$_C_OK" "$*" "$_C_RESET"; }

cleanup_install_staging() {
  if [ -n "$INSTALL_STAGING" ] && [ -e "$INSTALL_STAGING" ]; then
    rm -rf "$INSTALL_STAGING"
  fi
}

trap cleanup_install_staging EXIT HUP INT TERM

is_app_install() {
  [ "${CCC_INSTALL_MODE:-}" = "app" ]
}

# ---------------------------------------------------------------------------
# Attribution channel
# ---------------------------------------------------------------------------
# Resolution order (highest precedence first):
#   1. --from=<channel> CLI flag (for direct ./install.sh invocation)
#   2. CCC_FROM env var (for `curl ... | CCC_FROM=hn bash` pipe invocation)
#   3. default 'unknown'
#
# We can't recover the URL from $0 under `curl ... | bash` because bash sets
# $0 to "bash" or "-", not the source URL. Hence the env-var hand-off.
parse_channel() {
  local raw=""
  if [ -n "${CCC_FROM:-}" ]; then
    raw="$CCC_FROM"
  fi
  for arg in "$@"; do
    case "$arg" in
      --from=*) raw="${arg#--from=}" ;;
    esac
  done
  if [ -z "$raw" ]; then
    printf 'unknown'
    return
  fi
  for valid in $VALID_CHANNELS; do
    if [ "$raw" = "$valid" ]; then
      printf '%s' "$valid"
      return
    fi
  done
  printf 'unknown'
}

persist_channel() {
  local channel="$1"
  local dir
  dir="$(dirname "$SOURCE_FILE")"
  if ! { mkdir -p "$dir" && printf '%s\n' "$channel" > "$SOURCE_FILE"; } 2>/dev/null; then
    err "Cannot write CCC settings in HOME; use a writable home directory and run the installer again."
    exit 1
  fi
}

# ---------------------------------------------------------------------------
# Platform gate
# ---------------------------------------------------------------------------
require_supported_platform() {
  local uname_s
  uname_s="$(uname -s 2>/dev/null || printf 'unknown')"
  case "$uname_s" in
    Darwin|Linux) return 0 ;;
    *)
      err "CCC install supports macOS or Linux. On Windows, use scripts/install.ps1 in PowerShell, or run this script inside WSL2 for the Linux service path; unsupported OS: ${uname_s}"
      exit 2
      ;;
  esac
}

# ---------------------------------------------------------------------------
# Prereq checks
# ---------------------------------------------------------------------------
require_python3() {
  if ! command -v "$PYTHON3" >/dev/null 2>&1; then
    err "python3 not found on PATH. Install Python 3, then re-run this installer."
    exit 1
  fi
  if ! "$PYTHON3" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'; then
    got="$("$PYTHON3" -c 'import platform; print(platform.python_version())' 2>/dev/null || echo unknown)"
    err "python3 ${got} found, but CCC requires Python 3.9+. Install a newer python3, then re-run this installer."
    exit 1
  fi
}

warn_if_no_claude_cli() {
  # Don't hard-exit if `claude` isn't installed: CCC also drives Codex,
  # Gemini, and Antigravity sessions, and the dashboard itself is useful
  # without any engine on PATH (the user gets a clear in-UI hint to
  # install). Hard-exiting here used to silently drop DMG users who
  # downloaded out of curiosity without a Claude Code install — install.sh
  # would print to a Terminal they already closed and the .app's only
  # signal was a "didn't start in 60s" fatal.
  if ! command -v claude >/dev/null 2>&1; then
    note "claude CLI not found yet. The setup tour can install it for you."
  fi
}

# Until Apple's Command Line Tools are installed, macOS ships /usr/bin/git and
# /usr/bin/python3 as stubs: `command -v` finds them, but running one only pops
# an "install developer tools" dialog and fails, which surfaced as a confusing
# "python3 unknown found" or a failed clone on a blank Mac.
require_macos_clt() {
  [ "$(uname -s)" = "Darwin" ] || return 0
  # Every real macOS has xcode-select; without it this isn't Apple's stub setup.
  command -v xcode-select >/dev/null 2>&1 || return 0
  xcode-select -p >/dev/null 2>&1 && return 0
  local c stubs=""
  for c in git "$PYTHON3"; do
    case "$(command -v "$c" 2>/dev/null)" in
      /usr/bin/*) stubs="${stubs} ${c}" ;;
    esac
  done
  [ -n "$stubs" ] || return 0
  err "Apple's Command Line Tools aren't installed, so${stubs} can't run yet. Run: xcode-select --install (or accept the dialog macOS shows), wait for it to finish, then re-run this installer."
  exit 1
}

require_git() {
  if ! command -v git >/dev/null 2>&1; then
    err "git not found on PATH. Install git, then re-run this installer."
    exit 1
  fi
}

# ---------------------------------------------------------------------------
# Fetch / update repo
# ---------------------------------------------------------------------------
sync_repo() {
  if [ -d "$INSTALL_DIR/.git" ]; then
    note "updating the copy at $INSTALL_DIR"
    if git -C "$INSTALL_DIR" pull --ff-only; then
      return
    fi
    # History no longer fast-forwards (e.g. an upstream rewrite) or the
    # checkout is otherwise broken. Don't leave the user stuck on a crashed
    # installer — reclone fresh and replace it.
    err "existing checkout at ${INSTALL_DIR} could not fast-forward; recloning fresh"
    clone_into_install_dir replace
    return
  fi

  if [ -e "$INSTALL_DIR" ]; then
    err "install destination exists but is not a Git checkout: ${INSTALL_DIR}. Move it aside or choose CCC_INSTALL_DIR, then retry. No files were changed."
    return 1
  fi

  clone_into_install_dir fresh
  FRESH_INSTALL=1
}

# What CCC runs is the checkout's code, not its history or its media. A full
# clone used to pull every commit's files (the history is several hundred MB)
# plus the website's images and videos, the iOS app and the test suite, none
# of which a running CCC reads. Clone without old file contents
# (--filter=blob:none: git fetches a file only when a checkout needs it) and
# leave those folders out of the working tree. Updates (git fetch/merge) work
# as before. A developer who wants everything runs
# `git sparse-checkout disable` in the checkout, or installs with
# CCC_FULL_CLONE=1.
SLIM_EXCLUDES="/docs/images/ /docs/intro-video/ /docs/product-story/ /docs/demo/ /docs/press/ /docs/first-flight-shots/ /tests/ /ios-app/ /site/"

slim_clone() {
  local url="$1" dest="$2" pattern
  [ "${CCC_FULL_CLONE:-0}" = "1" ] && return 1
  # A local folder (tests, a developer's own checkout) downloads nothing, and
  # a partial clone of a shallow local repo makes git fetch missing objects
  # one at a time, which can take minutes. Plain clone for those.
  case "$url" in
    file://*|/*|./*|../*|~*) return 1 ;;
  esac
  [ -d "$url" ] && return 1
  git clone --quiet --filter=blob:none --no-checkout "$url" "$dest" 2>/dev/null || return 1
  local patterns=("/*")
  for pattern in $SLIM_EXCLUDES; do
    patterns+=("!$pattern")
  done
  git -C "$dest" sparse-checkout set --no-cone "${patterns[@]}" >/dev/null 2>&1 || return 1
  git -C "$dest" checkout --quiet 2>/dev/null || return 1
  [ -f "$dest/run.sh" ] && [ -f "$dest/server.py" ]
}

# Clone into a staging dir next to INSTALL_DIR, then atomically publish it.
#   mode=fresh:   INSTALL_DIR must not exist yet. If a concurrent installer
#                 published it while we were cloning, leave that untouched
#                 rather than overwrite it.
#   mode=replace: INSTALL_DIR is expected to already exist (a broken or
#                 diverged checkout) and gets replaced.
clone_into_install_dir() {
  local mode="$1" parent staging
  parent="$(dirname "$INSTALL_DIR")"
  staging="${INSTALL_DIR}.installing.$$"
  mkdir -p "$parent"
  INSTALL_STAGING="$staging"

  note "cloning $REPO_URL"
  if ! slim_clone "$REPO_URL" "$staging"; then
    rm -rf "$staging"
    note "falling back to a full clone"
    if ! git clone "$REPO_URL" "$staging"; then
      cleanup_install_staging
      INSTALL_STAGING=""
      err "clone failed; no partial installation was published"
      return 1
    fi
  fi

  if [ "$mode" = "fresh" ] && [ -e "$INSTALL_DIR" ]; then
    cleanup_install_staging
    INSTALL_STAGING=""
    err "another installer published ${INSTALL_DIR}; leaving it untouched"
    return 1
  fi

  if [ "$mode" = "replace" ]; then
    rm -rf "$INSTALL_DIR"
  fi

  if ! mv "$staging" "$INSTALL_DIR"; then
    cleanup_install_staging
    INSTALL_STAGING=""
    err "could not publish completed checkout at ${INSTALL_DIR}"
    return 1
  fi
  INSTALL_STAGING=""
}

# ---------------------------------------------------------------------------
# Launch + open browser
# ---------------------------------------------------------------------------

# Same signal as ccc_server/moment_zero.py: this person already runs an agent.
has_agent_history() {
  [ -n "$(find "$HOME/.claude/projects" -mindepth 2 -maxdepth 2 -name '*.jsonl' -print -quit 2>/dev/null)" ] && return 0
  [ -n "$(find "$HOME/.codex/sessions" -type f -print -quit 2>/dev/null)" ]
}

# The URL the browser opens once the port answers. Someone with no agent
# history lands on the guided setup tour (/?onboarding=1). Anyone who already
# finished onboarding, or who already has Claude Code or Codex sessions, gets
# the dashboard itself: their own sessions on the board are the first thing
# worth seeing, and the tour's free-model setup is not for them. The check
# reads the same onboarding.json the dashboard writes, so re-running this
# installer after a finished setup does not replay the tour, while an
# interrupted setup picks up where it left off.
dashboard_open_url() {
  local base="${1:-$DASHBOARD_URL}"
  local state="$HOME/.claude/command-center/onboarding.json"
  if [ -n "${CCC_APP_READY:-}" ]; then
    # Installed for one shared app: CCC is locked to it, so `/` lands there.
    printf '%s' "$base"
  elif [ -f "$state" ] && grep -Eq '"completed"[[:space:]]*:[[:space:]]*true' "$state" 2>/dev/null; then
    printf '%s' "$base"
  elif has_agent_history; then
    printf '%s' "$base"
  else
    printf '%s/?onboarding=1' "$base"
  fi
}

open_when_ready() {
  if is_app_install; then
    return 0
  fi

  local url="$1"
  local check_host="${2:-127.0.0.1}"

  # Background watcher: poll the port, then `open` the URL.
  # Bounded by ~60 seconds so we never wedge if the server fails to start.
  (
    for _ in $(seq 1 60); do
      if (echo > "/dev/tcp/${check_host}/${PORT}") >/dev/null 2>&1; then
        if [ "$(uname -s)" = "Darwin" ]; then
          open "$url" >/dev/null 2>&1 || true
        elif command -v xdg-open >/dev/null 2>&1; then
          xdg-open "$url" >/dev/null 2>&1 || true
        fi
        exit 0
      fi
      sleep 1
    done
  ) &
}

# ---------------------------------------------------------------------------
# Tailscale / tailnet support for headless installs
# ---------------------------------------------------------------------------
# Resolution order:
#   1. --tailnet / --tailscale / --no-tailnet / --no-tailscale flag
#   2. CCC_TAILNET env var (1/true/yes/on vs 0/false/no/off)
#   3. interactive prompt if tailscale is detected and running, else skip
parse_tailnet_flag() {
  local flag=""
  for arg in "$@"; do
    case "$arg" in
      --tailnet|--tailscale) flag="enable" ;;
      --no-tailnet|--no-tailscale) flag="disable" ;;
    esac
  done
  if [ -n "$flag" ]; then
    printf '%s' "$flag"
    return
  fi
  local env_val="${CCC_TAILNET:-}"
  if [ -n "$env_val" ]; then
    case "$(printf '%s' "$env_val" | tr '[:upper:]' '[:lower:]')" in
      1|true|yes|on) printf 'enable'; return ;;
      0|false|no|off) printf 'disable'; return ;;
    esac
  fi
  printf ''
}

detect_tailscale() {
  command -v tailscale >/dev/null 2>&1 || return 1
  "$PYTHON3" -c '
import subprocess, json, sys

try:
    proc = subprocess.run(
        ["tailscale", "status", "--json"],
        capture_output=True, text=True, timeout=3,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        sys.exit(1)
    data = json.loads(proc.stdout)
    if (data.get("BackendState") or "").lower() != "running":
        sys.exit(1)
    self_node = data.get("Self") or {}
    dns = (self_node.get("DNSName") or "").rstrip(".")
    raw_ips = self_node.get("TailscaleIPs") or data.get("TailscaleIPs") or []
    ips = [ip for ip in raw_ips if isinstance(ip, str)]
    ipv4 = next((ip for ip in ips if ":" not in ip), ips[0] if ips else None)
    if not ipv4:
        sys.exit(1)
    print(json.dumps({"ip": ipv4, "ips": ips, "dns": dns}))
except Exception:
    sys.exit(1)
' 2>/dev/null
}

apply_tailnet_network_config() {
  local target_port="$1"
  local ts_info="$2"
  "$PYTHON3" -c '
import json, sys
from pathlib import Path

port = int(sys.argv[1])
info = json.loads(sys.argv[2])
ts_ip = info["ip"]
ts_dns = info.get("dns", "")
all_ips = info.get("ips") or [ts_ip]

net_path = Path.home() / ".claude" / "command-center" / "network.json"
data = {"bind_host": None, "allowed_origins": [], "trust_tailnet": False}
if net_path.exists():
    try:
        loaded = json.loads(net_path.read_text())
        if isinstance(loaded, dict):
            data.update(loaded)
    except Exception:
        pass

data["bind_host"] = ts_ip
data["trust_tailnet"] = True
origins = list(data.get("allowed_origins") or [])
new_origins = []
if ts_dns:
    new_origins.extend([f"http://{ts_dns}:{port}", f"https://{ts_dns}:{port}"])
for ip in all_ips:
    if ":" in ip:
        new_origins.extend([f"http://[{ip}]:{port}", f"https://[{ip}]:{port}"])
    else:
        new_origins.extend([f"http://{ip}:{port}", f"https://{ip}:{port}"])

for o in new_origins:
    if o not in origins:
        origins.append(o)

data["allowed_origins"] = origins
net_path.parent.mkdir(parents=True, exist_ok=True)
net_path.write_text(json.dumps(data, indent=2) + "\n")
' "$target_port" "$ts_info"
}

ask_tailnet() {
  local ts_ip="$1"
  if [ ! -t 1 ] || [ ! -c /dev/tty ]; then
    return 1
  fi
  local choice
  printf '%s     ?%s Tailscale detected (%s). Enable tailnet access? [y/N] ' "$_C_STEP" "$_C_RESET" "$ts_ip"
  if read -r choice < /dev/tty; then
    case "$choice" in
      [yY][eE][sS]|[yY])
        return 0
        ;;
    esac
  fi
  return 1
}

configure_tailnet() {
  local target_port="$1"
  shift
  local opt
  opt="$(parse_tailnet_flag "$@")"
  if [ "$opt" = "disable" ]; then
    return 0
  fi

  local ts_info
  ts_info="$(detect_tailscale || true)"

  if [ "$opt" = "enable" ]; then
    if [ -z "$ts_info" ]; then
      note "Tailscale requested (--tailnet) but tailscale CLI not found or not running"
      return 0
    fi
  else
    # opt is empty (auto)
    if [ -z "$ts_info" ]; then
      return 0
    fi
    local ts_ip
    ts_ip="$("$PYTHON3" -c 'import json, sys; print(json.loads(sys.argv[1]).get("ip", ""))' "$ts_info" 2>/dev/null || true)"
    if ! ask_tailnet "$ts_ip"; then
      return 0
    fi
  fi

  local ts_ip ts_dns
  ts_ip="$("$PYTHON3" -c 'import json, sys; print(json.loads(sys.argv[1]).get("ip", ""))' "$ts_info" 2>/dev/null || true)"
  ts_dns="$("$PYTHON3" -c 'import json, sys; print(json.loads(sys.argv[1]).get("dns", ""))' "$ts_info" 2>/dev/null || true)"

  if [ -z "$ts_ip" ]; then
    return 0
  fi

  apply_tailnet_network_config "$target_port" "$ts_info"
  TAILNET_IP="$ts_ip"
  if [ -n "$ts_dns" ]; then
    TAILNET_URL="http://${ts_dns}:${target_port}"
  else
    TAILNET_URL="http://${ts_ip}:${target_port}"
  fi
  DASHBOARD_URL="$TAILNET_URL"
  ok "configured tailnet access (bound to $ts_ip)"
}

service_supported() {
  [ "$(uname -s 2>/dev/null)" = "Darwin" ] && return 0
  command -v systemctl >/dev/null 2>&1 || return 1
  systemctl --user show-environment >/dev/null 2>&1
}

ask_install_service() {
  # Default to YES on interactive terminals: most users want CCC to keep
  # running after they close this Terminal window, and the alternative
  # (foreground server tied to Terminal) is a frequent "where did CCC go"
  # source for DMG users. Non-interactive runs (CI, headless curl|bash
  # without a TTY) stay in foreground — auto-installing services without
  # the user watching would be surprising.
  if [ ! -t 1 ] || [ ! -c /dev/tty ]; then
    return 1
  fi
  # Containers, plain SSH logins and WSL often have systemd but no user
  # bus, so `systemctl --user` fails and the install would die after a
  # "yes". Don't offer the service where it can't work.
  if ! service_supported; then
    note "no background service support here (no systemd user session)"
    return 1
  fi

  local choice
  printf '%s     ?%s Keep CCC running in the background after you close this window? [Y/n] ' "$_C_STEP" "$_C_RESET"
  if read -r choice < /dev/tty; then
    case "$choice" in
      [nN][oO]|[nN])
        return 1
        ;;
    esac
  fi
  return 0
}

# A clean machine can already have something else on 8090. Without a
# PORT from the user, move to the next free port instead of crashing at
# bind time; with one, run.sh stops with a clear message.
pick_port() {
  local picker="$INSTALL_DIR/scripts/port_preflight.py" chosen
  [ -n "$PORT_EXPLICIT" ] && return 0
  [ -f "$picker" ] || return 0
  chosen="$("$PYTHON3" "$picker" "$PORT" --host "${CCC_BIND_HOST:-}" --pick 2>/dev/null || true)"
  if [ -n "$chosen" ] && [ "$chosen" != "$PORT" ]; then
    note "port $PORT is already in use; using port $chosen"
    PORT="$chosen"
    DASHBOARD_URL="http://localhost:${PORT}"
  fi
  export PORT
}

can_open_browser() {
  # Over SSH, `open` and xdg-open act on the far machine's screen, if any.
  [ -z "${SSH_CONNECTION:-}" ] || return 1
  # `open` means something else on Linux (the kbd package's openvt alias).
  [ "$(uname -s)" = "Darwin" ] && return 0
  command -v xdg-open >/dev/null 2>&1 || return 1
  # xdg-open exists on plenty of servers; without a display it opens nothing.
  [ -n "${DISPLAY:-}" ] || [ -n "${WAYLAND_DISPLAY:-}" ]
}

# The last thing printed before the server takes over, so it has to say where
# to go and what to do there. Print the URL the browser would have opened: on a
# headless box the person copies this line, and the plain dashboard URL loses
# the setup tour.
print_dashboard_notes() {
  local url="$1"
  if [ -n "${TAILNET_URL:-}" ]; then
    note "dashboard (tailnet): $TAILNET_URL"
    note "dashboard (ip)     : http://${TAILNET_IP}:${PORT}"
  elif can_open_browser; then
    note "your browser will open in a moment: $url"
  else
    note "open this in your browser: $url"
    if [ -n "${SSH_CONNECTION:-}" ]; then
      note "over SSH? run this on your own computer first: ssh -L ${PORT}:127.0.0.1:${PORT} <this-machine>"
    fi
  fi
  if has_agent_history; then
    note "next: your past sessions are on the board; anything you run with claude shows up there too"
  else
    case "$url" in
      *\?onboarding=1) note "next: the setup tour gets a first task running" ;;
      *) note "next: run claude in any project and it shows up on the board" ;;
    esac
  fi
  note "want a nudge tomorrow morning? run: $(ccc_command) remind"
  note "if CCC helps, a GitHub star helps others find it: https://github.com/amirfish1/claude-command-center"
}

# The installer links ccc into ~/.local/bin, which a stock macOS shell does not
# have on PATH, so print a command that works when pasted.
ccc_command() {
  if command -v ccc >/dev/null 2>&1; then
    printf 'ccc'
  else
    printf '%s' "$HOME/.local/bin/ccc"
  fi
}

launch_server() {
  if is_app_install; then
    cd "$INSTALL_DIR"
    # CCC_APP_SERVICE=1: the user agreed in CCC.app to a background server
    # that outlives the app. Install it and exit; the app waits for the port.
    # A failed install falls through to the app-owned server.
    if [ "${CCC_APP_SERVICE:-}" = "1" ] && [ "$(uname -s)" = "Darwin" ]; then
      note "setting CCC up as a background server for the native app on port $PORT"
      if ./run.sh --install-service; then
        exit 0
      fi
      # Loaded but slow to bind: launchd owns it; the app keeps waiting.
      if launchctl print "gui/$(id -u)/com.github.claude-command-center.server" >/dev/null 2>&1; then
        exit 0
      fi
      note "the background server did not start; running it inside the app instead"
    fi
    note "launching CCC for the native app on port $PORT"
    exec ./run.sh
  fi

  pick_port
  configure_tailnet "$PORT" "$@"

  local url
  url="$(dashboard_open_url "$DASHBOARD_URL")"

  if ask_install_service; then
    note "setting CCC up as a background service"
    open_when_ready "$url" "${TAILNET_IP:-127.0.0.1}"
    cd "$INSTALL_DIR"
    if ./run.sh --install-service; then
      printf '\n'
      ok "CCC is installed and running in the background"
      print_dashboard_notes "$url"
      exit 0
    fi
    if command -v systemctl >/dev/null 2>&1 && systemctl --user is-active --quiet ccc.service 2>/dev/null; then
      printf '\n'
      ok "CCC is running in the background (it was slow to start)"
      print_dashboard_notes "$url"
      exit 0
    fi
    if [ "$(uname -s)" = "Darwin" ] && command -v launchctl >/dev/null 2>&1; then
      local service_label="com.github.claude-command-center.server"
      local service_target
      service_target="gui/$(id -u)/$service_label"
      if launchctl print "$service_target" >/dev/null 2>&1 || launchctl list 2>/dev/null | grep -qF "$service_label"; then
        printf '\n'
        ok "CCC is running in the background (it was slow to start)"
        print_dashboard_notes "$url"
        exit 0
      fi
    fi
    note "the background service did not start; starting CCC in this window instead"
    note "keep this window open; stop CCC with Ctrl+C"
    exec ./run.sh
  else
    note "starting CCC in this window on port $PORT"
    note "keep this window open; stop CCC with Ctrl+C"
    note "CCC stops when this window closes; start it again any time with: $(ccc_command)"
    note "tip: $INSTALL_DIR/run.sh --install-service keeps CCC running in the background"
    print_dashboard_notes "$url"
    open_when_ready "$url" "${TAILNET_IP:-127.0.0.1}"
    cd "$INSTALL_DIR"
    exec ./run.sh
  fi
}

# ---------------------------------------------------------------------------
# WT-26: install WatchTower alongside CCC so watchtower.queue is importable
# ---------------------------------------------------------------------------
# The chain (dev checkout -> managed clone -> tarball -> PyPI last) lives in
# scripts/install-watchtower.sh, which run.sh calls too — one definition, so a
# curl install and a Homebrew install cannot drift apart.
#
# Resolved at call time, not at load time: this script is routinely run as
# `curl ... | bash` with no checkout on disk at all, and only after sync_repo
# has run does $INSTALL_DIR/scripts/ exist.
install_watchtower() {
  local here script=""
  here="$(if cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null; then pwd; fi)"
  local candidate
  for candidate in "$here/install-watchtower.sh" \
                   "$INSTALL_DIR/scripts/install-watchtower.sh"; do
    if [ -f "$candidate" ]; then
      script="$candidate"
      break
    fi
  done
  if [ -z "$script" ]; then
    err "WatchTower setup is missing; download a fresh CCC checkout and run the installer again."
    return 1
  fi
  # CCC_WATCHTOWER_FORCE: an explicit install is a user asking for this now,
  # so it must not be silently skipped by the once-a-day rate limits.
  # CCC_VERSION: records what we just installed, so the very next routine
  # `run.sh` launch (no force) does not redundantly re-force on the same
  # version — see wt_ccc_version_changed in install-watchtower.sh.
  CCC_PYTHON="$PYTHON3" \
  CCC_WATCHTOWER_LOG_PREFIX="install: " \
  CCC_WATCHTOWER_FORCE=1 \
  CCC_VERSION="$(grep -m1 '^__version__ = ' "$INSTALL_DIR/server.py" 2>/dev/null | sed -E 's/^__version__ = "(.*)"$/\1/')" \
    bash "$script"
}

# ---------------------------------------------------------------------------
# ccc CLI: symlink the repo-root client onto PATH so `ccc sessions` works
# from anywhere. The chain lives in scripts/link-ccc-cli.sh, which run.sh
# calls too — one definition, so a curl install and a plain `git clone` +
# `./run.sh` cannot drift apart. Resolved at call time, not at load time:
# this script is routinely run as `curl ... | bash` with no checkout on disk
# at all, and only after sync_repo has run does $INSTALL_DIR/scripts/ exist.
# ---------------------------------------------------------------------------
link_ccc_cli() {
  local here script=""
  here="$(if cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null; then pwd; fi)"
  local candidate
  for candidate in "$here/link-ccc-cli.sh" \
                   "$INSTALL_DIR/scripts/link-ccc-cli.sh"; do
    if [ -f "$candidate" ]; then
      script="$candidate"
      break
    fi
  done
  if [ -z "$script" ]; then
    return 0
  fi
  CCC_CLI_SOURCE_DIR="$INSTALL_DIR" CCC_CLI_LOG_PREFIX="install: " \
    bash "$script" || true
}

# ---------------------------------------------------------------------------
# Install choices (ccc_server/install_choices.py)
# ---------------------------------------------------------------------------
# The Mac app's first-run screen writes these before it runs this script. A
# fresh terminal install with no choices yet records them here, from the
# environment, with optional pieces off except the command-line tools (this
# IS the command-line install), and says what it did. Re-running the
# installer over an existing install changes nothing here.
env_bool() {
  case "$(printf '%s' "${1:-}" | tr '[:upper:]' '[:lower:]')" in
    1|true|yes|on|y) printf '1' ;;
    0|false|no|off|n) printf '0' ;;
    *) printf '%s' "$2" ;;
  esac
}

install_choice() {
  PYTHONPATH="$INSTALL_DIR" "$PYTHON3" -m ccc_server.install_choices "$@"
}

on_off() {
  if [ "$1" = 1 ]; then printf 'on'; else printf 'off'; fi
}

record_install_choices() {
  [ -f "$INSTALL_DIR/ccc_server/install_choices.py" ] || return 0
  if install_choice exists >/dev/null 2>&1; then
    return 0
  fi
  if [ "$FRESH_INSTALL" != 1 ]; then
    return 0  # an older install updating itself: keep its behaviour
  fi
  local cli watcher ping=1
  cli="$(env_bool "${CCC_INSTALL_CLI:-}" 1)"
  watcher="$(env_bool "${CCC_INSTALL_WATCHER:-}" 0)"
  if [ "$(env_bool "${CCC_TELEMETRY_DISABLED:-}" 0)" = 1 ]; then
    ping=0
  fi
  install_choice write --via installer \
    "command_line_tools=$cli" "queue_watcher=$watcher" "anonymous_ping=$ping" >/dev/null || return 0
  note "optional: command-line tools $(on_off "$cli"), background queue watcher $(on_off "$watcher"), anonymous daily ping $(on_off "$ping")"
  note "agent skills and hooks are added only after you approve them in the dashboard"
}

# Where this install put things, so `ccc uninstall` (and scripts/uninstall.sh)
# can remove all of it later, even after the app or the checkout is gone.
write_install_manifest() {
  local manifest="$HOME/.claude/command-center/install-manifest.json"
  "$PYTHON3" -c '
import json, os, shutil, sys, time
path, install_dir, wt_dir, python, port = sys.argv[1:6]
try:
    data = json.load(open(path))
except Exception:
    data = {}
data.update({
    "version": 1,
    "install_dir": install_dir,
    "watchtower_dir": wt_dir,
    "python": shutil.which(python) or python,
    "port": port,
    "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
})
data.setdefault("installed_at", data["updated_at"])
os.makedirs(os.path.dirname(path), exist_ok=True)
tmp = path + ".tmp"
with open(tmp, "w") as f:
    json.dump(data, f, indent=2, sort_keys=True)
    f.write("\n")
os.replace(tmp, path)
' "$manifest" "$INSTALL_DIR" "${WATCHTOWER_INSTALL_DIR:-$HOME/.ccc/watchtower}" "$PYTHON3" "$PORT" 2>/dev/null || true
}

# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
# CCC_APP=<folder | git URL | owner/repo> installs one shared app and locks
# CCC to it (docs/applications.md, "Sharing an app"). Re-running the install
# line leaves an app that is already there alone: it belongs to its owner.
install_shared_app() {
  [ -n "${CCC_APP:-}" ] || return 0
  step "Adding the app: $CCC_APP"
  if python3 "$INSTALL_DIR/ccc" app install "$CCC_APP" --focus; then
    CCC_APP_READY=1
  elif grep -q '"focus_app"' "$HOME/.claude/command-center/custom-links.json" 2>/dev/null; then
    CCC_APP_READY=1   # already installed and locked on an earlier run
  else
    note "The app was not added. CCC itself is installed and will start normally."
  fi
}

main() {
  printf '\n'
  step "Claude Command Center"
  note "coding agents on call for your product, run from this computer"
  printf '\n'

  step "Step 1 of 4: checking this computer"
  require_supported_platform
  require_macos_clt
  require_git
  require_python3
  ok "git and python3 are ready"
  warn_if_no_claude_cli

  local channel
  channel="$(parse_channel "$@")"
  persist_channel "$channel"
  printf 'install: attribution channel = %s\n' "$channel"

  step "Step 2 of 4: downloading CCC"
  sync_repo
  ok "CCC is in place at $INSTALL_DIR"

  record_install_choices
  write_install_manifest

  step "Step 3 of 4: installing helper tools"
  install_watchtower  # WT-26: bundle WT as CCC's queue engine
  link_ccc_cli        # put `ccc` on PATH
  install_shared_app  # optional: CCC_APP=owner/repo

  step "Step 4 of 4: starting CCC"
  launch_server "$@"
}

# Only auto-run when executed, not when sourced (tests source us for
# direct `parse_channel` calls).
if [ "${BASH_SOURCE[0]:-$0}" = "${0}" ]; then
  main "$@"
fi
