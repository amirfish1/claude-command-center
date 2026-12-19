# Applications

Enable **Launchpad tab** in **Settings → Advanced → Preview features** to switch between
built-in and custom apps from the left sidebar or the **Apps** shortcut on
phones. Opening an app keeps the expanded desktop sidebar available. With
the sidebar collapsed, the account menu also lists your apps.

Launchpad's **Sort by** menu starts in **Saved order**, the same order as the
Applications settings list. **Newest first** uses the app's recorded date or,
for older apps, the creation time of the local app folder. Entries
without a date appear last, in saved order. **Most opened** counts launches
from Launchpad in this browser. The sort choice stays with this browser and
leaves the Applications settings order available as **Saved order**.

Built-ins are Sessions (`/`) and Queues (`/q2.html`). Everything else is yours.

## Preview the conversation-first layout

Open `/?workspace_preview=<app-id>` in a dashboard window for an app that uses
the app kit. Open that app in Launchpad, or select its attached session in the
sidebar. Both entries use the same page and conversation. The resizable
conversation pane sits on the left. At workspace widths of 900px or less,
Launchpad opens the App tab and the session row opens Conversation. Open the
ordinary dashboard URL in a new window to use the standard layout.

## Adding an app

Choose **Add an app** in the account menu. It opens the
Applications panel over whatever you were looking at — name it, pick an icon,
say whether it is a web page, something running on a port, or an empty app to
build into. Drag rows to reorder, toggle to hide, `×` to remove.

Everything below is what that panel writes for you, for when you would rather
do it by hand or have an agent do it.

An app is a label, an icon, and a URL. There are two ways to add one, and you
can mix them.

### Drop in a folder (discovered automatically)

```
~/.claude/command-center/apps/
└── my-app/
    ├── app.json
    └── index.html
```

`app.json`:

```json
{ "label": "My App", "icon": "🛠" }
```

That is the whole contract. CCC serves `index.html` at `/view/my-app` and the
rail picks it up on the next page load. Assets in the folder are served from
`/app-static/my-app/<file>` (`.css`, `.js`, `.svg`, `.json`, fonts, and
`.png`/`.jpg`/`.gif`/`.webp`/`.avif` images), including subfolders such as
`img/hero.webp`. Plain relative links in `index.html` (`<img src="logo.png">`,
`<link href="style.css">`) are rewritten to those URLs when the page is served,
as long as the file exists in the app folder. URLs built in JavaScript are not
rewritten: use `/app-static/my-app/<file>` there.

Apps live under `~/.claude/command-center/` rather than in the repo so a
reinstall, a `git pull`, or a `git clean` never touches them.

| `app.json` field | Required | Notes |
|---|---|---|
| `label` | yes | Shown under the icon. Trimmed to 24 characters. |
| `icon` | no | An emoji or a short string. Defaults to a blue circle. |
| `url` | no | Defaults to `/view/<folder>`. Set it to point the rail somewhere else. |
| `added_at` | no | Unix timestamp in seconds for Launchpad's Newest first sort. Also supported on entries in `custom-links.json`. |

The folder name is the app id and must match `[a-z0-9_-]{1,40}`.

### Declare it in `custom-links.json`

For an app that is only a URL — a dashboard you already run, or a remote page —
skip the folder and add an entry to
`~/.claude/command-center/custom-links.json`:

```json
{
  "apps": [
    { "id": "hub", "label": "Hub", "icon": "🏠", "url": "https://example.com" }
  ]
}
```

Entries here also override a discovered app with the same `id`, which is how
you rename, re-icon, or reorder an installed app without editing its folder.

Only same-origin paths (`/…`) and `http(s)` URLs are accepted.

Apps always open **inside the CCC window**. An absolute URL is framed by
`/app/<id>`, which shows the host and an "Open in browser" link in case the
site refuses to be embedded (many sites set `X-Frame-Options`); if the frame
has not loaded after a few seconds, that link becomes the whole page.

## What an app can do

An app served from `/view/<id>` is **same-origin**, so it can call any `/api/*`
route with no extra setup. That is how the Queues page works — it is a separate
page that calls `/api/queue/*`, `/api/ux-fixes/*`, and `/api/wt/*`.

This is also why CCC has no app store. A third-party app installed this way
would run with your full CCC authority: your sessions, your queues, your repo
paths, and the ability to spawn agents. Only install apps you wrote or have
read.

## An app with an agent and routines

Every app in `~/.claude/command-center/apps/` gets the standard app shell. CCC
adds the kit to a page that does not load it itself. To choose where it loads,
or to set `data-ready`, add the line yourself:

