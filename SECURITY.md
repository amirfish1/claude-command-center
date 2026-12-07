# Security

## Threat model

Claude Command Center is a **single-user, single-host** dashboard. It is designed to run on the same machine as your editor and Claude Code sessions. The trust boundary is **loopback only** — there is no authentication, no per-user accounts, no permissions system.

The server:

- Binds to `127.0.0.1` by default (override only with `CCC_BIND_HOST` and at your own risk).
- Shells out to `gh`, `claude`, `git`, `osascript`, `tmux`, `pkood`, `vercel`, `lsof`, and `ps` on your behalf.
- Spawns headless Claude sessions with `--dangerously-skip-permissions`. Anyone who can reach the API can ask the headless Claude to read any file your user can read, write to disk, run commands, and reach the network.
- Reads Claude Code conversation transcripts under `~/.claude/projects/`.
- Can run Microsoft Freehand, **only after you switch it on** (off by default). Freehand has no sandbox and no approval prompts. The switch (`POST /api/engines/freehand/opt-in`) sits behind the same origin check as other writes, so anyone you let reach the API can turn it on.
- Writes into your agent config (`~/.claude/settings.json` hooks, `~/.codex/hooks.json`, `~/.claude/skills`, `~/.codex/skills`, WatchTower skill symlinks) **only after you approve each change** in the Agent config access dialog or with `ccc consent`. See "Agent config consent" below.
- Writes per-user state under `~/.claude/command-center/` (renamed from `~/.claude/log-viewer/` — the server auto-migrates on first launch). These files are created with your default umask (typically world-readable on macOS). On a shared machine, run `chmod 700 ~/.claude/command-center/`.
- **Experimental ACP adapter**: The optional `ccc_acp.py` standalone script exposes a JSON-RPC bridge over stdio. If manually run, it accepts arbitrary working directories from the connecting client (e.g., your IDE) and spawns Claude with `--dangerously-skip-permissions` in those paths.

If you expose the port to the network, the LAN, or the internet, you are giving every reachable peer the ability to run arbitrary commands as your user. **Don't.**

## What we do to enforce the boundary

