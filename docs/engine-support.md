# Engine support

[Back to the README](../README.md#engine-support) · [CLI and model catalog](cli.md)

CCC can start sessions with 13 engines, plus [Freehand](#experimental-freehand)
once you opt in. Gemini CLI uses a dedicated spawn
endpoint. The engine detector also recognizes Pi, whose adapter currently
reports that spawning is unavailable.

| Engine | Spawn | Resume / follow-up | Transcript reading | Model and effort controls |
|---|---|---|---|---|
| Claude Code | Headless from UI | Terminal inject and headless resume | First-class JSONL from `~/.claude/projects/` | Per-session model, 1M-context toggle; `low`, `medium`, `high`, `xhigh`, `max` |
| Codex | Headless from UI | Terminal inject and headless resume | JSONL; connected app-server streams tools, diffs, images, and approvals into the shared view | Per-session model, default `CCC_CODEX_MODEL`; `low`, `medium`, `high`, `xhigh`, no `max` |
| Cursor | `cursor-agent` | `cursor-agent --resume` | Partial agent transcripts from `~/.cursor/projects/` | Model only; default `CCC_CURSOR_MODEL` |
| Antigravity | `agy` print mode | AGY CLI or running app language-server RPC | JSONL from `~/.gemini/antigravity/brain/` | Model detected from transcript metadata; no effort ladder |
| Gemini CLI | `POST /api/sessions/spawn-gemini` | `gemini --resume` | Gemini CLI chat JSON | Model via `CCC_GEMINI_MODEL` |
| Kilo Code | `kilo run --auto` | No resume; fire-and-forget | Kilo SQLite store at `~/.local/share/kilo/kilo.db`, including external sessions | Model only; default `CCC_KILO_MODEL` |
| Kimi Code | ACP via `kimi acp`, token-level streaming | Live ACP steering and inline permission answers; TUI attach | `~/.kimi-code/sessions/`, live list and archive | Model, default `CCC_KIMI_MODEL`; effort from `config.toml` `support_efforts` |
| Grok | ACP via `grok agent stdio` | Live ACP steering; per-session always-approve | `~/.grok/sessions/` (`updates.jsonl` replay) | Model, default `CCC_GROK_MODEL` (Grok 4.7) |
| OpenCode | `opencode run --auto` | `opencode run --session <id> --auto` | External opencode.ai sessions | Model only; default `CCC_OPENCODE_MODEL` |
| Devin | Local CLI `devin -p` | Local CLI resume; cloud sessions stay read-only | Local `devincli-` sessions from SQLite `message_nodes`; cloud `devin-` sessions when `DEVIN_API_KEY` is set | Consult the live catalog for available controls |
| Aider | One-shot `aider --message` | New one-shot turns in the same CCC session | CCC-managed JSONL | Model selection; free router when set up |
| Hermes | `hermes chat --query` | `hermes chat --resume` | SQLite `state.db` across Hermes profiles | Uses the active Hermes configuration |
| Factory Droid | `droid exec` | No CCC resume | Captured spawn output | Model and model-specific reasoning effort |
| Pi | Detection only (`pi` on PATH or `CCC_PI_BIN`) | Unavailable | Unavailable | Unavailable |

For Gemini CLI, use the dedicated endpoint above. The engine value `gemini`
in the general spawn API is an alias for Antigravity.

## Read-only engines

**GitHub Copilot CLI** and **VS Code Copilot Chat** sessions
appear with their transcripts, but cannot be spawned or steered from CCC yet.
Devin cloud API sessions are also read-only; local Devin CLI sessions are
spawnable.

**eve** agent sessions are read-only unless the export opts in. eve keeps sessions in its own
server, so an eve deployment exports each session as a JSONL transcript into
`~/.claude/command-center/eve-sessions/<uuid>.jsonl` (or `CCC_EVE_SESSIONS_DIR`):
a first `eve_session_meta` record (`session_id`, `name`, `model`, optional
`cwd`), then Claude-style `user` / `assistant` records with text, `tool_use` and
`tool_result` blocks. Sessions without `cwd` list in every repo. The format is
documented in `ccc_server/eve.py`.

An export makes a session writable by adding a `send` block to its header:
`{"url": "http://127.0.0.1:<port>/<path>", "chat": "<id>", "secret_file": "<absolute path>"}`.
The composer then POSTs each message to that URL as `{"chat", "text"}` with the
file's contents in the `x-pilot-gateway-secret` header. Only loopback `http`
URLs are accepted, redirects aren't followed, and the secret is read at send
time and never logged. The deployment decides what a message means (for
example a private note to the agent) and rewrites the export afterwards. Esc,
force-restart and open-terminal stay refused for every eve session.

An export can also map its ticket tools to WatchTower verbs with
`"ticket_tools": {"<tool name>": "<verb>"}` (for example
`{"file_request": "add", "add_to_request": "note"}`). Compact view then shows
each mapped call as the purple WatchTower chip, `wt add · REQ-1`. The ref comes
from the tool result's `ticketRef`, `ref`, `id` or `requestId` field (first match), else the same field in
the tool input. Unmapped tools and sessions without the mapping are unchanged.

## Experimental: Freehand

[Microsoft Freehand](https://github.com/microsoft/FreeHand) is **off by
default**. It gives its model one shell tool with **no sandbox and no approval
prompts**, so a Freehand session can run any command your user account can.
Turn it on only on a machine where that is acceptable, under Settings →
Engines → Freehand (experimental), or with
`POST /api/engines/freehand/opt-in {"enabled": true}`.

Install a build that includes `freehand acp`, then sign in:

```bash
uv tool install --python 3.12 'git+https://github.com/microsoft/FreeHand'
freehand login
```

| | |
|---|---|
| Spawn | ACP via `freehand acp` |
| Resume / follow-up | Same session over ACP; stop cancels the turn |
| Transcript reading | CCC's own ACP transcript, for sessions CCC started |
| Model and effort | Chosen when the session starts; default from `~/.freehand/config.json` or `CCC_FREEHAND_MODEL` |

Limits: sessions started in a terminal are not listed, the model and effort of
a running session can't be changed, and Freehand can't be a default or worker
engine. Switching it off refuses new turns; past transcripts stay readable.
The model block list (`model-policy.json`) applies, including to Freehand's own
configured default. `CCC_FREEHAND_BIN` overrides the executable.

## Models and reasoning effort

Where an engine has no effort ladder, CCC hides the control. An API
`reasoning_effort` that the engine does not accept is dropped, not rejected.
Do not infer that an effort was applied just because a spawn succeeded.

`GET /api/engines/models` publishes the current model catalog and legal
`efforts_by_engine`. `ccc models` reads that catalog. Confirm a spawn's resolved
model and effort through `/api/sessions/spawned`.

## Codex conversations

Codex uses the shared transcript pane and composer. A live overlay merges
in-progress turns as they happen. Available features depend on the installed
Codex version and connected host; desktop-owned tasks connect through their
desktop owner when available. See [Codex workspace](codex-workspace.md) for
connection limits, previews, queue ownership, and verification coverage.

## Cursor IDE limits

Cursor CLI sessions can be bookmarked in the IDE sidebar with titles and
timestamps. This is metadata-only integration, not two-way chat sync: the
IDE's proprietary Protobuf Merkle tree in `store.db` is not a safe writable
chat interface. Use CCC for full CLI history, not the Cursor IDE window.

If an adapter is missing a capability you need, open an issue describing the
engine, CLI version, and workflow.