```html
<main data-ccc-content> ...your page... </main>
<script src="/static/app-kit.js" data-app="my-app" defer></script>
```

A page with no `<main>` or `data-ccc-content` (for example, one full-size
`<iframe>` onto a local server) still gets the agent pane: the kit moves the
body's own elements into a wrapper. Such a page shows routine cards only where
it marks `data-ccc-routines`. If the app's code lives in another folder, say
so in a `CLAUDE.md` in the app folder; the agent reads it.

Every app can open an agent. With `"agent": false` in its `app.json`, the page
keeps its own layout, shows no routine cards, and gets an **Agent** button that
opens the agent in a panel on the right. CCC's built-in app pages (Queues,
Savings, Canvas and so on) and external-app frames have the same button
(`data-layout="drawer"` on the kit's script tag). Such an app has no folder of
its own, so CCC creates one holding only the agent's notes the first time you
start or attach an agent. Sessions has no button: it is the agent view itself.

The kit adds two things:

- **One agent, on the right.** A resizable pane holding the app's builder
  agent: a normal session started in the app's folder the first time you press
  "Start the agent". Ask it to change the page or add a routine. To use a
  session you already have instead, press "Use a session" and pick it from
  your last 7 days, or paste its id. CCC does not send it a message.
  (`POST /api/apps/agent/attach` with `{"app": ..., "session_id": ...}` does the same.)
- **Routines.** One card per routine with its schedule, its last result, an
  on/off switch and "Run now", plus a box that asks the agent to build a new
  one. Click a card to see its last 10 runs and edit its name, icon and
  schedule or delete it. Put `data-ccc-routines` on the element that should hold the cards;
  otherwise they go at the end of the page.

The agent sidebar needs only the script include above. App agents and agent
routines use the engine, model, effort and context window from the default
worker settings; apps do not need their own model configuration. If workers
inherit the new-session settings, app agents do too. An existing conversation
keeps its session; **New agent** reads the current worker settings again.

A routine is a named, scheduled job declared in `app.json`:

```json
{
  "label": "Trips",
  "icon": "🧳",
  "tz": "America/Los_Angeles",
  "routines": [
    {"id": "booking-reminder", "name": "Booking Reminder", "icon": "🛎",
     "does": "Warns before a booking stops being refundable.",
     "schedule": "daily 08:00", "kind": "script",
     "run": ["python3", "booking_reminder.py"]},
    {"id": "price-watch", "name": "Price Watch", "icon": "🔎",
     "does": "Checks whether prices dropped.",
     "schedule": "every 12h", "kind": "agent",
     "prompt": "Look up today's prices, compare with prices.json, update it."}
  ]
}
```

- `id`: lowercase letters, digits, `-` and `_`.
- `schedule`: `daily HH:MM` (in the app's `tz`, else the machine's local time)
  or `every N` followed by `m`, `h` or `d` (five minutes at the least). A daily
  slot missed while CCC was not running runs once when it comes back. Leave it
  out for a routine that only runs from "Run now".
- `kind: "script"`: `run` is a command as a list of arguments (never a shell
  string), started in the app's folder. The last line it prints may be JSON:
  `{"summary": "one sentence", "alert": true, "notify": {"title": "...", "body": "..."}}`.
  `alert` turns the card red and sends a notification; `notify` alone sends one
  without the alert. A plain last line becomes the summary. A non-zero exit
  shows as failed and notifies. Scripts stop after five minutes.
- `kind: "agent"`: each run starts a fresh session in the app's folder with
  `prompt`. CCC tells it how to report its one-sentence result, and the card
  shows "See its work" to open that session.

Pick a script when the check is mechanical (dates, thresholds, a known API)
and an agent when the run needs judgement or looking things up. CCC keeps what
it learns (on/off, last result, the app's agent) in `ccc-state.json` in the
app's folder; `app.json` stays yours.

Endpoints: `GET /api/apps/routines?app=<id>` (omit `app` for a per-app
summary), `POST /api/apps/routines/run` and `/toggle` with `{app, id}`,
`POST /api/apps/routines/report` with `{app, id, summary, alert}`,
`POST /api/apps/routines/update` with `{app, id, name?, icon?, schedule?}`
(rewrites only that routine in `app.json`; the schedule must parse),
`POST /api/apps/routines/delete` with `{app, id}`, and
`POST /api/apps/agent` with `{app}`.

### Redrawing when a file changes

The agent and the routines change the app's files while its page is open.
`app-kit.js` fires `ccc:app-changed` on `window` within about ten seconds, so
the page can redraw itself instead of offering a refresh button:

```js
window.addEventListener('ccc:app-changed', e => {
  if (e.detail.page) location.reload();   // index.html itself changed
  else loadData();                        // another top-level file changed
});
```

Only files directly in the app folder count. CCC's `ccc-state.json` and the
page's own saves under `data/` do not fire it.

### Initial JSON reads

An app can name the small reads needed for its first render in `app.json`:

```json
{"startup_reads":{"files":["items.json"],"data":["selected-items"]}}
```

CCC includes current values in the app's no-store HTML. Use the explicit read
adapter where the page normally reads JSON; older servers keep the normal
fetch path:

```js
async function readJSON(url) {
  if (window.CCCAppReads) return window.CCCAppReads.json(url);
  const response = await fetch(url, {cache: 'no-store'});
  if (!response.ok) throw new Error('HTTP ' + response.status);
  return response.json();
}
```

`files` names top-level JSON files in this app; `data` names keys from
`/api/apps/data`. Each supplied URL is consumed once. The adapter releases
unused values when the app reports content readiness, so subsequent refreshes
and unopened sections use the current network APIs. It never changes when the
app or its conversation reports readiness. Only valid local JSON is included,
with at most 16 declared reads, 256 KiB in total (one value may use all of it); ineligible
reads retain their normal network and error behavior.

### Load time: one second to fully ready

An app page is **fully ready** when its own content is drawn and, if it has an
agent, the agent pane is showing the conversation. The budget is one second
from the moment someone asked for the app: the request for the dashboard page
on a link to an open app (`/?ccc_app=<id>`), the tap in the rail, or the
start of the page's own navigation when it is opened directly. `app-kit.js`
measures every load and reports it, so a slow app shows up without anyone
timing it by hand. Each sample's `shell_lead_ms` is the part spent before the
app page itself began; `content_ms` and `agent_ms` stay on the app page's
clock.

For responses with `Server-Timing`, `app` measures handler wall time and
`cpu` measures its CPU time. On the first request of a dashboard connection,
`req_wait` measures socket acceptance to handler start. It excludes network
travel and the socket backlog before acceptance; later keep-alive requests
omit it so idle connection time is never counted as dispatch delay.

Compressed static assets also have a disposable disk cache (32 MiB, at most
128 entries) in the dashboard state directory. Restarts can reuse unchanged
scripts and styles without recompression. Source metadata changes and corrupt
entries cause a rebuild; unavailable storage falls back to normal encoding.
The current agent-pane bundles are retained ahead of other assets within
the same cache limit.

- **Read it.** `ccc app speed` prints loads, typical, slow (p95) and worst
  times per app for the last 24 hours against the budget (`ccc app speed <id>`
  for one app, `--hours N` for a longer window, `--check` to exit 2 when any
  load went over). The same numbers are in `GET /api/perf/summary` under
  `apps` and `kinds.app_ready`.
- **Change the budget.** `CCC_PERF_APP_READY_MS` (default `1000`).
- **Freezes are recorded too.** While an app page is in front, the kit notices
  any stretch of a second or more in which the page could not respond and
  reports it. `ccc app speed` counts the ones of two seconds or more
  (`CCC_PERF_APP_FREEZE_MS`) as freezes and shows the longest.
- **A busy server no longer stalls an open app.** The dashboard hands its
  interpreter between threads every 0.5 ms instead of Python's 5 ms, so an
  app's reads are not held for seconds behind a background rebuild.
  `CCC_THREAD_SWITCH_MS` changes the interval; `0` keeps Python's default.
- **Tell the kit when your content is drawn.** By default content counts as
  drawn at the first frame after `DOMContentLoaded`. A page that fetches its
  data first should say so itself, or its number is flattering:

  ```html
  <script src="/static/app-kit.js" data-app="trips" data-ready="event"></script>
  ```
  ```js
  // once the data is on screen; cached = drawn from a saved copy
  window.cccAppContentReady = {ms: performance.now(), cached: false};
  window.dispatchEvent(new Event('ccc:app-ready'));
  ```

  When both halves are in, the kit sets `window.cccAppReady`
  (`{app, ms, content_ms, agent_ms, cached, framed}`) and fires
  `ccc:app-fully-ready` on `window`. Loads that happened in a hidden tab are
  not reported.

What keeps a page inside the budget:

- **Draw from a saved copy first.** Keep the last data you drew in
  `localStorage`, draw it immediately, then fetch and redraw only if something
  changed. This is what takes a table from seconds to under 100 ms.
- **Fetch each file once.** Do not let several sections read the same JSON.
- **Draw what is on screen.** Build folded or below-the-fold sections when
  they are opened.

CCC does its part: the agent pane loads a trimmed conversation view
(`embed=app`) that skips the dashboard's sidebar, settings and status reads;
the app HTML supplies its current agent so even a new browser can open the
pane before routines discovery finishes; the dashboard keeps the app you used last loaded in the
background, so opening it or switching back to it is instant; and a page
opened straight on an app starts loading the app before the dashboard behind
it. The surrounding dashboard assets wait until the app paints, with a
five-second fallback if it does not become ready. `ccc:app-shown` fires on
`window` when a kept-alive page is shown again.

The embedded conversation starts its transcript read while the shared
renderer downloads. When a saved tail wins the race, the existing composer
is usable beside a conversation marked as refreshing; the fresh response
replaces that tail. `agent_cached` in each readiness sample distinguishes
this saved agent view from the app content's own `cached` field. A failed
load without a saved conversation does not announce a ready agent pane.

Readiness timing includes the shared script, stylesheet and agent bootstrap
downloads, their encoded and decoded sizes, and their HTTP protocol. Static
responses also provide server wall and CPU timing, so a slow transfer can be
distinguished from work preparing an asset. These snapshots contain resource
categories rather than URLs or session identifiers.

### Alerts outside the dashboard

Routine notifications can also go to your phone. Create
`~/.claude/command-center/app-channels.json`; nothing is on until you turn it on:

```json
{ "whatsapp": { "enabled": true, "dry_run": true,
                "chat_id": "15551234567@s.whatsapp.net" } }
```

- `whatsapp` messages **only your own chat** through a local WhatsApp bridge
  (`bridge`, default `http://127.0.0.1:3000`). Groups and broadcasts are
  refused. `dry_run` defaults to on: nothing is sent until you set it to `false`.
- A channel that fails is skipped; the routine and the dashboard
  notification are never affected.

### A findings feed for research bots

For an app whose routines look things up, add a feed: a timeline of cards,
newest first, with an image when there is one. It refreshes on its own.

```html
<div data-ccc-feed></div>
<script src="/static/app-feed.js" data-app="my-app" defer></script>
```

Routines append a card with `POST /api/apps/feed`:

```bash
curl -s -X POST http://127.0.0.1:8090/api/apps/feed -H 'Content-Type: application/json' \
  -d '{"app":"my-app","title":"Price dropped","body":"Now $212.","url":"https://example.com/x","image":"https://example.com/x.jpg","routine":"price-watch"}'
```

Only `app` and `title` are required. `url` and `image` must be `http(s)` (an
image may also be a `/app-static/...` path). The cards live in `feed.json` in
the app's folder: the newest 200 are kept, writes are atomic. `GET
/api/apps/feed?app=<id>` returns them.

### Start from a template

Four ready-made apps, each with its own agent and a routine:

| Template | What it does |
|---|---|
| `tracker` | Dates and deadlines, closest first. A script routine warns you each morning before one arrives. |
| `research` | An agent routine researches the question in `question.json` on a schedule and appends findings to `feed.json`. |
| `watch` | An agent routine checks the prices or pages in `watches.json` and alerts you when one changes. |
| `blank` | An empty page and a sample routine to build on. |

`GET /api/apps/templates` lists them. `POST /api/apps/create` with
`{"template": "tracker", "label": "Taxes", "icon": "💸", "id": "taxes"}` copies
one into your apps folder and returns `{"ok": true, "id": "taxes"}`. Only
`template` is required; `id` defaults to a slug of the label (a taken id gets
`-2`). The new app lands at the end of the rail. Templates live in
`app_templates/`; add a folder there with an `app.json` and it shows up.
`{{label}}`, `{{icon}}` and `{{app_id}}` in a template's HTML are filled in.

## Sharing an app

An app is a folder, so sharing one means handing over the folder: put it in a
git repository (the folder itself, or one folder inside the repository) and
the other person installs it with one command.

```bash
ccc app install owner/repo            # GitHub shorthand, a git URL, or a local folder
ccc app install owner/repo --focus    # and make it the only thing on screen
```

The app is copied into `~/.claude/command-center/apps/<id>`; the id is the
folder name, or the repository name without a leading `ccc-` (`--id` picks
another). Another machine's state (`ccc-state.json`, `.venv`, `.git`,
`.claude`) is never copied. An app that is already installed is never
overwritten: once installed it belongs to its owner, who reshapes it with the
agent.

For someone who has neither CCC nor the app, the installer takes the app too
and opens CCC locked to it:

```bash
curl -fsSL https://raw.githubusercontent.com/amirfish1/claude-command-center/main/scripts/install.sh | CCC_APP=owner/repo bash
```

The warning above still applies: a shared app runs with the installer's full
CCC authority, and its setup routine runs a command on their machine. Share
apps with people who trust you, and install only from people you trust.

Three `app.json` fields make a shared app easy for someone who has never seen
CCC:

- **A setup routine.** Add `"setup": true` to a script routine and leave out
  its schedule. CCC runs it once, the first time it sees the app, then only
  from "Run now". Use it to install what the app needs into the app's own
  folder. If it fails, the card shows the last line it printed.
- **Suggestions.** `"suggestions": [{"label": "Record a booking", "prompt": "I
  booked a place. Record it: "}]` shows "Try asking" chips above the agent.
  Clicking one puts the prompt in the message box for the person to finish and
  send. Up to eight; a plain string is both label and prompt.
- **Instructions for the agent.** A `CLAUDE.md` (or `AGENTS.md`) in the app
  folder tells a fresh agent what each file is and how to make the common
  changes. The agent on the other machine has none of your session history.

### Focus: one app on screen

`ccc app focus <id>` limits the app list to one app: the menu shows that app and a
"More" button, and opening CCC lands on the app instead of Sessions. "More"
asks once, then shows everything; a "Just <app>" button in the app menu goes back.
`ccc app unlock` does the same from a terminal (`--forget` also removes the
button).

Focus hides nothing behind a permission. It decides what the rail shows and
where a bare `/` lands; every page still answers at its own URL. It is stored
as `focus_app` and `focus_home` in `custom-links.json`. `GET /api/apps` returns
it as `focus`, and `POST /api/apps/focus` with `{"app": "<id>"}` sets it
(`{"app": ""}` unlocks, adding `"forget": true` drops the button too).

## Embedding a dashboard that runs on another port

A browser iframe pointed at another localhost port renders blank inside the
CCC Mac app, which cancels navigation off the dashboard port. Route it through
CCC's proxy instead. In `custom-links.json`:

```json
{ "proxies": { "mytool": 9137 } }
```

Then iframe `/proxy/mytool/<path>` from your app's `index.html`. The proxy
forwards to `127.0.0.1:9137` and rewrites root-relative URLs so the embedded
dashboard stays inside the prefix.

## Diagnosing response delivery

For a single diagnostic request, send `X-CCC-Timing` with a random 16–32
character lowercase hexadecimal ID. CCC echoes the ID and adds an `emit`
epoch timestamp to `Server-Timing`. Its `[response-timing]` JSON log records
that ID, the header-write start/completion, write duration, and handler
completion. It records no URL, headers, body, or client identity. Requests
without a valid measurement ID produce no measurement log.

On Linux, a measured bodyless GET also reports `socket_wait` in
`Server-Timing` and `socket_wait_ms` in the log. It uses unprivileged
`TCP_INFO` metadata to bound how long incoming payload had already been at
the socket. The first request measures at handler entry, including time in
the pre-accept backlog. A reused connection measures when request-line
parsing begins, after its idle wait. Later incoming segments can reduce the
bound. Unsupported platforms or sockets omit the field. A large value
establishes server-side waiting. A small value leaves that possibility open.

Compare these phases with the browser's network timing to separate handler
work, backend writes, and later delivery. Handler completion is not proof of
client receipt; calibrate clock differences before comparing different
machines. This diagnostic needs no packet capture or transport configuration
change.

Archive `list_server` diagnostics include a `body_cache` object on full memory
responses: the snapshot/overlay/context version, graph and topic revisions,
cache entry count, retained bytes and byte budget, plus the actual replay result.
Compare consecutive misses to distinguish changing inputs from an unversioned
snapshot or eviction. These fields contain counters and hashes, not row content.
Disk replays and delta responses skip this memory-body lookup.

## Notes

- On phones, apps are accessible from the bottom navigation.
- `GET /api/apps` returns the resolved, ordered list if you want to inspect it.
- The rail renders its built-ins before that call returns and keeps them if it
  fails, so navigation survives a backend hiccup.

### Allowances

The **Allowances** app tracks separate accounts, automatic Codex usage windows,
and manually reported research or cloud-session balances. It recommends the
usable allowance with the earliest reset or expiration. See
[Allowances](allowances.md) for connecting a second Codex account.