- **Localhost-only bind** — `server.py` binds `127.0.0.1` by default. Setting `CCC_BIND_HOST=0.0.0.0` prints a startup warning.
- **Same-origin POST check** — every `POST` is rejected unless the `Origin` header is missing (curl, programmatic) or matches `localhost` / `127.0.0.1` / `[::1]` on **any port**. The any-port match supports multiple sibling CCC servers running on their own loopback ports, where the browser UI on one can fetch across them. A malicious external site cannot set a loopback `Origin` (browsers set it from the page's actual URL), so the loopback wildcard stays inside the existing trust boundary — anything that can reach loopback can already run commands as you. The allowlist can be extended for non-loopback origins via four layers: the `CCC_ALLOWED_ORIGIN` env var (read at startup), the persisted `~/.claude/command-center/network.json` (`allowed_origins`, re-read whenever the file changes, no restart), the origin recorded by **Phone access** in `phone-access.json` (live, see below), and Tailscale auto-detect when `CCC_TRUST_TAILNET=1` or `trust_tailnet: true` is set in the JSON (on a miss for a Tailscale-looking origin the node's own MagicDNS name is re-detected, at most once per 30 s, so a renamed machine is recognised without a restart). Each entry is a peer that can run commands as you — only list origins you fully trust. The **Network access…** modal in the UI writes the JSON; `POST /api/network-config` requires a localhost Origin **and** a request that did not arrive through a reverse proxy (none of `X-Forwarded-For`, `X-Forwarded-Host`, `Forwarded`, `Tailscale-User-Login`, `Cf-Connecting-Ip`, `X-Real-Ip`, and not a `*.ts.net` Host), even though other endpoints accept the broader allowlist, so a peer on a trusted network cannot expand its own trust further. (A tailnet peer reaching CCC through `tailscale serve` arrives from loopback and may omit `Origin`; the proxy-header check is what stops it.)
- **Phone access (opt-in, Tailscale)** — **Settings > Phone access…** runs `tailscale serve --bg --https=<port> http://127.0.0.1:<port>` so the dashboard is reachable at `https://<node>.<tailnet>.ts.net[:port]` from **your tailnet only** (Serve, never Funnel; CCC still binds loopback). CCC records the entry it created in `~/.claude/command-center/phone-access.json` (mode 0600) and, on turn-off, removes only that entry and only if it still points at CCC; serve entries it did not create are never modified. The recorded `https://` origin is trusted immediately. **This means anyone on your tailnet who can reach the node can run commands as you: there is no login.** Restrict the node with [Tailscale ACLs](https://tailscale.com/kb/1018/acls) (remember shared-in nodes and invited users), and consider the optional PIN. The admin endpoints (`/api/phone-access/{enable,disable,pin,test,status,nodes}`) and `/api/network-config` refuse any caller that arrived through a proxy or from off the machine, so a phone you let in cannot change how CCC is exposed. See [`docs/phone-access.md`](docs/phone-access.md).
- **Conversation-reader port** — a helper process serves read-only conversation opens (`GET /api/conversations/<id>`) on `127.0.0.1:<dashboard port + 10000>` (`CCC_CONV_READER_PORT` sets it, `0` turns it off) so a busy dashboard cannot delay them. It binds loopback only and runs the dashboard's own request handler, so the proxy-secret and PIN checks below apply unchanged; every other path is refused. Because the browser reads it cross-origin, it returns CORS headers (with credentials) only to an `Origin` that passes the same allow-list as POSTs; any other site's page cannot read its responses. To use it through `tailscale serve`, the port needs its own tailnet-only HTTPS entry; without one the UI keeps using the dashboard port.
- **Optional PIN gate for off-machine requests** — when a PIN is set, every request that arrives from off this machine (a non-loopback peer address, or loopback carrying reverse-proxy headers such as `X-Forwarded-For` from `tailscale serve` or a tunnel, or a `*.ts.net` Host) must present a session cookie, otherwise it gets `401` (the PIN page for HTML, `{"error":"pin_required"}` for the API). Loopback requests from this machine are never gated. Only the unlock page/endpoint and the Test button's echo probe (which returns just the nonce it was sent) are exempt. The PIN (4 to 64 characters) is stored as salted PBKDF2-SHA256 (200k iterations); unlock attempts are rate limited to 5 failures per minute across all callers; a successful unlock mints a random 256-bit token returned once as an `HttpOnly; SameSite=Strict` cookie (`Secure` over HTTPS) valid 30 days and stored only as its SHA-256; setting a new PIN revokes every session. The gate is a speed bump on a trusted network, not an internet-grade login: it has no accounts, and a forwarding-header check is only as good as the proxy in front of CCC, so do not rely on it alone to expose CCC publicly.
- **Agent config consent** — CCC never edits files outside `~/.claude/command-center/` on its own. Every such write is an item in `ccc_server/config_consent.py` with its exact diff; nothing is applied until you approve it, and the decision is stored with a hash of the proposed content in `config-consent.json`, so an update that changes a hook command or skill text is shown again instead of applied. Writes keep the file's formatting and other entries, write the real file behind a symlink, and back up the previous bytes to `config-backups/`. Declining or revoking removes only CCC's own entries. `POST /api/config-consent/{decide,revoke,notice-ack}` use the same origin allowlist, configured proxy secret, and optional phone PIN as other dashboard actions. Trusted remote dashboards (including Tailscale IPs and Phone access) can approve or remove these entries; a remote client must unlock with the PIN when one is configured. Only grant dashboard access to peers you trust to change agent config and run commands as you. Network and phone-access administration remain local-only. Installs that predate the gate are kept (recorded as approved) and listed once with a Remove option. Not gated, because they are runtime state rather than config: CCC's peer registration row in `~/.claude/sessions/<pid>.json` (the same registry every Claude session writes; `CCC_MESSAGING_BACKEND=legacy` turns it off), and state the Codex/Claude CLIs create in their own homes when CCC launches them. See [`docs/agent-config-consent.md`](docs/agent-config-consent.md).
- **No wildcard CORS** — the SSE stream and JSON endpoints serve same-origin only.
- **Remote-rendered rail browser** — `/api/browser/*` drives an on-demand headless Chromium helper (`scripts/rail-browser/browser_helper.js`, loopback-only HTTP, ephemeral profile) so the right-hand preview pane can render sites that refuse framing. This is server-side browsing: anything that can POST to CCC can make the machine fetch a URL and receive its rendered pixels, which already follows from the command-execution trust model above but is stated explicitly. Navigation is limited to `http`/`https`, and hostnames resolving to link-local or cloud-metadata addresses (`169.254.0.0/16`, `fe80::/10`, `0.0.0.0/8`) are refused before the request reaches the helper. The helper self-exits after 10 idle minutes or when the preview closes.
- **Federation stays inside the loopback trust model** — pairing two CCC nodes (see `docs/federation.md`) opens no new listener: peer traffic reaches the remote CCC on *its own* loopback, over an already-authenticated SSH channel (or direct loopback for a second instance on the same machine). Pairing exchanges a per-peer secret stored in `~/.claude/command-center/peers.json`; every peer-facing `/api/federation/v1/*` endpoint except the read-only identity card (`hello`) and the pairing handshake itself validates it and returns 403 `unpaired_peer` otherwise. Session-bundle imports are hash-verified, staged, and confined by construction: the destination path must be an existing checkout of the same repository identity on the receiving node, transcript targets are derived by slug-encoding (which strips path separators), and traversal in bundle file names or session ids is rejected. Note that a paired peer can run commands as you — pair only machines you fully control.
- **`/api/open` context and launch rules** — a request must resolve valid repository context from an explicit repository, working directory, or session. Existing absolute paths and other paths resolved without the bounded walk can point outside that context. Treat this endpoint as a trusted local desktop action. By default it reveals the result in Finder on macOS or opens the containing directory on Linux. With `launch` set, it opens the resolved target. The last-resort walk for unresolved multi-part relative transcript links rejects parent-directory components, searches only under session-derived working roots, and limits depth and scan size. It accepts Files-panel-safe document and media types. Only Markdown matches from that walk can honor an explicit launch request.
- **Paired Downloads reveals** — a user can select a paired machine for a missing Downloads link. The request uses the authenticated federation route and respects peer scopes. The receiving Mac checks that both the supplied and resolved paths are inside its own Downloads folder, then reveals the item in Finder. This route sends no file contents and accepts no launch option.
- **No server repo switching** — `/api/repo/switch` is deprecated and returns 410. Repo-scoped APIs validate explicit `repo_path` values against known, recent, custom, or discoverable repos.
- **Subprocess discipline** — every `subprocess.run` / `Popen` call uses list-form arguments. No `shell=True`, no `eval`, no `exec`, no `os.system`.
- **Path-traversal protection** — every static-file handler resolves the target and verifies it lives under the served root before reading.

## Removed outcomes surface (6.0)

`/api/outcomes` and all its subroutes are removed and return 404, including
settings, list/detail, create, update, link and review-event operations. CCC no
longer reads or changes the outcome enablement setting, forwards outcome intake
or edits, or associates spawned sessions with outcomes. `ccc spawn --outcome-id`
is rejected by the CLI parser, and `POST /api/sessions/spawn` rejects the removed
`outcome_id` field with 400 before forwarding or launching work. Ordinary spawn,
parent-session lineage, generic decision, session census and queue APIs keep
their existing behavior and access checks. Existing stored outcome data is not
migrated, enabled or deleted by this change.

## What we don't do

- **No auth** beyond the optional phone-access PIN above. If you need multi-user access, fork and add it.
- **No sandbox around spawned Claude sessions.** They run with full filesystem and Bash access. Be aware of what you ask them to do.
- **No encryption at rest.** State files (`~/.claude/command-center/*.json`) are plaintext.
- **No rate limiting.** A misbehaving local script can spam the API.

## Credential requests

The [credential broker](docs/credential-broker.md) lets local programs ask for a
value through a masked dashboard prompt. Broker values and retrieval tokens are
excluded from request logs, transcripts, activity feeds and browser storage.
Responses bypass generic event hooks and use `Cache-Control: no-store`. Request
metadata (name, kind, reason and reported session ID) is public to dashboard
users and must not contain credentials. Submission inherits the Origin and PIN
gates; remotely submitted values additionally require an HTTPS Origin. Creation,
retrieval, cancellation and deletion require a direct loopback program without
Origin/proxy headers. A random per-request token is required to retrieve or
cancel; retrieval is atomic and one-shot. This remains a single-OS-user tool,
not a sandbox between agents. A consumer can still leak a value it receives.

Ephemeral values expire in memory after at most 15 minutes. Explicitly remembered
values use owner-only plaintext files (`0600`) under the owner-only `secrets/`
directory (`0700`), separate from Vault/BYOK. Existing symlinks, foreign owners
and permissive modes are rejected. This portable fallback provides no encryption
at rest; other programs running as the same OS user and administrators can read
it. One-time codes cannot be remembered. `ccc secret forget NAME` deletes all
saved kinds for that alias and revokes outstanding deliveries. No askpass hooks,
remote listener, keychain integration or cloud/federation forwarding is installed.

## Logs may contain secrets

Spawn logs under `<repo>/.claude/logs/spawn-*.log` capture the full prompt and Claude output. If Claude reads a file containing a token or credential, it ends up in that log. The `.gitignore` excludes `.claude/logs/`, but the files are local and readable by other users on the same machine. `chmod 700` the logs directory if that's a concern.

## Session-row reports

The row report button saves a local evidence bundle with the visible row,
reply choices, browser metadata, a row image when available, and an independently
read transcript tail. Bundles live in the command-center state directory under
`decision-reports/` with owner-only permissions; screenshots use the existing
local annotation store. These files can contain private conversation content.
The `DECISIONS-FIX` queue uses the local file backend and points workers at those
files. Reporting never sends a reply to the reported conversation.

## Reporting a vulnerability

For non-sensitive issues, open a GitHub issue. For anything that could enable arbitrary code execution, credential theft, or escape the localhost boundary, **do not file a public issue**. Email the maintainer (see `LICENSE` for the contact handle) with:

- A description of the issue.
- Steps to reproduce.
- The commit hash you tested against.

We'll respond within a week. If the report is valid we'll cut a fix release before disclosing.

## Optional outbound call: new-session repo guess

When you start a new session, CCC guesses the right folder from your first prompt. Path and folder-name matching is local and never touches the network. Only if you add a TypeSafe Jev key (the new-session **Add Jev token** button, Settings > Engines provider profiles, or the `JEV_API_KEY` environment variable) does CCC also send the prompt (up to 3000 characters, with likely secrets such as tokens, API keys and passwords replaced by `[REDACTED]`) plus opaque repo labels, short repo descriptions (from each repo's README / CLAUDE.md / AGENTS.md) and up to a dozen of your past session titles per repo (scrubbed the same way) to `https://api.typesafe.ai/v1/systemone`. Vault entries named `jev-api-key`, `jev-api-key.password`, or `jev-api-key.token`, or marked with env var `JEV_API_KEY`, enable matching too. Environment keys take precedence over provider profiles, then Vault entries. No key means no call. The configured indicator checks key availability, not provider validity. The key is used only for this call and is not passed to spawned agent sessions unless you explicitly choose that BYOK profile at spawn; failures and timeouts (3 seconds) silently fall back to the local result.

## Session row reply suggestions

The model answering a session can include a `NEXT_ACTION` label and scoped
reply in its `<session-state>` footer. CCC validates those fields and renders
them directly for idle sessions with a pending request. Rendering makes no
additional model call and sends no session text to another provider. Answers
without valid action metadata keep their normal summary text. Hovering the
chip shows the exact reply; clicking sends it through the normal session input
API with the same `source:"composer"` provenance as a typed human reply,
so Claude receives the click as user input rather than an agent peer message.
Rendering the chip alone never sends that reply. Automated API and peer sends
keep their existing provenance. The older `/api/conversations/<id>/quick-action` suggestion endpoint
returns a no-action response for compatibility and never invokes a model.

## Optional outbound call: share card upload

The Throughput page has a Share button that renders a card image (totals only, never prompts, code, paths, session names or project names). Posting to X, LinkedIn, Bluesky or Threads, or clicking Copy link, uploads that one PNG and its one-line headline (for example "2.28B tokens processed this week") from your browser to the card worker at `https://ccc-card.claude-command-center.workers.dev` (source: [`infra/card-worker/`](infra/card-worker/)). Nothing is uploaded until you click one of those buttons, Copy image and Download PNG stay fully local, and CCC's own server makes no call. The worker stores the PNG and headline under a random unguessable id, serves them at a public page so social networks can show your card, and deletes them after one year. It accepts only real PNGs of exactly 1200x630 or 1080x1080, up to 1.5 MB, at most 10 uploads per IP per hour (the rate limiter keeps a salted hash of the IP for under an hour; no IP, user agent or account identifier is stored with a card). Browser uploads are accepted only from `localhost`, `127.0.0.1` and `[::1]` origins. Anyone with the link can view the card, so share it only if you are happy to share the numbers on it. If the upload fails, CCC falls back to text plus the repo link and copies the image so you can paste it. To use a different host, set `localStorage["ccc.share.cardBase"]` to an `https://` origin.

## Optional outbound relay: CCC Cloud

CCC can pair with a CCC Cloud relay service so you can see sessions and answer questions from a phone without exposing this machine. It is off until you pair, and CCC ships no service URL: you type the relay URL (or set `CCC_CLOUD_SERVICE_URL`). Unpaired installs make no relay calls and create no relay state. Privacy detail: [`docs/cloud-relay/SECURITY-AND-PRIVACY.md`](docs/cloud-relay/SECURITY-AND-PRIVACY.md). The wire protocol specification is maintained separately from this public repository.

- **Outbound only.** The client (`ccc_server/cloud_relay.py`) opens no listener. It pushes a state snapshot every 20 s and long-polls for commands over `https://` (plain `http://` only to a loopback relay). The device secret is sent only to the origin you chose; a pairing answer that names another origin is ignored. It does not change the bind address, the origin allowlist, `network.json`, or Tailscale.
- **Localhost-only control.** `/api/cloud-relay/{status,config,pair,pair/confirm,pair/abandon,unpair}` require a loopback `Origin` for this server's port (or none) **and** a request that did not arrive from off the machine or through a reverse proxy (same check as `/api/network-config`). A tailnet peer cannot pair this machine, enable the relay, or read its full settings. Credentials are saved only after you confirm the masked account email.
- **Read-only account indicator.** `/api/cloud-relay/indicator` is available within the dashboard's existing access boundary, including trusted remote views, and rejects foreign browser origins. It returns only the masked account email, opaque device ID, paired/enabled/disabled flags and connection state. It exposes no credentials, relay URLs or error details and grants no permission to change pairing. Existing proxy-secret and phone-PIN checks still apply.
- **On-call home screen (preview).** `/api/oncall/home` and `/api/oncall/answer` are available within the dashboard's existing access boundary, including trusted remote views, and reject foreign browser origins. They list the questions waiting for the owner and apply an answer to one, the same authority as answering a session. Permission prompts cannot be approved there. All other `/api/oncall/*` routes (setup, channels, sources, customers, secrets) remain local-only. Existing proxy-secret and phone-PIN checks still apply.
- **Closed command list.** The relay can only ask for `session.send_input`, `question.answer`, `session.wake`, `session.detail` and `session.history`. Everything else is rejected locally as `unknown_capability`. Commands run against CCC's own loopback API, so they get the same validation as local callers. Each command expires within 10 minutes, runs at most once (reserved before dispatch, deduplicated by `request_id` for 24 h), and is logged to `~/.claude/command-center/cloud/audit.jsonl` without payloads.
- **Minimized data.** Titles, repo labels, question text, summaries and transcript turns pass through a redactor (paths, emails, credentialed URLs, long tokens) and fixed length caps before they leave the machine. Turn off **Share session titles** to send opaque labels instead. The redactor is best-effort, not a guarantee.
- **Kill switch and revocation.** `CCC_CLOUD_DISABLED=1` stops the loop unconditionally. Unpair asks the relay to revoke the device, then wipes local credentials. A revoked device, a deleted account, or repeated credential rejection stops the loop and wipes the local credential. The secret is stored mode `0600` in `~/.claude/command-center/cloud/credentials`, separate from `config.json`, and is never logged or returned by the API.

## Free router (free models)

The optional free router — [freellmapi](https://github.com/tashfeenahmed/freellmapi), MIT — is a managed local subprocess that proxies "Free ($0)" sessions to free-tier LLM providers:

- **Loopback only.** It binds `HOST=127.0.0.1`, `PORT=3017` (chosen over freellmapi's default 3001 so it never collides with a freellmapi you run yourself). It opens no listener on any other interface; it is supervised by a per-user LaunchAgent on macOS and a managed child process elsewhere.
- **Credentials.** The router's admin password and unified API key are stored in `~/.ccc/free-router.json` written mode `0600`. Provider keys are submitted to the router over loopback and live in its own encrypted store under `~/.ccc/freellmapi/`; CCC never logs them, never echoes them in an API response, and never includes them in diagnostics.
- **Per-child env only.** Free routing is `ANTHROPIC_BASE_URL` / `ANTHROPIC_AUTH_TOKEN` / `ANTHROPIC_MODEL` injected into the spawned child's environment. CCC never writes these to `~/.claude/settings.json`, and a Claude subscription OAuth token is never routed through it — the router carries strictly non-Anthropic traffic, and only inside sessions you explicitly spawned as free.
- **Prompts leave the machine.** A $0 session's prompts, file contents, and outputs are sent to whichever external provider serves the model — the same exposure class as any API call, except free tiers are paid for in data-use terms rather than money. Each provider card carries a data-use note; the keyless provider (Kilo) **logs prompts and outputs for training** and stays disabled until you click that specific disclosure.
- **Install provenance.** The source is cloned from the upstream repo pinned to a fixed commit (`CCC_FREELLMAPI_SRC` substitutes a local checkout for development), and the Node runtime it needs is downloaded from nodejs.org and verified against the published `SHASUMS256.txt`.
- **Existing-router detection is read-only.** Probing well-known loopback ports for a freellmapi/Ollama you already run never mutates those installs.

## Private queue diagnostics

Q2 can prepare a sanitized WatchTower queue/worker snapshot for explicit private
support. Diagnostic mode sends only the editable text visible in the existing
Report a bug window; it does not append browser, session, identity, screenshot,
file, prompt, ticket-text, path, or raw-log data. The dedicated intake service is
separate from telemetry, has no list/read endpoint, and stores only a seven-day
request-ID deduplication result—not report bodies. See
[`docs/private-diagnostics.md`](docs/private-diagnostics.md) for the complete
allowlist and delivery contract.

## For contributors

If you're adding a new endpoint:

1. **Use list-form subprocess args.** Never `shell=True`.
2. **Validate any path that comes from the request body or query string.** Use the pattern from `/image-cache/` and `/static/morning/`: `target.resolve()` + `Path.relative_to(base)` check before opening the file.
3. **Don't introduce wildcard CORS or weaken the same-origin check.** If you need cross-origin access, propose it in an issue first.
4. **Don't spawn subprocesses on attacker-controlled paths.** Use caution when allowing operations on unbounded file paths.
5. **Treat anything in a log file as potentially containing secrets.** Don't log raw request bodies or shell-out output if it's user-supplied.

## UX lab authentication bootstrap

UX lab uses fresh disposable browser profiles. Authenticated plans opt into
operator-reviewed, SHA-256-pinned login scripts, verified again at execution.
Bootstrap completes before the model tester starts. Tester tools, page captures
and request traces are disabled during login; helper failures close the browser
and report a generic error. Exact POST exceptions apply only during bootstrap
and retain host, risky-endpoint and financial-digit restrictions. Login endpoints
are denied after bootstrap. Login helpers are trusted executable code, not a
sandbox; review their source and use disposable accounts. See
[UX lab authentication](docs/uxlab.md#authenticated-plans) for the helper contract,
artifact redaction limits and the temporary local MCP socket.

Read-aloud uses the browser voice for English and the device voice as fallback.
Version 7 removes the server speech-generation (`/api/free-runtime/tts*`) and
offline voice installation (`/api/local-speech/*`) endpoints. Dictation and
live conversation APIs are unchanged.

The legacy `POST /api/restart/managed` route is a refusal-only compatibility
endpoint. It cannot launch an execution artifact, stop a daemon, or grant
restart authority. The normal worker restart gate still refuses loaded or
active Codex threads.
