# CCC

**English** · [日本語](README.ja.md) · [简体中文](README.zh-CN.md) · **[Try the live browser demo ↗](https://ccc.amirfish.ai/demo/)**

[![Stars](https://img.shields.io/github/stars/amirfish1/ccc?style=flat&color=yellow)](https://github.com/amirfish1/ccc/stargazers)
[![Release](https://img.shields.io/github/v/release/amirfish1/ccc?color=blue)](https://github.com/amirfish1/ccc/releases)
[![CI](https://github.com/amirfish1/ccc/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/amirfish1/ccc/actions/workflows/ci.yml)
[![License: FSL-1.1-MIT](https://img.shields.io/badge/license-FSL--1.1--MIT-green)](LICENSE)
![Platforms](https://img.shields.io/badge/platform-macOS%20%7C%20Linux%20%7C%20Windows-lightgrey)
[![Discord](https://img.shields.io/badge/Discord-join%20chat-5865F2?logo=discord&logoColor=white)](https://discord.gg/aK325db94M)

**The fastest way to ship with Claude Code, Codex, Cursor, OpenCode, Gemini CLI, Antigravity, and every coding agent on your machine.**

CCC attaches to the agent sessions you already run in your terminal or IDE — no wrappers, no migration, no account — and gives them one fast local workspace you can drive from your desktop or phone:

- **Move fast after every turn:** one-tap next-step action chips, live clickable chips for running subagents and background commands, and inline cards when an agent stops to ask.
- **Preview everything side by side:** live streaming web & app previews beside the conversation, clickable `file:line` source views, inline diffs, versioned artifacts, PDFs, structured JSON cards, and split panes.
- **Put worker agents on call:** bugs from GitHub, Sentry, PostHog, email, or WhatsApp go into a queue that worker agents fix — messaging you only when a real decision is needed.

<sub>Runs locally on macOS, Linux, and Windows · Source-available ([FSL-1.1-MIT](LICENSE)) · Not affiliated with Anthropic.</sub>

```bash
curl -fsSL https://raw.githubusercontent.com/amirfish1/ccc/main/scripts/install.sh | CCC_FROM=readme bash
```

Or `brew install amirfish1/tap/ccc && ccc` · [macOS DMG](https://github.com/amirfish1/ccc/releases/latest) · [Windows PowerShell](#running-on-windows) · [Interactive demo (no install)](https://ccc.amirfish.ai/demo/)

<sub>Needs curl, Git, and Python 3.9+. Opens http://localhost:8090 and asks before installing a background service. Sends one anonymous daily ping; `CCC_TELEMETRY_DISABLED=1` turns it off ([what it sends](docs/telemetry.md)).</sub>

![CCC showing nested Claude, Codex, and Gemini sessions with a one-tap Fix both chip on the left and a live transcript on the right](docs/images/ccc-v5-41-hero.png)

<sub>Already using Claude Code or Codex? Your existing sessions appear the moment CCC opens. Close CCC and your agents keep running.</sub>

![Claude Code](https://img.shields.io/badge/Claude%20Code-D97757?logo=claude&logoColor=white) ![Codex](https://img.shields.io/badge/Codex-000000) ![Cursor](https://img.shields.io/badge/Cursor-1E1E1E?logo=cursor&logoColor=white) ![OpenCode](https://img.shields.io/badge/OpenCode-2B2B2B) ![Gemini CLI](https://img.shields.io/badge/Gemini%20CLI-4285F4?logo=google&logoColor=white) ![Antigravity](https://img.shields.io/badge/Antigravity-4285F4?logo=google&logoColor=white) ![Kimi Code](https://img.shields.io/badge/Kimi%20Code-1A1A2E) ![Grok](https://img.shields.io/badge/Grok-111111) ![Aider](https://img.shields.io/badge/Aider-14B8A6) ![Hermes](https://img.shields.io/badge/Hermes-6366F1) ![Kilo Code](https://img.shields.io/badge/Kilo%20Code-F8F675?logoColor=black) ![Devin](https://img.shields.io/badge/Devin-0EA5E9)

## Built for moving fast

- **Zero-setup session attach (13+ engines):** CCC reads each agent's own on-disk state ([how attachment works](docs/session-attach.md)). Start a session in a terminal, steer it in CCC, or jump right back to your terminal or Claude Desktop.
- **Chips that keep every turn moving:** Clickable next-step actions, a live task strip above the composer, `Working` / `Waiting on` chips for subagent lanes and background commands (click a chip to open that lane), and one-tap inline approvals and questions.
- **Rich live previews beside the chat:** Stream a live browser or local app right next to the transcript (`ccc pane open <url>` or paste any URL), click `server.ts:83` to inspect the exact line, review diffs, version Claude/session artifacts, preview PDFs and iOS simulator snapshots, or drag two sessions into a split view.
- **Desktop, phone, and multi-machine:** Answer questions and steer runs from your phone over Tailscale (**Settings > Phone access** walks through setup with a QR code), or link multiple machines over SSH.

![A session asking how cancelled-stay refunds should work, with clickable options and summaries right inside the conversation](docs/images/ccc-v5-41-question.png)

## Start free — and never stall on usage limits

<a href="docs/product-story/assets/video/V-20-limit-hit-16x9.mp4"><img src="docs/product-story/assets/video/V-20-limit-hit-16x9.gif" alt="A Claude session hits its usage limit and CCC keeps all 12 sessions going on a free model through your own router" width="100%" /></a>

When a paid plan hits its cap, CCC can keep sessions moving on **$0 free models** through a local router — and its cost-aware composer offers cheaper fresh continuations or history search before resuming a huge stale context.

New to coding agents? The first-run wizard helps set up an agent CLI and local free-model router, then runs your first real task on a **$0 model** ([setup](docs/onboarding.md) · [free providers & privacy](docs/free-models.md)). Free providers have their own limits; keyless providers log prompts for training, so CCC asks for consent first — never send them private code.

## Put your agents on call

**Your agents are on call. You are not.**

Turn on **CCC On-call** (preview, off by default) when you want worker agents draining bugs while you are away:

![How a bug moves: bugs come in from customers, GitHub issues, Sentry, PostHog, an uptime check or your test suite. Agents fix them. Real decisions reach you. Your customer hears back.](docs/images/oncall-flow.png)

1. **Bugs arrive automatically** from GitHub issues, Sentry, PostHog, a support mailbox, SMS/WhatsApp, an uptime check, or `ccc oncall report "..."`. Each becomes a deduplicated ticket in a [WatchTower](https://github.com/amirfish1/watchtower) queue that a worker agent picks up and fixes.
2. **Small reversible choices don't wake you.** With one switch, agents decide minor reversible steps and log each one with its undo. Money, customer messages, public posts, irreversible actions, and deploys always wait for you.
3. **Real decisions reach you by message** on Telegram, Email, ntfy, iMessage, SMS, WhatsApp, or your own script — with no public webhook needed. Reply in plain words in the same thread and the agent resumes.

Try it locally without an account: `ccc oncall demo` ([demo details](docs/oncall-demo.md)), or run `ccc oncall setup` to connect your own repo and channel ([full On-call guide](docs/oncall.md)).

## See CCC at work

<table>
<tr>
<td width="50%" valign="middle"><h3>One view, 13 engines</h3>See sessions you started in a terminal, an IDE, or CCC. Each agent's own files keep the list live.</td>
<td width="50%"><img src="docs/images/feature-wall/fleet-scan.gif" alt="CCC scanning coding-agent sessions into one list" width="100%" /></td>
</tr>
<tr>
<td width="50%"><img src="docs/images/feature-wall/flow-canvas.gif" alt="Organizing sessions on the CCC Flow canvas" width="100%" /></td>
<td width="50%" valign="middle"><h3>Flow canvas &amp; Project tree</h3>Group sessions under named Flow objects and keep live work above a map of your projects.</td>
</tr>
<tr>
<td width="50%" valign="middle"><h3>Split conversations</h3>Drag any session to the edge of an open conversation to drive two agents side by side, or pair a chat with a live preview.</td>
<td width="50%"><img src="docs/images/feature-wall/split-pane.gif" alt="Two agent transcripts side by side in CCC" width="100%" /></td>
</tr>
<tr>
<td width="50%"><img src="docs/images/feature-wall/search.gif" alt="Searching session history in CCC" width="100%" /></td>
<td width="50%" valign="middle"><h3>Instant search across history</h3>Full-text search across past sessions out of the box, plus optional semantic search when you don't remember the exact words.</td>
</tr>
<tr>
<td width="50%" valign="middle"><h3>Group chat across agents</h3>Post once and every participating session gets pinged — no copying answers between terminals.</td>
<td width="50%"><img src="docs/images/feature-wall/group-chat.gif" alt="Agent sessions coordinating in a CCC group chat" width="100%" /></td>
</tr>
<tr>
<td width="50%"><img src="docs/images/feature-wall/queues.gif" alt="CCC queue inbox and a ticket waiting on a decision" width="100%" /></td>
<td width="50%" valign="middle"><h3>Durable queues, one inbox</h3>Put plans and bugs into <a href="https://github.com/amirfish1/watchtower">WatchTower</a> queues. Tickets survive closed sessions and workers drain them in parallel.</td>
</tr>
<tr>
<td width="50%" valign="middle"><h3>Workers that compound learnings</h3>Workers read their queue's shared learnings before starting and write back afterwards, so the next agent starts smarter.</td>
<td width="50%"><img src="docs/images/feature-wall/queue-workers.gif" alt="WatchTower workers draining CCC queues" width="100%" /></td>
</tr>
<tr>
<td width="50%" align="center"><img src="docs/images/feature-wall/mobile.gif" alt="CCC session list and conversation on a phone" width="46%" /></td>
<td width="50%" valign="middle"><h3>Full control from your phone</h3>Check live progress, preview output, and answer prompts from anywhere on your Tailscale network. <a href="docs/phone-access.md">Phone setup</a>.</td>
</tr>
</table>

All captures use seeded demo data. [Full feature guide](docs/features.md).

## How CCC compares

### CCC and T3 Code

![CCC and T3 Code compared row by row: working with agents yourself, fixing bugs without you, and the project. Green marks a strength on either side.](docs/images/ccc-vs-t3code-2026-12-03.png)

<sub>From a read of both codebases on 3 December 2026. Both projects move fast — check each project's docs for the latest. Also see [CCC vs heavyweight IDEs](https://ccc.amirfish.ai/vs-heavyweight-ides.html).</sub>

### Features that arrived earlier

Ten selected capabilities shipped in CCC before comparable implementations merged in Orca or Paperclip, with leads from **4 days to 21 weeks**:

[![CCC feature timeline: ten milestones in release order, with arrows to later competitor implementations and a separate research panel](docs/images/ccc-feature-timeline-2026-11-12.png)](https://ccc.amirfish.ai/feature-timeline.html)

<sub>[Dates, sources & accessible text](https://ccc.amirfish.ai/feature-timeline.html) · [Full-size PNG](https://ccc.amirfish.ai/images/ccc-feature-timeline-2026-11-12.png) · [PDF](https://ccc.amirfish.ai/images/ccc-feature-timeline-2026-11-12.pdf). Selected examples from a 12 November 2026 snapshot, not a claim of market-wide priority; **×** means no equivalent established in reviewed sources.</sub>

<a id="install"></a><a id="installation"></a>

## Quickstart

Requires **Git** and **Python 3.9+** (`curl` for the one-liner; `gh` optional for GitHub PR/issue surfaces). On Debian/Ubuntu: `sudo apt-get install git python3 curl ca-certificates`.

Prefer Python package runners? [Build and run with uvx or pipx](docs/install.md#python-runners-preview) (source-build preview). WatchTower comes bundled for queues ([requirements](docs/install.md#watchtower-queue-engine)).

### Running on Windows

```powershell
irm https://raw.githubusercontent.com/amirfish1/ccc/main/scripts/install.ps1 | iex
```

From a clone, run `.\run.ps1`. Native Windows runs in the foreground; WSL2 supports the Linux systemd service route. [Windows guide](docs/install.md#running-on-windows).

### From source (macOS & Linux)

```bash
git clone https://github.com/amirfish1/ccc
cd ccc
./run.sh
```

Open [http://localhost:8090](http://localhost:8090). Use `./run.sh --install-service` for a background service (`launchd` on macOS, `systemd` user service on Linux/WSL2). [Linux & WSL2](docs/install.md#running-on-linux-and-wsl2) · [macOS services](docs/install.md#from-source-on-macos) · [Docker](docs/docker.md).

### Your agent config

CCC asks for consent before adding [question tags](docs/user-question-tags.md), hooks, or skills to your global agent config — review the diff, skip, or undo anytime in Settings ([details](docs/agent-config-consent.md)).

## Engine support

CCC spawns and tracks **13 engines** (Claude Code, Codex, Cursor, OpenCode, Gemini CLI, Antigravity, Kimi Code, Grok, Kilo Code, Devin, Aider, Hermes, and Factory Droid; plus experimental Freehand opt-in and Copilot read-only attach). Follow-up steering, model pickers, and multi-account support (including Antigravity Primary/Secondary accounts: [setup](docs/antigravity-accounts.md)) vary by engine — see the [full engine support matrix](docs/engine-support.md).

## Share your fleet

![A CCC share card with token, agent-hour and cache totals for the last 30 days and a daily activity heatmap](docs/images/share-card-example.png)

<sub>Share your 30-day totals from the throughput page (counts only — no prompts, code, or project names), or export a redacted single-session replay with **Share this run** / `ccc share <session>` ([privacy details](docs/sharing.md)).</sub>

Built something with CCC? [![Built with CCC](static/built-with-ccc.svg)](docs/sharing.md#the-badge)

## Docs

- [Full feature guide](docs/features.md) · [Comparisons and scope](docs/features.md#how-it-compares) · [Free models](docs/free-models.md) · [Phone access](docs/phone-access.md)
- [Codex workspace](docs/codex-workspace.md) · [BYOK and Vault](docs/byok-and-vault.md) · [Vault secrets](docs/byok-and-vault.md#vault-any-other-secret) · [Credential broker](docs/credential-broker.md)
- [Decision Inbox](docs/decision-inbox.md) · [Throughput & usage database](docs/usage-db.md) (`GET /api/usage/current`) · [Share a run](docs/sharing.md)
- Multi-agent orchestration: [CLI](docs/cli.md) · [spawn, send & ask APIs](docs/orchestration.md) · [12-skill pack](skills/README.md) · [skill ecosystem](docs/features.md#agents-working-together) · [pack inventory](docs/skills-ecosystem-inventory.md)
- [Cookbook: wire your own app into CCC](cookbook/README.md) · [How-to guides](docs/guides/README.md) · [Architecture](docs/architecture.md) · [Configuration](docs/configuration.md) · [Shared-clone Git guard](docs/shared-clone-guard.md)
- Releases & breaking notes: [CHANGELOG.md](CHANGELOG.md) · [GitHub releases](https://github.com/amirfish1/ccc/releases) · [6.0 `/api/outcomes` removal](docs/outcomes-api.md) (v7 also removed `/api/free-runtime/tts*` and `/api/local-speech/*` in favor of device voices). Request features in [GitHub issues](https://github.com/amirfish1/ccc/issues).

## Community & Contributing

Join the [Discord server](https://discord.gg/aK325db94M) (`#general-fleet`, `#bugs-and-ideas`, `#ship-log`), browse [GitHub Discussions](docs/community.md), or see [CONTRIBUTING.md](CONTRIBUTING.md).

If CCC helps you ship faster, **[star `amirfish1/ccc` on GitHub](https://github.com/amirfish1/ccc)** — it is the #1 way other developers discover the project.

<!-- star-history:start -->
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/star-history/star-history-dark.svg">
  <img alt="Star history" src="assets/star-history/star-history-light.svg">
</picture>
<!-- star-history:end -->

## License

[Functional Source License 1.1, MIT Future License (FSL-1.1-MIT)](LICENSE) © 2026 Amir Fish. Free to use, modify, and run at work, including on your own servers for your team. You may not sell CCC or offer it as a competing product or hosted service. Each release becomes MIT two years after it ships. Versions before 2026-07-28 remain [MIT](LICENSE-MIT); see [NOTICE](NOTICE) for third-party code.
