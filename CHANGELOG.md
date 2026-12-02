# Changelog

All notable changes to this project will be documented here.

The format is loosely based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [7.2.0] - 2026-12-02

### Added
- Every app now gets the agent pane on the right, including apps that are just a frame onto a local server (like a portfolio dashboard). CCC adds the app kit to any app page that lacks it. Put `"agent": false` in an app's `app.json` to turn the pane off.
- An app's agent pane can use a session you already have: press "Use a session" and pick one from the last 7 days or paste its id.
- Preview an app with its attached conversation on the left and its page on the right by opening the dashboard with `?workspace_preview=<app-id>`.
- Codex conversations now show background commands and subscribed open tickets in the transcript’s Waiting on strip.
- The end of an open conversation now shows a "Working:" strip of clickable chips — one per subagent lane still mid-turn, each with a green pulsing dot — so a finished parent turn tells you which lanes are still running; clicking a chip opens that lane's transcript.
- Apps opens Launchpad from the first tab in the mobile bottom bar, including from inside an open app.
- Move sessions to Other from the sidebar row menu, restore automatic tab placement, or assign a tab at launch with `ccc spawn --lane`.
- A **‹ Queues** button on a queue's header goes back to the list of all queues.
- The right rail's Queue tab is now **Queues** and opens on the list of all queues; pick one to see its tickets. Queues is also a left sidebar tab in every layout, and Log and Ask (when enabled) can be opened from the left sidebar too.
- Drag an app up or down the left rail to reorder it; the order is saved and shared with the Applications page. Alt+Up/Down moves the focused app, and Escape cancels a drag.
- Manual app routines have a **Run daily at 7 AM** button beside **Run now**. The first run starts at the next 7 AM in the app’s time zone.
- Open enabled apps from the Launchpad grid in the dashboard sidebar.
- When a session has no running process, the end of its conversation now lists the watchers that died with it (for example after a machine restart) under "Stopped: nothing is watching these", so a reply that says "when X happens I will ..." is not mistaken for something still watching.
- The "Waiting on" strip lists open WatchTower tickets the session subscribed to, with their state; click one to open the ticket.
- ### Added
- Translate (🌐): double-click to translate the turn with Claude Haiku 5.5 instead of the on-device engine (needs an Anthropic API key in Settings → Keys or the Vault; about a tenth of a cent per turn). Single click stays on-device.
- Haiku translations show a ✨ badge on the 🌐 button so you can tell them from on-device ones.
- Assistant messages get a Translate button next to read-aloud and copy. It uses Chrome's on-device Translator, so text never leaves your machine; the translation shows under the message with a language picker (Shift-click to change language). Hidden in browsers without the API.
- Translate now works in Safari and the Mac app too: where the browser has no built-in Translator, it uses Mozilla's on-device Bergamot engine (Hebrew included), keeping bold, links and code intact. Message text never leaves your machine; the language model (~20 MB) downloads once from Mozilla.
- The "Waiting on" strip at the end of a conversation now also lists what the last reply says it is waiting on (an outside reply, a deploy), marked "not watched" when no background command or watch will wake the session for it.
- The end-of-conversation strip is now "Waiting on:" and also lists background commands and Monitor watches the session is still running (amber `cmd`/`watch` chips; hover for what it is and when it started), so you can see everything a finished turn is still waiting for.
- Settings > What's installed, `ccc installed` and a complete `ccc uninstall`: one list of everything CCC puts on the computer (required vs optional, size, location) and what it sends over the network. `ccc uninstall` / `scripts/uninstall.sh` now also removes the WatchTower watcher login item, the agent skills and hooks CCC added, `pt` and `q-next`, the voice pack, the `watchtower-cli` package and `~/.ccc/watchtower`; `--remove-app` deletes the app and `--purge-data` its settings. Optional pieces can be removed one by one from Settings.
- Swap the conversation and artifact panes in desktop app and file previews. Your browser remembers the order.

### Changed
- Browse sidebar tabs without leaving an app, refresh the app in place, or close it to use its attached session and artifact viewer.
- Reduce cold app conversation loading time by serving a smaller shared renderer when script compaction is available.
- The Sessions dashboard prioritizes its main controllers and can deliver smaller JavaScript when the operator provides a local esbuild executable.
- Optional pieces now wait for a choice: the WatchTower background watcher (a login item), the `ccc`/`pt`/`q-next` commands in `~/.local/bin` and the anonymous daily ping follow `~/.claude/command-center/install-choices.json`, written by the first-run screen or a fresh terminal install. Installs from before keep their current setup.
- Browser voice is off until you switch it on in Settings, so the ~65 MB voice pack no longer downloads on first open. Browsers that already have it keep it.
- A fresh install downloads about 60 MB instead of several hundred: the checkout no longer carries old file history, website media, the iOS app or the test suite.
- The guided Decisions composer labels its answer button “Send.”
- The dashboard starts faster on slow links: its scripts are sent about 11% smaller, and an open tab or installed app pre-caches the next version's changed scripts, so the next launch after an update loads them from cache.
- The sidebar's first paint on a page load is faster: the newest-conversations preview is now prebuilt and replayed instead of being rebuilt and recompressed on every load.
- Show Finished above Active in conversation lists grouped by session state.
- Launchpad has larger app icons and omits Sessions. Apps without an agent suggest up to three existing sessions using local recall, title matches, and recent activity.
- Progressive disclosure: in the sidebar "View options" menu's List presentation card, the GitHub-issues and separate-tabs toggles and the Reset list presentation button now sit behind a collapsed "Advanced" disclosure, leaving the chip-color picker as the default surface.
- The Mac app asks before it sets anything up: a first-run screen lists what CCC needs and has a box for each optional piece: background server, queue watcher and command-line tools start unticked, and the anonymous daily ping starts ticked and can be unticked. Opened from the disk image, it offers to move itself to Applications first. New "Uninstall CCC…" in the app menu removes CCC and everything it installed.
- On phones, tapping the session name at the top of a conversation now opens its full name and original ask.
- The composer’s + menu can draft a task for another session or request a second opinion. Metadata now shows a collapsible lane map for sessions with child lanes.
- Mobile settings show queue overrides on demand, a native worker preset picker, and labeled fallback routes with readable engine status.
- Progressive disclosure: the app rail, Jobs tab, Decisions tab, Mazkir (Ask) and the rail Log tab are now off by default and re-enable via Settings > Experimental flags; a new Settings > Appearance "See CCC as a new user" debug toggle temporarily hides all five in this browser.
- Search and open recent sessions while the dashboard loads the full workspace.
- Launchpad replaces the permanent app rail. The account menu keeps app management and standalone navigation available.
- Simplified session Metadata to show Launcher and Parent directly and keep the opening message in the conversation. Enable Advanced Session Data in Experimental settings to show terminal launch, session activity, unavailable dev-server status and Codex diagnostics.
- Keep the session row menu short by placing specialized commands under More actions.
- The Sessions dashboard defers configuration history, health, and other Settings panel downloads until Settings opens.
- New-session model preferences editor is much simpler: shorter labels, one-line add buttons, and billing collapsed to only the fields that match each engine's funding type.
- ### Changed
- Translate (🌐) now swaps the whole turn into the chosen language in place, in a proper Hebrew font (Heebo); click again for the original, Shift-click to pick another language.
- Clarified the unused plan quota setting and show the project picker and suggested tasks only when a plan has quota likely to go unused before it resets.
- Waiting on chips show the latest reported progress or source status alongside the wait start time.
- Opening a background command in "Waiting on" now starts with a plain sentence (running since when, what wakes the session); the raw command sits behind "Show the command".
- The "Waiting on" block at the end of a conversation now lists one item per row. Sub-agent rows open their transcript; background command rows expand to show the command and its live output, with a link to the call in the transcript.

### Removed
- Removed the floating Close button above the conversation composer. Finished sessions can still be archived from the conversation list or completion card.
- Removed the transcript view switch from the right sidebar. Compact, Normal, and Verbose are available in the desktop conversation header’s Reading options menu.

### Fixed
- A forced All sidebar refresh right after the dashboard restarts no longer takes ~20 seconds: it waits for the first list build to finish instead of rebuilding every row itself.
- The All sidebar no longer stalls 10-20 s after you start, archive or refresh a session: that refresh now gets only the changed rows instead of rebuilding the full list.
- Rebuild the All conversation sidebar's saved history basis in the background after an archive schema change, so refreshes can resume using the faster history layer.
- The All sidebar window no longer takes 6-28 s to load right after a restart: the dashboard now gives the list reader its full wait for All-window tokens instead of rebuilding the list itself.
- The All sidebar keeps small updates after a dashboard restart: a page that reloads no longer downloads the whole list (about 4 MB) again, because the server saves each list view compactly and the next process can still answer it.
- The All sidebar no longer stalls for 10+ seconds when a topic title is saved mid-refresh: the reader re-reads the list once (about a second) instead of rebuilding all rows, and a routine database checkpoint no longer counts as a change.
- The All sidebar no longer stalls for 8-20 seconds when a session is spawned or archived while the topic index is being written or checkpointed; the read retries the topic snapshot instead of rebuilding every row.
- The All sidebar window no longer rebuilds every conversation on each background refresh. The list reader process now loads the stored session titles, so it answers unchanged All polls from the saved history snapshot (about 0.1 s of server CPU instead of 2-8 s).
- Switching the sidebar to All, or loading the dashboard on All, paints its first rows faster: that preview is now kept and prebuilt instead of being rebuilt for every read, and the background list refresh no longer rebuilds two All lists nobody reads, which had been slowing every sidebar read for a day after All was opened.
- Reloading the dashboard after switching the sidebar to the All window no longer rebuilds the whole history list: the saved list now follows the window you are viewing, and the server waits a little longer for the background list reader to confirm nothing changed.
- Highlight-to-annotate now works on phones and touch screens: long-press a sentence in a conversation and a larger "+" appears below the selection (clear of the phone's Copy menu), and the note box has a Save button.
- Picking an existing session as an app's agent no longer starts a new session when CCC hasn't been restarted since the update. The pane now says a restart is needed.
- "Use a session" in an app's agent pane now shows the session list when the app already has an agent. It used to open behind the agent's conversation, so the button seemed to do nothing.
- Phone app workspaces keep the app switcher and refresh button in one compact row, with session actions and Close app under More. The embedded conversation accepts taps and the workspace follows the visible viewport.
- Private apps can ship images and other files next to `index.html`: relative links such as `<img src="logo.png">` now load, subfolders work, and `.gif`, `.webp`, `.avif` and `.woff` are served.
- Keep the expanded desktop sidebar accessible when opening apps and Queues.
- App workspaces share one named toolbar, use a distinct default conversation color, and can be reopened from the attached session. Clicking a sidebar session title returns to its conversation.
- Sessions started by automation no longer appear in the main All list. Scheduled CCC app routines and the hand-off sessions of WatchTower workers now sit in Workers, and a worker's continuation no longer files its own Features ticket. Sessions you started yourself, with or without a ticket, stay in All.
- The session sidebar shows the avatar and its full settings and account menu when the Applications rail is hidden.
- Headless `ccc run` sessions (such as automated posting jobs) stay in the Other tab after a page reload instead of briefly showing up in the main tabs as empty rows.
- On Linux, a Codex restart check no longer misses a running Codex app-server child whose command line is longer than 80 characters, so a restart is not reported as safe while that child can still run a turn.
- Codex follow-ups show the current turn's progress without replaying an earlier turn's red no-response warning.
- Keep completed Codex turns from reappearing at the bottom of the session viewer when their saved messages are outside the loaded history window.
- The dashboard starts the recent sessions preview before a cold full-archive download, leaving bandwidth free for the startup scripts. Saved archives still validate early.
- Peer reports now collapse to a single green status row. Expand it to see the sender, report, and attachments.
- Repeat dashboard loads over local HTTP can now reuse unchanged page HTML, and gzip revalidation survives server compression-cache resets.
- Refresh the compact dashboard startup bundle after live script updates so cold loads stay fast between restarts.
- Reduce cold dashboard downloads by loading the issue setup wizard and additional Settings tools when opened.
- Reduce cold dashboard startup downloads so recent sessions and the full workspace load sooner.
- The main dashboard downloads the same compact stylesheet as embedded conversation panes, reducing the bytes needed on a cold page load.
- Acknowledged "notice never delivered" alerts no longer come back after 30 days.
- Open the allowances documentation from the hosted demo instead of a dashboard page that is unavailable there.
- Keep a late delivery confirmation from adding a second copy of a message already shown in the conversation.
- Phone app conversations use the space between the app header and bottom navigation. The empty message field stays one line tall, and regular multiline drafts grow up to four lines before scrolling.
- Apply the repository filter to decisions returned by paired machines.
- Dashboard startup metrics exclude embedded pages, including frames that load
the session list during startup.
- Grok sessions accept typed follow-ups after an approval expires, and queued manual `continue` messages retain their dashboard attribution.
- Hermes sessions now show last-prompt context usage and the model's known window. Lifetime token totals remain available for cost reporting.
- Show when a Hermes session has no recorded workspace in the conversation bottom bar.
- Hand edits to the deployed hook scripts in `~/.claude/command-center/hooks/` are no longer silently overwritten at dashboard start: CCC saves them to `hooks-replaced/` and warns, and `ccc doctor` reports when the deployed hooks drift from the repo.
- Apps opens the sidebar Launchpad. Browsing tabs keeps the header, search controls, and ticket totals consistent.
- Keep scheduled Claude sessions in their selected tab as soon as they appear in the sidebar.
- Restore the CCC Dock and Finder icon in macOS disk images built from a clean checkout.
- The mobile conversation header’s back chevrons now point left toward the conversation list.
- On a phone, the Original-ask reader, ticket notes, ticket details and the Activity log can always be closed: the header and a larger × stay below the status bar, the phone back gesture closes the modal instead of leaving the app, and a subagent transcript opens the reader full-screen rather than inside its frame.
- Keep the text selection annotation button and editor visible and clickable in narrow conversation views.
- A double-chevron in the narrow conversation header brings the conversation list back into view.
- New Session has a labeled New folder button on desktop and mobile. Creating from the suggested name now uses a fresh destination even when another folder is selected.
- New session: the model panel opened by Change no longer has the folder chips painting through it or vanishes at mid widths; the ranked list scrolls while the engine, model, effort and account dropdowns stay visible at the bottom, including on phones.
- When a session transcript lives on a paired machine, the conversation pane offers a link to open it on that machine.
- Keep the phone session list in place when sessions refresh or a header status band appears or disappears.
- Add a clear button to the Queue panel’s ticket search so you can restore the selected queue’s results in one step.
- Dashboard settings preserve the builder, planner, and fallback routing for WatchTower queues configured with `worker_routing_locked: true`.
- Prevent duplicate ticket mentions during Git refresh and gradually clean up existing copies in the ship graph.
- Speed up sidebar startup when the browser already holds a saved list.
- Keep sidebar reads with saved tokens responsive while the archive reader reloads its snapshot.
- Sidebar cards no longer slide over other cards when a session moves between Active and Finished.
- Saved sidebar lists now receive a delta after a continuation topic changes, avoiding a full download on reload.
- The session-start timing card no longer lands in the middle of a transcript after earlier history loads.
- Resolved WatchTower questions no longer reappear as "Needs your input" errors when the dashboard briefly fails to read its ticket snapshot.
- Dashboard tabs left open for days now pick up new client code on their own: when a new build is out, an unused tab (in the background, or idle for 30 minutes, with nothing typed and no dialog or audio open) reloads itself once.
- Keep the current session list visible and retry when both background sidebar refresh routes stall before sending headers.
- Task-subagent lane rows now show the green working dot and "Working…" status while their transcript is still mid-turn, instead of looking idle until they finish.
- Keep conversation progress visible when WatchTower cannot adopt its ticket, and use the stable ticket ID for supervision.
- Keep formatted assistant replies visible with their headings, lists, and paragraph breaks when more tools run in the same turn.
- The transcript labels active lanes “Sub-agents working” and blinks their status dots when reduced motion is off.
- Unwatched waits in the conversation now use muted heading and row colors while keeping their status visible.
- Links to other Markdown files inside the file viewer now open: relative links like `./other.md` or `../README.md` resolve against the open file's folder.
- The welcome screen no longer pulls keyboard focus back to "Set up an agent" after you tab to another button, so pressing Enter on "Connect an engine instead" or "I will explore on my own" does what it says.
- Saying no to WatchTower skills on a new install is honoured: CCC no longer records skills that appeared before you were asked as an approved earlier install (needs WatchTower with `WT_SKIP_SKILL_SYNC` support, amirfish1/watchtower#13).

## [7.1.0] - 2026-11-28

### Added
- Steer now works on Antigravity sessions: CCC drives each conversation through `agy acp`, so a steered message joins the running turn (the agent reads it after its current step) instead of waiting for the turn to end. Falls back to the previous stream-json process if ACP can't start; set `CCC_ANTIGRAVITY_ACP=0` to turn it off.
- Operators can reserve a bounded dashboard observation window after a planned restart while keeping routine requests queued and emergency restarts available.
- `ccc decisions` now asks every paired machine by default (`--scope local` for this machine only); stored decision quotes from any machine are listed before session snippets, tagged with the machine they came from.
- Assistant messages get a 📝 "Copy and open as MD file" icon that copies the message, saves it as a Markdown file, and opens it in the file preview.
- Web links now open in a real remote-rendered browser inside the right-hand preview pane: a headless Chromium streams frames into the rail with click, scroll, and keyboard input, so sites that block iframes (GitHub, Google, Slack…) render and stay interactive. Falls back to the old iframe preview when the browser helper can't start.
- `ccc recall` now searches WatchTower ticket text (filing, comments, questions, answers and close summary) on every paired machine, and lists the sessions that closed or worked each matching ticket.
- Show separate elapsed timers on the latest narration and tool preview in the conversation’s Working block.

### Changed
- The new-session **Why?** panel now lists the other ranked engines with their remaining allowance, or the reason each was skipped. Click one to use it instead.
- Start validating the saved All sessions list while its IndexedDB snapshot opens so startup work delays the reload less.
- Large archive updates refresh the saved server base in the background and keep recently superseded browser caches eligible for incremental updates.
- Reduce disk reads during archive refreshes by selecting and ordering hot conversations before loading their bodies.
- Batch SQLite checkpoints during small archive updates so a single transcript change is less likely to pay for earlier writes.
- Load the All sidebar archive while checking for live Antigravity terminal sessions, so process discovery can overlap with the archive read.
- Skip scanning unchanged cold sidebar pages during incremental conversation archive refreshes.
- Reduce archive refresh overhead by scoping launch metadata lookups to the sessions being refreshed and running fewer garbage-collection passes in one-shot builds.
- Reuse a fresh Codex liveness sample and a single launch-marker snapshot during background archive refreshes.
- Reduce archive refresh work by rechecking spawn markers only for the sessions being refreshed.
- Warm archive refreshes spend less time preparing titles from long Codex prompts.
- Batch Codex continuation title lookups when validating the full conversation archive.
- Warm archive refreshes reuse unchanged prose scores and read only the ticket and Codex title data needed by the archive.
- Opening session artifacts and web previews (images, videos, PDFs, HTML files, Markdown links, and inline-code/conversation web URLs) on desktop now displays them in the right-hand status rail (`#statusRailFileViewer`) alongside the active session, automatically collapsing the left-hand session list to make room and restoring it on close.
- Reduce delays when the All sidebar restores older session rows while the dashboard is busy.
- `ccc run` sessions now write a typed spawn marker and file under the dashboard's Other lane by default instead of landing in Coding/All among interactive sessions; new `--lane {other,workers,coding}` flag picks a different lane or opts out.
- Reduce full All archive downloads when many sessions change order.
- Reduce the size of packed full-history sidebar responses by omitting JSON whitespace.
- Startup performance now has its own measurement: the dashboard reports how long it takes to become ready to show the session list (`dash_boot` in `/api/perf/stats`), and the first session-list read no longer counts the time its already-delivered list spent waiting for the dashboard to start.
- Reduced the work needed to refresh Devin session metadata in the sidebar.
- Reduce dashboard contention by moving large Devin sidebar lock checks to the background helper.
- The new-session composer has one engine control: **Change** opens the model picker, and the allowance and ranking card now floats beside it instead of sitting behind a separate **Why?** toggle and pushing the composer down.
- The auto-pick **Why?** panel now has two tabs. **Allowances** shows two bars per account on the same scale: how much of the allowance is used and how much of its week (or day) has elapsed, so a shorter Used bar means spare quota, with banked resets and plan end dates as tokens and the account's models as one-click chips. **Ranking** lets you drag to reorder the Deep and Routine lists and drag a "good enough" line.
- Auto-pick is now expiry-first: among models above your good-enough line, the allowance that would waste the most per hour wins (a daily window expiring tonight beats weekly spare). Behind-pace accounts sink unless a banked reset can refill them, and a plan end date counts everything left as expiring then.
- Reduced the time the background archive publisher spends reading saved conversation titles.
- Reuse compressed seven-day sidebar responses during dashboard startup when the browser accepts Zstandard.
- Use Zstandard for full conversation archive downloads when the client supports it, reducing transfer size and server compression work.
- Apply current archive, trash, and lane flags only to rows the recent Sessions preview inspects.
- Large All archives use asynchronous browser storage reads on reload and smaller transfers on fresh visits.
- Background refreshes of the sidebar list now report as their own `list_poll` speed metric with a 3 s budget; `list_read` keeps the 1 s budget for list loads you wait for (first load, switching views, forced refresh).
- On phones, the read-aloud and last-message row above a session now scrolls away while you read back through the transcript and slides back in at the latest message, without interrupting momentum scrolling.
- Phone session lists now use a native-style swipe: swipe left reveals More and Archive (a long swipe archives at once), swipe right stars the session for today, and More opens a bottom sheet with the session's other actions, with Trash shown in red.
- The new-session **Change** panel now floats above the composer, so opening it no longer moves the Routine/Deep row. Model ranking and allowance pace are one list: each ranked model shows its used-versus-time meter and verdict, with **Edit order** for drag-to-reorder.
- Narrow sidebar rows now show only the session name and its status line; ticket, AUTO, context %, lanes, earlier-sessions, PR and suggested-action chips are hidden there.
- A turn now shows a single "Working" block: the latest narration and the latest command replace each other in place under it, instead of a new "Working" row after every message. Expand it to see the full history.
- Show the All sidebar's initial selection sooner while the full archive is loading.
- On phones, the session list shows changes after a page load about a second sooner: its first refresh reuses the page's open connection instead of opening a new one to the list reader.
- Opening a file or web preview now narrows the session list to its narrow layout instead of hiding it, and closing the preview restores its previous width.
- Opening a preview keeps the conversation at least 560px wide instead of squeezing it to a sliver, and each session now remembers which preview it had open: switching back or reloading reopens it, and closing it with × or Esc forgets it.
- The standalone queue board downloads only changed tickets after its first load, reducing repeat transfer while keeping ticket order and removals current.
- Full queue lists use Zstandard when the client supports it, reducing compression work while preserving gzip and plain JSON responses.
- Reused a background archive snapshot after large sidebar refreshes to reduce work when opening All again.
- Saved seven-day sidebar reloads reuse the encoding of an unchanged ticket snapshot.
- Reduce the work needed to open the All sidebar by reusing unchanged archive preview pages.
- Reuse the sidebar list's ticket encoding while ticket and lineage data stays unchanged.
- Savings reads transcript file stamps in a batch without rounding them, reducing contention during ledger refreshes.
- Concurrent Savings requests share one transcript scan per ledger. While a scan is running, other ranges can display committed totals with the existing partial-data indicator.
- Savings refreshes use one filesystem scan to check transcript types and modification times, reducing background work on large archives.
- Reduce continuation-topic lookup work when opening a large conversation sidebar window.
- Skip redundant Settings ownership scans when the dashboard updates help or status text.
- Reuse the compact seven-day archive response in the browser cache to reduce storage and speed up saved reloads.
- Reduced server work when rebuilding the seven-day sidebar from cached rows while keeping current ticket updates and live session timestamps.
- The seven-day conversation list reuses window membership from a matching recent preview when it is available.
- Reduce nested row copying when building the packed seven-day conversation sidebar response.
- Keep archive snapshot reads and refreshes responsive while the sidebar hashes its appended rows.
- Reduce transfer size for large saved sidebar archive snapshots, including the seven-day view.
- Build the mutable sidebar view faster when loading the full archive or reopening a saved archive.
- Bound the Codex sidebar title lookup to the latest thread candidates so archive refreshes skip sending the entire archive ID set to SQLite.
- Reuse continuation-topic records on repeated sidebar loads while the archive database is busy.
- Reuse validated archive membership across sidebar refreshes when the captured rows are unchanged.
- Skip reading Codex sidebar details for indexed threads that are too old to appear in the live overlay.
- Skip loading a second large sidebar archive file on startup when the current archive can be validated against the newer snapshot.
- Cold All sidebar loads can reuse the archive snapshot already read from disk when the current changes fit a bounded projection.
- Reuse the All sidebar’s continuation-title snapshot across transcript activity that leaves titles unchanged.
- Defer gzip for conversation-list requests that prefer another encoding, preserving gzip fallback and restart replay.
- Reduce filesystem work when the conversation sidebar checks for recent Devin sessions missing from its archive snapshot.
- Reuse stored row bytes to check unchanged All sidebar rows on the first load after a restart.
- The full seven-day conversation list can reuse the preview's window selection while the preview is still choosing which recent rows to display.
- Reuse unchanged session-family graphs when checking for sidebar updates.
- Reduced conversation sidebar selection work by tracking family links that can add rows to the current window.
- Reduce repeated guard comparisons and family edge processing when the sidebar validates an All history update.
- The All sessions archive can read its ordered inventory without loading the full row bodies from SQLite.
- All archive refreshes send fewer repeated rows, and local browsers can use faster Zstandard compression for deltas.
- Reuse a validated local snapshot for the complete session archive so repeat reads only project sessions whose inputs changed.
- Skip redundant identity encoding when building a sidebar archive response from a hot-only selection.
- Reuse sidebar identity and ancestry checks for unchanged conversations when the live archive snapshot refreshes.
- Reduce cold sidebar load delays under CPU contention by reading hot archive rows in bounded SQLite batches.
- Reduce the server work needed to read the full sidebar archive inventory.
- Large updates to the All sidebar use a more compact response on compatible browsers.
- The sidebar conversation list is now served by the conversation-reader process, so it loads quickly even while the dashboard is busy; reads fall back to the dashboard automatically. Set `CCC_LIST_READER=0` to turn it off.
- Use Zstandard for conversation lists when browsers advertise it alongside equally preferred Brotli, reducing compression delays on fresh responses.
- Skip redundant topic resolution for established standalone sessions when loading the conversation sidebar.
- Reduce the data transferred by full seven-day sidebar loads using shared row layouts.
- Reuse continuation-topic reads after small batches of new standalone topics commit in another process.
- Seven-day sidebar rebuilds reuse prepared fields for unchanged rows after an archive refresh.
- Compress sidebar previews with Zstandard when the client supports it, reducing encoding time and transfer size.
- Share the recent preview’s source snapshot with the matching seven-day sidebar load to avoid scanning live overlays twice.
- The All archive preview reads indexed timestamps directly from SQLite, reducing the work needed to show recent sessions.
- Reduce repeated work when the sidebar selects recent conversations and calculates when that selection expires.
- Start the Antigravity process lookup alongside seven-day sidebar reads to reduce the wait for recent sessions.
- Avoid measuring the status rail twice when opening the session archive with the rail expanded.
- Sidebar list reads after a page load stay fast: the list reader prebuilds the one-day body after each refresh, and the one-day read starts its process lookup in parallel.
- Prepare the full sidebar archive in the background after a large first refresh so the next All load can reuse its results.
- Decode packed sidebar rows faster during full archive loads and saved archive reloads.
- Reuse the captured hot sessions across saved All sidebar refreshes when the archive source is unchanged.
- Seven-day sidebar reloads use smaller updates when a few sessions enter, leave, or move within a saved list.
- Saved All sidebar updates can reuse more of the saved session order when many rows move, reducing the size of the refresh.
- Reduce field projection work when building conversation sidebar responses.
- Reuse a validated archive snapshot to deliver the complete seven-day conversation sidebar with a smaller projection after the snapshot changes.
- Reuse conversation title lookups across archive windows so the sidebar spends less time resolving continuation topics.
- Skip a redundant native title lookup when a concurrent topic write has already invalidated the sidebar’s first archive snapshot.
- Reuse ticket projection guards across archive reads of the same ticket snapshot.
- Reduced sidebar archive work by projecting only recent ticket moves for bounded history lookups.
- The archive sidebar can reuse its continuation topics after several small local commits, avoiding a full topic read when every revision is accounted for.
- Reduce the work needed to resolve topics when loading the conversation sidebar archive.
- Reduce database page reads when the conversation sidebar reloads continuation origins.
- Reduce the work needed to read continuation topics when loading the conversation sidebar.
- Cold conversation sidebar loads read continuation topics in fewer SQLite batches.
- Reuse continuation-topic records when a small, verified topic update overlaps an archive load.
- Reduced contention when the conversation sidebar rebuilds its continuation-topic snapshot.
- Prepare continuation topics alongside the saved seven-day sidebar after startup so the first full view can reuse them.
- Reduce sidebar work by resolving mounted row controls only and computing throughput counts when Debug mode is enabled.
- Reduce the work needed to load the saved All sidebar by retaining only rows that can take part in ticket processing.
- Reduce dashboard layout work by preserving reader scroll once when opening the status rail.
- Reduce layout work during dashboard startup when the status rail already has the correct width.
- Thinking text stays visible in full while a turn's Working block is collapsed; only tool calls fold away.
- Reduce database round trips when loading continuation titles for large conversation lists.
- Reduce CPU use when the usage-limit watcher scans old Claude transcripts.
- WatchTower alerts reuse status fields from the published ticket snapshot, avoiding a second parse of ticket histories after refresh.
- Opening a turn's Working history now shows thinking in full while tool calls stay collapsed.

### Fixed
- Stop building bounded sidebar archive responses when the dashboard cancels their requests.
- Stop building recent archive updates when the requesting tab has moved on, while still completing updates shared with another tab.
- Stop building a shared All sidebar response once every browser waiting for it has navigated away.
- Stop shared sidebar archive reads early when all browser requests waiting for the snapshot disconnect.
- The sidebar stops reading continuation topics when a local browser cancels an archive request.
- Stop reading the full sidebar archive after a local browser disconnects, including when the archive uses its unpacked SQLite fallback.
- All now shows a session with no ticket while it waits on you, even without reply buttons, and keeps the conversation you have open; on large boards these had dropped into Other.
- Antigravity session rows show background work and pick up the final reply when the native transcript changes.
- Shortened the Antigravity session footer account labels to leave more room for the context meter and other controls.
- Antigravity sessions over the auto-compact limit now compact after 10 minutes idle, so your next message runs right away instead of waiting behind a compaction.
- Antigravity queued messages now show a Steer button. It's enabled when the session runs on `agy acp` (so the button doubles as the "is this on ACP?" indicator), and otherwise shown disabled with a tooltip explaining that the next message switches the session to ACP. The composer's Steer button works for ACP Antigravity sessions too.
- Show live Antigravity activity in resumed session rows while the transcript catches up, and surface prolonged gaps in activity.
- Reduce repeated Antigravity log scans in the sidebar once native transcript output is available.
- Loopback previews in app shells and embedded conversations use the dashboard's bound port behind HTTPS, including when the conversation reader builds the page.
- Speed up archive sidebar rendering by indexing continuation titles once per render.
- Speed up archive refreshes when many small conversations age out of the recent history at once.
- Small batches of sessions aging out of the recent archive no longer trigger repacking of every cold sidebar page they touch.
- Archive rebuilds retain the hot-row index so the next transcript edit can update cold history pages incrementally.
- Keep All conversation history loads on the faster packed path when recently active sessions age out of the hot window.
- Warm archive refreshes reuse compact transcript lineage records and avoid reading full parser metadata for unchanged sessions.
- Avoid a redundant full scan of session launch markers during background archive refreshes.
- Archive refreshes that include engine updates now reuse unchanged dormant conversations across cache generations.
- New transcripts can join the archive without a full session-index scan during refresh.
- Archive refreshes reuse previously hydrated dormant rows after a verified point update, reducing work for small transcript changes.
- Reduce repeat All conversations list latency when nearby refreshes straddle the history cache's expiry.
- One-session archive refreshes update only the affected pages of the packed sidebar preview index.
- Keep conversation archive lists available when sessions have queued inputs, and avoid collecting queue health twice while building seven-day lists.
- Archiving a session on the phone now collapses its row smoothly instead of making the list jump, and no longer opens the next session's chat when the archived one was the last one you viewed.
- Warm archive refreshes can update edited transcripts without reading the full archive row index.
- Reduce disk writes on archive refreshes by storing transcript signatures separately from the archive list metadata.
- Read recent Codex archive titles in one snapshot per account, reducing the work repeated during transcript refreshes.
- Reuse unchanged continuation records across All-conversations sidebar requests.
- Reuse unchanged continuation data on repeated All-history reads while keeping titles and new links current.
- Archive refreshes use WatchTower worker identities without scanning transcripts for worker idle times.
- The sidebar's first list read on page load now goes to the conversation-reader process too, instead of waiting behind a busy dashboard.
- Dashboard startup and the 15-second queue poll no longer rebuild WatchTower ticket chips and the whole session list when no ticket changed, and the trimmed ticket list drops closed-ticket records only detail views read, cutting about 0.3-0.5 s of page freeze after each load.
- Reduce post-spawn polling delays by looking up the requested Codex session directly when checking whether it has appeared.
- Compact transcripts update one Working preview in place as reasoning and tools arrive, with expandable activity history.
- Move connection notices to a compact panel near the top right and show whether the server is restarting, retries are underway, or a request failed.
- Refreshing the daily throughput digest now calculates transcript totals in the background helper, reducing CPU use in the dashboard process.
- Devin lanes report rate-limit stops and reset times to their dispatchers, and `ccc spawn --continue-from` follows the exact Devin session and its working directory.
- Reuse the Devin sidebar's replay file inventory while its directory is unchanged, reducing work during repeated archive loads.
- Show Working in the session list during native Devin CLI turns, including brief gaps between tools.
- Embedded agent panes no longer fail when they load the session list on demand.
- Sessions that ended recently no longer go missing from the session list and search. The background list refresh asked the worker about every past Codex session one at a time, kept hitting its time limit, and stopped picking up new sessions.
- Refreshing the session sidebar (after a spawn, archive or manual refresh) now downloads only the sessions that changed instead of the whole list, so it no longer stalls for seconds on a slow connection.
- The dashboard no longer freezes for 2-6 seconds every 30 minutes, half an hour after each restart, or after 12 hours of uptime; short-lived leftovers are cleaned on every regular pass, and the full memory sweep runs only if memory or open files grow abnormally, waiting for a moment with no request in flight.
- **Grok transcripts no longer go missing behind plumbing noise.** Grok
  Build >=1.0.92 leaves sessions that never completed a turn with an
  `updates.jsonl` of pure `_x.ai` status events; transcript source
  selection is now content-aware — it prefers whichever of
  `updates.jsonl` / `chat_history.jsonl` / the CCC ACP transcript
  actually carries conversation events, so cancelled or worker-driven
  sessions show their prompt instead of an empty pane. Injected context
  rows (`<user_info>`, `<system-reminder>`) are also filtered from
  chat-history transcripts and titles now mine the real `<user_query>`
  prompt.
- `ccc run --worker-defaults` jobs (such as the BYM studio digest) now try the next Worker fallback route when the engine rejects the worker model as unsupported, instead of stopping after one attempt.
- Queued messages to a headless Claude session could wait forever and then silently drop after the 600s hold TTL when an earlier injected input's `command_lifecycle` ended `cancelled` (queued → started → cancelled when its turn ended/errored before consuming it) instead of `completed`. Cancelled is now treated as a terminal acknowledgement, so the session stops reporting a turn in progress and the queue drains at the next boundary.
- Hermes sidebar updates check the database for the watched conversation directly when messages invalidate the session index.
- Archive refreshes write changed transcript metadata and archive rows, and send changed row bodies back to the dashboard.
- Reduce repeated row indexing and hot-row selection during incremental archive refreshes.
- Speaker on iPhone: reading aloud now plays even with the ringer switch on silent, and the phone's built-in voice is labeled "Phone voice" instead of "Mac voice".
- The light theme no longer hides the first letter of the "Claude Command Center" title.
- Session-limit notices are readable in the light theme instead of showing dark text on a dark card.
- Sidebar refreshes no longer stall for 10-20 s on a slow connection: when a list read from the reader process stops making progress, the dashboard read now starts alongside it and the first complete answer wins, instead of discarding the read and starting over.
- Phones and other browsers no longer re-download the whole session list after their first load: the background list reader now continues from where the dashboard's first read left off.
- The sidebar list no longer reloads in full when a read falls back between the dashboard and its conversation reader; the dashboard now passes those reads to the reader, which answers with only the changes.
- The sidebar no longer hangs for up to 45 seconds when the separate list-reader connection stalls; it falls back to the dashboard after a few seconds.
- Fixed the daily DMG backfill on macOS, which crashed under bash 3.2 before building any pending signed app update.
- Keep the mobile conversation Send button above the iPhone keyboard, including with expanded drafts and an active goal.
- Scrolling the session list on phones no longer stops abruptly: the header finishes folding or unfolding only once the scroll comes to rest, so momentum scrolling stays smooth in both directions.
- The phone session list now scrolls with full native momentum: the CI, workers and New session bars slide away with the list instead of being moved by script, so flicks no longer stutter or stop short.
- Phone queue picker shows the list of queues again: the sheet stays on screen when the keyboard opens, and touch screens no longer pop up the keyboard as soon as the picker opens.
- Keep multiline iPhone drafts and Send visible when the software keyboard opens over a conversation with read-aloud controls.
- Scrolling inside a session on a phone keeps its momentum: the jump and read-aloud buttons now update when the scroll pauses instead of on every scroll frame.
- Swiping a session row on a phone now shows the More and Archive buttons; they were laid out but hidden, so the swipe looked like it did nothing.
- The mobile voice ticket button turns red while recording.
- Give session names and previews more room in very narrow sidebars by removing portraits and timestamps from the title line.
- Fixed the nav "Download" link to download the macOS DMG directly instead of scrolling to the install section. On mobile it was the only visible nav item, so tapping "Download" appeared to do nothing.
- New sessions started from the composer reach Claude about 1.5 s sooner: the "already shipped?" check no longer runs for sessions a person starts, and the page frees its connection for the launch before checking the repo or folder. Each launch now records how long every step before it took, and logs a stack sample when one waits more than 3 s.
- Clicking Send (or pressing Enter) repeatedly on a new session no longer launches the same session twice.
- The sidebar no longer re-downloads the whole session list when you reload a page after a while: a saved list from earlier in the day now catches up with a small update even after many ticket or usage-limit changes (one phone reload went from a 633 KB download and 7.9 s to a small delta).
- Show shared WatchTower launch and purpose evidence once in session origin details.
- Reduce cold seven-day sidebar work by reusing existing row templates and caching the packed response for replay.
- Large peer session inventories reuse their sorted cache between polls, reducing repeated dashboard CPU work.
- Opening the dashboard after a quiet spell no longer waits for the sidebar reader to reload: it picks up new snapshots in the background (first sidebar read on phones ~400-970 ms faster on the server).
- The dashboard opens faster on phones and slow connections: an unchanged page is no longer downloaded again on every load, and the service worker no longer sits in front of every request on iPhone and iPad.
- Phone session list: the search and + buttons in the folded header no longer blink and fade back in about once a second while the list is scrolled.
- An app's agent pane no longer reloads the whole session list four times after every message; it refreshes only its own row through the new `GET /api/conversations/<id>/row` endpoint.
- Reduce dashboard queue refresh CPU by reusing the full snapshot's encoded rows for later delta checks.
- Slow queue-list downloads no longer hold a shared slot needed by other dashboard background reads.
- The Queues page follows the dashboard theme, including System mode and changes made while either page is open.
- Fixed self-served previews falling back to the remote browser (or a blank
  frame) when the dashboard is reached through the tailnet HTTPS proxy:
  loopback URLs on the bound port now rewrite to a same-origin relative URL
  so the plain iframe path survives mixed-content rules.
- App routines and app builder agents now start on the next Worker fallback route when the worker model is rejected at launch, instead of failing the run.
- Read Savings totals in bounded batches so a busy dashboard can serve other requests while loading the ledger.
- Scheduled source releases keep the tested revision when main advances during the release gate.
- The daily release cuts its WatchTower patch release from a pinned origin revision, so concurrent commits in the shared clone no longer fail the job after CCC ships.
- Decision Inbox scans now load archive records only for live sessions, reducing CPU contention with sidebar loads on large archives.
- Reduced the work needed to render the seven-day conversation sidebar preview.
- Keep the compact seven-day sidebar snapshot when a refresh arrives before the first cache write.
- Reuse unchanged ticket metadata when building the complete seven-day sidebar response.
- Shorten the database lock held during WatchTower refreshes on large ship graphs by indexing ticket resolution edges.
- Page loads with the 7d (or another non-default) sidebar window no longer rebuild the whole list on the request path after each archive update; the list reader now prebuilds every window a browser has used in the last day.
- The All sidebar can reuse packed history after a restart even when hundreds of sessions have aged out of the recent snapshot.
- Avoid full archive scans when the sidebar loads pinned or recently moved sessions and their ancestors.
- Reduce browser work when loading and reloading the full session sidebar by copying archive rows more efficiently.
- An All archive reload can reuse a slow saved snapshot after the server validates it, avoiding an unnecessary full download.
- Retry a briefly locked archive database so sidebar startup can reuse saved row fingerprints. If the lock persists, show the fallback rows and refresh them in the background.
- Read configured Codex accounts once when checking for new sessions and conversation titles in the sidebar.
- Reduce sidebar refresh work by fetching Codex thread details only for threads missing from the archive during the ranked overlay read.
- The conversation sidebar fetches missing Codex titles by row ID after ranking recent threads once, reducing repeated reads from the local thread index.
- Reduce cold sidebar disk reads by covering continuation origins in the local ship index.
- Open pages keep small sidebar updates across a dashboard restart: the restarted list reader answers the previous reader's delta token with only the rows that actually changed, checked against saved row digests, instead of resending the whole 1-7 day list.
- Reduce sidebar list build work by reusing the serialized context snapshots that drive incremental updates.
- Skip redundant family membership scans when the sidebar already contains the complete archive.
- Reduce sidebar load delays by reusing the Codex goal snapshot while its database and write-ahead log remain unchanged.
- Avoid rendering a hidden duplicate of the CI status list during dashboard startup and refreshes.
- Reuse unchanged row data when rebuilding complete sidebar archive responses after small changes.
- Reduce full sidebar archive reloads by reusing rows when a background refresh only changes the order of their top-level fields.
- Reduce cold sidebar processing by reusing field layouts when encoding hot rows.
- Rebuild the seven-day conversation archive in the background when its compressed snapshot no longer matches the rows served by the dashboard.
- Reduce delays opening the full conversation archive when other dashboard work starts during its inventory scan.
- The sidebar no longer downloads the whole session list twice in a row when the server briefly answers a refresh without a change token; the next refresh asks only for what changed.
- Reuse unchanged conversation fingerprints after archive, trash, and lane updates so the sidebar refreshes faster.
- Load the session sidebar faster on slow phone connections: list reads from the conversation reader no longer wait for a CORS preflight round trip first.
- Sidebar list reads reuse their ticket and resume snapshots so the returned rows match the response’s refresh token.
- The recent All-sidebar preview does less timestamp work when enough current sessions are available.
- Build the first All sidebar preview with fewer database lookups for related sessions.
- Reduce sidebar preview work by reusing activity timestamps and session family links during archive selection.
- Reuse the prebuilt All sidebar history snapshot over gzip for browsers connected through a reverse proxy.
- The sidebar list loads faster: reads share a recent process table for Antigravity terminal sessions instead of running a process scan on every read.
- Prepare newly published sidebar history snapshots before the next archive request reads them.
- Reuse row hashes from detached archive refreshes to reduce CPU work on the first full sidebar read.
- Use compact order updates when saving large conversation archives so reordering rows can avoid rewriting the entire browser cache.
- Reduce repeated sidebar archive validation work when continuation topics are unchanged.
- Keep the sidebar's archive cache compatible with the rows retained during a
refresh so reopening the seven-day view can reuse the cached archive.
- Sidebar page loads stay fast after archiving, trashing or moving a session: the list reader rebuilds the cached list right away instead of on the next page load, and picks up archive updates in about a second instead of ~20 s.
- Keep the previous sidebar archive snapshot available across dashboard restarts so saved tabs can refresh with just the changed conversations.
- Reuse the saved sidebar order fingerprint when validating and encoding history updates.
- Reduce conversation sidebar stalls when reading changed archive rows under load.
- Sidebar archive updates reuse hot rows from the validated snapshot and load only the missing rows from disk.
- Reduce sidebar refresh layout work while preserving the visible scroll anchor.
- Reduce the pause after loading All sessions by saving the packed response directly for the next reload.
- Keep the complete archive snapshot on its fast path after startup by capturing all cached title inputs and the selected recent rows.
- A saved All sidebar can reload using the current archive snapshot when its previous validator expires, avoiding an extra disk read after a dashboard restart.
- The sidebar no longer rebuilds the whole 7-day list on page load after a ticket or session change. It shows the last list at once and catches up with a small update right after.
- Skip archive sidebar row hydration when a local topic commit has already superseded the read snapshot.
- Prepare a saved sidebar history base in the background after dashboard startup so the first complete archive view can reuse it.
- Keep the All sidebar on its cached path when the archive is read alongside startup activity.
- Avoid unnecessary sidebar layout measurements while opening the desktop dashboard.
- Prepare continuation topic guards during dashboard startup so the sidebar can reuse them when loading the seven-day archive.
- Concurrent sidebar reads share the ticket-state reload after startup and ticket changes, reducing duplicate work before recent and full rows can appear.
- Reuse the conversation topic cache when a sidebar request has already opened the session index.
- The sidebar keeps its prepared conversation topics through SQLite checkpoints when the topic records are unchanged.
- Retry the compact seven-day sidebar response once when concurrent topic indexing invalidates its snapshot.
- Avoid a redundant sidebar topic scan when a concurrent edit lands before the archive read begins.
- Reuse the sidebar's continuation-topic snapshot after a small archive update commits.
- Reuse the All conversations sidebar's validated archive view after a refresh leaves the rows and their order unchanged.
- Keep the sidebar title cache ready when new untitled transcripts leave the visible titles unchanged.
- Show automatic silence checks with a sender label instead of exposing the transcript delivery header.
- Keep the Investigate button visible and focused while the dashboard refreshes a silent session’s status.
- Release the queue read slot when a client stops reading, so other dashboards can keep polling.
- Place transcript jump controls in their own row so conversation text and the Investigate action stay accessible.
- Delivery follows continuations with available transcripts or live sessions, so removed transcripts no longer intercept incoming messages.
- Identify the mobile voice ticket toggle as a browser preference in its accessibility description.
- The Workers tab shows each listed ticket once while keeping live worker status and newly claimed tickets visible.
- Keep Workers ticket rows compact on tall windows while allowing long lists to scroll.
- Show the full assistant progress note under Working in Compact and Normal conversation views.

## [7.0.0] - 2026-11-21

### Added
- CCC compacts Antigravity CLI conversations at the saved context threshold before sending the next turn. Use `/autocompact` to open the threshold setting.
- Compact Antigravity sessions from the conversation toolbar using the native `/compact` command, with completion confirmed by the session checkpoint.
- Add Gemini 4 Neon to Antigravity model selectors with High, XHigh, Medium, and Low reasoning levels and CLI aliases.
- Apps can explicitly include bounded initial JSON reads with their current HTML, avoiding sequential startup requests while retaining normal refresh APIs and conversation readiness.
- Archive-list performance diagnostics now record cache-key revisions and memory usage so rebuilds can be traced to changing inputs, unversioned snapshots or eviction without recording conversation content.
- Archive list diagnostics now separate elapsed and CPU time for window selection, row projection, title and driver overlays, continuation topics, ticket enrichment, and delta state preparation.
- Dev-clone (main update channel) installs now show an "Update · N commits behind" pill when HEAD is behind origin/main, using a 30-minute git-fetch cache; the update modal shows the behind count and a compare link, and the "…" menu always shows the origin/main sync state.
- Add `ccc spawn --wait` and `ccc run` headless single-turn runner so scheduled jobs and automation scripts automatically follow CCC's saved default session engine, model, and reasoning effort instead of hardcoding `claude -p`.
- Add an opt-in Claude Cloud CI dispatcher that waits for commit-specific test results and keeps existing CI checks active during setup.
- Compact conversations show the latest tool description beneath collapsed tool groups.
- Credential request cards can include an optional reason when denying a request. The requesting CLI shows the reason on stderr.
- Scrolling up in a conversation now keeps the message you asked frozen at the top of the transcript (the first message of the session when no message of yours is loaded). Click it to jump to that message; it clears when you return to the end.
- Added “Locate in session view” to the conversation’s Session actions menu. It opens the session list, scrolls to the matching row, and briefly highlights it.
- Hold the draggable mobile microphone shortcut to record a ticket, then release to review its transcript before submitting. Web recording uses local server transcription; the button remembers its position and dragging cancels capture.
- Added a local On-call illustration where visitors can answer a sample message and follow a ticket through a scripted fix.
- Added a `pt` UTC-to-Pacific time helper with daylight-saving handling, and agent instructions to verify action outcomes before reporting them.
- Load the latest 500 archived sessions, pinned sessions and required ancestors first while the full selected archive loads in the background. Mark search and counts as incomplete until completion, and record initial and full loading times separately.
- The queue dashboard shows separate hourly graphs for Open, Needs input, Awaiting worker, Waiting on other tickets, and Other status over seven days. New snapshots retain status breakdowns; missing historical observations appear as gaps instead of invented zeros.
- Added an opt-in, expiring Linux read-aloud CPU-priority trial with playback leases, automatic restoration, and a local off switch.
- Added `ccc recap --date YYYY-MM-DD --out file.html`: a public-safe HTML recap of one day's agent sessions, commits, and shipped items (with engine/model mix). Paths, prompts, and session names are never included; repo names appear only when passed via `--repo`. Served by `GET /api/recap` (JSON or `format=html`).
- The "⋯ more" menu now has a "Share today's recap" link that opens `/api/recap?format=html` in a new tab.
- Read-only daily release watch distinguishes historical failures and waived runs from timer-triggered success backed by a published release containing the required fix.
- Opt in to response-write timing with a random hexadecimal `X-CCC-Timing` request ID. The matching header and timestamp-only log distinguish backend writes from later delivery delays without recording request content.
- Credential requests include a “View hidden” checkbox to reveal and re-mask the entered value. Submission and page hiding still clear the value and reset visibility.
- Add per-ticket session activity with recorded drivers, message delivery links, hourly inputs and measured tokens. Move inherited ticket lineage into the session graph through an explicit migration, and stop automatic lineage and handoff comments.
- Allow snoozing session-limit popups for seven days per engine in the current browser. Session limits remain available in Settings.
- Session origin now expands beneath the title in the Metadata rail to show launcher, helper purpose, parent navigation, and the evidence behind recorded or inferred attribution. Helper sessions also show their tool and purpose in search and sidebar rows. Missing parent links are explained separately from missing launcher attribution.
- Show the recorded turn initiator and last owner input on session rows and headers, distinguishing people, peer sessions, services, and background wakes.
- Sidebar search stays in the selected tab and accepts `-word` to exclude matching session titles.
- Opt-in response diagnostics on Linux now report incoming socket wait separately from handler and response-write time, without capturing request content.
- Local speech-to-text endpoint for the mobile ticket recorder: `POST /api/ticket-audio/transcribe` and `GET /api/ticket-audio/status`, using local ffmpeg and whisper.cpp (`CCC_WHISPER_MODEL` to pick the model).
- Ticket view: a switch in the sidebar ⋮ menu that folds the All, Features and Small bugs tabs into Workers, where their tickets are listed alongside worker tickets. Available while the idea tickets preview is on.
- Added a live TTS server CPU/load metric (`×/core` and CPU cores used) to the bottom-left host pressure pill and popup panel so text-to-speech synthesis load is directly comparable against overall host CPU load.
- Show a compact worker activity line beneath CI status, grouped by repository, using recent token receipts and reported plan progress rather than idle process counts.

### Changed
- Make the agent-owned next-step label explicitly state that work proceeds without waiting for acknowledgment.
- Share repeated field names in full All archive responses to reduce encoding work and download size.
- App agent panes download archive refresh code when they first use it, reducing the initial conversation script transfer.
- HTTPS app navigations can preload the shared conversation renderer and styles while the server prepares the app page, without changing conversation readiness or controls.
- Dedicated app documents include their canonical startup bridges directly, avoiding extra blocking script requests while preserving shared conversation controls and readiness.
- Reduce repeated app page preparation by caching identical script-policy checks and escaped bootstrap JSON within fixed memory bounds. Current app source, data and conversation tails still determine every response.
- App conversation panes use a dedicated entry with the dashboard’s shared renderer, composer, live state, and controls instead of loading hidden dashboard panels. Shared controllers arrive in one cacheable response, and the pane omits the dashboard scan overlay. Desktop app navigation starts independently and initializes hidden dashboard controls on demand while retaining the open app and its draft. Static page revisions use immediate filesystem notifications on supported local Linux filesystems, with conservative edit checks elsewhere. Conversation extensions share cacheable responses while retaining their original source and initialization phases. Session navigation and ticket detail actions load their canonical controller on demand while retaining live conversation state.
- App agent panes download a smaller version of the shared stylesheet while preserving its rules and controls.
- Reopening an app with identical embedded content reuses its existing document markup, shortening server preparation.
- App pages preload the shared conversation extension bundles while preparing their HTML, reducing cold agent-pane download delays.
- Carry the canonical app kit in local app HTML to avoid a separate startup request, preserving static and dynamic script loaders. Apps with content-security policies or integrity attributes retain the versioned external script.
- App load diagnostics include critical stylesheet and bootstrap downloads, transport sizes and protocol, with server timing on static responses.
- App load diagnostics distinguish page construction and compression time, including CPU work in the isolated reader process.
- Cold app agent panes load their small controls with the conversation document to avoid extra requests.
- Prepare compressed app agent-pane bundles during dashboard startup so a first visit after an update can reuse them.
- Prepare app agent-pane preload links in the page reader to reduce dashboard request contention.
- Reuse HTTP connections for bodyless app and static GETs with framed responses and bounded idle waits, reducing new connection and handler-thread work during app startup. Other routes and methods retain their connection behavior.
- App deep links defer the surrounding dashboard's conversation workspace until you open dashboard controls. The embedded agent pane still loads with the app.
- App shells fetch hidden Settings and board markup when dashboard controls are first used, reducing the initial page payload while preserving the app's document and draft.
- Prepare versioned app assets without scanning the embedded startup data.
- App deep links load the selected app and its agent before the surrounding dashboard assets, using current route and agent details to avoid discovery delays and stale-route reloads.
- Allow explicitly declared startup JSON reads up to 128 KiB per value and 256 KiB combined, retaining the 16-read limit and canonical payloads so medium-sized reads can avoid an extra startup request.
- Decode full conversation archive reads in bounded batches to reduce wait time for older history.
- Full-history sidebar refreshes can reuse unchanged conversation rows and download only the changes.
- Reuse compressed full-history responses when the freshly projected rows still match.
- Concurrent All-history requests for the same snapshot share manifest hashing, reducing repeated work while keeping each tab’s refresh response tied to its own saved rows.
- Reduce sidebar layout work as the archive fills in by skipping reorder animation during preview replacement.
- The archive list now rebuilds at most every 10 minutes instead of every 2 (a build takes about 5 minutes of CPU, so the old gap kept one core busy around the clock). New transcripts still refresh it immediately.
- Reuse the saved sidebar preview during reload while the complete archive is being validated, reducing competing recent-list requests.
- Reduce the cost of merging large archive lists while preserving independent row snapshots and PR metadata.
- Reduce warm sidebar reload work by storing the complete archive cache as JSON text while retaining current server validation and compatibility with older cached snapshots.
- Avoid redundant recent-row requests when a warm sidebar reload already has a complete server-validated response, with bounded fallback for missing, slow, or damaged caches.
- Reduce dashboard contention by reusing attention archive validation between SQLite commits.
- Reuse the Attention feed’s archive index so refreshes spend less time revisiting sessions that cannot produce an attention card.
- Reduce dashboard contention during cross-repository Attention refreshes by skipping sidebar lane projection and leaving transcript metadata saves to the parsers that update it.
- Reuse unchanged attention classifier rows across polls with bounded memory, reducing repeated history parsing while preserving current state and full-history results.
- Skip Git checks for unpushed commits when the Attention feed excludes those items.
- Identify background refresh categories in CPU diagnostics without including repository paths or other request scope values.
- Move periodic runaway-session scans to the background helper to reduce contention with sidebar loading.
- Report a problem: the Send button now says "Sending…" right away instead of "Collecting diagnostics…".
- Reduced dashboard work during Claude session discovery by checking process identity only for PIDs in the session registry.
- Shorten the agent-owned step label to “Doing next” and reduce session-state footer verbosity while preserving completion checks.
- Display tool and generated images in a compact right-hand column inside assistant turns, keeping text and tools flowing on the left without image-height gaps. Narrow conversation panes stack media below the text.
- Move Productivity, System and Throughput below Settings in the desktop avatar menu. Smaller layouts retain their existing shortcuts.
- Desktop Settings now lives in the bottom-left rail avatar menu alongside account controls; phone Settings navigation is unchanged.
- Desktop now shows CI runs, usage left and savings on one header line, matching the phone layout. CI run details open from that line, and the mouse wheel scrolls it when the sidebar is narrow.
- Devin CLI session list refreshes reuse folder and Git root checks for sessions in the same directory.
- Stop scanning large Devin transcripts for commit, push, and pull request indicators once all three indicators are known.
- Speed up session-state footer parsing in conversation discovery while preserving commented footers and visible reply cleanup.
- The last message you scrolled past now sits in the read-aloud row beside the speaker controls, so it no longer floats over the transcript.
- Reduce CPU contention from quota headroom refreshes by skipping expired and superseded observations while rebuilding forecast history.
- Hermes sidebar previews spend less time processing tool-heavy conversations.
- Avoid forced transcript layout when updating hidden speaker controls; position the speech dial when it becomes visible.
- Serve HTML with optional Brotli compression when supported, with cached gzip and uncompressed fallbacks, reducing embedded app shell downloads.
- Report opt-in socket queue timing for reused app and static connections on Linux.
- Speed up full All sidebar responses for local browsers that support Zstandard.
- Reduce dashboard CPU use by skipping the full usage scan once all API-value milestones have been awarded.
- Reduced CPU work when applying archive, trash, and lane settings to packed conversation history.
- Reduce dashboard contention while saving the question-tag index by encoding cache records in small batches.
- Reuse question-list compression when only the question index's scanner status changes.
- Reuse compressed question-tag responses when the questions, ticket decisions, and scan status stay the same.
- Queue worker engine/model/effort (plus fallback and headroom) now lives in the single queue settings dialog: a "Runs on" line and top-used combo chips replace the separate worker-settings editor, with full model/effort pickers under Custom.
- Queue workers use WatchTower claim-time related-work lookup instead of checking a generic drain prompt at spawn; concrete session goals keep the shipped warning.
- Read-aloud diagnostics now identify the phases of slow sidebar renders, including DOM replacement and action updates.
- Pause automatic session-list redraws during read-aloud, with a visible Refresh control; navigation and urgent lifecycle updates remain live, and updates catch up when reading stops.
- Conversation replay only types messages you wrote in the composer. Injected briefs, lane reports, task notifications and worker messages now slide in whole instead of being typed out keystroke by keystroke.
- Repository rankings reuse parsed dates across transcripts to reduce dashboard CPU during refreshes.
- Reduced repository picker refresh work by checking each transcript's file type and cache freshness in one filesystem read.
- Reduced the cold-start work needed to find repository logos in Settings and the conversation sidebar.
- Session-row three-dot menu now opens as a normal dropdown with text labels, anchored to the dots, instead of an icon strip covering the row.
- Put Archive first in the sidebar session row's actions menu.
- Replace the session row hover speaker with a pop-out button that opens the session in its own window.
- Session limit notices show session titles, status and last activity, open the engine/model/effort continuation picker with a saved fallback suggestion, and can be hidden and reopened without dismissing recovery actions.
- Show ranked model shortcuts before detailed dropdowns, with engine account selection inside the model Change controls instead of the folder area.
- Share repository usage scans across tabs that open the dashboard at the same time.
- Stop reading packed sidebar history when a disconnected dashboard request has no other reader waiting for it.
- The All conversations sidebar batches archive order reads to reduce delays when the dashboard is busy.
- Load the All sidebar preview from archive indexes and reuse packed cold rows for the complete list while applying current session and lifecycle updates.
- Reduce compression delay for changing conversation-list responses while keeping Brotli transfer sizes close to the previous setting.
- Reduce cold archive sidebar projection work by avoiding JSON escaping when estimating cached row sizes.
- Full sidebar responses spend less time on Brotli compression.
- Sidebar refreshes transfer fewer bytes when the session order stays the same.
- Download full conversation history alongside recent sessions, while preserving their first paint and the incomplete-search notice until history finishes.
- The Sessions sidebar resolves browser-stored family links once per render to reduce grouping time.
- Full sidebar loads reuse the same row layout when computing the delta manifest and encoding the response.
- Reduce All conversations reload transfers when a few sessions change the saved sidebar order.
- Reuse recently decoded archive history when reloading the All sidebar against the same stored snapshot.
- The All sidebar reuses decoded history rows whose Archive, Trash, and lane settings are already current.
- Sidebar archive responses spend less time assembling and reusing encoded rows.
- Reuse sidebar eligibility and utility checks within each render, and avoid rebuilding container type tuples while projecting archive rows.
- Reuse unchanged archive pages when a new snapshot arrives during a sidebar reload.
- Reduce repeated browser preference reads while counting and filtering large session lists.
- Reloading the All sessions sidebar can reuse prepared history for longer after a slow list load.
- Save sidebar previews faster when their size budget is nearly full, preserving the same cached sessions and family context.
- Reduce cold archive preview cleanup by stopping once enough plain text is available, preserving link captions and displayed previews.
- Reuse the decoded All sidebar history when a few live overrides disappear, reading only the newly exposed stored rows.
- Keep the prepared conversation archive available for an immediate reload after a complete sidebar load.
- Avoid unnecessary sidebar layout measurements when sessions retain their relative order, while preserving reorder animations.
- Refined sidebar repository/project group headers with a borderless sticky layout, aligned geometric disclosure chevron, crisp 18px repository emblem, integrated count pill, subtle trailing hairline, and hover/focus-revealed action bar for light, dark, and narrow sidebar layouts.
- Reuse unchanged scalar fields when rebuilding sidebar lists, while refreshing live metadata and isolating mutable row contents.
- Reduce cold sidebar projection overhead by sizing cached metadata without tracking object references.
- Overlapping initial and full sidebar reads share their live source scan without retaining results between polls or delaying explicit freshness requests.
- Reuse session IDs from unchanged spawn logs so live sidebar updates do less repeated work.
- Reduced sidebar topic processing for sessions without continuation ancestry.
- Keep cached sidebar continuation topics across unrelated title metadata updates so a small refresh does less work on the next full read.
- Silent sessions now receive one automatic “?” after five minutes without activity. Investigate appears after another five minutes without a response, with checks protected against repeated status updates and browser reloads.
- Queue worker settings are now one short screen: current route on top, engine/model/effort pickers, fallback options under "More options", and a single Save (no more Override / Follow default / Preview steps).
- Normal transcript view keeps one stable Working heading while the latest thought or command description updates below it. Expand it to inspect the full history; questions and approvals remain visible.
- Reduce dashboard CPU use while saving cached transcript statistics.
- Reduce CPU use during usage stats and repository ranking refreshes by skipping transcript records that cannot contribute a user or assistant turn.
- Open System on the Status tab by default, with service checks starting immediately.
- System Health shows resource and process measurements directly; configuration checks remain in Settings, with setup links and explanatory prose removed from Health.
- Consecutive thoughts share one stable Thinking row with a two-line preview of the latest thought. Expand the row to read the full latest thought; replies and tool calls start a new activity.
- Reuse ticket inheritance projections when session graph writes change only activity, while still refreshing for new lineage and ticket membership.
- In the Workers tab, clicking a ticket name opens its session, including tickets with several sessions; the count button still shows the rest.
- Reduce archive list work by checking ticket eligibility before parsing session provenance. Eligible helper sessions remain excluded from ticket filing and inheritance.
- Keep recent session rows in memory and older history in a transactional per-row store, preserving pinned sessions and topic parents. Forward cache-version changes retain usable rows while detached refresh runs; empty and freshness-requested archive HTTP reads no longer wait for a full transcript rebuild.
- Session search and recall now retrieve and boost parent sessions with multiple topic-matching children, using bounded relevance evidence rather than total family size. Explicit query syntax keeps exact-match behavior.
- Reuse sidebar continuation topics when a known root still has no title, while checking for newly available titles.
- Prepare browser voice after the embedded conversation's first paint so audio setup does not delay its content and composer.
- Simplified Voice & sound settings: keep the read-aloud voice and phone shortcut visible, and expand live calls, dictation, offline voices, or Car Mode only when needed.
- The floating mobile Hold button is now off by default, with a Voice ticket button switch in Settings to enable it for this browser.
- WatchTower command chips show ticket references, including references returned by filing and claiming commands, and queue names for queue-wide actions.
- Workers rows now fit in two lines (ticket, then question and answers), so a screen shows about three times as many tickets; a test keeps them inside that height budget.
- Working activity previews now end with three dots as commands and thoughts replace one another.

### Removed
- Removed the redundant Session search entry from More actions; the search box and keyboard shortcuts remain available.
- Remove the experimental managed-daemon restart controller and proof harness. The existing restart gate continues to refuse restarts while Codex threads are loaded or active.
- Removed the dormant `/api/outcomes` API, `ccc spawn --outcome-id`, and outcome-specific spawn context, inheritance and association. Spawn requests containing `outcome_id` now return 400. This breaking API/CLI removal raises the version to 6.0.0; ordinary session, decision and queue contracts remain unchanged.
- Remove Sol 6.1, Gemini 4 Argon, Gemini 3.8 Flash, and Gemini 3.1 Pro from model pickers and recent shortcuts.
- Browser voice is the English read-aloud default. Remove server speech synthesis, audio clip caching, prefetch and cache diagnostics; retain device voice fallback, playback controls and dictation. Server TTS and offline voice-install API endpoints are removed in version 7.
- Remove the per-session repository chip and the “no edits” badge to reduce clutter on session cards.
- Remove the floating Session limits counter from the top-right corner of the dashboard.
- Remove repeated “Where this applies” disclosures from settings and contextual dialogs while preserving control descriptions and reset safeguards.

### Fixed
- Stop building an All sidebar refresh when the local dashboard that requested it disconnects, while finishing shared work for tabs that are still waiting.
- Stop preparing the full sidebar history when an opted-in refresh is abandoned, freeing capacity for the next load.
- Avoid scanning historical spawn markers when filling a newly attached ACP session into the sidebar; read only that session's attribution marker.
- Read recent activity from the end of the log so dashboard polls stay responsive as the log grows.
- Model advisor no longer re-applies its pick on every composer render: auto-selection applies once, and a pick that later becomes ineligible shows a "Use <model>" suggestion instead of silently spawning a different engine.
- Keep the full All sidebar snapshot available for reload when a live refresh arrives before the first browser save.
- Keep full All-session sidebar snapshots in the browser cache so reloads can validate a small update instead of downloading the entire list again.
- Allow compact requests to proceed after finished Antigravity turns on macOS by using portable process checks and verifying conversation identity before stopping lingering CLI processes.
- Refresh Antigravity's context meter after compaction using its native rebuilt-context estimate; show a pending measurement instead of a stale pre-compaction count when no estimate is available.
- Release queued Antigravity messages promptly when workspace trust blocks automatic compaction, and keep follow-ups in order on the Antigravity queue.
- Show explicit Antigravity reply choices on settled session rows and keep unticketed decisions visible in All.
- Antigravity Compact recognizes the Linux CLI readiness footer, so it starts compaction instead of waiting at an idle terminal until timeout.
- Antigravity Compact now runs the native command in an invisible terminal. Headless prompt replies can no longer masquerade as a completed compaction; completion requires a fresh transcript checkpoint.
- Group native Antigravity subagent sessions beneath their recorded parent and show the role assigned at launch.
- Antigravity follow-ups can resume after a quiet stream saves its final response without reporting turn completion.
- Antigravity sidebar updates skip trajectory token accounting, leaving token counts available in the conversation pane.
- Antigravity conversations now offer `/compact` in the composer's slash command menu.
- Antigravity opens its native conversation as soon as CCC finds it and shows separate timings for process launch, first activity, and the first visible reply.
- Antigravity sessions started directly in a terminal now appear as live in the dashboard, including plain `agy` launches without a conversation argument.
- Show the complete saved Antigravity thinking text in conversation transcripts.
- An app's agent pane now follows its agent into the newest continued session (for example after switching engines), instead of reopening the original one.
- Shared apps: when no agent program is installed, the app's agent pane now says to install Claude Code and links to it, instead of showing a command-line error.
- App agent panes load their transcript alongside the shared renderer, skip hidden dashboard resources, and show a usable saved conversation while refreshing.
- App agent sidebars and agent routines now follow the default worker engine, model, effort and context window instead of the separate new-session defaults. New agents read the latest settings; existing conversations are preserved.
- Start standard local apps and their conversation panes from canonical HTML supplied in the first response, removing successive child document requests while preserving URLs, reloads, drafts and normal navigation fallbacks.
- Skip transcript and engine resolution while preparing an app page when no cached transcript could be embedded; existing cached transcripts retain their freshness checks.
- Deliver app extension preload links with the final document headers too, preventing their downloads from queuing ahead of the page on HTTP/2 connections.
- Carry eligible validated conversation reads with the app's initial document, preserving the shared renderer, composer initialization, live stream cursor and normal read fallback. Restore live transcript updates in the native entry by sharing file-cache invalidation with the dashboard.
- Keep issue details, pull request summaries, and issue composer actions available in app conversations through the dashboard's shared controller, loaded when needed.
- Opening straight into an app no longer freezes it for a second or more while the dashboard behind it starts up: the hidden session list, the last conversation and the settings scan now load when you leave the app.
- Opening an app (for example Ski) no longer freezes while the dashboard behind it keeps working: the session list hidden under an open app is not rebuilt by background refreshes until you leave the app, its queue digest is skipped there, and a toolbar layout check that ran on every change now runs once per frame.
- Prepare app shells, app pages and their conversation embeds in the existing isolated reader so busy dashboard work does not contend with their HTML builders; retain the same templates and foreground fallback.
- Reuse unchanged app-shell and agent-page transforms, asset stamps, and compressed HTML across navigations. Template, asset, and app metadata edits still take effect immediately, and browser HTML caching remains disabled.
- App agent panes open without waiting for the dashboard’s archive startup script.
- Start the app agent pane once its markup is parsed so a slow optional extension download cannot hold up the transcript and composer.
- Keep the current agent-pane bundles in the dashboard’s disk cache so ordinary asset traffic does not force a cold reload to compress them again.
- Start large app bundles from the final response's preload headers so early downloads do not delay the document headers on shared HTTP/2 connections. Smaller extension bundles still preload during page preparation.
- Keep app data, routine, and individual conversation reads on reusable HTTP connections so subsequent app loads can avoid repeated connection setup.
- App deep links start their content before the surrounding dashboard, and agent panes skip hidden dashboard markup while retaining the shared conversation, composer and dialogs.
- App load times now count the whole wait. On a link to an open app the dashboard page loads first, and that time was left out, so `ccc app speed` read up to a few seconds faster than what someone actually waited. Each sample also records that lead as `shell_lead_ms`.
- `ccc app speed` keeps app load and freeze history on busy machines: these samples were dropping out of the summary after an hour or two.
- Reduce repeated filesystem checks when loading an app's declared startup data, while retaining current values, file size limits and path validation.
- Move background ticket-list reconstruction outside the dashboard interpreter so it competes less with app startup requests.
- Full archive list builders now read row templates in one batch, reducing cache-lock contention between concurrent readers while preserving current row data and cache limits.
- Reduce archive snapshot persistence work by encoding conversation rows in bounded batches while preserving atomic cache publication.
- Share matching archive delta response builds across overlapping dashboard reads, reducing duplicate projection and compression work while keeping explicit fresh reads independent.
- Save small sidebar archive updates without rewriting the browser's complete archive snapshot.
- Read early archive replies while the app initializes, allowing validated full results to replace redundant preview work while preserving cancellation timings and incomplete-result cues.
- Start the complete archive read during page boot even without a saved response, while retaining the recent-session preview and server validation.
- Reuse unchanged archive encoding chunks across snapshot refreshes to reduce full sidebar response CPU time while preserving fresh live rows.
- Keep unchanged session archive encoding chunks reusable when sessions are added, removed, or reordered, reducing work rebuilding full sidebar responses.
- Start loading full session history while the recent-session preview paints, reducing archive wait without delaying the preview's paint for full-response processing.
- Reduce cold session-list projection work by reusing field layouts within each request, preserving archive contents and metadata freshness.
- Reuse recent sidebar selection work while keeping time-window boundaries and live row state current.
- Reduce the time spent classifying session lanes when loading a large conversation archive.
- Reuse transcript lineage checks and persist Codex-only metadata updates across archive refresh workers, reducing repeated transcript reads.
- Reuse archive projections when live sessions change recency order, preserving fresh timestamps, window membership, and response order. Skip empty recency fields when selecting archive windows.
- Reuse encoded archive rows when live sessions only advance their timestamps, while keeping full-window membership, ticket processing, and live fields fresh.
- Reduce cold session-list work by skipping state-footer parsing for replies that have no state footer.
- Keep existing conversation rows available with unknown driver metadata while refreshed subagent attribution is rebuilt after an upgrade.
- Reduce repeated text processing when checking archived sessions for unanswered questions.
- Skip expensive terminal-session metadata construction when the live Claude registry has no eligible sessions missing from the archive.
- Reuse a bounded complete archive snapshot for conditional reloads, validating it with the server before showing the archive as complete.
- Reuse compressed archive sections when only live timestamps change, while preserving fresh metadata and complete conversation rows.
- Restore reused archive projections faster while preserving fresh live fields and isolated mutable rows.
- Large full-history reads preserve the cached conversation rows used by shorter archive windows.
- Reuse unchanged archive encoding chunks when live ticket updates change a session row, preserving current ticket data without recompressing the full list.
- Keep remote ticket title refreshes in the dashboard instead of blocking every detached archive rebuild on remote queues.
- Reduce archive refresh stalls by reusing unchanged row templates across snapshots, batching continuation topic persistence, and sharing title-marker scans across concurrent requests.
- Defer automatic browser voice preparation until the full session sidebar has painted, keeping audio and model setup out of archive startup. Explicit voice requests still start immediately.
- Avoid repeated JSON encoder setup and temporary byte copies when accounting for cold archive rows in the bounded cache.
- Reduce dashboard contention when selecting recent and active conversations from archive snapshots.
- Ticket detail views return to the queue while WatchTower closes the ticket. The dashboard reports the confirmed result, prevents repeat submissions while a close is pending, and keeps the resolution draft if the close cannot be confirmed.
- Reduce background attention-feed work by reading compact classifier inputs instead of complete historical session bodies, while preserving historical items and current live state.
- Reduce background dashboard work by skipping question scoring for ended sessions in the attention feed.
- Reduce background attention-feed copying and duplicate index scans while preserving complete history, freshness checks and isolated results.
- Remove the permanent selected-looking highlight from the Auto-fix rail action while retaining hover and keyboard-focus feedback.
- Opening the conversation list no longer backfills idea tickets. New idea tickets use launch provenance to exclude automated sessions.
- Reduce default local speech inference parallelism and CPU spent saving ticket display snapshots.
- Queued background dashboard reads sleep until a slot opens or a restart begins, reducing CPU use when many reads are waiting.
- Serialize expensive dashboard cache refreshes and coalesce ticket-list prewarms so simultaneous background scans do not crowd out page requests.
- Overlapping Background Runs requests share a single scan, reducing dashboard contention when several tabs refresh together.
- Run the diagnostic worker import fingerprint in the existing background helper so cold maintenance checks do not block dashboard requests with Python import scanning. Disabled or older helpers retain the local fallback and existing restart decisions.
- Reduce dashboard slowdown during recall embedding backfill by finding pending sessions through the row index and loading only the next batch of documents.
- The top Claude Command Center title no longer opens GitHub when tapped or clicked.
- Session briefs use repository paths from the background index instead of scanning every local clone, avoiding slow lookups and CLI timeouts while indexing.
- Browser read-aloud highlighting now follows phrase audio boundaries and measured speaking pace, preventing timing drift across long reads while keeping audio streaming immediately.
- Let cached sidebar rows paint before a ready full archive replaces them during reload. Automatic full loading and incomplete-search notices remain unchanged.
- Cancelled dashboard restarts resume their worker queue without releasing a newer drain owned by another operation.
- Honor simple session-list limits before decoding historical row bodies, preserving lifecycle filters, live updates, response fields, and compatibility aliases while reducing background polling work.
- Keep the default sessions census warm between CLI calls, so an occasional caller can use completed results instead of restarting an expired refresh.
- Reduce dashboard contention by reusing unchanged project directory listings when the session census looks up transcripts.
- Avoid repeated transcript searches for missing session identities so session census refreshes stay available on large installations.
- Keep child lanes and earlier continuation sessions attached to visible topics when narrowing the sidebar time window.
- CI status shows distinct Claude Cloud, GitHub-hosted, and self-hosted icons and labels. Cloud runs show an indeterminate status instead of treating result-receiver steps as test progress.
- CI runner setup and status controls now have accurate action scope guidance in Settings.
- Avoid fetching the Codex worker's complete thread-state map when reading a cached Claude conversation; retain invalidation for queued inputs and discovered Codex state or captures.
- Fixed occasional session-listing failures for narrow `ccc sessions --since` windows by reusing the warm default census while preserving the requested time filter.
- Session CLI timeouts now check dashboard health and report warming or busy state with elapsed time, while preserving uncertainty when health is unavailable.
- Keep Claude Cloud attribution on completed workflows that explicitly mark their result-verification jobs with `CI compute: Claude Cloud`; skipped markers retain native runner attribution.
- Codex sessions whose turn was interrupted or aborted no longer keep showing as working; a late end-of-turn receipt from another turn cannot mark a newer active turn idle.
- Keep Codex compaction progress in one card and queue typed follow-ups, including “continue”, during compaction.
- Keep Codex follow-ups in the durable input queue when they arrive during a dashboard compaction.
- Reduce peer-message acknowledgment delays while the Codex stuck-session counter refreshes by batching thread metadata and skipping fresh transcript reads, without limiting candidate coverage.
- Report native Codex goal failures without a success banner, and keep confirmed goals current in the sidebar.
- Claude helpers launched by Codex retain their parent session at startup, so short-lived helpers show parent navigation even after they exit.
- Keep Codex replies in transcript order when a later live answer arrives before earlier saved messages, while preserving reply actions and expanded tool groups.
- Avoid parsing Codex tool activity when resolving the working directory for peer messages, preserving the latest complete turn context.
- Persist validated Codex parser cursors across archive workers so growing rollouts read appended records instead of their entire history.
- The session list refreshes much faster on machines with many Codex sessions: unchanged Codex sessions are no longer re-read on every refresh.
- Batch Codex thread schema reads to reduce sidebar delays while sessions update.
- Reduce duplicate transcript reads when loading live Codex replies in the sidebar.
- Worker restarts no longer abort live Codex turns. Every path that stops the worker refuses while a Codex turn could be running, or while that cannot be checked. This covers the `run.sh` stale-code roll, its compatibility retire and unit restart, `--install-service`, the maintenance roll, `/api/restart/worker` and `/api/restart/all`. Each path first freezes Codex admissions. It then asks the Codex app-server which threads it has loaded, and goes ahead only when none are loaded and no CCC request is unanswered. It checks again as the last step before stopping the worker. A long-silent turn never stops counting. A worker started before this change cannot report its turns, so its restart is deferred. Pass `{"allow_codex_interrupt": true}` to `/api/restart*` to restart it anyway.
- Codex progress now reads wake acknowledgments from the worker's shared ledger, so accepted turns show as thinking instead of remaining on “Waiting for delivery.” Earlier turns cannot falsely acknowledge a newer send.
- Reduce cold sidebar topic lookup work when loading large metadata archives.
- Collapsed child-session groups defer building hidden rows until opened, preserving lane counts, saved expansion, and keyboard focus while reducing archive rendering work.
- Build rows in collapsed session sections when opened, preserving counts, family deduplication, saved expansion, search visibility, and keyboard focus.
- Routine combined restarts let the dashboard update when Codex delays the worker restart. The worker releases unused, saved Codex subscriptions through native idle cleanup and keeps the live-turn safety check. Server Status flags restart requests that keep retrying.
- Combine read-aloud controls with the visible conversation header and remove redundant driver attribution from header titles.
- Live worker rows now use a compact two-line layout with their current ticket title, activity state, and a session link on the title.
- Compact tool summaries now reveal grouped tool rows in one action, and standalone tool groups retain a single disclosure.
- Complete sidebar row pools skip redundant continuation-chain traversal while preserving row order and parent restoration for filtered lists.
- Keep the repository name visible when composer paths are truncated and simplify the Codex account label to “Primary”.
- Eliminated multi-hundred-millisecond composer keystroke stalls by stopping a self-triggering Workers recent-work sidebar render loop, deferring background sidebar and queue-board rebuilds while typing, skipping layout-forcing single-line textarea autosize reflows, and fast-pathing body mutation observers.
- Composer terminal and headless retries preserve the original message and quoted reply, and failed sends restore the pending quote.
- Concurrent dashboard tabs share a transcript scan when loading the same conversation's Files panel.
- Share the first session inventory read across concurrent peer requests so it does not slow other dashboard requests after startup.
- Conditional sends to an older session reuse its existing continuation, including before transcript indexing catches up, instead of starting parallel successors. Preserve normal message delivery, queue controls and sender attribution.
- Keep the predecessor composer's Continued label and newer-session link consistent when a continuation moves between live and archived sessions.
- Keep the Continue in a new session model dropdown in sync with the New Session catalog, even when the catalog loads after the dialog opens.
- Bound conditional-send preflight to indexed session metadata and a small transcript tail, retain current context and successor routing, and refuse conditional delivery when usage is unknown.
- Session titles for vague takeover requests now use the conversation's actual task. Regenerating a title also replaces the saved live title, so the old name cannot reappear on the next turn.
- Continuation rows avoid repeating a topic already present in their name when hyphens and spaces differ.
- App agent panes now finish loading conversations containing uncached turns instead of stopping with a diagnostic logging error.
- Right-align incoming agent reports and compact conversation messages, with clearer blue user bubbles and green report backgrounds on light conversation palettes. Preserve message wrapping and image-report layout when mirrored in the header.
- Wide Markdown tables in conversations now scroll horizontally to reveal every column.
- Keep conversations following the latest message when images finish loading, content folds, or the composer changes height, while preserving intentional scrolling into history.
- Pause archive-list reads while an app covers the dashboard; returning to Sessions resumes the list without losing the conversation draft.
- Keep dashboard requests moving when CPU accounting samples many live threads.
- Show pending credential requests while the dashboard loads so short-lived requests can be answered before they expire.
- Prepare the dashboard script’s compressed response during startup so the first sidebar visit can reuse it.
- Dashboard-only restarts preserve the running execution worker when pulling new code.
- Dashboard lifecycle events now retain restart callers, reasons, uptime, process and service memory evidence, with a systemd post-stop hook for OOM and forced termination.
- Space optional dashboard startup reads, serve CI and model discovery from snapshots while refreshing, and batch remaining decision and session-index reads.
- New dashboard tabs avoid repeating the archive list read for events that predate the page.
- Decision inbox reports and owner actions are preserved when background analysis and incoming reports overlap; simultaneous reports share source deduplication and stable decision references.
- Remove Steer from already-delivered transcript messages while retaining queued-message steering.
- Keep message forwarding responsive during session-index updates by reading committed continuation lineage without running schema migrations or corpus refreshes on the delivery path.
- Restore the browser demo's visible session list and interactive guided decisions in fresh builds, while preserving saved layout choices.
- Avoid repeated transcript scans for Desktop sidebar visibility when no Desktop metadata destination exists; retries still recover when Desktop becomes available.
- Reduce conversation sidebar contention during Devin CLI discovery by reading small session lists in one batch and reusing unchanged session lock contents.
- Reduce sidebar loading work by reading the latest meaningful Devin replay event before parsing its session state.
- Ticket activity now includes recorded Devin CLI inputs, with missing token usage accurately shown as unobserved.
- Queue signed macOS assets for source-only releases and retry them independently of daily release waivers. Backfills use isolated tag builds, preserve newer Sparkle updates, and recover from interrupted uploads or appcast pushes.
- Automatic Codex messages held during a dashboard restart now retain normal queued delivery when the original turn has ended, without retrying uncertain sends or overriding explicit queued-message steering.
- Rebuild saved conversation rows when upgrading to turn-driver badges, and keep saved sidebar responses scoped to the current row schema so existing sessions receive their driver metadata.
- Keep the saved conversation list available while new turn-driver metadata is rebuilt; old provenance stays explicitly unknown until it is observed.
- Show saved or recent session titles before dashboard startup finishes, with an updating notice and direct conversation links while the full archive loads automatically.
- An empty orchestration map no longer forces dashboard layout while clearing stale nodes and edges.
- Keep engine icons recognizable in light mode with theme-aware colors and solid, legible corner badges that do not fade with model cost.
- Reduce dashboard contention while indexing conversation files by skipping ordinary text faster without changing which paths are recognized.
- Finished sessions no longer regain a stale Working badge when the archive list redraws after a live status refresh.
- Surface the fleet limit banner when an engine account hits its usage wall: `fleet-limit` was implemented but never added to the pop-up allow-list, so stopped sessions stayed silent on the dashboard. Codex limit stops now also read the real reset time Codex prints inside the error ("try again at …") instead of guessing a 5-hour window, and stale cached estimates are re-derived.
- Reduced dashboard load from fleet limit details by looking up requested sessions in one batch.
- Folder previews now display text reports, logs, and JSON safely, including a working full-screen view.
- Avoid a full dashboard garbage-collection pause when that dashboard is about to restart and replace its heap.
- Gemini sessions through Antigravity show current thinking in the session list while working, including thought-only updates, without replacing completed answers.
- Finish in-flight requests before service shutdown or Ctrl+C, and cancel busy in-place restarts instead of dropping requests.
- Keep ACP agents alive after their launching request ends on Linux, open accepted Grok sessions immediately, and apply the selected reasoning effort correctly.
- CCC-spawned Grok sessions keep their recorded approval mode when they reconnect. Native sessions and sessions without a recognized approval mode continue to prompt.
- Translate versioned Claude model aliases from saved defaults and explicit model flags when running `ccc run`.
- Retire an exhausted headless Claude process when a different model is queued, preserving active turns and applying the choice on the next submitted message. Fix the duplicate “next” in the pending model label.
- Restore the dashboard's plan headroom response on installations without the optional spend integration.
- Keep automatic loop checks and temporary review calls in Other even when they inherit a ticket or parent session; preserve ordinary reviewer lanes.
- Allow hiding scheduled-resume session notices without cancelling the scheduled resume. Hidden notices stay dismissed across reloads and reappear when the session's limit or resume state changes.
- Keep a small reserve of connection workers ready so busy dashboard traffic does not make the accept loop wait for a new thread, while preserving concurrent streams and graceful shutdown.
- Idle sessions with a scoped, reversible agent repair offer a transcript-checked Fix issue action limited to that first step.
- Interrupt approval prompts now link to the affected conversation so it can be inspected before approving or dismissing recovery.
- Reopening a newly landed Claude session now uses its real transcript immediately, even while the archive list is catching up. Resolved spawn cards no longer open an empty transcript or keep background refresh paused.
- Speed up session message acknowledgments on Linux by reading process working directories and parent chains from procfs instead of launching a command for each lookup.
- Reduce conversation-list transfer sizes with optional cached Brotli compression, preserving gzip and uncompressed fallbacks.
- Keep conversation-list caching and incremental updates active when older pinned sessions or topic parents are included.
- Keep the live-only session census warm after first use so occasional HTTP callers do not repeatedly receive refreshing responses.
- Reuse the warm session census for `ccc sessions --live`, avoiding spurious refresh errors between calls while preserving older live sessions and explicit time filters.
- Avoid parsing unrelated agents' full prompts during Antigravity live-session discovery, reducing repeated sidebar status work.
- Live-session status now shares a bounded worker-read budget when reconciling dashboard-owned sessions after a helper reply, preventing repeated worker timeouts from stalling the snapshot. Aggregate phase timings identify any remaining reconciliation delays.
- Fixed live session rows losing their current work explanation after Codex coordination events.
- Live sidebar updates now batch row-action geometry checks after their content updates, reducing repeated layouts during read-aloud while keeping status changes immediate.
- Bound worker queries during live-status refreshes so a busy Codex worker cannot stall the sidebar's status build for several seconds. Action requests retain their normal deadlines.
- Live assistant replies now finish their word reveal within a brief 600 ms animation, catching up after delayed frames instead of making long answers crawl word by word.
- Workers view: a live worker now shows the ticket it claimed straight away, instead of "no listed ticket" next to the same ticket still marked Open while the full ticket list catches up on a busy machine.
- Run maintenance helpers and archive startup at lower CPU priority while preserving interactive live-status priority.
- Support immutable Python worker/control bootstrap with pinned dependency source, explicit kernel identity visibility, and a shared custom state directory; native execution remains disabled in these profiles.
- The mobile session-list header now slides gradually into the top as you scroll, pauses with your gesture, and returns progressively when scrolling back.
- Made "Load earlier messages" on phones about five times faster: the page no longer re-styles the hidden session list and the whole document on every update while you read a conversation.
- Restore the microphone position after mobile navigation finishes measuring, and open ticket drafts without waiting for worker health checks.
- Keep phone transcript jump controls clear of the floating Hold microphone button.
- Hide the session-row pop-out window icon on mobile to leave more room for session content and actions.
- Fix mobile session thumbs-down taps opening the conversation instead of the report editor, and enlarge the report touch target.
- Smooth the phone session list's compact header transition, including interrupted scroll gestures, while preserving native scrolling and reduced-motion preferences.
- Keep the Settings close button below the phone status bar and make it easier to tap.
- Make System Health and restart controls discoverable from the mobile More menu and label the service restart tab explicitly.
- On phones, the last lines of a conversation now scroll clear of the floating jump buttons, and tapping anywhere on the latest Thinking block expands the whole thought (tap again to collapse).
- Keep engine, model and effort adjustments open after choosing a model shortcut. Use compact Primary/Secondary Codex account choices without stretching the account selector.
- Headless Claude model changes now wait for the current turn to finish and replace the old process before delivering the next message. Pending choices are labeled in the model picker and session strip.
- Named idea and small-bug ticket refs keep their numbers in session avatars instead of showing redundant ticket chips.
- Named WatchTower ticket notices retain their readable names while alert grouping, queue routing and delivery supersession use the stable ticket number.
- A sidebar dragged narrow (under 320px) now lays out for its real width: usage rows no longer overlap, New session and Ticket share one line with search below, session titles get the full row, and the footer stays inside the column.
- Narrow (≤1200px) conversations show the status row (branch, context, model) below the composer, matching wide mode.
- Shorten sidebar ticket chips in narrow views (for example, `I-374`), keeping the full reference and session count in their accessible label and tooltip.
- The session sidebar's lane count expands native subagent names and opens their read-only transcripts instead of displaying an inert badge. Conversation opens and streams decode URL-encoded subagent IDs so these transcripts load correctly.
- Opening a session directly now reads its recorded creating client and WatchTower origin ledger, recovering launcher, purpose and parent information even when the session list or CCC launch registry has no entry. Creating-client evidence stays separate from inferred helper identity and missing parent links.
- Collapsed Claude tool groups show purple orchestration chips, including the filed ticket reference, and keep long command and result previews to two lines each. Expand the group to read the full text.
- Avoid rebuilding continuation topics when native session metadata refreshes without changing titles.
- A browser opening the dashboard for the first time now gets its apps in the left rail within a couple of seconds. The app list was held behind the optional startup reads, so the rail showed only Sessions and Queues for about 23 seconds on a busy machine.
- Strip injected host instructions from newly created Codex session titles before shortening them. Truncated instruction-only launch summaries fall back to a useful session name.
- A continued Codex session now joins its origin's ticket right away, so it shows under All and Features without waiting for the full list rebuild.
- Keep the new-session folder shortcuts and path field at full width when an engine account picker is shown, with aligned folder-menu and browse buttons.
- On phones, the Next (↓) button no longer nudges the view a few pixels in one-prompt sessions; it hides when there is no later message of yours, leaving End to jump down.
- On-call accepts named WatchTower ticket references when filing reports and reading automatic decisions.
- Overlapping All-history requests share projection work when they read the same archive snapshot, reducing duplicate work across browser tabs.
- Teammate steering now reaches Claude at the next tool boundary instead of cancelling an active hook with misleading user-stop text. Agents are reminded to report tool denials and cancellations, preserve unknown attribution, and honour real user stops and permission boundaries.
- Keep peer session polls from repeatedly decoding full historical session details by reading a bounded, transactionally current inventory projection with the same live updates and ordering.
- Keep cross-session reports in one quiet, readable container; prevent compact view from clipping report previews or expanded details.
- Queued restarts pick up CLI upgrades before dispatch while preserving the pending request and restart safety checks.
- Pending tasks that explicitly ask to rerun, retry, or resume now offer a **Retry task** chip when they are within scope and reversible. The reply retains prerequisites and approval limits, and requires a fresh transcript check before display and send.
- Attach recurring performance alerts to the existing WatchTower investigation while its fix awaits release.
- Tighten phone session-list spacing and show complete decision questions with expandable saved context before reply choices.
- Phonon retries after a page reload when voice loading or playback fails, instead of permanently switching off the user's browser voice preference.
- Keep disposable plugin checker sessions out of automatic ticket inheritance and lineage comments, preventing unnecessary worker wakeups.
- Text reports stay available as inert folder previews without expanding the OS file opener allow-list.
- Make Last/Previous jump to genuine user messages, skip generated resume text, reveal sticky-hidden requests, and load earlier history when needed.
- Build historical productivity snapshots in the maintenance helper so transcript scans do not compete with dashboard requests for Python execution time.
- Reuse saved transcript metadata when the Productivity helper starts its first refresh.
- Historical productivity scans skip per-session live Codex activity requests,
avoiding unnecessary worker round trips while retaining transcript statistics.
- Speed up Productivity refreshes by resolving each repository alias once per scan.
- Keep optional startup probes queued while the full session archive loads, including when cached or recent rows have already painted. The sidebar stays usable and explicit user actions remain immediate.
- Keep question chips and ticket status available during startup while loading transcript explanations only when a question or its history is opened.
- Keep question-preview chips alongside ticket shortcuts, restoring one-tap access to the original decision context and options.
- Queue history reuses the shared queue snapshot and shows a saved graph immediately on reload while refreshing in the background. Failed refreshes preserve the graph and retry instead of leaving an indefinite loading message.
- Include a newly recorded queue-status observation in the current hourly graph immediately.
- Open a queue's worker settings without resolving every other queue's launch configuration first.
- Reduce CPU wakeups from queued background reads while preserving immediate admission when their slot becomes available and bounded restart draining.
- Keep delayed ticket-save confirmations quiet instead of showing warnings or reopening the composer; confirmed failures still show errors and retries retain their submission key.
- Keep ambiguous request framing on closing connections and exclude idle keep-alive waits from server slow-request logs and CPU wall-time accounting.
- Dock read-aloud controls in the conversation view toolbar so the speaker and speed dial no longer cover messages.
- Worker session headers show a clickable ticket reference beside the task name. Repository portraits stay sharp and retain readable initials when a logo cannot load.
- Keep conversation titles readable in narrow panes by moving read-aloud controls below the session header when they need more room.
- Avoid a redundant saved-sidebar preview render when a complete response for the selected archive window is already ready, while retaining the preview if a full resync fails.
- Recent model shortcuts remain available beside Routine and Deep recommendations, including newly used models missing from saved rankings.
- Fix managed session message attribution, preserve conservative process checks across platforms, and restore release test isolation and version consistency.
- Reuse token-usage aggregates for unchanged Claude transcripts, reducing background CPU work while keeping edits, compaction, overrides, and pricing current.
- Resolve reply routes before synchronous asks and worker delivery; reject unknown return addresses without resuming a session. Sender display labels no longer create unusable reply addresses.
- Reduce peer-message acknowledgment delays under load by serializing reply routes in a single write while preserving atomic updates and rebindable return addresses.
- Session-row reports now return a durable receipt promptly while ticket filing continues in the background. Retrying a saved submission reuses its ticket identity, including after a dashboard restart.
- Keep resource snapshots responsive with large session archives by batching transcript activity, running display scans in the existing live-status helper, and caching completed snapshots for their full lifetime.
- Routine CLI restart requests now merge over 30 minutes, with atomic dispatch reservations to prevent concurrent callers from restarting the dashboard repeatedly. Explicit immediate restarts fulfill matching queued requests while preserving other pending targets.
- Keep best-effort diagnostic logging failures from displaying an unsaved-change warning during restart recovery.
- Restart pauses now resume dispatch automatically after failed worker restarts and automatic worker upgrades, while preserving newer manual pauses. Temporary restart notices explain automatic recovery instead of asking for a Resume click.
- Routine CLI restarts now respect the dashboard's actual start time, including service-manager starts, so queued requests preserve the full warm-up window. Explicit `--now` restarts remain immediate.
- Start restart batching from the observed new dashboard generation so drain and startup delays cannot shorten the warm window; keep queued requests and newer explicit targets intact.
- Dashboard restarts now defer queued background reads with a retry response, so a backlog cannot consume the shutdown drain window. Reads already running and accepted writes still finish.
- Retry dashboard and Queues reads across brief restart outages with a visible recovery notice, and retry writes only when the server confirms they never started.
- Keep queued restarts pending through safety refusals until the server permits a restart, instead of dropping them after ten retries. Other consecutive failures retain their retry limit.
- Restart banners explicitly ask users to wait and explain that messages send automatically; the Resume control stays hidden during automatic restarts.
- The dashboard no longer leaves defunct (zombie) helper processes behind after each in-place restart.
- Keep confirmed continuation buttons stable during transcript refreshes so session descriptions do not repeatedly expand and collapse; retain fresh checks before sending.
- Reuse unchanged root-session metadata when upgrading native subagent attribution, verifying Codex session headers before reusing their metadata so archive refreshes do not unnecessarily reparse the entire transcript history.
- The Runaway card no longer flags sessions that are busy verifying (running tests, checking production): a turn with four or more tool calls now ends a "nothing changing" run.
- Saved sidebar reloads reuse their verified conversation order when only row contents change, reducing the data transferred.
- Avoid scanning the entire Savings claims ledger whenever a transcript changes.
- Reduce background session-scan cache formatting work while retaining atomic persistence and allowing HTTP request threads to run between records.
- Resolve only the selected app on a deep link instead of scanning unrelated app folders. Manifest overrides, disabled apps, and live metadata edits keep their existing behavior.
- Keep System status responsive while WatchTower ticket and queue summaries refresh in the background.
- Sessions with missing launch attribution now show Unknown instead of claiming Terminal. TokenEconomizer and WatchTower model helpers are identified from their working-directory conventions, including older cached sessions; their origin tooltips explain the inference and missing parent evidence.
- Resolve stopped-session names, latest status and activity directly from saved session records and native transcripts, including sessions outside the loaded sidebar page.
- Tighten session list tabs, filters, and section spacing so the first session appears sooner, while preserving phone controls.
- Opening a session no longer jumps the transcript up a few seconds later when earlier messages load in and thinking blocks merge across the page join.
- Reuse known transcript locations for session status and usage reads, and avoid rewriting unchanged subagent graphs during dashboard startup.
- Keep session status polls responsive while aggregate dashboard reads occupy background slots, retaining duplicate-poll serialization and safe restart draining.
- Avoid repeated scans of long text tokens when cleaning image paths from session titles.
- Reduce sidebar refresh CPU spent cleaning whitespace in long session prompts,
while preserving title truncation and image attachment cleanup.
- Skip session-state trailer scans for ordinary text to reduce CPU during session-list rebuilds.
- Report census warmup explicitly in health, share one background census build across startup callers, and return prompt retry guidance while sessions are unavailable instead of holding requests through repeated cold index joins.
- Coalesce settings ownership annotations within each frame and scan nested settings roots once, reducing startup work while retaining accessible descriptions.
- Share concurrent Task-child discovery and short-lived Claude process snapshots so dashboard startup polls do not repeat the same filesystem and process scans.
- Show Claude's descriptive shell-action headlines in conversations while keeping the underlying command expandable.
- Avoid unnecessary sidebar layout measurements when updating session actions or when the Decisions views are inactive.
- Reduce repeated archive scans when refreshing sidebar action and popout controls, while keeping each update current.
- Reuse the archive refresh's successful sidebar paint during startup instead of shaping the same rows again.
- Reduce dashboard CPU use while streaming Codex sidebar previews by copying only the latest turn when the live cursor changes.
- Place the conversation-list collapse arrow next to the sidebar divider.
- Reduce sidebar refresh work by retaining ancestor membership during window selection instead of checking every visible row twice.
- Avoid inspecting Devin replay logs for sessions already present in the sidebar snapshot, while keeping missing sessions' replies and activity current.
- Start the dashboard's recent sidebar request before the main scripts initialize, reuse its response, and include the entire request lifetime in list timing.
- Keep sidebar row controls responsive while checking visible transcript eligibility after the rows first paint.
- Avoid waiting on engine startup locks while collecting sidebar session overlays.
- Reduce sidebar refresh work by skipping ticket-history and title calculations for sessions that cannot be worker helpers.
- The All sidebar reuses decoded history when live sessions appear or replace stored rows, keeping the saved order and showing current session details.
- Reuse static preparation for recently loaded sidebar history rows so refreshes spend less time rebuilding the All list.
- Avoid building hidden Active and Issues session rows while another sidebar tab or search is displayed.
- Existing archives now get the sidebar indexes during a background refresh even when their source files have stayed unchanged.
- Reduce sidebar live-feed CPU by skipping discarded Codex tool formatting while preserving message text and user-turn boundaries.
- Reuse unchanged session-name overrides across sidebar refresh phases while immediately detecting peer renames and preserving isolated mappings for writers.
- Avoid repeated sidebar identity scans while keeping newly started sessions visible across engine overlays.
- Session-list pagination now loads sessions matching the current view, keeps related lanes reachable, and confirms new additions without changing collapsed groups.
- Keep spawned sessions with their loaded parents in startup previews, distinguish loading status from incomplete work, and show a parent link for lanes outside their cluster.
- Prioritize sidebar list reads ahead of optional queued polls while preserving the HTTP/1.1 connection limit and the slot reserved for user actions.
- Limit recent Codex sidebar metadata lookups to visible missing sessions instead of copying the full thread registry on each refresh.
- Avoid measuring archive scroll geometry on unchanged sidebar refreshes while preserving scroll anchors when rows are rebuilt.
- Reuse unchanged archive projections when ticket metadata changes, while refreshing ticket fields and preserving current window membership and delta freshness.
- Keep established continuation topics cached when unrelated session metadata changes, while detecting newly discovered fallback titles.
- Reuse unchanged topic records when new sessions arrive, avoiding repeated archive-wide database reads while preserving continuation and title corrections.
- Reduce sidebar list work by skipping indexed Codex titles for sessions already loaded from the archive.
- The conversation sidebar identifies workers from the live roster and history without fetching whole repositories for worker cards.
- Ticket submissions now retry silently instead of showing repeated confirmation-wait warnings.
- Open a ticket's sole worker session directly from its title or row, without a redundant session/lane disclosure chip.
- Source commit pushes no longer appear Major merely because the question says "publish"; question guidance asks for the actual consequence or missing decision instead of citing an approval rule as its reason.
- A launch handler crash (for example after an on-disk upgrade) now returns a JSON error with a reference instead of a dropped connection showing "Load failed".
- Budget speculative speech preparation under CPU contention; foreground playback bypasses preparation pauses.
- Collect Python stack snapshots with less overhead and stop sampling when the diagnostic client disconnects.
- A failed transcript request from a previous conversation no longer replaces the newly selected conversation with its error.
- Show Open parent on standalone child session rows on desktop as well as phone, so search results retain visible navigation to their parent.
- Starring a session for today keeps its project in one group, with starred topics first, instead of creating a second identical project heading.
- Fixed clean installs and foreground startup failing when Bash expands the worker health check.
- Keep compressed dashboard assets cached across a full page boot, with a byte limit and individual eviction instead of flushing every asset at once.

- Keep ready apps visible while the dashboard finishes loading in the background.
- Serve smaller canonical static assets with optional system Brotli compression, retaining gzip fallback and separate bounded encoding caches.
- Reuse bounded, integrity-checked compressed static assets across dashboard restarts so the first app open does not recompress unchanged scripts and styles.
- Steer and Steer all immediately move pending messages into the conversation while delivery continues in the background, preserving safe queue replacement and visible retry on failure.
- Keep steering messages above the live activity row during transcript refreshes, preventing “Generating…” from jumping above and below them.
- Expose a View structured output disclosure in compact transcripts so schema responses show their actual payload instead of only a tool acknowledgement.
- Explicit dashboard restarts now proceed after the bounded HTTP drain even when handlers are stuck. Disconnected reads no longer hold the drain, and the dashboard and CLI confirm a new server generation before reporting success or show the cancellation reason.
- Keep turn-driver badges compact in session lists, attribute native subagents to their parent sessions, and retain owner-input details in headers and tooltips.
- Taking back a ticket from a continued conversation now cancels its canonical WatchTower supervision and clears stale adoption retries.
- Reuse discovered Task-subagent transcript paths during family polling while keeping live activity checks and copied-transcript recovery fresh.
- Keep Master and background-task tabs above the conversation when using the right status rail, including collapsed and narrow layouts.
- Show terminal Antigravity conversations automatically while the archive snapshot is still refreshing.
- Daily throughput ticket counts run in the existing background helper so scanning every queue does not compete with dashboard archive requests for the Python interpreter.
- Ticket decision Send closes immediately while submission continues in the background, with pending feedback, duplicate-send protection, and saved drafts for unconfirmed answers.
- Answering a ticket from another session's reply chip also sends a visible decision receipt to that conversation. The ticket's worker is notified once, and receipt failures remain distinct from a recorded answer.
- Keep slow ticket saves running once across confirmation retries, and show the queue, ticket preview, elapsed time, and waiting reason while checking their result.
- Ticket confirmation retries and pending warnings show the queue, ticket preview, elapsed time and last check, with plain-language timeout explanations across ticket composers.
- Keep the mobile New queue ticket actions above the on-screen keyboard and add a Hide keyboard button that preserves the draft.
- Ticket details and answers work again for every queue. A local variable in the dashboard's request handler hid the queue engine, so tickets showed as "not found" with a misleading GitHub message.
- Reduce dashboard pauses during ticket refreshes by encoding the saved ticket display cache in the background reader process.
- Ticket decision buttons now use the current theme’s raised surface so reply and plain-English labels remain readable in light mode.
- Ticket submission safely retries interrupted saves and distinguishes pending confirmation from rejection after dashboard restarts.
- Avoid building discarded session rows before rendering ticket lifecycle sections, reducing sidebar refresh work while preserving grouping and collapse controls.
- Avoid rescanning unchanged Claude and Codex transcripts for the conversation activity timeline; transcript edits immediately invalidate the bounded result cache.
- Reuse unchanged saved session titles when unrelated status files change, reducing sidebar refresh work while preserving title additions, replacements, and removals.
- Tool screenshots now stay in a compact image stack beside the reply. Open the stack to browse an animated gallery with zoom and download controls, without stretching the transcript.
- Avoid measuring expanded tool history during conversation startup, and preserve long-result expansion when folded history is opened.
- Avoid resolving newly discovered continuation topics twice during archive loads when the database is unchanged, while preserving concurrent title and ancestry corrections.
- Preserve cached continuation topics across unrelated index updates while refreshing title and ancestry changes.
- Reduce repeated filename parsing when sidebar continuation titles use cached transcript metadata.
- Reduce archive topic-resolution contention by reading continuation records and indexed origins together in bounded, indexed queries.
- Keep the sidebar and Workers steps visible during the guide, and preserve reclaimed engine-column space without shifting task-avatar rows.
- Bare web links after bold labels in conversation messages are clickable.
- Reduce dashboard contention when saving large transcript metadata caches, and prevent concurrent saves from sharing a temporary file.
- Keep open conversations receiving replies when a live stream reconnects during history loading. Resume from the last applied transcript line so delivered messages clear when their transcript entries arrive.
- Interrupted API writes no longer leave a generic “check whether your change was saved” banner. Individual features retain their error handling, and uncertain writes are never automatically repeated.
- Avoid rewriting ticket state and invalidating archive snapshots when takeover status has not changed.
- Fixed the update dialog showing old feature announcements as new changes. Main-channel installs now preview the actual incoming commits, and updates preserve unrelated local work while refusing to overwrite conflicting files.
- `uv run pytest` no longer fails dependency resolution on Python 3.9: the ACP extra is now limited to Python 3.10 and newer.
- Show unlisted workers inside the scrollable Workers list with their identity, activity, and an Open session action, without waiting for conversation history. Only a new process without a registered session is Starting, for at most ten seconds; longer launches show Startup delayed.
- Show clickable chips for tickets currently ready and awaiting a worker directly above the Workers ticket list; omit blocked, deferred, paused, and already claimed work.
- Load voice choices and call settings immediately when Voice settings opens, even while background startup reads are waiting.
- Refresh What’s New with November highlights for update previews, Antigravity controls, ticket activity, Apps, and delivery status. Keep sidebar dates readable in light themes.
- Honor the configured systemd worker restart opt-out after a dashboard-only restart.
- Worker blocker categories now sit inline with their explanation instead of occupying a separate row.
- Clarify that worker activity counts span all queues, group them by queue rather than working folder, and keep every actively working ticket visible beyond the recent-history limit. Live workers without listed tickets appear before ticket history.
- Queue tickets parked for agent follow-up or verification now say "worker follow-up" instead of "awaiting worker", distinguishing them from tickets ready for automatic pickup.
- Worker header now shows every live worker and queue separately from measured token activity, matching the Workers tab when token receipts are unavailable.
- Refresh worker health on heartbeats without rereading the conversation archive when worker rows are unchanged.
- Queue worker launch instructions now appear as a compact disclosure in the conversation. Expand it to read the complete prompt without letting setup boilerplate crowd out the actual work.
- Fixed flickering worker previews while the queue snapshot is loading, keeping session-backed ticket rows at a stable height during live updates.
- Worker restart errors now distinguish confirmed running Codex turns from loaded threads or an unavailable safety check.
- Keep a separate row for every live worker even when its session is grouped under a ticket. Label waiting tickets as queued, show queue staffing in their tooltips, and exclude archived or unconfigured queues from assignment expectations.
- Workers rows open ticket details when no session is attached to the list. Titles support keyboard activation, and row status and context remain clickable without changing session-group expansion.
- Worker session titles now show the current ticket description instead of the generic queue-draining launch prompt, including pane headers.
- Removed misleading token activity counts from the live worker strip; live totals, queue groups, and reported plan progress remain visible.
- Worker decision cards now offer scoped approval chips and submit answers in one tap, with duplicate-tap protection and a fresh-question check. Custom answers remain available.
- Workers now shows the same deferred status as Queues for scheduled tickets instead of a red Open label.
- The Workers tab now shows ticket activity only when a worker or session on the current machine actually participated, instead of mixing in unrelated work from synced queues. Local work remains visible across queues, reassignment, and worker cleanup.
- Workers now show active ticket claims while session details load, avoid counting those workers again as starting, and show elapsed time for the current ticket instead of the entire session.
- Consecutive commands stay in one expandable Working step when hidden empty reasoning entries occur between them.
- Fixed the dead-notify alert parser so notices with a sender header keep their ref, queue and severity.

## [5.46.0] - 2026-11-14

### Added
- Support Primary (Google Cloud) and Secondary (personal Google OAuth) Antigravity accounts across session and worker defaults, the composer, launch policy and previews, CLI/API launches, replies and continuations. Keep credentials separate and preserve each conversation's account.
- App pages can redraw themselves when their files change: `app-kit.js` fires a `ccc:app-changed` event after the agent or a routine edits a file in the app folder, so an app no longer needs a refresh button.
- Routine alerts can also be delivered outside the dashboard through opt-in channels (WhatsApp to your own chat, dry run by default); set up in `app-channels.json`.
- Concierge: describe a new app in one sentence at `POST /api/apps/concierge` and an agent sets it up, asking at most three questions and proposing routines.
- Research apps get a findings feed: add `<script src="/static/app-feed.js" data-app="...">` and a `[data-ccc-feed]` element; routines append cards with `POST /api/apps/feed`.
- An open app page now records any stretch in which it could not respond, so a hang shows up in `ccc app speed` (freezes and the longest one) instead of going unseen. `CCC_PERF_APP_FREEZE_MS` sets how long counts as a freeze (default two seconds).
- Apps get an automatic preview image (preview.png) re-rendered when their files change, so the Apps home can show pictures without live previews.
- Every app page now reports how long it took to become fully ready (content drawn and agent pane showing) against a one-second budget. `ccc app speed` shows the numbers per app, and `CCC_PERF_APP_READY_MS` changes the budget.
- Apps can have an agent and routines: add `app-kit.js` to an app page for a resizable agent pane and routine cards, and declare scheduled script or agent routines in `app.json` (see `docs/applications.md`).
- Default app templates (tracker, research, watch, blank) and one-call app creation: `GET /api/apps/templates` and `POST /api/apps/create`.
- Apps home: a built-in page at the top of the rail with a card for every app (preview, one-line status), a resizable side panel to open an app beside the grid, and a + New app card.
- Show elapsed time beside each CI job and deployment, with a fixed duration for completed runs.
- Add “File as bug for CCC” to error toasts, resume failures, and Simple mode errors, opening an editable report with the error prefilled for private support or public GitHub submission.
- Added Gemini 4 Carbon (High, Medium, Low) to the Antigravity model catalog and picker.
- iMessage channel for app routine alerts: sends to the one configured owner handle via Messages on macOS, or through an ssh host from Linux.
- Routine cards expand to their last 10 runs and can be edited (name, icon, schedule) or deleted; the New routine card sits in the same grid.
- Share an app with someone else: `ccc app install owner/repo` copies an app from a git repository or folder, and `--focus` (or `ccc app focus <id>`) locks CCC to that one app, with a "More" button in the rail to show everything else. `CCC_APP=owner/repo` on the install line does both for a new user. Apps can declare a setup routine that runs once on install and "Try asking" suggestions shown above the agent.
- New ticket popups prefill the IDs of sessions visible in conversation panes as editable context, with the cursor ready for the description above them.
- Show the active repository’s Vercel production deployment alongside CI progress on desktop and phone, with build phases, final outcomes, deployment links and dismissible results.

### Changed
- Apps open much faster: the page draws from a saved copy, the agent pane loads a trimmed conversation view, the app you used last stays loaded in the background so opening or switching back to it is instant, and a page opened straight on an app loads the app before the dashboard behind it.
- Group GitHub CI activity into one compact, expandable row per repository and commit, with shared attribution, overall workflow progress, wall-clock duration, visible failures, and dismissal of completed groups.
- Composer buttons (Esc, Compact, Steer) now move into the + menu when the agent pane is narrow (under 600px) or embedded in an app, not only on touch devices.
- In narrow or app-embedded panes, the info bar (folder path, context meter, model chip) now sits below the composer instead of above it.
- Live session status (working/idle chips) is now built in its own helper process, so a busy or stalled dashboard no longer delays it. If the helper is down or slow, the dashboard builds it itself as before.
- Mobile CI runs share one comma-separated status line. Expand it to inspect individual runs and dismiss completed checks; status updates preserve the expanded view.
- Question history now has a labeled link in the Decisions header. Removed the floating question count button; current counts remain in Decisions and its phone menu entry.
- Move queue worker defaults and the worker fallback/model profile editor from Agents to Queues in Settings.
- Known session IDs in transcript messages now link to named session chips, with a Child label for child sessions.
- Start with a collapsed session sidebar and three setup choices for local agents, automatic issue fixes, and phone access. Open All checks whether engine setup is needed; first-run guides remain available on request.
- Pages open faster: every script and stylesheet is now cached by the browser until it changes, so reloads and the agent pane stop re-fetching 100+ files.
- Move the savings chip beside the plan usage meters and distinguish GitHub-hosted, machine-hosted, mixed, and unverified CI runners with compact icons.
- Workers now shows compact, theme-aware ticket history with a bounded expanded list, keeps time filters above activity, and avoids repeating status labels and section counts. Queue warnings remain visible, and ticket details retain the full work history. Cozy worker rows use tighter typography, and activity labels show the current status without the confusing “Worked” prefix.
- Replace terminal worker sign-offs with the ticket's blocker reason and a compact reason category in Workers. Distinguish owner decisions from worker, dependency, and external waits; show recorded answer choices as drafts in the existing ticket dialog. The queue view shares the same reason categories.
- Let the Workers ticket list fill the tab, hide independent sessions and manual idea/small-bug queues, and show ticket lifecycle statuses with Open in red.
- Refresh ticket descriptions on the same live message stream as their attached sessions, including collapsed tickets, without replacing expanded lanes.
- Workers now combines recent tickets, assigned tickets and worker session groups in compact expandable rows, with live Working/Needs you states and a small updating description. Session and lane clicks open their conversations. Workers without a linked ticket remain accessible as Session entries. Expansion survives reload, and placeholder descriptions are hidden. Time filters sit below the compact rows. Removed the activity heading and warning chips, increased the ticket area's height, and refresh worker data immediately on tab entry.

### Fixed
- Advanced mode uses the app rail at every window width instead of showing the old Coding / Workers / More bottom bar.
- Removed the redundant “Allow screenshot” button and tab-sharing prompt from annotations; selected areas are captured automatically.
- Bulk archive/trash bursts no longer start a new background archive rebuild on every poll (at most one per two minutes, unless a new transcript lands), which stalled the session list for tens of seconds.
- Pages, apps and the agent pane no longer wait seconds for the dashboard while it is busy in the background: database and file reads were being held up to 900 times longer than they need whenever another part of the server was computing. `CCC_THREAD_SWITCH_MS` tunes the fix; `0` turns it off.
- Restore recent CI progress immediately after a browser refresh while live status updates, and retain saved progress if an update fails.
- CI progress identifies GitHub Actions, runner location, trigger, commit, and available agent, worker, and related ticket evidence. Push hooks keep session attribution locally; missing attribution is explicit.
- Fixed unnamed Codex sessions showing a UUID while the sidebar refreshes, and restored automatic titles when Codex leaves its stored prompt empty. Screenshot attachment paths no longer appear in fallback names.
- Codex sessions now include file links and image attachments from messages, custom tool calls, and structured tool results in the Files panel.
- Compact conversation runs keep orchestration chips and a thinking preview visible, reveal thinking before tools, and provide explicit tool and collapse controls.
- Remove the empty spacer between compact composer controls so the message field uses the available width. New-session model selectors stay together on their own row.
- Decision choices use compact rounded rectangles so wrapped labels stay readable in narrow sidebars.
- Show local image previews in the Files tab, alongside uploaded and remote images, while keeping the newest conversation mentions first.
- Inline script previews summarize each script in a command chain instead of copying later scripts into the preview. Full source remains available under View script.
- Completed JSON-only verdict sessions move to Finished without requiring a footer that would break their requested response format. New work and pending questions keep the session active.
- Show “No timer” when mobile CI progress has no elapsed-time information.
- Preserve the CCC logo and gradient title on mobile Home, combine CI hosting/progress/timers, engine usage and savings into one horizontal row, and collapse extra list controls while scrolling. Sessions keep the full screen for reading and composing, with keyboard-aware draft sizing, no mobile Steer button, and jump controls above the composer. Restore responsive swipe-to-archive across session lists, including Simple Home and History, with cancellation, restore and Undo support.
- Start the mobile and narrow-screen composer with one line of input beside the attachment and send controls, while preserving draft growth and wrapping secondary actions.
- On-call home reuses one Vault scan per response, avoiding repeated decryption for every alert and reply choice while refreshing redaction secrets on every request.
- Explicitly opening On-call home gives its data request priority over background dashboard startup reads.
- Peer reports now start collapsed with their status and first summary sentence; expand Details to read the full report and view its screenshots.
- Make peer reports easier to scan in all conversation engines with upright text, spaced sections, and smaller bulleted file references.
- Restore mobile Features, Bugs, Workers, and hamburger navigation, with apps inside the hamburger menu instead of a desktop rail. Phone conversations use the full screen width with compact jump controls; successful CI checks stay in the session list.
- Preserve all quick reply choices when short decision labels contain commas or four words.
- Background archive updates now share the sidebar's read-aloud refresh limit, reducing repeated redraws while session state changes remain immediate.
- Allow config approvals and removal from trusted remote dashboards, including Tailscale, using the existing origin, proxy-secret, and optional PIN checks.
- Routine `ccc restart` now waits (up to 8 minutes) while a read-aloud is playing, so a restart no longer cuts the voice mid-read. The Restart button, auto-update and `ccc restart --now` are unchanged.
- Resume existing CLI sessions in plain working folders without requiring the folder to be registered as a repository first.
- Open Sessions by default when On-call is enabled; opening the On-call home at startup now requires opting in through Settings.
- Share card pages now display the current CCC description in their visible footer as well as their social preview metadata.
- Simplify the sidebar footer with consistent, keyboard-accessible dashboard controls. Keep completion sounds in Settings and show Usage & diagnostics only in Debug mode.
- Reduce sidebar refresh stalls during busy agent activity by batching bounded thread and continuation-topic index reads.
- Restore plan usage to the sidebar header without debug mode or opening a diagnostics drawer, and prevent its initial request from timing out behind deferred startup reads.
- Keep a visible subagent under its parent topic when time windows or section filters would otherwise hide the parent; group topic families together across lifecycle sections.
- Ticket creation errors now identify the queue and ticket text, preserve server or connection details, and explain how to check an unconfirmed save instead of showing “Add failed: unknown.”
- Keep finished and archived tickets in their queue's sidebar budget and offer Show more sessions in Features, Small bugs, and All so older tickets remain reachable.
- Group ticket-prefixed helper and continuation sessions, historical workers, and their attached lanes under their ticket instead of separate generic Session rows.
- Fixed broken session images and visible HTML when an image filename or alt text contains a ticket reference.
- Fixed unreadable conversation toast messages in light mode by matching their background to the active theme.
- Session Trash confirmation now appears beside the clicked button instead of in a browser dialog.
- Worker rows show the ticket's issue description with Bug or FR labels, keeping ticket numbers in the avatar badge and status in the second line.
- Use the worker ticket headline in conversation headers and popouts instead of the queue-draining launch prompt.
- Put active worker tickets ahead of resolved history, distinguish parked claims from live work, and give ticket activity the full Workers list height. Show GitHub-hosted CI progress alongside local runner jobs. Prioritize the first CI reading so it appears during session loading.
- In Workers, open ticket details only from the ticket number; click the title or row to expand and collapse its sessions.
- Keep session-to-ticket grouping synchronized with ticket refreshes so a newly claimed ticket and its worker do not appear as separate topics.
- Use the conversation theme's foreground color for the Working badge and elapsed timer so they remain readable on light backgrounds.

## [5.45.0] - 2026-11-11

### Added
- Turn firing Alertmanager groups into tickets and add recovery evidence without closing a worker's ticket or claiming a fix.
- Add twelve command-first On-call guides with real local result captures, fast checks, and full isolated command and agent proofs.
- Add Settings → CI runners with a one-click setup agent using saved new-session defaults, plus read-only checks for GitHub access and local runner processes.
- File Docker health failures, restart loops, and nonzero exits with bounded, scrubbed recent logs.
- Add a dated feature comparison graphic, downloadable PDF, and linked evidence page to the website and README, with qualified research notes for four distinctive workflows.
- Add an isolated Linux prerequisite matrix with a quick mode and a report of measured first-run gaps.
- **Auto-fix issues from production**: a guided setup that connects your product to agents through GitHub issues. Your product opens an issue, a WatchTower queue picks it up, an agent works on it in your local checkout and closes it. The wizard checks that `gh` and WatchTower are ready, lets you pick the repo, creates the queue, hands you copy-paste code (curl, Node.js, Python) for opening issues, then runs one real test issue and shows it travel through each stage live. It ends by opening the new queue on the Queues board, where the flow lives from then on. Open it from the **Auto-fix** button in the left rail, the starter card on the empty Sessions view, or the bolt at the top of Queues. Two modes: only issues carrying the `watchtower:play` label (recommended for public repos and repos with existing open issues, since GitHub lets only collaborators add labels), or every new issue after a 3-minute grace period, with the option to leave already-open issues alone.
- Show active self-hosted GitHub Actions jobs beneath the dashboard title, with step completion progress, the current step, and a link to the run. Refresh every ten seconds and hide the indicator when local runners are idle.
- Follow application files, journal units, or Docker logs and file scrubbed, grouped errors without replaying existing logs.
- Add isolated monitoring proofs for GlitchTip, HTTP health checks, and commands, with explicit PostHog contract-only results.
- Add local logs, Docker health, and Prometheus with Alertmanager repair proofs, plus Sentry burst and clock-skew checks.
- Add a Claude Code On-call plugin, a Codex hook installer and a local background service launcher, with terminal reply limits documented.
- Add an opt-in local On-call proof that runs one Codex WatchTower worker and checks its commit, test, ticket closure and approved reporter notice.
- Add an isolated On-call benchmark with scratch bug cases and observable result checks.
- Add isolated benchmark checks, record tool revisions, and make quick mode run its four cases once by default.
- Add opt-in On-call phone escalation with spoken alerts, replies through an existing SMS channel, quiet hours and a call-attempt cap. General channel tests skip calls; `ccc oncall test --call` explicitly places a call.
- Added an isolated On-call crash proof and a report of tested recovery behavior and remaining limits.
- The On-call chaos proof adds a simulated month, reporter restart checks, and optional isolated worker and watcher fault stages.
- Add CI failure intake with branch selection, log excerpts and green-run recovery.
- Offer CI setup, optional flaky-run rechecks and GitLab pipeline intake.
- Add CI intake for allowed pull requests and verify fixes on Gitea and Forgejo.
- Add a local On-call walkthrough with a scripted worker and demo tickets, real message routing, terminal replies and optional Codex fixes.
- Record the customer demo as a terminal cast and, with Puppeteer and ffmpeg, an 800-pixel browser MP4 and GIF under 4 MB each.
- Show a refund hard stop in the customer demo using WatchTower policy, with a simulated local ledger that waits for an explicit answer.
- Add local CI and monitoring scenes to the On-call demo, with a one-key scene picker and an option to run all three scenes.
- Add command-configured escalation steps, backup reply permissions and an on-call rota.
- Added `ccc oncall film` to replay retained fixes locally as silent films, with a poster and an HTML fallback when ffmpeg is missing.
- On-call can post questions, updates and fixed notices as comments on the GitHub issue a bug came from, each one only after you approve it, and it routes later comments from the issue author back to the ticket.
- On-call (preview): with On-call on, a desktop window opens on a quiet home screen with three lists (needs you, being worked on, fixed this week) where you can answer questions directly. The full dashboard is one click away, and the screen follows the light and dark themes.
- On-call question alerts on ntfy now carry up to three answer buttons taken from the session footer's NEXT_ACTION choices.
- On a phone, On-call is now the first entry in the More menu, so the home screen with what needs you, what is being worked on and what got fixed can be reached without a desktop.
- Add optional bounded phone replies through Claude Code and Codex hooks, with session-bound claims, cancellation and local proof scripts.
- On-call (preview, off by default): bugs from customers and monitoring become tickets that agents fix. Reports come from email, SMS, WhatsApp, GitHub issues, Sentry, PostHog, a URL check or your own command. CCC messages you on Telegram, email, ntfy, iMessage, SMS or WhatsApp only when an agent needs a decision or has stopped, and your reply there answers the agent. Agents can ask the person who reported a bug a question, with your approval. Turn it on with `ccc oncall setup` or in Settings. See `docs/oncall.md`.
- ccc oncall quiet sets, clears and zones the quiet hours; status prints them with their time zone.
- Add opt-in local On-call screen recording tools with labelled cuts between separate real runs, verified phone replies, and silent film exports.
- Add preview `ccc oncall replay` to compare agent fixes with tests from closed public GitHub issues and save local reports.
- On-call prunes completed history older than 13 months in small indexed batches while keeping open work and the full 52-week summary window.
- Add an isolated Linux server image and native user service for On-call, with headless setup and recovery proofs.
- On-call (preview) now messages you when a Claude Code or Codex agent ends its turn with a question for you and sits idle for two minutes, and when an agent is waiting for tool permission. Your reply answers the question; a permission prompt takes only `allow` or `deny`.
- Add an opt-in proof that starts an isolated dashboard and a real Codex session, and checks that a closing question reaches a local ntfy topic once after the idle wait and that the reply reaches the session.
- Add an optional daily On-call summary with a local time setting and the existing delivery limits.
- Add owner replies over Slack, Discord, Matrix and Mattermost, with a setup reply check and durable poll acknowledgments.
- Add weekly On-call counts and private post exports from saved reports and WatchTower records.
- Export private weekly On-call cards as SVG or PNG and eight-week pages as HTML.
- Connected agents can create a fresh session in the repository of an existing session, with local validation, retry protection, and an owner-confirmed creation receipt.
- Settings → Queues has a "+ Add" button: name the queue, pick its repository, save. New queues start manual, like queues created elsewhere.
- Add `ccc uxlab` interactive model usability sessions for disposable local apps, with guarded fresh browsers, replay evidence, standalone reports, and optional queue filing.
- Add validated UX lab plans with trusted SHA-256-pinned login bootstrap before testers launch, temporary exact endpoint exceptions, authenticated starting paths and restart behavior, and an additive versioned findings export with reported token usage. Phone testers use touch scrolling and receive policy-block and remaining-time feedback; credential redaction preserves nonsecret routes.
- Voice mode: a microphone button in the call panel mutes your mic without ending the call.
- Voice mode: the call panel collapses to a small bar (state, timer, mute, end) and remembers the choice.
- Voice mode: type a message during a call instead of saying it; on a direct line it goes straight to the session.
- Voice mode: ask what is working right now (only unfinished turns, split into your own sessions and queue workers), hear what each waiting session asks with its reply options, answer by voice with no confirmation step, and open a direct line to a session ("bring me back, Bob" returns).

### Changed
- Keep the two latest completed local CI runs with their final outcomes until dismissed, with dismissal shared across devices. Show CI activity and recent results at the top of both the mobile session list and conversation reader.
- The first-run welcome now says what CCC is for ("Your agents are on call. You are not."), tells you when no agent is installed and what to do next, links to what the daily ping sends, and no longer reappears on reload.
- Narrow and phone layouts: the menu button's list now ends with a pinned Settings item, and the left app rail is hidden whenever the bottom bar is shown, since the menu already lists every app.
- The seam between continued sessions now reads as a bold "New session" divider showing the new session's engine, model and effort, with changed values highlighted.
- On-call question and permission alerts name the session by display name and project folder, and no longer leave a blank line before the question.
- On-call alerts are reworded: they say who is asking, ntfy no longer repeats the title in the body, tasks that are not questions say so, and Fixed notices show only the outcome paragraph.
- The opt-in On-call agent proof now lets WatchTower start the fixing agent on its own instead of starting it itself, and runs its own isolated watcher so nothing is left running afterwards.
- Mention the local demo when On-call status is requested with the preview off, and make plain ccc oncall show status.
- Give the local demo a paced terminal walkthrough, boxed messages, fast mode and a phone thread with reply buttons and live ticket state.
- Use an isolated real WatchTower store and minor-decision policy in the local demo when the Python package is installed, with a disclosed fixture fallback.
- Add a render-only On-call film edit with larger real UI crops, readable captions, labelled cuts, and recorded crop and timing details while keeping the original films.
- On-call Fixed alerts lead with the ticket title instead of the ticket ref; the ref moves to a 'Ticket <ref>.' line.
- The README, the landing page and the in-app copy now describe what CCC is for: coding agents on call for your product. Bugs from customers and monitoring go to agents that fix them, and real decisions reach you by message. On-call itself is still a preview and off by default.
- `ccc oncall setup` is shorter: it offers ntfy first (no account), makes up a private topic and the queue name for you, accepts piped answers, and ends by saying what is on and how to turn it off. `ccc oncall status` marks channels that are untested or send only. `scripts/oncall-proof.py` checks ntfy and email end to end against local servers in Docker.
- The landing page and the README now show CCC On-call instead of describing it: a phone thread with the decision message and your reply, a four-stage picture of how a bug moves, the five-step story as chat scenes, and channel cards. The link preview image carries the new headline.
- Read recent On-call queue activity through WatchTower time windows when supported, and refuse incomplete results.
- Waiting-task chips now offer Run verification or Continue work with the actual pending task, preserving its trigger and approval limits, instead of asking for a generic progress report.
- Settings: "Workspace" is now "Appearance" and is the first page, leading with Theme, Font, Font size and Simple mode. The "Layout & visibility" group is gone (its switches sit directly on the page). The preferences review and transfer tools moved to Advanced, condensed to one row per item, and the three separate reset buttons are replaced by one "Reset all settings" on Advanced.
- Settings: Launch defaults offer the favorite engine/model/effort chips for new sessions and queue workers, with "Apply to all queues" in one click; worker fallback and model profiles are edited on the Agents page instead of a pop-up.
- Settings: Queues rows can set each queue's model and effort, not only its engine.
- Settings: Repositories lists every repository from the new-session picker with its avatar ("Auto mode" when none is chosen), inline Upload/Auto, and "+ Add".
- Settings: notifications use plain on/off switches (no mode menu), agent config is four on/off switches, and Preview features and Optional capabilities live expanded on Advanced.
- Settings: Agents is now three pages. Agents holds the launch defaults (pick the engine, model and effort for new sessions and queue workers), Queues has its own page, and Engines is a one-row-per-engine list at the bottom of the menu.
- Settings: removed the "Where this applies" notes and page intro text, and the Workspace page now edits repository appearance, list presentation, text size and the queue sidebar in place instead of sending you to another screen.
- Settings shows voice, phone access, capability controls, engine steps, Vault advanced controls, and preference review details inline. Free model setup and Add forms remain collapsed.
- Settings: engine setup, Network access and Nodes & peers now open in place on their own page instead of as pop-ups over Settings, and Settings stays open.
- Settings: System shows health-check issues inline with a Fix button that jumps to the right Settings page, replacing "Open health checks".
- Settings opens on Appearance. Repository avatars moved to a new Repositories page. The list presentation and queue sidebar blocks are gone from Settings (they remain in their own menus). Advanced now shows a single Preferences row with Export and Import, and Free model setup starts collapsed.
- Settings → Usage & budgets: session limits appear only while sessions are actually waiting on a limit (and are no longer collapsed). Spare quota and free model setup moved to a new "Advanced" page, the last item in the Settings menu.
- Settings → Vault is now titled "Vault" and has a single "+ Add" button that opens a name and secret value form at the top of the page. Saved secrets are plain rows with Edit and Delete.

### Removed
- Removed the send/newline keyboard hint below the conversation composer and its empty footer space.

### Fixed
- The Decisions panel now lists auto-decisions whose record was never stored (rebuilt from the delivered answer), so failed follow-through is no longer hidden.
- Show follow-ups to busy sessions in the queued-message tray immediately, keeping them in place while the server confirms delivery instead of flashing through the conversation.
- Shorten the primary Codex account label so the conversation model name has room in narrow composer rows.
- Preserve Codex continuation links when an instruction preamble pushes the origin past the prompt preview, and expose the predecessor when opening a Codex conversation.
- A valid Codex form answer is no longer rejected as "exceeded the supported time limit" on a slow or busy machine; the two-second limit now covers only the validation itself, not the validator's start-up.
- Keep Codex Steer available despite stale session status or unknown writer attribution, including on touch devices; idle sessions use the existing send fallback.
- Starting a Codex session with the `gpt-6.1-terra` model no longer fails as an unknown model.
- Stop the compaction progress card from flickering and jumping around live tool activity while its timer updates.
- On a phone, tablet or narrow window, "Continue in a new session" now opens above the message box and scrolls inside itself, so its Continue button is always on screen. Before, the button sat below the screen and could not be reached by scrolling.
- Open the All tab on each dashboard visit, including reloads and restored mobile tabs, instead of restoring a previous Features selection.
- Offer a Build chip for saved design-only handoffs awaiting implementation authorization, with fresh transcript checks and existing spending and launch limits preserved.
- Automatically preserve parent relationships for externally launched Codex helpers using verified process ancestry and held native writer locks, including launches under shared app servers.
- Keep unticketed child sessions in their parent's ticket group and render lane, retaining loaded ancestors within the row budget so the All tab builds complete nested family rows without duplicate standalone helpers.
- Conversation commentary, command headers, and result hints now wrap without truncation, including in compact view.
- Retry GlitchTip issue checks with its supported sort order and project route.
- Kept the hero phone glow within the page on narrow screens to prevent sideways scrolling.
- Opening a conversation containing a multi-megabyte pasted log no longer freezes for up to two minutes; long replies render the first 40k characters and fold the rest into a collapsed plain-text block.
- Closing an image with Back, Escape, or the viewer controls keeps the current session open on phones.
- Keep Codex queued-message Steer and Steer all available immediately after sending. Early clicks wait for queue confirmation and avoid resending messages already delivered.
- The installer explains how to recover when it cannot write settings in the home directory.
- Improve purple orchestration and conversation annotation chip text contrast on light themes and conversation backgrounds.
- Codex and Kimi sessions are readable in the light theme: agent text, tool rows and borders now follow the light conversation background instead of a fixed dark palette that left pale text on a pale page.
- Include required runtime files in the wheel preview and document current wheel selection and Linux prerequisites.
- Installation stops with a recovery step when the required WatchTower setup script is missing.
- Honour monitoring servers' Retry-After delays across polls and restarts, including when clocks disagree.
- Keep the More menu compact by grouping workspace tools, group chat/view controls, and help/setup links into expandable sections while preserving their actions and keyboard access.
- On-call alerts identify sessions by name or first request, include readable prompt context and accepted replies, render and translate structured or numbered choices, and show honest unreadable-content guidance after one extra observation. Home cards mask secrets in context and choices; transcript reads use persisted modification-time and size caching behind candidate gates.
- On-call reserves each owner answer before applying it, so an interrupted approval cannot be applied again by a duplicate reply.
- Show fixing agents the single comma-separated attestation argument so reversible choices do not lose safety checks.
- State benchmark return types explicitly, check hard stops before the owner answer, and retain private failure evidence.
- Reject old benchmark result directories so a failed retry cannot reuse a previous successful case.
- Keep CI findings through crashes and scan bursts across bounded pages.
- On-call: `ccc oncall source add ci` failed with `bad-json` on repositories whose list of the last 100 workflow runs is larger than 1 MB (most active GitHub repositories). The run list is now read whole; job logs keep their 1 MB bound.
- On-call keeps the hourly alert budget across backward clock changes without holding messages until the old wall time returns.
- On-call resumes scheduled checks after the clock moves backward instead of waiting for the old time.
- On-call checks closed tickets with one listing per queue and rotates report batches so older reports are not skipped.
- On-call treats command exits after a send as uncertain and limits the possible-repeat owner alert to one retry.
- On-call rotates small batches of unsent alerts so old alerts are not hidden behind newer sent messages.
- Keep demo ticket closure inside the temporary store, without running WatchTower's installed-checkout deployment sync.
- The portable On-call demo supports paged closed-ticket checks and skips unattended queue-health checks.
- Limit browser demo recording encoders to two threads as well as limiting their decoders.
- Let the demo phone recover from a failed refresh without losing its reply buttons.
- Fix isolated On-call demos with user-installed WatchTower, report bridge failures with their cause, and detect proof listeners on macOS.
- On-call: a report or monitoring finding is now linked to its ticket in seconds. Filing used to wait for WatchTower to start a worker, could time out after the ticket existed, and then no "fixed" notice was sent for it. A slow answer is no longer reported as "CCC is not running".
- On-call settings remain usable when decision history cannot load, including when small decisions are off. History shows an unavailable message until loading succeeds again.
- On-call skips closed-ticket listings when no filed report needs them.
- On-call (preview) still alerts when an agent's permission prompt cannot be safely answered from a phone; the alert says to answer it in the session and accepts no reply.
- Resolve log file paths from the terminal folder before sending them to the dashboard.
- Tell fixing agents how to record a small reversible choice with a verified commit and an exact undo when minor decisions are on.
- Keep minor-decision instructions accurate for WatchTower versions that support repeated attestations.
- Clarify that minor decisions are for discretionary choices, not another approval step for routine fixes or an answered owner request.
- On-call accepts late ntfy replies newer than its initial baseline even when a newer reply arrived first.
- On-call retries an uncertain owner alert once after two minutes and marks it as a possible repeat; customer messages still wait for review.
- On-call preserves the single warned owner retry for uncertain attempts saved before the retry policy changed.
- On-call records owner send attempts before delivery and holds interrupted attempts for review instead of sending them again.
- On-call accepts a plain reply after the first channel receives an alert, even when the message cap holds delivery to another channel.
- On-call saves received channel messages and polling cursors in one transaction, so a restart cannot skip a fetched reply.
- On-call service ownership and supervisor health checks use the shared process liveness helper so probing a process cannot terminate it on Windows.
- On-call re-raises an identical session question only after the earlier alert was answered by the owner, not when it merely cleared.
- On-call no longer re-sends an unchanged session question every turn; it alerts again only when the question text changes.
- On-call keeps reply thread context after interrupted delivery so owner review can identify the original conversation.
- On-call home preserves reply drafts, errors and keyboard focus during refresh, explains empty replies inline, and labels its settings link. Setup documentation distinguishes an accepted test send from receipt on a phone.
- On-call shows an owner alert for replies whose delivery failed or was interrupted, without applying them twice.
- Stop claiming a worker will start when a bug report has only been filed.
- On-call bounds log cleanup per tick and protects recent summary records when clocks move.
- The On-call sandbox proof stops child process groups on timeout or termination before removing its temporary workspace.
- Improve On-call security proof tool-call evidence and add synthetic attack cases.
- On-call settings keep channel test results and save errors visible, show the ntfy subscription address and persistent setup field labels, and retain decision history when small decisions are turned off. History includes the question and follow-through state.
- On-call setup now turns alerts off if every test message fails, including when setup is run again.
- On-call email channels can use implicit TLS on a custom SMTP port with `smtp_security=tls`.
- Rechecking logs and Alertmanager connections preserves new errors for the next poll.
- Fix On-call cleanup on newer SQLite versions, including macOS installations, and upgrade existing retention indexes without expiring waiting work.
- Running the test suite on a machine with On-call turned on no longer raises test alerts in your real On-call list or sends them to your phone.
- Give disposable On-call mail servers a 30-second startup limit to avoid partial initialization under load.
- Give a pending minor decision five seconds to settle before alerting, while explicit refusals and owner questions still arrive immediately.
- On-call retries refused owner deliveries after long outages but holds uncertain transport failures to avoid duplicate messages.
- On-call keeps failed or interrupted reporter sends for owner review and does not retry them automatically.
- On-call holds an uncertain WhatsApp fallback for owner review instead of sending it again after a restart.
- On-call reports a stuck WatchTower queue once per incident and clears the alert when progress resumes.
- Keep the phone's Task actions menu inside the viewport when its button sits near the left edge, so action labels remain readable.
- Read all PostHog baseline pages before accepting new groups, and stop with an error when the baseline exceeds 2,000 groups.
- Drain new PostHog exception groups beyond the first page with at most four queries per poll.
- Fix unreadable question dialog text in light mode and match answer fields, links, dividers, and keyboard focus to the active theme.
- Queued messages stay visible during live transcript updates, preventing the panel and conversation from jumping between refreshes.
- Restart recovery tests now isolate all default state paths and reject JSON access outside their temporary directory, preserving the dashboard's real shutdown classification history.
- Restore (Move to Active) and Archive respond faster: the server no longer deep-copies the whole Codex thread registry or rewrites ticket state when no ticket is involved.
- Automatically retry conversation sends up to twice after HTTP 502 gateway failures, preserving the request ID to avoid duplicate delivery.
- Review requests now show Open review when the current answer supplies one clearly labeled review link outside its session-state footer, without sending a reply or approving a rollout.
- Keep older Sentry issues out of the queue when they move onto the first page after setup.
- Read Sentry issue bursts across bounded page scans and compare baseline dates using the server's clock.
- Settings → System → Agent config access: Review now opens over Settings and returns to it on Close or Esc, instead of closing Settings and leaving you on the dashboard.
- Show weekly beacon version counts on the public stats page, with small version buckets grouped as other and legacy ping versions labeled separately.
- Add a Check progress chip to idle agent callback waits, requesting status without restarting jobs or authorizing the waiting action.
- Failed WatchTower setup stops installation with a retry step instead of a queue fallback promise or startup traceback.
- Wheel installs now include the ccc command used by the On-call guide.

### Security
- On-call refuses unknown alert numbers and replies whose number conflicts with their thread.
- On-call limits direct owner replies to 20 per day across channels while keeping decision alerts queued under the shared hourly cap.
- On-call holds unverified email and requires a verified sender and private thread token for email follow-ups.
- Repeated replies cannot grow a held On-call report beyond its 20,000-character intake limit.
- Count owner messages across channels and preserve hourly and held-report limits after delivery or filing.
- On-call keeps reporter names and source links on one line so they cannot forge report markers.
- On-call masks detected secrets in owner alerts and acknowledgements as well as reporter messages.
- Email decisions require a matching private alert token, and closed tokens cannot pause or resume On-call.
- Bind On-call permission answers to the exact pending request.
- On-call reads and writes require a local browser origin for this server, or a direct local program without an Origin header.
- On-call channel requests refuse redirects, and monitoring redirects drop credentials when the scheme or host changes.
- On-call rejects customer thread replies from a different sender or channel.
- On-call rejects HTTP channel responses larger than one MiB before parsing them.
- Clarified On-call reporter approval and held messages and monitoring evidence that contain possible secrets for review with secrets masked.
- Telegram group members cannot answer On-call alerts as the owner; use a private bot chat for replies.

## [5.44.0] - 2026-11-09

### Added
- Add an Allowances app with account-scoped Codex quota readers, manual research and cloud-session balances, reset/expiration deadlines, and earliest-usable-deadline recommendations.
- Archiving a session now shows an Undo for 8 seconds that restores the session and its helpers.
- WatchTower auto-decisions now appear in the Decisions view with a Revert button; reversed ones are listed first.
- Blocked ticket view and decision cards now have a collapsible read-only 'Block parameters' section showing the worker's proposal (class, weight, recommend, undo, major reason) and the gate-check PASS/FAIL list.
- Claude Fable 5.2 is now in the Claude model picker, with its $8 / $40 per 1M list price and 2.5% cache-read rate used for session cost and cache-weighted token counts.
- Settings → Agents: when Codex has more than one account, each account in the Codex tile has its own **Sessions** button, so new Codex sessions can default to the primary or the secondary account. The new-session account picker starts on that saved choice, and spawns from the API or CLI that name no account use it too.
- New Codex sessions can select a connected Allowances account, with persistent account isolation for follow-up messages, approvals, and live output.
- Settings → Agents: each Codex account in the Codex tile now has its own **Workers** button next to **Sessions**, so new sessions can run on one Codex subscription and queue workers on another. CCC saves the choice as `worker_codex_account_id` and publishes the account's Codex home to WatchTower, which starts Codex workers there (needs a WatchTower version with per-account Codex workers).
- Each Decisions card now says Major or Minor under its ticket number, with the reason.
- Decisions 2 can now close a question. A WatchTower question closes its ticket with no more work, only if it is still the exact question you saw; a session question is hidden in CCC only. Both ask you to confirm first, and a closed ticket shows the `wt reopen` command to undo it.
- If Claude Code is already installed, the welcome now offers a first task on your own Claude account, without installing Node, the router or a free key. It says so plainly, shows no $0 math, and tells you to run `claude` and sign in if you aren't signed in yet.
- Compact view now keeps small thumbnails of images from folded tool calls visible beside the run chip; click one to enlarge.
- Decisions now lists questions from GitHub-backed queues and links each to its ticket, where you answer it.
- On phones, long-press the session header to copy the session ID and transcript path.
- Image viewer: Left/Right arrow keys step to the previous/next image on the page without closing the viewer.
- `local-overrides.json` in the CCC state folder holds per-install repo-to-queue names, repo aliases, commit scopes and the server's repo folder. With no file, CCC uses its generic behaviour.
- Add Decisions 2 to the Apps menu, including mobile More navigation, with direct links and reload support.
- Old owner requests offer a contextual recap and a bounded, read-only recheck, deduplicated across refreshes and restarts with one checker at a time and at most three attempts per day.
- Add preview `/api/outcomes` endpoints and `ccc spawn --outcome-id` for WatchTower outcome records. Off by default, with no dashboard screen; see `docs/outcomes-api.md`.
- Support an installation-local opt-in for decision replies that stays consistent between question eligibility and delivery endpoints across dashboard restarts.
- Phone access also exposes the conversation-reader port on your tailnet (and removes it on Turn off), so conversation opens skip the dashboard from a phone or another computer too; existing Phone access setups get it at the next dashboard start.
- Explain catalog and policy restrictions in Launch policy and queue model choices, prioritize cached local setup evidence, preserve stored custom selections, and open engine setup without automatic checks or losing the policy draft.
- `ccc remind`, and a button at the end of the first task, set one local notification for tomorrow morning saying what your sessions did. It fires once and does not repeat.
- Runaway flags are now appended to runaway-flags.jsonl in STATE_DIR (once per session+streak) so thresholds can be tuned from real flag history.
- Preview and reset selected supported host launch defaults or one queue’s exceptions in Workspace preferences, with exact replacements, source checks, preserved local metadata and existing configuration-history recovery where supported. Browser reset remains separate.
- Find configuration tasks through Settings search, with read-only browser and saved-routing summaries, explicit queue selection, and return links to the original query.
- Add **Share this run**: save a redacted replay page or image of a session, a weekly stats card, and a README badge. Files are built locally and nothing is uploaded; redaction is always on and an export that fails its final check is refused. Also available as `ccc share`. See `docs/sharing.md`.
- Add a one-time first-week note offering to make a stats card. It stays local and asks for no post, star or sign-up.
- Added a Latest activity button to ticket details in the dashboard and Queues page, jumping directly to the newest visible comment, question, or other activity.
- The New queue ticket dialog now picks the queue for you from what you type, the same way new sessions pick a repo, until you choose a queue yourself.
- Star a ticket row for today: starred rows lead the Active section in a Today group, stay in sync across devices, and clear themselves at local midnight. Pins are unchanged.
- Ticket rows show a thin left strip by kind: blue for Features, red for Small bugs, so the All tab reads apart at a glance.
- Add source-bound replies for explicitly promoted session questions with durable inboxes, explicit session acknowledgment and at-most-once advisory wakes. Preserve local questions and winning local resolutions.
- Reconcile historical ticket-linked reports read-only with current source questions; require a fresh canonical answer instead of executing old choices when source answering is enabled.
- Add `ccc question` commands for explicit creation, promotion, inbox reads and acknowledgment.
- Worker session rows can be starred for today; starred workers lead their section in the Workers tab.

### Changed
- The Active section in the Features and Small bugs tabs now lists sessions newest-first, the same as the All tab, instead of lifting older Needs You rows to the top. The yellow dot still marks sessions that need you.
- Settings → Agents is now two colorful diagrams instead of pages of text. **Engines** shows every engine as a tile: click Sessions or Workers on a ready engine to make it the default, pick model and effort (and Claude autocompact) in one compact bar, and open sign-in or setup in a pop-up from the gear. Engines that need sign-in sit in their own red row; uninstalled ones are grayed out below. Codex shows its primary and secondary accounts with how much usage each has left. **Queues** lists one queue per row with a single engine picker ("Default" or an engine of its own). Worker fallback and model profiles open in one pop-up; search and deep links still reach every detailed control.
- The Decisions view now shows each auto-decision's follow-through state (pending, consumed, applied, verified, failed) with its reason, failed first.
- Show Codex as Primary or Secondary in engine selection labels (new-session picker, account select, settings summaries).
- Conversation opens are served by the conversation-reader process on its own port (dashboard port + 10000), so a busy or restarting dashboard no longer delays them; the UI falls back to the dashboard port when that port is not reachable.
- Decisions 2 no longer shows a manual Check source button on a healthy list; it says when it last updated, and Try again appears only if a read fails.
- Keep one Decisions entry in desktop and mobile navigation, with history and reports linked from the queue.
Classify routine assistant behavior changes by their consequences instead of treating them as major decisions by default.
- Decisions now opens on the question: the Browse and Finished rows are gone, status sits below the card, and the latest answer leaves a one-line confirmation.
- First-run wording: an empty board now says how to start a session instead of "No conversations on disk", the installer prints the full URL with an SSH tip when it can't open a browser and says what to do next, its pip and `wt` notes no longer read like errors, and `ccc doctor` no longer cites an internal ticket.
- README, website and first-run wizard no longer promise five minutes, and they describe the Claude Code path. Setup on a new computer takes about ten.
- Decisions 2 can answer GitHub-backed questions directly; the live ticket is rechecked first so a changed question is never answered.
- Heredoc shell commands that write a file (cat > x <<EOF) now say which file they write and show the command that runs after the heredoc, instead of 'Inline script: 1 line'.
- The Jobs tab now labels each machine with its real host name.
- Browser main-thread blocks of 200ms or more now log a [LOAF] line naming the longest script (function and source offset), so the top sources can be ranked from the service logs.
- Long-task logging now records whether read-aloud was playing and the source function name, so main-thread blockers during a read can be ranked across builds.
- Workers tab: the separate "Working now" strip is gone; the session list below is the single live view, and idle-worker counts moved into the queue-health chips.
- Personal names left in the source moved to local config: `local-overrides.json` gains `hermes_pending_dir` and `owner_names`, and `imessage-relay.json` gains optional `label` and `tag`. Linked conversations place any assistant role on the right, the Decisions inbox reads any `QUEUE#123` reference, and the Jobs tab shortens every `com.<vendor>.` launchd name except Apple's.
- Merged the two Decisions tabs into one: the guided queue is now Decisions, and past answers and older reports moved behind its History and reports link.
- `ccc send` from an agent session now steers into the receiving session's current turn by default, so coordination between sessions no longer waits behind a whole turn. Pass `--queue` to wait instead. A person running `ccc send` from a shell keeps the old behaviour.
- The public demo at ccc.amirfish.ai/demo is now the interactive try-it-in-ten-seconds demo: the real UI on invented data, where tapping a decision sends the agent back to work.
- The floating "?" pill now counts what needs you now: the same number as the Decisions 2 tab, instead of every unanswered question tag ever written. Clicking it opens Decisions 2. The old tag list moved to a "Question history" view (hold the pill), which says plainly it is a record, not a to-do list; recent asks and questions tied to open tickets stay listed there, older ones are collapsed.
- The queue status strip now keeps only the gear, auto-drain, worker count and plan inline; LIVE, sync age, refresh, claim types, Learnings and Log moved into a ⋯ menu, and the two ticket-stat lines are merged into one.
- Queued messages that were not typed in the composer (sent by another session, WatchTower, or a service) now have a purple frame and a "From:" line naming the sender — session title, engine, short id, and how it arrived — so they no longer look like your own words waiting to be sent.
- A session row's name now starts with its newest ticket, e.g. `CCC#333 Folded tool call runs…`.
- Pasted images in a session's ask now show when the pane header message is expanded, under the right-hand panel description, and in the "Working on" ticket block.
- Settings: moved-setting links on the Workspace page are now ordinary rows with an Open button, and the stray second "Where this applies" line under each page now sits inside its folded section.
- Share this run now hides hosts made of ordinary words and written-out dates with a year, and lists every capitalized word and number still readable beside the preview so you can click to hide them.
- Dashboard-side throttle of poll-driven sidebar renders while read-aloud plays (30s).
- Speaker: when a reply is not prepared yet, the built-in Mac voice reads its first sentence instantly while the free voice makes the rest, then the free voice takes over (desktop; iPhone keeps the short tick). Set `localStorage['ccc-tts-mac-bridge']='0'` to turn it off.
- A question a ticket is blocked on now goes by that ticket: chips show the ticket and open it in CCC, and "Needs you" gains Talk to worker, which opens the worker's session without sending anything. The question stays open until the ticket is unblocked.
- Ticket links in chat open the ticket inside CCC; Cmd/Ctrl/Shift-click still opens the WatchTower page.
- Workers tab: the list is now sectioned by state (Starting, Working now, Needs you, Standing by, Finished) with a fleet count strip above it, each row's ticket sits under its avatar instead of prefixing the title, stage helpers (independent verifier, planner, assessor, critique) nest under the worker that owns their ticket, raw launch prompts and "X worker" placeholders are replaced by what the worker is doing, Hermes chats without a worker profile no longer appear, and "Recently worked tickets" starts collapsed.

### Fixed
- Active sidebar: spawned child rows whose parent fell outside the list now pull their parent in, so they nest and collapse instead of showing loose.
- Active no longer shows spawned child rows loose when their parent is older than the In Progress window; the parent now anchors them.
- On a new install the All tab now lists sessions you run in a terminal. They used to go to Other, so All could read 0 while your work sat one tab away. Boards past 50 such sessions keep All as the ticket list.
- Add a guided Sign in with ChatGPT flow to automatic allowance entries, with an isolated account home, OpenAI device code, cancellation, and preservation of existing reports until connection succeeds.
- Launching CCC when it is already running prints one clear line at a terminal instead of a bind traceback.
- Approval cards now show a preview of the command, and Approve/Deny appear for headless sessions even when the session issued a parallel tool call.
- Archiving a session now archives its spawned child sessions too, matching Trash.
- `ccc start`, as the website teaches, now starts CCC instead of failing with an invalid choice error.
- Keep child-session decision buttons on a full-width line below the title so short labels remain readable in narrow desktop sidebars.
- Child sessions with no status text stay one line in the sidebar instead of growing into tall, mostly empty rows.
- Codex sessions now switch by themselves to another connected account, or to a fallback engine, when an account's plan refuses the model. New sessions also skip a saved account that no longer offers the model.
- Codex sessions spawned with `--report-to` now show under their parent immediately instead of only after the next server restart.
- Keep successfully steered messages delivered across late queue replies and pane refreshes. Refresh delivery history when a queued Steer targets a message that already left the queue, clearing stale cards without sending the message again. When Codex explicitly rejects an outdated active turn, refresh its turn identity before retrying Steer once.

Preserve queued-message identity through secondary-account workers so Steer and Cancel find the same message the browser displays.
- A Codex session whose thread the shared app-server daemon stops answering no longer sits with queued messages forever. CCC notices after three timed-out requests over a minute. From then on, requests for that thread fail straight away instead of piling up in the daemon, apart from one probe every five minutes. Once no other Codex turn is running and no other Codex session is writing, CCC restarts the daemon, at most once every 30 minutes. It tries a graceful restart first. If that hangs, it stops the daemon and starts it fresh, because a stuck daemon never finishes a graceful restart and meanwhile refuses every session. Until then the session's status shows why delivery is waiting.
- A queued Codex message is no longer delivered twice when the Codex app-server is slow. If a send times out but the message still reaches the session, CCC now finds it in the session's transcript and drops the queued copy instead of sending it again. Every removal from a session's message queue is now logged, so a queued message that disappears can be traced to what removed it.
- Compact assistant messages reserve space above the text for timestamps and
speaker/copy controls, including when hovering or focusing a narration row.
Phone and narrow-window layouts also reserve space for the larger touch controls
in compact and normal views.
- Compact view's "N thoughts" count skips thoughts whose reasoning text was not saved.
- Compact view no longer counts hidden silent thoughts in the "N thoughts" fold label, so the count matches what expands.
- Continuation sessions now show "via: Resumed" instead of "via: Terminal" in the rail.
- Offer a “Continue investigation” reply chip for idle sessions whose valid completion assessment leaves a scoped, reversible investigation unassigned and omits reply actions.
- Keep upward trackpad and touch scrolling free from bottom-follow snaps, and preserve scrolling done while earlier messages load.
- Ignore approval badges left behind by exited permission hooks so interrupted sessions do not show an unanswerable request.
- Decision choice chips in the session list no longer wrap one letter per line; they get their own full-width line.
- Hide the guided Decisions answer field and Send control when replies are unavailable, while keeping browsing and the explanation visible.
- Allow Decisions projection updates alongside active readers without unnecessary database-lock warnings.
- Serialize concurrent Decisions source refreshes without reusing cached coverage, and allow bounded waits for projection writes.
- Bound reply waits so a lost response releases the controls after 30 seconds. Preserve the exact answer and offer receipt checks rather than resending; show a clear waiting state during an active request.
- Retain accepted, received and rejected states learned from another browser or a source refresh; stale reads cannot restore Send for an already accepted answer.
- Keep accepted-reply confirmation clear when its source stops waiting; do not show an unrelated withdrawal warning beside a confirmed receipt.
- Decisions 2 no longer stacks old copies of finished or skipped questions above the current card, and the count drops as soon as an answer is accepted.
- Settings → Spawn defaults now offers Devin as the engine for new sessions and for workers.
- Sessions started before you open the dashboard now appear on a small board within seconds. The list could stay on "No sessions yet" for five minutes, or longer on a busy machine.
- Find in conversation now matches question-tag chips such as Q761, which it used to skip because the chips are buttons.
- If you already have Claude Code or Codex sessions, a new install now opens your board instead of the free-model setup tour, with no engine screen or 23-step guide on top. Leaving the welcome no longer starts the guide on its own, and the "Install as an App" banner waits for your second visit.
- First task now shows the agent's real failure (e.g. error 401, authentication_failed) instead of a generic "The agent hit an error."
- The dashboard no longer stops every request for about a second, several times a minute, for Python garbage collection. Long-lived caches are now kept out of those passes, and a full pass runs every 30 minutes. Set `CCC_GC_FREEZE=0` to turn this off.
- A cleared Claude `/goal` banner no longer reappears when the session list serves a stale pre-clear snapshot; it stays hidden until the server confirms the clear.
- Decisions 2 refreshes when revisited and once a minute while visible. Answers
confirmed at source move to history instead of remaining the current question;
drafts and uncertain deliveries stay available for recovery.
- Route temporary TokenEconomizer and WatchTower model conversations to Other by default, while preserving manual tab assignments.
- Keep the reading position when older conversation messages load instead of jumping back to the bottom.
- Idea tickets closed directly in WatchTower now show as closed in CCC, and the recent-session backfill no longer files worker continuation sessions as ideas.
- Idea and small-bug tickets close again when their session reports the work done. Since WatchTower took over supervision, CCC had stopped closing finished tickets, and WatchTower only picks up unfinished work, so done tickets piled up as open.
- Keep scrolling stable when image-containing user messages appear in the sticky ask summary.
- An inject whose dashboard-to-worker call timed out after sending is now reported as "delivery unknown" (`ccc send` exits 3) instead of a failure, so callers no longer resend a message that already landed.
- The installer no longer says your browser will open over SSH, no longer runs Linux's unrelated `open` command, prints the exact line to add `ccc` to your PATH, and says how to start CCC again after the window closes.
- Confirm the current transcript before displaying or sending a derived investigation continuation, so a stale idle list row cannot prompt an already-running session again.
- Reduce live-session candidate lookup work by reading only Codex thread IDs and timestamps instead of full prompt metadata.
- Show saved dispatcher parent links for externally launched sessions in the live session list, even before the conversation archive refreshes.
- The sidebar's live session status no longer freezes behind a slow rebuild. CCC shows the last saved status at once, including right after a restart, and refreshes it in the background. `/api/sessions/live-activity` adds a `live_status` field with the status source, its age, and whether a refresh is running.
- Lowered the dashboard's memory use on large session histories: its biggest caches now have byte budgets, its processes hand freed memory back to the system, and leftover refresh files in `/dev/shm` are swept at startup.
- The dashboard now starts from cached bytecode instead of recompiling `server.py` on every launch, which saves about 100 MB of resident memory per dashboard.
- The floating mobile CALL button stays hidden unless you turn it on, and every switch for it now agrees; a live call always shows it.
- Place Decisions 2 first in the mobile More menu and refresh the Apps catalog when opening More, so an already-open dashboard can discover newly available apps.
- Phone "More" menu no longer runs under the status bar: it is capped to the visible area and scrolls, so Decisions at the top is reachable.
- The composer model pill now follows Codex's confirmed live turn immediately,
instead of briefly showing a pending switch after the new model starts.
- Narrow windows (701-1200px) keep the bottom navigation bar visible while a conversation is open.
- Fixed: Needs-you reply chips no longer run their words together ("Yes do it" showed as "Yesdoit").
- On a new install, a session you start in a terminal now reaches the board in seconds (9 in testing) instead of up to ten minutes, even on a busy machine. The first task shows under its own name rather than its internal instructions.
- Apply notification policies consistently to informational alerts and browser/native banner sounds; queued alerts respect subsequent policy changes.
- Orchestration now defaults to an agent you have installed, so a Claude-only machine no longer sees a Codex model as its executor.
- Distinguish reading options from session actions in conversation headers with a sliders icon and a clear accessible label instead of two adjacent dots buttons.
- Peer-attribution chips ("claimed via ccc-inject → ccc-uds · reply route available") no longer balloon into a tall one-word-per-line blob on phone-width screens; they wrap as compact labels.
- Show inline image previews for screenshot paths in peer reports, including filenames listed beside a shared report directory, with full-size viewing on click.
- Keep sessions with pending agent work in Active after an earlier ticket closure, and show a bold, colored “Waiting for agent” status on desktop and phone.
- Performance alerts reuse the existing investigation for a topic, including tickets waiting for an answer or review. Sidebar initial loads and list refreshes share one investigation and receive throttled evidence updates. New investigations use atomic deduplication and the deep workflow.
- A dead permission prompt no longer uses a raw process probe that Windows treats as a kill, so the release test gate can pass.
- Private problem reports now identify CCC to the support endpoint, avoiding a firewall rejection of Python's default user agent (HTTP 403).
- The floating open-questions button can be dragged to a saved position. Hold or right-click it to hide it; restore it from Open questions in the actions menu.
- Save edited queue roles and other queue fields together after validating the whole form, so a refused role model leaves the native configuration unchanged. Queue and host feature controls now show saved durability warnings without retrying or claiming rollback.
- Queues on phones no longer says "No queues yet" before the first load finishes (or while offline), and the top bar clears the iOS status bar.
- Fixed Windows proxy registry-key noise in the free-router install log (_run filter).
- Reply chips such as Approve plan now answer a waiting ticket, so the ticket unblocks. They used to send only a chat message and left it blocked.
- A large process no longer pops the "Runaway process detected" dialog. It stays listed in the Health panel, and browsers, editors, CCC itself and process trees holding agent sessions are never flagged for it.
- Sidebar search now finds a session from four or more characters of its id, even when the session is old or not loaded.
- Show new Codex sessions from every configured account while a full sidebar rebuild is deferred, and refresh the archive on thread additions without rebuilding it for every streamed turn.
- Opening a long session no longer freezes the page for many seconds: a Settings observer searched the page on every transcript change, Codex tool groups were rebuilt per event, and each new message made the next open re-read the whole attribution journal.
- Validate and publish the complete queue configuration once, make network saves atomic with stale-draft protection, and serialize feature-switch updates without losing unrelated fields. Keep later reconciliation, restart and history outcomes separate from saved configuration.
- Enlarge phone controls for queue configuration, network settings and preview switches while preserving their native behavior.
- Share this run hides more: every bare number of four or more digits, digit groups and seed words split by any punctuation or line breaks, everything after a password word on its line, the block under a label that ends a line or heads a table, and digits after PIN words such as `door code`. Reasoning, local command output, peer and queued messages, hook and IDE text, subagent turns, private planning and messages other people sent through a chat bridge are left out, and the final check now reads the export with its own tokenizer.
- A word in **Also hide** now always beats **Keep these words**, also hides its plural and unaccented forms and any tool name holding it, and a list too long to use stops the export instead of being shortened.
- Share this run no longer exports other people's chat messages as your prompts. A session holding a chat bridge message is refused on any engine, and Hermes sessions export only from the desktop app or when every prompt was sent from the dashboard.
- Share this run now includes prompts typed in the dashboard. CCC records a fingerprint of each dashboard send and matches it to the transcript row, so prompts dispatched by agents still stay out.
- Share this run hides a password written on the line after a label such as `The password is:`, and reads tab, semicolon and quoted table headers. Copilot Chat thinking and progress parts, Aider and Antigravity console output, and Grok sub-agent progress stay out, and an unreadable hide list now stops the export.
- Share this run now needs proof on every engine. A row with no proof stays out, including older Claude Code SDK rows, queued messages and dispatched slash commands, and terminal prompts count only on Claude Code and Codex. A session with no prompt CCC can prove you wrote is refused, and so is one holding a Claude channel message such as Telegram.
- Share this run hides more passwords made of ordinary words: `wifi:`, `p:`, `p/w`, `code word`, misspellings of `password`, `vault key`, `the key is ...`, `admin / ...` and `... that's the password`.
- Avoid repeatedly processing identical safe replies when exporting long session replays, while preserving redaction counts and final verification.
- Share this run: clicking Steer on another agent's message no longer turns it into your prompt. The message keeps its sender, on queued cards, Steer all and delivered rows, and a steered message with no known sender stays out of the export.
- The dashboard no longer pauses every request for up to several seconds while it loads a refreshed session list. The rebuild result now arrives in small pieces.
- Faster sidebar and live-session discovery by using the native timestamp index for bounded Codex thread queries, while preserving legacy timestamp fallbacks and result ordering.
- Moving a session to split view reliably opens a different visible session on the left and keeps it focused. If no other session is visible, the view stays unsplit.
- Keep the current successor as a ticket's session-row lead when an earlier session receives late activity.
- fixed: System pill and CPU chip now open the live resource snapshot (CPU, memory, hogs) first and auto-loaded, instead of the setup-only Health checks list.
- Public usage stats no longer run out of their daily database reads. Numbers are now computed at most once an hour, and if the database is unavailable the stats page gets the last good numbers, marked as stale.
- Ticket chips under session avatars now wrap long refs onto two lines instead of truncating them with an ellipsis.
- Auto-titles for Codex sessions that open with a vague prompt plus a pasted image ("what are these?") now use the user's later messages instead of titling the image.
- Read aloud no longer pauses between clips when the dashboard is busy. On browsers with MediaSource, a read now plays as one stream with its clips appended ahead of the listener, so a blocked page can't delay the next clip. Starting a new read also stops the old read's unfinished clips, and a cold read's second clip now uses the voice already prepared for that message.
- Switching voices during a read no longer stalls the new voice, and an interrupted start no longer drops the read to the slower clip-by-clip player.
- User messages containing pictures stay expanded and show their images by default, including in compact view and when the ask is pinned.
- Voiceover skip (">") now falls back to the browser voice while the free voice makes the target clip, and jumps to the next bullet when one starts before the next sentence.
- Windows onboarding: Node.js 22 now installs through winget, the supported Node range matches freellmapi (<25), and the free-router first task no longer inherits stray `CLAUDE_CODE_*`/`ANTHROPIC_*` variables that caused 401 errors.
- Windows launcher now installs watchtower if missing; install must not start router before .env exists (free_router.start guard).
- Fix cramped Working now rows on phones, use compact engine icons, and show ticket identities and titles for workers waiting on input.

## [5.43.0] - 2026-11-02

### Added
- Added an account avatar pinned to the bottom of the applications rail: it shows this machine's CCC Cloud connection state (green only when paired, enabled and online) and opens a popover with the masked account identity, the machine's device id, Sign in (opens the real Network access pairing flow from any page), and Sign out of this machine. The Report a problem flag moved off the bottom edge and now rides mid-rail.
- Sidebar: new **All** tab, first in the row, lists Features and Small bugs tickets together, newest first.
- Added a browser preference workbench in Settings → Workspace to review supported overrides, export/import nonsecret profiles, preview resets, and undo the latest workbench change. Changes reload the dashboard after saving; stale previews and invalid profiles are rejected. Added notification policies that coordinate alerts and completion sounds while preserving custom combinations and browser permission control.
- Long-press or right-click the floating Call button to hide it, with the option to show it again in Settings. Dragging and ordinary taps still work.
- Show live startup diagnostics for new Codex sessions, including pre-response elapsed time, thread creation, turn acceptance, first event, reasoning, and first text. Keep the timeline visible in the spawn log and measure browser and server milestones from the same submit action.
- Make every session lifecycle category expandable with keyboard-accessible headings and remembered choices per tab. Archived starts collapsed, while search temporarily reveals matching content.
- Stage conditional WatchTower answer delivery with exact source snapshots and validated receipts, preserving existing reply routes until unified workflow admission is enabled.
- Add bounded, nonsecret machine and queue configuration history with previewed, revision-checked undo and explicit interrupted-save recovery states in Workspace preferences.
- Preferences now reviews supported browser, machine launch-policy and queue customization together, distinguishing explicit saved defaults, inherited and shadowed values, unavailable evidence and context-dependent baselines. Scoped Edit actions reuse existing editors; profile and history boundaries are unchanged.
- Stage durable decision answers with revision checks, duplicate suppression and source-receipt recovery; this foundation does not enable a new answer endpoint or change existing delivery routes.
- Add a shadow decision-request registry and read-only source coverage endpoint with stable source identities, preserved legacy references, explicit stale-source diagnostics and no changes to live answer delivery.
- Show explicit initialization provenance for legacy owner questions, distinguishing a newly initialized episode from its unknown historical block date.
- Decision Inbox explains when cards are created and shows each item’s source, recorded trigger, and repeat reports. Includes mobile access guidance.
- Decision Inbox now shows all retained sweeps with exact timestamps, added decisions and sources, skip counts and errors, replacing the generic explanation. New sweeps retain source snapshots and manual/scheduled triggers.
- Add Decisions 2, a deterministic guided question queue with exact ticket questions and receipt-based reply handling; no model calls, with source answering still disabled by default.
- Bundle a portable `q-next` counter and shared user question tagging guidance with standard setup and CCC session prompts; offer reversible Claude/Codex global instructions through config consent while preserving custom helpers and existing counters.
- Added default-disabled, source-bound answer APIs with separate record, status, send and receipt-reconciliation operations; retries preserve the original answer identity, and source acceptance never implies completed work.
- Add an explicit Archived section below Finished, with Archive actions on ticket rows. New owner messages immediately return finished work to Active and reopen its ticket. Preserve saved task titles through frontend row shaping.
- Add opt-in owner-answer controls with separate Save, Send and receipt-check actions, frozen submission recovery, and retained rejection history; answering remains disabled by default.
- Add selected-field portable host preference profiles to Workspace Preferences, with explicit native-policy import previews, source checks, operational history, and separate browser applies.
- The image viewer now offers Zoom in, Zoom out, Actual size, and Fit controls. Enlarged images can be scrolled on phones and desktops.
- Settings now explains saved launch routing for a new local session, an unpinned
worker or a selected queue, including value sources, effective queue pins,
fallback candidate order and unresolved runtime headroom decisions. The preview
is read-only and marks unverified consumer resolution explicitly.
- Mobile More now includes the shared app catalog. Apps open inside the dashboard with persistent bottom navigation, app switching, browser Back, and direct-link/reload support. Desktop app navigation is unchanged.
- Phone bottom nav gains a first-class All button (idea-tickets flag) as the leftmost destination, promoted out of the More menu — the bar is now All / Features / Bugs / Workers / More.
- Queue-local worker policy shows saved launch routing and sources, with staged Override and Follow default actions for engine, model, effort, failure fallback and headroom dispatch. Previews protect against stale saves and preserve unrelated queue metadata; the cross-queue report includes manual queues and keeps bulk pin removal.
- Session rows now have a one-click mismatch report button that files a Decisions Fix ticket with the observed status and choices, an independent transcript snapshot, session identity, and screenshot evidence when available.
- The session-row thumbs-down button now opens a small optional description field before sending a report. Your note is saved with the ticket and its captured evidence.
- Add authoritative local owner-request coverage with durable source binding, ordered reconciliation, and withdrawals scoped to proven source membership; cached observations cannot overwrite the canonical source state.
- Allow disabling off-dashboard stopped-session alerts with `CCC_ALERT_SESSION_DEATHS=0` while retaining dashboard notifications and other alert types.
- Add explicit session-question lifecycle events with local visibility by default, revision-checked promotion, durable audit history, and local answer reporting; ordinary question tags do not enroll requests.
- Add a saved By state / One list control for ticket session lists. One list combines active, finished, and archived sessions using the selected time, project, or cost ordering.
- Add shared “Where this applies” guidance for Settings and contextual preference editors, distinguishing browser, host, repository, queue, session and external ownership without changing native save behavior.
- Settings now groups engine setup, session defaults, queue engines, model routing, provider keys, and voice controls into focused panels. Inspect seven-day starting-model counts and effective auto-drain queue routing, preview applying worker defaults to auto-drain or all active queues, and use clearer labels, keyboard navigation, search results, and mobile layouts.
- Added a Decisions tab with a shared owner-question table, explicit local-session promotion, delivery states, and visible coverage gaps; source checks do not run scans or models, and unavailable sources never appear as an empty inbox.
- Add engine-neutral takeover observation and exact-session delivery adapters, with bounded native transcript reads, persisted user-input receipt evidence, and guarded delivery to current ACP connections or native session resumes.
- Preserve validated producer links to exact owner-question episodes, freeze their source binding, and reserve one delivery owner per canonical question; reject stale links and legacy actions on outbox-owned cards while retaining existing references.
- Let worker defaults explicitly follow new-session defaults, with effective
worker fields saved atomically for queue launchers. Independent worker settings
are preserved for return; queue pins, fallback policies and active runs keep
their existing behavior.

### Changed
- System status now opens actionable health checks from saved launch policy and cached engine/service evidence, with canonical repair links and explicit unchecked, stale and unavailable states. Service checks and resource diagnostics remain explicit actions; opening Settings reads launch defaults without seeding or migrating them.
- Group repeated Hermes CLI batch tasks under a collapsible task row, even when generated titles differ or other sessions appear between runs. Individual sessions remain accessible as indented rows, with separate groups for each profile, model, and folder.
- Blocked ticket messages now lead with the decision and offer a cached plain-English explanation of the proposal, tradeoff, and alternatives. Technical wording stays expandable, and the current question links directly to the reply box. Explanations use the optional Claude CLI with tools disabled; the original remains readable if it is unavailable.
- Make green completion checkmarks visibly heavier in both session row layouts.
- Tighten child session rows to single-spaced lines in expanded lane groups.
- Combine attention and working sessions in one Active section, with items needing input first.
- Move repository avatars beside repository controls, conversation text size into
reader actions, and session/queue presentation controls into their view menus.
Settings keeps navigation links instead of duplicate editors; existing control
IDs, storage formats and contextual reset actions remain available.
- Sidebar rows that wait on a decision now read "Decide" and show one tap-to-send chip per option, instead of "Next: Answer Q…". Agents are asked to supply the option chips; older answers get chips derived from their "A or B" wording.
- Decision Inbox now has numbered expandable rows, question references, local timestamps, search, status/source filters, sorting, paginated history, and explicit feed freshness/error states. Retained history is no longer truncated to 200 API items.
- Engine setup now uses one connection flow for choosing an engine, installation, native sign-in, explicit setup checks, staged launch-default review and entry to the session composer. Local setup evidence is distinguished from live connectivity, legacy setup entries redirect to the same flow, and saved defaults remain unchanged until explicitly applied in Launch policy.
- After a restart, the hourly engine and model-catalog maintenance pass waits out the boot burst (90 s, CCC_BOOT_WARM_DELAY_S) instead of competing with the dashboard's first loads.
- Redesigned Jobs around attention, upcoming schedules, recent results, and a searchable inventory. Added explicit statuses, project and status filters, accessible expandable run details, and clear labels for estimated or outdated schedule data.
- Mobile search now opens from an icon beside New session and focuses the existing field. Hold the floating TTS debug header to confirm hiding the panel and cache markers.
- Phone Advanced keeps tabs in a single strip — the bottom nav — with All/Other under its More menu. The new-session screen now shows the selected repo as 'Auto · repo · Change' (tap to expand the full picker), and spawning lands on a sidebar tab that actually lists the new session.
- Simplify sweep history to one row per decision with only Pacific date/time, decision reference and title, trigger, and decision-specific LLM usage.
- Add a metadata-only optional capability catalog for voice, remote access, free-model routing, hands-free operation and preview feature gates. Fresh setup is deliberate, existing configuration stays accessible, and native runtime controls retain their actual effects. Viewing Phone access no longer enables its preview flag.
- The relay client remains public; the wire protocol specification is now maintained separately. Public setup and security guides remain available, and existing repository history is preserved.
- Bring provider accounts and named service credentials into one Connections directory, with existing secure editors, explicit credential replacement, and storage-versus-access status.
- Spawned sessions now hide only the machine JSON lines (`NEXT_ACTION`/`COMPLETION`) of the `<session-state>` footer inside an HTML comment: markdown-rendering terminals show the readable DID/INSIGHT/NEXT_STEP_USER summary and skip the JSON, while all block formats still parse.
- Moved the session list’s By state / One list controls into the three-dot view options menu, including the phone menu.
- Show completed session summaries with a green checkmark, emphasize decision labels in bold amber, and start child lanes collapsed unless explicitly expanded.
- Highlight Working with a soft green glow and give Finished a quieter, stronger label. Keep status emphasis synchronized with live updates and respect reduced motion.
- Refine the Features and Small bugs session lists with Needs you, Active, and Finished sections, stable ordering across status updates, compact project marks, and a quieter toolbar. Idle turns and sessions ready to close remain Active until explicit closure; archived deletions stay separate. Move plan usage and performance diagnostics into an expandable footer drawer with a visible low-capacity warning.
- Keep Settings focused on preferences: workspace launchers and Help move to More,
service operations live in System status, and starting-model counts live in
Stats & usage. Existing action IDs and retired Tools/Help links keep working,
including on phones and with the keyboard.
- Settings now has six task-based destinations instead of a long list of pages. Launch defaults come first; setup, queue overrides, routing, reports, and tools expand inline. Existing section links still work, duplicate tour navigation is removed, and search finds collapsed settings while preserving hidden controls and disclosure state.
- The sidebar toolbar's engine-filter button and the "Table" toggle have moved into its ⋮ menu. The menu is now always available and shows the engine buttons in a row, plus a "Table view" item with a check mark when it is on.
- Saved session/worker routes, worker fallback and managed capability profiles now
share one staged Launch policy editor with validated preview and atomic apply.
Default shortcuts and first-run setup lead to that workflow. Existing policy
schemas, consumer-specific restrictions and metadata on retained routes remain
intact; queue pins and runtime routing decisions stay independent.
- Show decision sweeps as a flat table in Pacific time with added decisions, sources, and explicit LLM usage. Hide empty script-only runs and record model request counts, including failed requests and retries.
- Images returned by tools now show as half-size thumbnails, several per row, with a (+) button to enlarge them.
- The TTS queue inspector ("TTS: N sent · N waiting") can be dragged anywhere on screen by its header, with a mouse or a finger, and remembers where you left it.
- Voice setup now brings dictation availability, read-aloud output, live call defaults, offline speech and call shortcuts into one Settings workflow. Existing setup links redirect there, saved unavailable voices and profiles remain selected, and status distinguishes configuration from an actual microphone or connection test.
- Session takeover delegates supervision to compatible WatchTower installations,
independently of browser refreshes. Existing handoffs migrate with their reminder
budgets, owner questions and cancellation state; answers have a single delivery
owner. The sidebar distinguishes pending delivery from confirmed supervision.
Guarded delivery stays in the same session and never falls back to a queue or
changes its permission settings.

### Removed
- Removed the separate Wrap and Details controls from session toolbars; Coding and Workers keep the combined Compact / Cozy / Detailed display control.
- Removed the obsolete Features / Small bugs migration banner now that the All tab provides a combined session list.

### Fixed
- Move answered decisions below waiting items immediately within the combined Active section, including while hovering.
- All sessions now sorts active rows by recent activity, interleaving questions with working sessions and using consistent timestamps instead of putting older questions or pins first.
- Keep Sessions in memory when switching to another dashboard app, so returning preserves the view and drafts without a page reload.
- Archive refreshes stay responsive while the ship index is updating; continuation titles remain durable for explicit spawns and renames.
- Sessions started on GPT-6 Astra are named after the request instead of the "<astra-guardrail> You are running as gpt-6-astra…" preamble CCC adds to their first prompt.
- Keep ticket numbers and engine badges in square project avatars, and remove the extra ticket metadata row.
- The dashboard responds sooner after a restart: the notification scheduler's spend totals are now summed inside SQLite instead of parsing every usage row in Python, which blocked other requests for about 2.5s on each boot.
- Explicit short category choices in older session footers now get reply chips; agent instructions also request chips for categorical clarification questions. Offline tasks remain text steps.
- Preserve compact child engine icons in flat search results and keep inherited ticket references from expanding child rows.
- Use compact engine icons for child lanes without their own ticket, avoiding large placeholder project circles.
- Codex diagnostics requests now return promptly while slow checks run in the background, with explicit collecting and refreshing states and bounded concurrent collection.
- Codex live text no longer waits for redundant engine metadata reads when the current connection already knows the session's workspace.
- Codex Send now explains when a model switch is pending instead of sending into the previous model's running turn; queued messages stay queued for the selected model's next turn.
- New Codex sessions and continuations open their confirmed thread immediately, without waiting for the full session archive to refresh.
- Codex sessions show the submitted prompt immediately and bind their accepted session without waiting for the full sidebar refresh. Live answers survive transcript handoff and reconnects, and startup timings record visible output separately from time spent in hidden tabs or other sessions.
- Codex continuation sessions now attach to their ticket as successors (`continued`) instead of `child`, so the freshest leg can lead a ticket cluster; existing mislabeled entries are relabeled once on upgrade.
- Prevent concurrent sidebar requests from failing when another connection holds the session index during initial SQLite journal setup.
- Switching the sidebar to a repo for the first time after a dashboard restart no longer takes 5-18s: the worktree/branch detection for each session is now saved to disk and reused instead of being recomputed from every transcript.
- Keep child repository portraits inside their compact row without overlapping the next lane.
- Compact transcript disclosure arrows expand their own command group consistently; a separate Fold button collapses the whole tool run.
- Keep session workspace, context usage, and model controls on one row in narrow panes; shorten Token Sitter to TS and trim secondary details when space is tight.
- Keep Repository appearance out of the composer and bottom session bar until its settings action is opened, and remove the editor from the layout when closed.
- Count instruction blocks in agent config consent summaries and describe config edits accurately, including when only question guidance is waiting for approval.
- Keep contextual Settings links within narrow screens and give reader text-size controls larger phone touch targets.
- Leave desktop reader header actions unobstructed by notification toasts.
- Session continuations show their current agent plan instead of an earlier conversation's saved AUTO question when no user action is currently needed.
- Live row updates survive temporary visibility changes during resizing, keeping the latest status while the stream reconnects.
- Keep shadow coverage responsive during registry contention, avoid reimporting unchanged cards and open existing identities without taking a write lock.
- Update session rows and reply buttons from the latest owner decision even when automation retains a waiting or takeover flag.
- Keep Decisions within the normal sidebar and add prominent ticket links that open the originating ticket's context without reloading the question list.
- Persist continuation topic titles and expose stable root session identity independently of loaded ancestor rows, preserving the root topic across multiple continuations and generated task-title updates while honoring explicit root renames.
- Keep saved task titles available after refreshes that return continuation boilerplate, and serialize session renames so concurrent writers preserve each other's names.
- Already-running Claude sessions receive reply-chip guidance through the prompt hook on their next normal turn, without waking idle conversations.
- Expose Archive on historical Finished rows and protect explicit archive state against delayed polls, including after a confirming local render.
- Keep the read-only work badge stable when a finished agent remains alive, preventing sidebar rows from jumping during status refreshes. Clarify that the badge does not restrict replies.
- Move streamed decisions into Needs you immediately, including while the cursor hovers over a session row. Keep status text and lifecycle grouping synchronized in both directions.
- Show a reply's decision and authored options in the session list as soon as its footer reaches the open conversation or live spawn feed, without waiting for another poll or tab switch. Preserve richer metadata when duplicate feeds race.
- Keep sidebar tab selection independent per browser window/tab and retain each window’s selection on reload.
- Show the conversation's repo path, context usage, and model immediately from
loaded session data, and keep the bar visible while workspace details refresh.
- Preserve the listening socket across in-place macOS restarts when Darwin rejects the SO_ACCEPTCONN query, keeping queued connections available to the successor.
- Opening a large screenshot no longer freezes the dashboard on a slow remote link: images over 150 kB open as a small JPEG preview, with a **Full size** button for the original. Download still saves the original file.
- Keep the mobile Ticket button directly accessible and fit embedded apps and bottom navigation to the visible screen, respecting iPhone safe areas.
- Keep the repository path, context usage, and model visible in narrow session composers by wrapping the status strip.
- Session names use the full text width in narrow desktop sidebars, with context percentage, report control, and activity time below the description.
- Show the next reply's choices after answering an older question, while preserving newer approval and question events.
- Fix batch session grouping for live sidebar previews that normalize away blank lines, so repeated runs appear under one collapsible task row.
- The session view's top bar now shows the same name as the sidebar row for continued sessions, instead of CCC's "You are continuing a task from an earlier session…" handoff text.
- Show pending agent work or external dependencies in open session summaries instead of repeating completed milestones.
- Match session avatars to the clean project marks: centered initials in a quiet square, with ticket references in row metadata instead of stacked numbers and engine badges.
- Keep injected question guidance out of question tracking and document the default counter installation.
- Keep the agent configuration dialog above announcement banners so its title remains visible on phones.
- The Queue panel and the sidebar's ticket badges now download only tickets that changed (`/api/queue/list?since=<version>`) instead of the whole multi-MB board on every queue change, and worker heartbeats no longer trigger a ticket reload. On a slow connection the full board held the page's single connection for 5-15s and every other request (session list, health, voice) waited behind it.
- Queues now shows deferred and dependency-waiting tickets without misleading launching or stale-claim labels; historical session links remain available.
- Keep decision buttons below their prompt and wrap long labels so phone users can read every choice beside the audio control.
- Repo-scoped polls (deploy status, Next.js status, throughput) no longer stall for 2-3s: every such request re-recorded its repo as "recent", which rewrote the recent-repos file and dropped the known-repos cache even when nothing changed, so the next requests waited on a cold disk walk.
- Restarting the dashboard no longer causes a burst of HTTP 502 errors behind a reverse proxy such as `tailscale serve`. The restart now lets in-flight requests finish and passes the listening socket to the new process, so requests made during the restart wait for it instead of failing. A message that was already delivered no longer shows "Resume failed: HTTP 502" and then sends twice on retry.
- After a restart, the savings and background-runs panels build faster: model pricing lookups are memoized instead of re-running regexes for every transcript row.
- After a restart, the model picker catalog and polled panels (savings, headroom, issues) are built once and shared by concurrent requests instead of once per request, and a catalog rebuild reads the model policy file once instead of thousands of times.
- Reloading the dashboard right after a restart shows the sidebar immediately from the last saved session list while the fresh list is built in the background, instead of waiting up to 40 seconds.
- A dashboard tab left open across a restart also gets the saved list right away (or a 304 when it already holds it) instead of waiting for the first rebuild.
- After a restart, cheap sidebar reads (queue status, history, live activity) no longer queue for up to a minute behind slow cold rebuilds: background reads whose recorded CPU cost is small skip the shared slots.
- The sidebar list looks up continuation topics in a few batched queries instead of several per session, and concurrent Codex stuck-summary requests after a restart share one scan.
- Review requests with an explicit artifact link now show an action chip even when the assistant omitted reply actions. The chip opens the artifact without sending a reply or approval.
- Sidebar rows with decision chips keep the read-aloud speaker on the same line as the chips, so they no longer spend an extra line on it.
- Runaway detection recognizes completed, verified read-only reports as progress for Claude and Codex sessions, so active verification work is no longer mistaken for a stagnant loop. Identical repeated reports and incomplete work do not reset stagnation.
- Typing in the session search box no longer shows the native browser autocomplete popup (a stray "old UI" chip under the field).
- Keep the selected new session visible by following it to Small bugs when automatic
classification finishes. Background sessions and manual tab navigation keep their
current sidebar tab.
- Keep All, Features, and Small bugs populated from the cached session preview while the session feed loads, and prevent large worker fleets from crowding ticketed sessions out of the preview.
- Restore newest-first ordering within session lifecycle sections. New activity now moves an existing ticket above older sessions; equal timestamps use a deterministic tie-breaker to prevent polling jitter. Pinned rows and explicit project/cost grouping retain their existing priority.
- Preserve a continuation's original topic or manually assigned name, followed by its current task, across session lists and conversation headers.
- Keep first-run notices clear of phone controls: reserve the wrapped intro-banner height and place the install prompt above bottom navigation. Pinned sessions now obey search queries instead of appearing as unrelated matches.
- Keep the sidebar More actions menu within the screen on phones and narrow sidebars, with scrolling for shorter screens.
- The sidebar search field now shares the New session row when there is enough room, and wraps onto its own row in narrower sidebars.
- Keep session activity times at the top right of narrow desktop sidebar rows.
- "Move to split view" now leaves focus on the newly loaded left pane, instead of the moved pane taking it back a moment later.
- Keep a submitted session Active and Working through delivery acknowledgment, and follow fresh replies from historically finished sessions without waiting for a list refresh.
- Show prominent decision references in sweep history and link directly to the matching inbox item. Cards without a Q-reference now use persistent D-numbers instead of internal hashes.
- Session takeover uses a shared lifecycle across engines, with engine adapters
for session observation, same-session delivery and receipt verification.
Auto remains available across engines, and requests rejected by the former
engine restriction recover through the normal adoption path.
Native session settings remain authoritative over ACP facade defaults when
capturing settings for a later same-session resume.
- Bound Devin takeover transcript materialization by bytes as well as message count, retaining complete recent messages and pausing when the latest message exceeds the read budget.
- Keep takeover observation responsive by sharing one owner snapshot per request and bounding worker snapshot reads; unavailable owner state pauses delivery without starting a competing native writer.
Dashboard-owned ACP engines keep their local owner instead of querying an unrelated worker.
- Current decisions and resumed work take precedence over an older ticket closure; selecting a conversation no longer freezes its attention category.
- Bundle tool-returned images into one thumbnail gallery when only tool calls separate them, keeping zoom, Open, and Download available for every image.
- Images returned inside a tool output (for example a Codex image generated inside `exec`) now show inline in the conversation, with Open and Download links, instead of being visible only to the agent.
- Keep expanded compact tool output and the reading position stable as new tools arrive. Expanding a shortened Codex tool result now loads its complete saved or live output.
- The usage-limit watcher no longer stats every Claude transcript on disk every 45 seconds; it rescans only project folders that changed (with a full sweep every 5 minutes), which cuts background I/O that slowed the sidebar after a restart.
- Keep the Working status and glow after a new owner message supersedes an older idle or waiting snapshot.
- Working sessions move from Needs you into Active immediately, including the open conversation and live status updates.

## [5.42.0] - 2026-10-31

### Added
- Ticket rows show an AUTO switch under the avatar: purple and moving while CCC drives the work, amber when it is waiting on you, faint when you drive it. Click it to hand off or take back.
- Child lanes show only a tiny model icon instead of a repeat of the parent's numbered avatar.
- Features and Small bugs now manage themselves (idea tickets). A finished session closes its ticket with its own summary and moves to Archived. A session that still has work it owns is handed off: CCC tells it to drive the ticket to a verified close and watches it, nudging a stalled session and turning it into a "Needs you" question if it stays stuck. A new 🤝 Hand off button does the same for any row, including one that is mid-deploy. Handed-off tickets sit in a collapsed "Handed off" section with a Take back chip. Rows that need you say so, with an Answer or Open chip.
- Ask for a server URL on first iOS launch, remember it on the device, and provide native Settings and Retry controls that remain available while offline.
- `GET /api/telemetry/health-report`: a local, nothing-sent health snapshot, last 24 hours by default or `?hours=` up to 7 days (view-switch, conversation-open and rail latency histograms with p50/p75/p95, bucketed session, Decision, message, and WatchTower counts) to paste into bug reports. Rail clicks now record `view_switch` timings and the rail's app fetch records `rail_apps`. See docs/telemetry.md.
- `ccc brief` and `/api/memory/brief` now show a session's continuation predecessor and successors, tagged with the machine they live on. An origin that lives on a paired peer is looked up there (one hop, bounded deadline), and a session handed off to another machine shows the successors it got there. Trashing a session no longer cascades into an origin that only exists on another machine.
- A ⚑ Report flag on every page opens Report a problem, which now sends privately by default (you get a report ID) and attaches a 7-day diagnostics report you can inspect under "Show exactly what's sent". A public GitHub issue remains the second option; the mail-app draft option is gone.
- Runaway card: **Hold** stops a session waking itself (timers, cron, /loop, WatchTower and peer messages, Codex goals) until you click **Release**; a send from the CCC composer also releases it.
- The runaway-session detector now also watches Kimi, Devin CLI and Hermes sessions, not just Claude and Codex.
- A "Runaway" card at the top of the dashboard lists sessions that keep working on their own (timer wakes, goal continuations, WatchTower pings) long after you last spoke to them, with nothing changing. Each row shows turns, hours, idle streak and cost-weighted tokens, with Open and "Let it run 24h". It only reports; it never stops a session. Claude and Codex sessions; `GET /api/runaway`.
- Show purple TokenEconomizer chips for its CLI commands and a conversation annotation for recorded hook activity and optimization actions, without implying measured savings.

### Changed
- Codex `gpt-6-astra` spawns now always get the astra-guardrail skill pasted into their prompt, even on machines that allow Astra; before, only blocked-and-confirmed spawns did.
- The AUTO switch changes colour as soon as you click it instead of waiting for the server; it reverts if the request fails.
- Remove redundant Take back chips from handed-off sessions; use the AUTO switch to return to manual control, while keeping Answer for blocked sessions.
- Child lanes no longer show Close, Answer, Take back, Open or Hand off; they run, end and report to their parent row, which keeps those actions.
- Child session rows in the sidebar now fit on one line: a smaller avatar, the title, the latest update in a smaller font, then context % and age.
- Ticket rows with lanes are more compact: no ticket chip strip under the title, no rail or divider lines between the parent and its lanes, no empty line above the "↳ N lanes" chip, and no separate Collapse button (click the lanes chip again to collapse).
- Every message sent into a session now carries one `delivery_id` from the `/api/inject-input` response through the queued-message card to `/api/pending-input/cancel`. Queued cards pair with the composer echo by that id, so two queued sends with the same words stay two cards and Cancel removes the one you clicked. The id is additive: text-based cancel still works.
- Handed-off tickets stay where they are in the Features and Small bugs lists, marked by their AUTO switch, instead of moving to a separate "Handed off" section.
- Queued messages recover faster: the terminal-queue watcher and the inject router now share one liveness snapshot per delivery attempt, so a status flicker between the two reads no longer re-parks a cleared message for a minute, and the tool-child process scan runs once per tick instead of twice.
- Session recall stays fast on large session archives. The recall index's periodic sync now runs in the background helper process instead of on the dashboard's own threads, and title/snippet lookups for recall hits go through a row map instead of scanning the whole index. `CCC_BG_HELPER=0` keeps the old in-process sync.
- Session recall answers in the conversation-reader process instead of the dashboard, so a busy dashboard no longer slows it from tens of milliseconds to seconds. `CCC_CONV_READER=0` keeps recall in the dashboard.
- In a new session, opening the model override ("Change") now shows the engine, model and effort dropdowns right above the suggested model chips, and the toggle reads "Collapse" while open.
- Sidebar rows show the read-aloud speaker only when there is an answer to read, and with a mouse only while hovering the row (or while it is reading).
- Features and Small bugs now show a single **Archived** section. Trashed tickets appear there too, and their rows offer Archive and Restore instead of Trash.
- Session rows list their recorded tickets by number only; the expandable list of ticket titles under each row is gone (click a number to open the ticket).

### Fixed
- Queued follow-ups to aider sessions now drain: the resume-queue watcher and the inject router share one engine transport table instead of two hand-written copies, and the watcher's copy had no aider branch.
- Phone-width session rows now show the AUTO handoff switch under the ticket avatar, and child-lane titles on desktop sit right beside their small model mark.
- Fixed ccc restart wait: detects exec restarts via started_at
- Child lanes no longer pick up a Close button when a live status update marks them finished; only the parent ticket offers Close.
- Child lanes in the chat-list sidebar layout now show only the tiny model mark under their parent ticket, not a second full numbered avatar.
- A session that only closed a WatchTower ticket (never claimed it) is no longer renamed after that ticket, so idea-tracked sessions keep their own title.
- Codex replies no longer appear twice in a live session: rows streamed during a turn now carry their turn id, so the live preview copy is matched and removed.
- Codex thread lookups and custom-repo reads are cached by file signature, so polled stuck-summary and repo lists stop reopening SQLite and re-resolving paths on every call.
- Codex tool groups no longer count a live tool row that the saved transcript already replaced ("4 tool calls" over three rows), and their headers now show the purple wt / ccc / CCC API chips in every view, not only in compact view.
- Codex turns that end with an error (usage limit, sign-in expired) now show the reason in the transcript instead of "No visible response".
- Earlier-message loading now bypasses background polling, times out with a retry button, and clears its loading indicator reliably. Search rows with folded earlier sessions now provide an expandable list to open them.
- Claude transcripts no longer show a "HOOK {}" row after every tool call when a plugin hook replies with empty JSON, and compact view hides successful hook rows (failures stay visible).
- The session family map now shows node-tagged continuation predecessors and successors across paired machines, including unresolved origins and unavailable peers, using the same bounded lazy resolver as session briefs.
- A handed-off ticket that waits on another ticket, a worker or a client now shows "Waiting on …" with only Take back, instead of a "Needs you" question with an Answer chip, and is not nudged while it waits.
- Session search on hosts with Hermes installed is faster: Hermes message matches are ranked first, and highlighted snippets are built only for the sessions returned, not for every matching message.
- Idea tickets keep the title from the session that started them; a continuation or child session no longer renames a long-running topic.
- The inject-receipt read (`GET /api/session/<sid>/inject-receipt`) is truthful again: a queued message's receipt now settles when its row is committed as delivered on the Codex resume queue (previously only the terminal queue closed receipts, so every Codex-queued message stayed "outstanding" forever) or cancelled by id, and `outstanding` carries a `state` of `queued`, `held` or `unproven` plus the queue name. Receipts nothing settled within a day expire instead of flagging the session for good.
- Restore parent attribution for script-launched Claude sessions on Linux so automated children nest under their launching session.
- A cross-machine continuation origin in `ccc brief` no longer shows as unresolved when a busy peer answers in 1.5-4 s; resolution now uses the same per-peer deadline as memory recall.
- Added a stale-while-revalidate cache for the polled vercel-deploy, issues/all, savings, headroom, repo/worktrees, nextjs/status and throughput/daily endpoints.
- Queued messages in a popped-out conversation show the Steer button again for CCC-spawned Codex sessions: the popout URL now carries the row's engine, not just its source.
- Question chips now appear for bare `Q528` and `[Q528]` references (for example in Codex session-state cards), not only full `[Q528:slug]` tags.
- The queue list and attention feeds reuse their last encoded response between rebuilds, so the polled 20 MB queue board no longer re-serialises and re-compresses on every request.
- The left rail now paints your full app list (Decisions, Savings, your own apps) immediately on every page from the last good answer, and retries a failed fetch; before, a slow or failed app-list fetch left only Sessions and Queues showing.
- Sidebar rows no longer flip status (Working, Close, Next) a few seconds after they appear: the first paint and the live updater now share one set of status rules.
- Opening a session no longer waits behind background polls when the browser is on HTTP/1.x: the click's conversation fetch (and a hover prefetch it reuses) now skips the background request pool.
- Steering a queued message now names its row by `delivery_id` (`replace_queued_ids` on `/api/inject-input`), so two identical queued texts no longer steer the wrong one; releasing a stop-held message keeps the id it was sent with, so its card, receipt and cancel still match.
- Show Close beside the latest ready session-state card, use the same label above the composer, and keep historical assessments from offering stale Close actions.
- A trashed session that gets a new prompt now returns to Active (marked unarchived) instead of staying hidden in Trash; finishing an in-flight turn still leaves it trashed.
- The text-to-speech clip cache and question-tag scanner stop rescanning whole directories on every call, which freed a busy dashboard thread on large hosts.
- Keep theoretical answers and unbuilt product topics open; an inapplicable delivery assessment no longer bypasses Close gates.
- The usage database (`throughput.sqlite3`) now refreshes itself: the dashboard runs an incremental ingest every hour when the database exists, so notification digests and savings lines stop reading a frozen copy. Set `CCC_USAGE_INGEST_DISABLED=1` to turn it off.
- Fixed the Working Now strip sticking on "loading ticket…" / "loading workers": queue SSE invalidations no longer discard in-flight ticket-list reads mid-parse (which starved the cache under workers.json heartbeat churn), freshness expiry no longer un-renders loaded rows, and event-driven repaints are coalesced into one revalidation per burst.

### Security
- The iMessage relay no longer ships a hardcoded contact; it runs only when `~/.claude/command-center/imessage-relay.json` names a `phone` and `session_id`, and otherwise never polls `chat.db`.

## [5.41.1] - 2026-10-29

### Changed
- The macOS app can keep the CCC server running in a background service (asked once on first launch). Quitting, relaunching or updating the app no longer stops the server or live streams, launchd restarts it after a crash, and the CCC menu has Restart Server and Stop Server and Quit. The dashboard launch agent is now `com.github.claude-command-center.server`, so it no longer collides with the app's bundle ID; an older install is migrated automatically and its plist is kept in `~/.claude/command-center/service-backup/`. New `./run.sh --start-service` and `--stop-service`.
- Open session-state cards with no next step now offer an **Ask for next step** button instead of a dead-end "Not stated."
- Session avatars for ideas and small bugs now show the repo initials above the ticket number.
- The dashboard runs its heaviest background refreshers (GitHub queue watch, queue health, session-graph indexing) in a helper process, so session-list refreshes no longer wait behind them. `CCC_BG_HELPER=0` turns the helper off.
- Messages delivered to agent sessions now carry a one-line `[sender: name (kind) · msg id]` attribution header (about 25 tokens) instead of the full JSON envelope (about 250 tokens); text you type into a session from the dashboard carries no header at all. The full record stays in the attribution journal.
- Phone sidebar: child sessions nested under a parent drop the repeated ticket avatar and use a smaller one-line title and preview, so they take less space.
- The boot splash now loads only the last day of sessions instead of the whole history, so page loads no longer build and parse a ~30MB list next to the sidebar's own read.
- Reopening a conversation now shows the last-seen copy instantly (saved in the browser), marked "refreshing", and swaps in the fresh transcript when it arrives; a busy host no longer leaves the pane blank for seconds. Turn off with localStorage `ccc-conv-cache=0`.
- Cross-machine memory (`ccc memory recall/brief/shipped --scope all`) is faster against SSH peers: the dashboard keeps a persistent SSH pipe to each paired peer, so a query skips the SSH connect and the remote Python startup (warm peer call p50 about 0.5-1.2 s down to about 0.3 s, Mac to VM).
- Queue rows, chips, status dots, tooltips, the ticket detail and the "needs input" counts now say who a blocked ticket waits on. Red "needs you" is kept for a decision only you can make; a client or other outside party shows blue "waiting on <who>", answer delivery and a worker resuming show amber ("answer queued", "answer delivered", "working on answer", "awaiting worker"), and dependencies and deferrals stay neutral. A comment after a question no longer reads as an answer. Workers record the wait with `wt block --wait-on` / `wt wait-on`, or `POST /api/ux-fixes/wait-on`.
- README: new first screen with the latest 33-second product video, fresh v5.41 screenshots (helper lanes, a session asking a question), a clearer pitch, and a single Docs list in place of a dozen one-link sections.
- New-session folder picker collapses to one "Auto · repo · Change" line when smart repo (Jev) is on, matching the model line; Change shows the full picker.

### Fixed
- Dropping a session row onto another row inside an Active-mode object group moves it into that object again and the move persists.
- Queue picker dropdowns and the Queues health strip no longer list queues retired via `wt queue archive` — CCC reads queue-config.json directly and now honors the `archived` flag like `wt status` does.
- Long Codex sessions now show their first prompt at the top of the conversation, above "Load earlier messages", instead of starting mid-conversation.
- ### Fixed
- Deferred tickets with a queued run show a static neutral dot instead of an animated queued-run spinner.
- Fixed the landing page still showing the v5.39 screenshot after the README moved to v5.41, and replaced the em dash shown for unknown ready/worker-slot counts in the queue workload summary with a plain dash.
- A session's "needs you" dot now appears as soon as it asks for permission and clears within seconds of you answering, instead of lingering for about 90 seconds; a terminal session's next turn also shows as working from its first tool.
- The needs-you badge no longer drops while a second tool in the same Claude session is still waiting for permission; it clears once the last pending ask is answered.
- Keep productivity snapshots in memory when the state directory is read-only, so startup succeeds and polling reuses the completed report.
- Queue rows on an in-progress ticket now show an amber "answer queued" or "answer sending" label while your answer is still being delivered. The q2 board's status dot and text for a blocked ticket now name who it is waiting on, instead of an orange "claim unverified" or "stale claim" warning.
- In both the q2 board and the sidebar, an in-progress or stale-claimed ticket whose answer is still queued or being delivered now has an amber status word, dot and row tint. A live worker on a delivered answer shows a green "working on answer". A GitHub-synced ticket that is waiting on someone else no longer tells you to answer it on GitHub.
- Queue board: deferred tickets read "deferred · in 1h" with a neutral dot instead of amber "open"; in-review tickets no longer inflate the Backlog "needs input" count; plain open and working rows are no longer tinted amber like an answer in flight.
- Show deferred tickets first by return time, prioritize current deferrals over past answer delivery, label legacy blocked tickets, and summarize unfinished work, ready tickets, active work, and worker slots in the queue panel. Exclude future deferrals, duplicate followers, and readiness-gated tickets from the ready count.
- Explain unfinished ticket states across queue views, including preparation, dependencies, review, worker assignment, and unverified claims. Separate working and idle counts, label the local machine scope, and prioritize visible queue snapshots so background probes cannot leave the panel showing a false zero.
- Queued messages above the composer no longer flash in and out on every refresh; the tray stays put until the message is delivered.
- ### Fixed
- Deferred sidebar tickets keep a neutral status indicator despite historical worker claims or pipeline stages, and no longer show a contradictory ready badge.
- Speaker: clicking a message whose audio is still being prepared now makes that audio at full priority instead of queueing it behind other messages being prepared, so cold clicks start sooner.
- Stopping a session (Stop/Esc, or a steer that says STOP / "end your turn") now holds its queued after-turn messages instead of replaying them as new turns once the stopped turn ends. They appear in a "Held after Stop" block where each one can be released or cancelled; `ccc held <session>` does the same from the CLI, and `ccc send --steer --stop` marks a steer as a stop.
- Sessions started from a terminal now show up in the sidebar within seconds, instead of waiting up to five minutes (or indefinitely on a heavily loaded machine) for the next session-list refresh.
- Fixed the Working Now strip flashing "loading ticket…" / "loading workers" over live data on every WatchTower workers.json heartbeat: queue SSE hints now expire caches without un-rendering loaded rows, and repaints are coalesced into one revalidation per burst.

### Security
- Add `CCC_PROXY_SECRET` / `CCC_PROXY_SECRET_FILE` backend authentication boundary (`X-CCC-Proxy-Secret` or `Authorization: Bearer <secret>`) to protect against local-program and Docker bridge bypass when running behind an authenticating reverse proxy.

## [5.41.0] - 2026-10-28

### Added
- `ccc restart [all|dashboard|worker]` restarts CCC through the drain-aware restart endpoints and merges restarts requested within 5 minutes of the last one into one deferred restart. Agent instructions now use it instead of `systemctl`/`launchctl`.
- **Tailscale headless install**: scripts/install.sh auto-detects Tailscale and prompts (or accepts `--tailnet` / `CCC_TAILNET=1`) to bind the node's Tailscale IP, configure `network.json`, and apply boot retries with `StartLimitIntervalSec=0` so remote headless setups connect reliably.
- Session-list header now auto-collapses while scrolling down on touch layouts and returns on scroll-up or at the top (headroom-style, no library).
- Optional hourly browser audit checks finished Features and Small bugs rows on desktop and mobile for missing action, question, or Close controls, and files deduplicated WatchTower bugs. Install with `systemd/install-row-audit.sh QUEUE`; reports remain local under the command-center data directory.
- iOS shell: drag the composer chrome down to dismiss the keyboard, plus interactive scroll-dismiss; mic button now uses on-device iOS speech recognition via the SpeechRecognition Capacitor plugin (Web Speech API doesn't exist in WKWebView).
- Option to remove the floating "CALL" voice button on mobile view via Settings > Layout & View, Simple mode settings, and Voice mode settings.
- Add Routine and Deep new-session recommendations using configurable model rankings, thinking levels, fresh usage, reset times, and locally stored subscription or credit preferences. Manual choices remain selected until recommendations are resumed.
- The conversation header now shows the short session ID in parentheses after the session name when there is room; click it to copy the full ID.
- Messages sent through CCC and WatchTower retain a sender snapshot and logical message ID across delivery retries and relays. Conversation sender badges distinguish runtime evidence, caller claims, remote relays, and legacy gaps; none implies authenticated identity. Monthly attribution journals support local cross-application history without automatic expiry.
- The new-session model picker now shows each model's cost next to its name (Devin's free SWE-2 models read "Free"; Claude and Codex show their $ in/out rate per 1M tokens).
- Switch the read-aloud voice mid-read: a new ⇄ button beside the floating speaker (Shift-click for previous) and the rail voice stepper now restart the current read from the same word in the new voice.

### Changed
- Sidebar: a session's child lanes now show as real indented rows under it, with one "↳ N" fold toggle (like the Workers tab), instead of a "↳ N lanes" list of links. The duplicate second lane-count chip is gone.
- Make Routine / Deep the primary new-session choice beside the composer, with the automatically selected model as a secondary override and on-demand reasoning behind Why?.
- Dragging a session row no longer starts a range selection; hold Shift (or Cmd/Ctrl) while dragging to select a range, so a plain drag can move a session into a pane.
- Self-filed perf tickets now compute p95 over steady-state samples only (outside warmup, load1 at or below the core count, at least 30 minutes after a dashboard boot) and report the excluded samples' count and p95 separately, so host overload and restart churn no longer read as a CCC regression.
- Replace the new-session repo matching card with a compact Smart repo status icon; keep token management in Settings → Vault and offer setup from the icon when off.
- Speaker: the latest reply in the focused pane keeps preparing its audio while another message is being read, so clicking "next" right after a read starts instantly; the second clip of a read is shorter (~160 characters) so it no longer pauses after the first sentence; a soft tick plays when a read must wait for its first clip; and an interrupted iPhone stream retries instead of starting over.

### Removed
- Removed the expand/resize toggle from the conversation composer; the textarea still auto-grows with its content.
- Sidebar rows no longer show the meaningless "user" origin chip or an "Object · Inbox" chip for sessions auto-filed into the default Inbox.

### Fixed
- Releasing an unfinished drag of a sidebar conversation inside the window no longer pops it out into a separate window.
- Support Node.js 26 for the free model engine and setup checks.
- Archiving a grouped topic no longer floods its ticket with one comment per session; parallel unarchive handlers now reopen it only once and ignore superseded actions.
- Message attribution uses the platform-safe process liveness check, avoiding terminating processes when checking their identity on Windows.
- Late delivery receipts preserve the complete recorded relay history and permission-mode assertion in sender badges.
- `ccc send`/`ccc ask` to a full session UUID no longer waits on the seven-day session census, so it returns promptly on a busy dashboard.
- Codex conversations no longer repeat an earlier turn at the bottom of the transcript when its start falls just outside the initially loaded window.
- A Codex steer whose reply times out is now checked against the session transcript before it is reported: if the message landed it counts as delivered, otherwise `ccc send` reports "delivery unknown" (exit 3) instead of "send failed", so senders no longer resend duplicates.
- Codex sessions: the in-flight tool card ("▶ Bash …") now expands on click to the full command, `wt` / `ccc` / CCC API calls get the same purple compact chips as Claude sessions, and skill loads (reads of a `SKILL.md`) show as "Skill loaded" cards.
- Codex sends no longer flicker while waiting: the wake progress card and the Working pill stopped swapping places every poll, and the card stays hidden until it has progress beyond the "Delivered" note (it used to say "Waiting for delivery" right under it).
- Sessions no longer report "Ready to close" after doing only a narrow slice of an open-ended request; the end-of-turn guidance now keeps the user's whole aim as the goal and treats further recommended work as remaining.
- Composer messages and inputs without a recorded sender keep normal user-bubble styling without peer badges. Identified agent and service messages retain their sender badges; attribution metadata is preserved.
- Typing in the composer with a multi-line draft no longer makes the conversation jump up and flicker the status pill and Last/Previous button.
- Feature and Small bugs lists now preserve continuation metadata, so a newer continuation leads its topic instead of being hidden as a spawned child.
- Opening a conversation no longer waits behind dashboard background work: opens are served from a separate reader process with its own interpreter, falling back to the old in-process path if it is unavailable (`CCC_CONV_READER=0` turns it off).
- Show depth-specific ranked model choices above the new-session composer, including thinking level, instead of unrelated history and engine defaults. Keep the full catalog and free runtime labelled as manual overrides.
- Fixed Devin session rows showing stale summaries after an ACP turn while the local CLI database had not yet caught up. Newer requests clear the earlier completion state.
- Devin sessions no longer leave an answered message stuck on "Delivered - waiting to pick it up" at the bottom of the conversation, and the note now names Devin instead of Claude.
- Devin CLI sessions now receive dashboard reporting instructions, retain authored action/question/completion state beyond long previews, and expose it in session rows. Hourly audits also detect explicitly ended replies that ask a permission or destination question without exposing a question control; missing footers alone do not trigger tickets.
- Moving an older session to Features or Small bugs now keeps it visible in the destination's recent time window and brings it to the top of its topic.
- **Collapse project groups in Features sidebar**: Ensure session rows and child elements properly fold and hide when project groups are collapsed via chevron or "Collapse all", across both desktop and responsive layouts.
- Idea rows keep the parent session as the lead row; a newer subagent it spawned no longer takes over the row.
- Reviewer and critic sessions that another session starts with `wt spawn` now show under that session's idea, even when the parent joined the idea after the reviewer started.
- **Install background service**: `run.sh` extends the service bind wait from 2.5s to 20s (aborting early if the service fails) to accommodate slower startup on headless hosts, and `scripts/install.sh` avoids falling back to a conflicting foreground instance if the background service is active.
- Lowered the mobile bottom-nav icon row so it sits closer to the home indicator instead of floating above the safe-area dead space.
- Fixed the iOS conversation view sliding under the status bar (fixed panes now add safe-area-inset-top) and made the composer snap above the keyboard instantly instead of settling over 1-2s (Keyboard plugin keyboardWillShow drives --app-vh).
- Fixed the composer refocusing after Send on touch devices, which popped the keyboard back up even when it had been dismissed.
- Shrunk the floating speaker button and rate dial on phones (56→40px, dial 84→56px).
- Fixed the iOS shell so the header respects the status-bar safe area and the composer rides above the keyboard (Capacitor Keyboard resize 'native'; WKWebView never shrinks visualViewport).
- Keep routine task-dispatch acknowledgments out of the Jobs day timeline while retaining them in job details.
- The sidebar no longer re-downloads the whole session list when an idea ticket, parent link, or usage-limit resume changes; open pages get a small delta with just the affected rows.
- Fixed mobile session rows clipping question chips, action buttons, and speaker controls beneath the session ID. Controls now reserve their full height and wrap on narrow phones.
- Mobile now opens Simple Home by default when no interface mode has been saved, while preserving explicit Simple or Advanced choices.
- Desktop Mobile view now condenses worker ticket history like the phone does: the "N recorded tickets" label is gone and the ticket chips sit on one line.
- Turn-end notifications show the session's actual outcome and any required next step instead of the generic “Ready for your input” message. Older agents fall back to the latest response, with no extra AI call.
- **Onboarding setup wording on Linux**: adapt copy and developer tools step dynamically between Mac, server, and PC so remote and Linux hosts show the machine's hostname instead of hardcoding "Mac".
- In narrow conversation panes the composer strip now drops the "peak" token label before the current `Xk / XXk` context count, instead of hiding the count first.
- Phone session rows show worker ticket chips on one compact line instead of three tall wrapped lines.
- Steering or cancelling a queued message no longer fails with "queued message no longer exists", and a queued message no longer shows up twice; queue rows that carry sender attribution now match the text you see.
- Daily releases fast-forward sibling repositories before choosing their version, retain detailed notarization errors, and refresh homepage release labels and stable download links automatically.
- Folded repeat-session groups on phones no longer blow the idea's repo logo up across the whole session list.
- The "Report a bug" form can be reached again from the sidebar **⋮** menu. Its only button had been hidden since the sidebar icon row was collapsed behind ⋮.
- Searching for an idea now opens that idea's newest session (as the Features tab does), instead of an older session that only pointed onward with "Go to newer session".
- Sidebar search results now show one row per idea ticket instead of one row per session in that ticket.
- Show saved search suggestions only while typing a nonempty query, so clearing, dismissing, or refocusing search does not reopen the browser dropdown.
- **Setup GitHub CLI on Linux**: `_install_gh` now supports installing from official release tarballs when Homebrew and passwordless package managers are unavailable, the setup runner preserves step failure details when an install returns False, the onboarding wizard displays the failure reason and prompts to skip instead of looping silently, and skipped optional steps persist in `localStorage` across page reloads.
- The "No response for Xm" stall bar no longer appears next to a contradictory "Thinking…" card, and Codex app-server activity now counts as a response.
- Make the website’s macOS download buttons link directly to the published installer, expose Download in desktop and mobile navigation, and measure download and installation-option clicks by placement.
- Use consistent punctuation in the Smart repo status tooltip and accessible label.
- New-session spawn no longer shows "Spawn failed: Can't find variable pickedModel" after a successful launch.
- Speaker speed dial now sits centered around the read-aloud button on phones and narrow windows instead of drifting up and to the left.
- Grouped the floating speaker's speed readout, voice switch, and next-sentence buttons into one pill under the rate dial instead of three scattered overlapping controls
- In split view, the right rail's Original ask, session activity, session ID and Codex diagnostics now follow the focused pane instead of showing the other pane's details.
- Steering a queued message from the dashboard now records it as your own input, so it no longer shows as an unattributed peer message and its queued card clears once delivered.
- The New queue ticket dialog asks before discarding a typed draft when you click outside it or press Esc, and you can move it by dragging its header.
- The speaker debug queue box (cache-debug mode) now hides while no speech requests are pending, so it no longer covers the header controls.
- Speaker cache-debug overlay no longer paints a stray column of marks across the conversation from a long pinned ask's hidden (scrolled-away) lines.
- Read-aloud no longer slows to half speed while another message is being prepared in the background: background voice work now waits until the read being heard is idle.

## [5.40.0] - 2026-10-25

### Added
- Set `CCC_ALERT_COMMAND` to a command that reads stdin and CCC also alerts you there (chat, SMS) when a session dies or an automatic wake is refused: once per incident, at most 10 an hour.
- Automatic session wakes (limit-reset "continue", stuck-inject recovery) now share one ledger: at most 2 per session per 24h, never a second without progress from the first, and CCC asks you instead of waking again. `CCC_AUTO_WAKE=0` turns them off.
- Settings → Layout has a new "Floating call button" toggle (default on) to hide the floating CALL button.
- Dead sessions can opt in to one automatic rerun (`/api/auto-rerun`, or a host rule for scheduled jobs that reruns the job's command). Every rerun goes through the wake guard; without an opt-in, dead sessions stay notify-only.
- A red toast now appears when a session stops mid-turn or hits an API error, instead of a misleading "finished" toast. CCC waits 90 seconds and checks that nothing restarted the session before alerting. It ignores Esc and Stop, usage limits, WatchTower-owned sessions and machine restarts. Each incident alerts once, and the toast stays until dismissed.
- Desktop conversation header now has a ⋮ session menu with Archive / Unarchive / Untrash, Move to Ideas / Small bugs, and copy session id / repo path.
- Add evidence-backed end-of-turn completion assessments with independent resolution, verification, delivery, and decision-dependency gates. Blocking caveats and unfinished actions prevent Close, and archiving stays manual. Show assessment details without expanding session rows, and limit desktop and mobile row labels to Working, Next, and Close. Session instructions favor completing authorized low-risk work over unnecessary permission requests.
- Perf pane logs time from page load to the first conversation list response as a first-list row in the list column.
- A large floating speaker button now reads whichever assistant message is on screen; tap again to pause/resume. The tiny per-turn speaker icons still work.
- Drag a session onto the Ideas, Small bugs or Other tab to move it there (Other detaches and closes its idea ticket).
- Experimental **Idea tickets** (Settings > Experimental, off by default): every session you start from the UI gets a WatchTower ticket after its first reply, labeled an idea or a small bug (by Jev when a `JEV_API_KEY` is in the Vault, otherwise Ideas). CCC files, logs, and closes the ticket itself, so agents spend no turns on it; continuations and child sessions join their origin's ticket, and archiving the latest session closes it. With the flag on, **Ideas** and **Small bugs** tabs replace Active and Coding, one row per ticket with its `IDEAS-N` / `SMALL-BUGS-N` chip and a one-click move between them.
- Idea tickets: a session without a ticket (started before the flag, or outside the UI) shows 💡 and 🐛 buttons that file its ticket in Ideas or Small bugs, and `POST /api/idea-tickets/backfill` files tickets for a list of older sessions, oldest first, so continuations join their origin's ticket.
- Idea tickets backfills the last 2 days of sessions once per machine when the flag turns on, so upgrading doesn't leave recent work untracked; older sessions are left alone.
- Ideas and Small bugs now have collapsible Archived and Trash sections with restore actions. Explicit completion reviews show “Ready to close” until newer transcript activity arrives; closing remains a manual Archive action.
- A live session that has written nothing for 30s now shows an **Investigate** button that starts a new session asking what is wrong with it and opens it in a split pane to the right.
- The bottom-left background-runs pill now explains itself and shows CPU load (per-core load and Linux PSI), turning on when the host is busy.
- Make Jev repo matching discoverable beside the new-session folder picker, with direct Vault setup, a configured indicator, and support for tokens saved through the credential broker.
- Show a blue speaker with a LIVE badge while the current audio clip is still streaming. Keep cache coverage colors on the outer ring, and clear the indicator when the clip finishes downloading or playback stops.
- Sidebar ⋮ menu gains a **Mobile view** checkbox (desktop) that shows the session list exactly as it looks on a phone, reusing the phone stylesheet.
- Phones: the conversation view's ⋮ menu now has an **Archive** item for the open session.
- Phones: each session row gets its own avatar: a character from its project's theme (robots and space for CCC, fitness for BYM, plants for growth, funny animals for the rest) on a per-session gradient, with a corner badge for the kind of work (🐞 bug, 💡 idea, ✨ feature, 🔍 investigation, 🚀 release). The engine shows as a small mark by the time.
- Rename a session straight from its conversation header: double-click the session name, or choose ⋮ → Rename.
- Perf telemetry rows now carry the server build stamp, and `scripts/perf_gate.py` turns them into a WatchTower `cmd:` acceptance gate: a perf ticket passes only when enough samples measured on code containing the fix meet the latency budget.
- Added a collapsible `perf` strip above the sidebar footer: the left column logs every `/api/conversations/list` read (time, duration, size), the right column logs each conversation open's click→render time — useful for spotting index-refresh jank.
- Perf pane now has a third "speaker cache" column: one row per read-aloud clip, showing whether it was replayed from the clip cache (HIT), made fresh (miss), or reused from audio prepared before the click, with timing.
- Perf watchdog: session-list read times and server-side list builds now feed the same breach evaluation as archive loads and conversation opens; self-filed WatchTower tickets are opt-in via CCC_PERF_TICKETS=1 (off by default on regular installs), still capped at one ticket per day per regression.
- Session view turns `[Q<n>:slug]` owner-question tags into tappable chips that open the first full explanation, plus an open-questions pill and panel (mobile-friendly).
- Perf pane now shows queue health on each session-list read: sessions with a turn still in flight, durable queued inputs, and how long queued messages have been waiting for sessions whose turn already finished.
- Completed sessions with only a reload or no-action next step now show “Ready to close” with an always-visible Archive button in desktop and phone rows. Active work, approvals, questions, and unfinished delivery keep their existing attention state.
- Repository avatars detect local logos and favicons automatically, fall back to initials, and can be customized per repo in Settings > Appearance.
- After a machine restart (an update, a crash, a preempted cloud VM), a card lists the Claude sessions the restart cut off mid-turn, with Open, Resume and Dismiss. Resume tells the session what it was doing when the machine went down.
- The restart card now says how the machine went down: shut down cleanly, preempted by the cloud provider (GCP), or crashed / lost power.
- Open question details from compact question chips on desktop and phone session rows, and send or draft answers in the current continuation without navigating to the session. Add a row speaker button to read the latest full answer without opening the session. Ignore answers quoted in unrelated sessions when tracking open questions.
- Drag across session-list rows to multi-select them, then trash all selected sessions at once from the toolbar.
- Phone ⋮ menu on an open session now has Unarchive, Untrash, Move to Ideas and Move to Small bugs (files the idea ticket if the session has none); each shows only when it applies.
- Session rows can offer a one-word, AI-written action chip for a clearly scoped go-ahead, such as Restart. Hover to see the exact reply; click to send it to that session without opening the conversation.
- A brief toast now confirms when auto-classification files a new session into Small bugs, so it's not easy to miss.
- Add a Speaker cache debug switch in Settings → Appearance: amber highlights show text sent for audio preparation, green shows fully downloaded clips, and highlights follow browser cache removal and conversation rerenders.
- Speaker cache debug now shows numbered browser waiting positions, requests sent to the engine, and purple text/ring coverage for queued work cancelled by newer priority. Sent requests still finish and retain their cached audio; late head completions no longer queue continuations for superseded turns.
- The New queue ticket dialog now has the same + button as the session composer for attaching files or photos.
- Tracked sessions table (prototype): a "Table" toggle in the sidebar toolbar opens a gridded table over the main pane listing pinned sessions (or In-progress ones when nothing is pinned) with ticket ref, name, status pill and each session's next step from its end-of-turn summary. Clicking a row opens that session; the table refreshes with the sidebar.
- Add transcript-backed row checks for stale summaries, missing action or question controls, contradictory user steps, open topics without a plan, and invalid Close suggestions. Inspect evidence without opening a session; optionally watch visible rows without additional model calls.
- Ultra-fresh session rows: the top four visible sessions receive agent message explanations through a bounded live stream, without waiting for the archive poll. Tool activity no longer replaces row explanations; selection, scrolling, manual Archive, and completion safeguards stay in place.

### Changed
- Antigravity conversations now run on one persistent `agy` process per conversation using its documented stream-json mode. The end-of-turn `result` event, not whether the process is alive, decides busy versus idle, so queued messages go out as soon as a turn ends and later messages reuse the same process. A message that arrives mid-turn waits in the durable queue, and a process that dies mid-turn puts its message back. Idle processes close after 10 minutes. Set `CCC_ANTIGRAVITY_STREAM=0` to use one-shot `agy -p` runs instead; any stream failure falls back to them automatically.
- Make completion assessments easier to scan with contrasting labels and scores, a compact score/caveat heading, and an explicit Needs you line.
- Idea avatars sit higher with an engine-colored badge at the lower right showing only the model name and cost tier.
- Phone session avatars now carry context: one fixed background color per repo, a topic emoji shared by every session on that topic (tests, deploy, payments, voice…), and a corner badge that follows the idea ticket's queue.
- Session-list rows now bound `last_assistant_text` at the serve boundary even when the emitting path skipped the cap, keeping multi-KB previews out of `/api/conversations/list` responses.
- Sidebar briefs flip to WORKING the moment you send, drop the old next step, and pick up the reply's opening line about 8 seconds later instead of at the next sweep.
- The brief's separate status column is gone: one label (WORKING, NEXT STEP in green, NEEDS YOU, LATEST) now carries the state, leaving more room for the text.
- Sidebar session briefs now lead with the session's own **Next step** (amber) instead of the DONE line when it names an action; the DONE line still shows when there is nothing to do, and both are in the tooltip.
- Credential broker's **Remember for this service** now saves to the CCC Vault (Keychain or encrypted file) instead of plaintext files.
- **`ccc sessions` matches Command Center titles, lineage (`↳` / `↱`), and 24h window by default**: `ccc sessions` now defaults to a 24-hour window (`--since 24h`, with `--live` for attached processes only), resolves session names using the same priority chain as the Command Center sidebar (`name_overrides` > WatchTower `<QUEUE>#<N>` ticket overlay > `ai_title` > `display_name` > `first_message`, plus continuation title inheritance), nests `↳` subagent children under their parent by default (`--flat` to disable), folds `continued_from_session_id` chains into the active head with a `↱ N earlier` badge, and hides empty WatchTower queue-drain polls and archived/trashed sessions unless `--all` is passed.
- Codex stuck-session footer skips rollout-file lookups for threads too old to be recent, and no longer rescans the sessions directory when a recorded rollout path is gone.
- `/api/conversations/list` is ~2× faster per poll: row projection deep-copies only container fields instead of all ~130, assistant previews are memoized, and devin session liveness probes are cached for 5s instead of stat'ing lock files per row.
- The composer no longer shows a Speak button on desktop (the floating speaker reads the on-screen turn), and the floating speaker's ring now shows cached audio and read progress like the old Speak bar.
- When a session's next step sits beside its title, its IDEAS ticket chip now stacks right under the title in the same row.
- Idea tickets: in Ideas / Small bugs rows the title gets the full first line; the ticket chip moves to the line below, and the goal and queue-progress chips plus a "1 recorded ticket" line that only repeated the idea ticket are gone.
- Show idea numbers in repo-colored avatars with model badges. Restore clickable child-session links and let Earlier expand the list of previous sessions.
- Idea tickets now defaults on: new sessions get filed onto an Ideas or Small bugs ticket, and the sidebar's Active/Coding tabs become Ideas/Small bugs (desktop and mobile). A one-time banner explains the change with a Revert button; existing sessions are untouched unless backfilled.
- The idea-tickets "Ideas" tab, mobile nav button, intro banner, and file/move toasts are now labeled "Features" (the underlying ticket queue is unchanged).
- With detailed rows, a session's next step now sits to the right of its title, with the badges on a second line.
- `[Qn:slug]` tags in a sidebar next step are now chips that open the same explanation sheet as in the conversation pane.
- Landing page refreshed for v5.39: a new "Hit the usage limit. Keep working." chapter (free-model fallback, $0 sessions, the free-models leaderboard and key wizard), Devin in every engine list, cross-engine recall with citations, one-button Tailscale and the opt-in Cloud relay for phone access, a "Start free in five minutes" install section, and no more "thirty sessions" framing.
- The floating mobile CALL button is now off by default and can be enabled in Settings → Layout.
- Phones: the session list uses WhatsApp-style rows: engine avatar, one-line name and time, a two-line preview of the last reply, a pulsing dot while working and a ? when it needs you; child sessions show as indented rows that collapse from the parent's ↳ N.
- Phones: the composer is a soft rounded card with sans-serif text, a round + menu button and a round Send/mic button; the waiting-questions pill moves under the header in a conversation so it no longer covers the composer.
- Phones: Esc moved into the composer's ⋯ menu, the Steer button and the attachment preview strip are hidden, and the composer keeps the caret in view after a long paste.
- Phones: the composer puts + outside the text card, tucks expand and Send/mic into the card's corner, and grows with your text up to about a third of the screen.
- The floating read-aloud button can be dragged anywhere in the conversation; its spot is remembered.
- Phones: Compact/Normal moved into the ⋮ menu (⋮ now sits beside the session name), the composer text is smaller, and an empty composer shows the mic in Send's place until you type, like iMessage.
- Phone conversation header now shows just Back and the session's name (the same title as its sidebar row); Compact/Normal and the ⋮ menu move to a second row, and header, composer and floating buttons are all thumb-sized.
- Phones: the time window (Now/1d/7d/All), the engine filter and a new Show other machines toggle moved into the session list's ⋮ menu.
- Phones: the session list's top row (share, Discord, savings ticker) is gone; the CCC icon now sits on the Usage left line.
- Phones: the session list's small controls (header icons, New/Ticket/Search, the Now/1d/7d/All window, section menus, lane and ticket chips, Trash, Show more) are now thumb-sized.
- The phone ⋮ menu now shows the open session's id and repo path (tap to copy), and the text-size A−/A+ buttons sit on one row and keep the menu open between taps.
- Phones: the New session screen is just a row of folder chips, a row of model chips and the composer; the intro copy, price table, fresh-folder form, folder path box, worktree toggle and floating scroll buttons are hidden.
- Phones: the sidebar ⋮ menu now holds just Open questions, the session-list view filters (grouping, density, time window, engines, other machines) and Reload page; the list's second ⋮ row is gone. Restart servers, What's new, Check for updates, Discord and Last updated moved into Settings, which the CCC icon now opens.
- The floating read-aloud button now sits in the right-hand column with Last/End instead of covering the transcript, and the composer's duplicate Speak button is gone on phones.
- Start mobile session explanations with a quiet, inline status word such as Working, Next, Ready, or Latest, using the same status and explanation as the desktop row.
- Phones: + Ticket folds into a ▾ on the New session button, and the ? questions pill moves into the ⋮ menus (with a count badge on ⋮).
- The cache-adjusted turn total is now just a number at the end of the in/cached/out token row.
- Notification toasts now appear top-right, are skipped for the session already in front, and every notification attempt is logged to activity.log (NOTIFY lines) with its outcome.
- The conversation header now shows just the session's name: the repo label beside the engine icon and the latest-ask line are gone, so the name gets the room.
- The sidebar perf pane now lists only anomalies (slow or failed list reads, opens over ~1s, speaker clips not prepared at read time); normal samples show as a per-column "✓ N ok" count. Every sample is still logged to `service.out.log`.
- Phone bottom bar: Jobs, Queues and Ask moved into a ☰ More menu at the bottom right.
- Phone session avatars use five topic categories (Money, Data & evals, Customers & growth, Product & UI, Build & ops), each one emoji on one color.
- On phones, "ready for your input" and task-finished cards no longer pile up over the screen; the "? N" pill shows how many sessions are waiting and jumps to the first one.
- Phone session list: titles wrap to two lines instead of cutting off, the time is shorter (11:42, Mon, 10/19), and the engine mark only shows for non-Claude sessions.
- Question-tag sheet shows the original explanation as readable rendered text and has an answer box that adds `[Q<n>] ...` to that session's composer without sending, so several answers can be stacked.
- 'Jump to original' on a question tag loads earlier history as needed and scrolls to the first message that carried the tag, even when it is above the loaded window.
- Question tags `[Q<n>:slug]` are now indexed from Codex, Kimi, Hermes and Devin transcripts as well as Claude's.
- Daily release gate blocks only on uncommitted work or unpushed commits on main; stale worktrees and branches go to a REPO-FIXER ticket, and a second blocked day reports FAILED.
- Repository avatar logos display at full opacity, with repo colors retained as a narrow rim.
- The "a machine restart cut off N sessions" banner now also finds Codex, Kimi and Devin sessions that a reboot stopped mid-turn, not just Claude ones, and labels each with its engine.
- A finished session row now ends its explanation with a Close button (it archives the session); the separate "CLOSE" label and Archive chip are gone.
- `ccc secret request` now saves to the Vault and returns only the entry name by default; `--return-key` (alias `--stdout`) pipes the value as before.
- Session IDs appear in the row's actions menu, opened with the three-dot button on hover.
- Mute ready-to-close explanations and Archive actions, shorten the action label to Next, remove the done chip, show session IDs with lower-row metadata, and move Archive below explanations. Numbered avatars use a bottom-right engine icon whose brightness reflects cost tier.
- Desktop session rows use the tighter mobile layout: larger avatars, bold titles, plain details, thin dividers, and context and time together at the top right. Hover replaces time with the actions menu.
- Sidebar polls now fetch only the conversations that changed since the last poll instead of the whole list, and a background refresh that changed nothing no longer forces the list to be rebuilt.
- The sidebar list refresh no longer waits behind slow background requests right after a dashboard restart.
- The session sidebar with the All window re-renders less often and does less work per render, so it uses noticeably less CPU while open.
- Sidebar rows are cleaner: the "Where?" button (row, pane header, overflow menu and mobile header) and the "⤴ from:" chip are gone, there is no separate "pushed"/"committed" chip, and on rows with an inline next step the context % sits beside the time. "N legs" now reads "↱ N earlier" and opens the previous session in the chain; "N lanes" now reads "↳ N spawned".
- Working rows flip to WORKING (and drop the yellow needs-you dot) from the live 5s poll, instead of waiting for the next list refresh.
- A single desktop conversation now has the phone's clean session header: the session's sidebar avatar beside its name, without the engine/repo chip and latest-message text.
- Small bugs tab now opens in Mobile view by default (its own setting, still toggleable) and shows the numbered ticket avatars Ideas uses.
- Keep speech controls with the floating speaker: drag the outer rim clockwise or counterclockwise to change speed, read the speed underneath, and use the small button at 3 o’clock to skip to the next sentence. Dragging the center still moves the whole control; arrow keys also adjust speed.
- Skip sentences using existing prepared or streaming audio instead of restarting synthesis. Preserve paused playback and wait for buffered audio when a streaming seek is not ready yet.
- With text selected in a conversation, every speaker button (floating, per-message, and composer) now reads just the selection; tapping again with the same selection pauses and resumes.
- Split view: the focused pane's header is highlighted, and the sidebar marks the other pane's session row in blue. Desktop pane headers now lead with the session name in large bold text, as on phones. The New ticket composer opens on the left with a light dim, so the conversation stays visible.
- Phone swipes on Active rows now mean two different things. Swipe right is **Done**: the session is archived and stops, but if it's mid-turn it finishes that turn first. Swipe left is **Background**: the row leaves Active while the session keeps working, and it comes back on its own when the turn ends or the session asks you something.
- Speaker cache debug now marks each rendered text row with slim colored lines in the left gutter instead of coloring the text background. Rows containing multiple cache states show their colors side by side; markers follow scrolling and text wrapping.
- Read-aloud now continues from the selected assistant paragraph across tool calls until the next user message or the loaded conversation end. Preparation and cache gutters use the same prose grouping. The speaker speed rim now shows a blue circular slider arc and position marker that update while adjusting speed.
- Sidebar rows: the green working dot now sits at the right edge, centred in the row, instead of on the avatar's corner.
- Sidebar WORKING rows now show the tool the session is running right now (for example "Bash command: …"), refreshed every few seconds, instead of a bare "Working…" or the previous turn's text.

### Removed
- Removed row Check buttons, Check rows, and Watch rows so the session list stays focused on actions and question details.
- Removed the sidebar's Triggered Workers section; the Workers tab covers it.

### Fixed
- Keep accepted messages out of the composer when updating their delivery status fails, preserving the pending message and any new draft instead of restoring already-submitted text.
- A Devin session whose ACP state lost its working directory (for example after a worker restart) can be attached again: the directory supplied by the caller is now used instead of failing with "session cwd unknown". That failure sent queued messages down the slower one-shot path, which delivered them twice.
- Session action chips now use the label and reply supplied by the model writing the original answer. Removed the separate Haiku inference call; older answers without action metadata keep their summary text.
- Show Antigravity CLI errors and live tool activity when its transcript still contains only the starting prompt. Refresh the reader when CLI logs or conversation storage change, including quota errors that leave the transcript untouched.
- The Archive button for a finished session now sits above the composer on the right, styled like the sidebar's Archive chip, instead of an unstyled button inside the composer.
- Opening the dashboard with the archive window set to All no longer gets silently switched back to 7 days and loaded twice when the first load is slow.
- Archived sessions no longer silently reappear as active. The dashboard and the worker each rewrote the whole archive list from their own copy, so one could erase archives the other had just made. Archive and Trash saves now take a cross-process file lock, re-read the file, apply only their own change and replace it atomically. Every save is logged to `archive-events.log`, and tests no longer write to the live archive files.
- Archiving or restoring a session moves its entire ticket group and child sessions together, keeping grouped Ideas visible in the correct section.
- Sidebar renders with the archive window set to "all" are much cheaper: archive rows are shaped as one plain object (V8 kept them in slow dictionary mode before), and row time labels reuse their date formatters instead of building new ones per row.
- The bottom-left background pill now always shows host CPU load per core and memory used (it used to hide CPU unless the host was busy and never showed memory), turns amber/red under pressure, and its details panel no longer opens empty.
- A blocked ticket's detail view keeps its "open in CCC" link to the session that parked it, instead of showing "unassigned" with no link.
- Homebrew install is now `brew install amirfish1/tap/ccc`: the tap was renamed, and the fully qualified name keeps newer Homebrew from refusing an "untrusted tap".
- `ccc` CLI no longer falls through to `run.sh` (and attempts to start a second server) when given a mistyped subcommand; added `ccc session` as an alias for `ccc sessions`.
- Cmd+F find in a conversation now highlights and scrolls to matches after the transcript re-renders, instead of only advancing the counter.
- Keep session avatars circular with ticket numbers and the corner model badge; repo logos now replace only the avatar background. Remove dollar markers from session portraits.
- Show Close on completed session rows when the next-step field explicitly says “None” followed by an explanation of delivered behavior.
- Remove stale queued-message cards when Codex records several submitted messages together in one transcript entry. Match complete paragraph boundaries and consume each delivery receipt once, preserving newer and repeated submissions.
- A finished /compact card on a Codex session no longer stays pinned to the bottom of the transcript under every new turn.
- Compact transcripts now fold Codex and Kimi tool activity and reasoning into inline summaries, use consistent reply styling, and hide output previews while keeping approval prompts accessible.
- Show latest replies and user prompts from current Codex rollout messages in the session sidebar. Codex sessions started or resumed through CCC now receive the same structured end-of-turn summary reminder as Claude sessions, enabling next-step summaries.
- Keep running Codex sessions labeled Working between tool calls, preventing the sidebar from briefly showing a previous turn's next step and shifting neighboring rows.
- Keep Codex turn timestamps visible without hovering, including in compact view, with space above the text to prevent overlap.
- Codex sessions no longer flicker their Thinking row and Working badge when a single live-status read comes back empty or fails mid-turn.
- Keep the Codex Working indicator below the latest message and prevent status polls from rebuilding unchanged content, splitting assistant updates, or duplicating the indicator.
- Sidebar loads in seconds, not tens of seconds, right after a server restart: the list no longer re-reads thousands of spawn-marker files or re-stats the usage-limit store once per row.
- Shorten structured session summary cards to the current update, the next planned step with an explicit owner, and status. Keep grading evidence under one Details disclosure, and make missing plans visible without inventing a user approval.
- Use small engine-icon and cost badges, remove leading title chevrons, and require an explicit review before marking an unchanged session ready to close.
- Prevent compact transcripts from jumping during live refreshes by preserving unchanged tool groups and fold chips, and folding new content before scrolling.
- Preserve session summaries across compaction when rows enter the live feed, and keep pending user reviews visible instead of recommending Close from completion scores alone.
- Keep conversations at the end when an assistant reply finishes instead of automatically jumping back to the start of the reply.
- Show the completion decision and unmet gates in transcript assessments, and add the manual Close action when a live row first becomes complete.
- Clear a submitted draft restored while Send is pending once the message is accepted, while preserving new typing and drafts in other conversations.
- Link a continuation to its existing Ideas or Small bugs entry before its first reply, so switching engines keeps the new session in the same sidebar group.
- Archiving an open conversation returns to the conversation list. Conversations ready to close also show an Archive button above the composer.
- Cap Kokoro local TTS ONNX threads (`CCC_KOKORO_THREADS=2`), disable per-thread CPU memory arena bloat, serialize synthesis requests, and wait for stream completion before chaining TTS prefetches; use file-offset seeking in `/api/conversations/stream`, memoize usage snapshot ISO timestamp parsing, and bound ACP diff payloads to 64 KiB.
- CCC-launched sessions whose native ID arrives after the spawn response now receive their Ideas or Small bugs ticket. Manual filing also reads Antigravity's opening request instead of creating an untitled ticket.
- Stop incremental polls on tail-windowed Devin CLI conversations from re-emitting every historical ACP `result` row (`DONE` / `STOPPED - ERROR`) at the bottom of the transcript, and keep same-second microsecond ACP result events ordered after the assistant reply they close.
- Unstick queued Devin messages by safely recycling an idle CCC-owned connection when its loaded-session marker is lost; preserve external owners and active turns.
- A queued Devin message is no longer sent several times to a long-lived session. Loading such a session over ACP takes about 27s and used to time out at 30s, so the queue fell back to one-shot CLI runs; those wrote no delivery proof, so the same message was re-sent after every turn. ACP loads now wait up to 120s (`CCC_DEVIN_ACP_LOAD_TIMEOUT_S`), the user message in the session transcript counts as delivery proof, the proof window is 120s, and a fall back from ACP is logged as `DEVIN_ACP_FALLBACK`.
- Opening a Devin (or Gemini, Antigravity, Kilo, OpenCode, Aider, Copilot) session now loads only the latest window of the conversation instead of the whole transcript, so long sessions open much faster; scrolling up still loads earlier history.
- Recall now indexes saved Devin ACP conversations, including their visible prompts and replies.
- Sidebar no longer goes empty for minutes after a restart on hosts with a large Devin CLI `sessions.db`; the Devin freshness query uses the covering index again.
- Devin sessions no longer sort below a false time gap ("13h") while their row says "8m ago". An expired Devin list cache now refreshes in the background instead of being served stale forever.
- Devin sessions now show the model and context pills promptly; usage is read incrementally instead of re-decoding the whole session on every poll.
- Session guidance now distinguishes diagnosing a malfunction from resolving it, surfaces repairs that need authorization, and preserves explicitly explanation-only requests. Refresh cached session rows so existing short action labels appear after upgrading.
- Features / Small bugs opt-in messages and a few debug tooltips no longer use em dashes.
- Opening a session right after a page load no longer waits behind the dashboard's deferred startup reads or a burst of sidebar live-preview reconnects.
- Informational follow-up answers now receive guidance to preserve the ongoing task summary and outstanding actions instead of replacing them with the side question's result.
- Docs: Grok is listed as a spawnable, steerable engine (ACP); it is no longer described as read-only.
- Experimental Ideas and Small bugs cards keep the same session during live-status
refreshes instead of flickering between sessions on the same ticket. Equal-time
sessions also resolve consistently across refreshes.
- Idea tickets no longer rename their session to "🧵 IDEAS#N: <first line>"; the session keeps its own title, and the ticket takes that title once the session has one.
- Idea tickets: the phone row shows its IDEAS-N / SMALL-BUGS-N chip, a session with an open idea ticket stays listed however old it is, a newly started session sits in Ideas until its ticket is filed, and tapping the row already loaded behind the phone list now opens it.
- Ideas and Small bugs now respect the selected Now, 1d, or 7d time window instead of keeping old open-ticket sessions visible. All still shows the full history.
- The one-line installer no longer fails with "Failed to connect to bus" on Linux machines without a systemd user session (containers, plain SSH logins, some WSL setups): it skips the background-service question there and starts CCC in the window, and falls back to that if the service does not start.
- The session menu's Archive / Unarchive / Untrash now moves the session straight away and undoes the move if the server request fails. Before, a click could look like it did nothing while the request waited behind background refreshes.
- Read-aloud on iPhone (and other browsers without MediaSource) now plays a whole message as one continuous stream, so it no longer pauses for 20-45 seconds between chunks or when the phone is locked.
- A local-voice clip that fails partway through is no longer cached as finished, so replaying that text no longer stops short. The voice server now logs the failure to `~/.ccc/local-tts/server.log`.
- The sidebar list and live-session chips no longer stall for 20-30 seconds right after the dashboard restarts, and session-list refreshes do less repeated work when several tabs are open.
- Sidebar list polls no longer read every spawn marker on disk when no Kimi/GLM session needs an overlay row, and the list-read perf number no longer counts time the tab spent hidden.
- Live session status rebuilds no longer fork a host-wide `lsof` or re-tokenize process command lines on every build, cutting warm rebuilds from ~2s to ~0.3s on a busy host.
- Start speaker audio preparation automatically for live replies and on pane focus. Repeated unchanged live snapshots no longer postpone preparation, and cache debug highlights now cover standalone Codex answer blocks.
- Fixed the dashboard getting stuck on "Loading conversations…" after reload by stopping boot-time single-row restore shaping from triggering an unrequested `window=all` archive fetch, deferring pre-`app.js` and federated background reads until archive rows paint, dismissing the loading overlay when archive rows settle, and raising the HTTP server TCP listen backlog (`request_queue_size = 128`).
- Suppress Mermaid v10 default error rendering and clean up stray body elements so invalid Mermaid diagram syntax does not leak floating error icons onto document.body.
- Annotate opens its note editor in about a second on phones instead of 10+ seconds: the element screenshot no longer clones the whole conversation pane.
- Keep the mobile response input on its own row, including in minimized mode, so voice playback controls cannot squeeze away the space to type. Controls wrap below the input on narrow screens.
- Fixed opening `.png` and other media/document links on mobile and standalone PWA mode so they open in an in-app media lightbox with a **← Back** toolbar and browser history support instead of replacing the main CCC view with a raw `/api/media` page that had no way back.
- Tapping Send on a phone with the keyboard open sends on the first tap instead of only dismissing the keyboard.
- Phones: swiping right on an archived session now moves it back to Active instead of trashing it.
- New session model chips always name a real model: "Claude default", "Devin default" and "Auto (default)" chips are replaced by the model they stand for, or dropped when no named model is known.
- Restore word-by-word text highlighting during neural TTS playback, including prepared clips, pause/resume, and clip handoffs. Highlights follow the audio clock independently of cache-debug gutter marks; neural timing is estimated because audio responses do not include word timestamps.
- Show newly launched sessions in Ideas immediately, before ticket assignment or the first response. Keep continuations in their topic queue and background workers in their existing lanes.
- The "No response" banner no longer appears on finished sessions or while a tool is running, and waits 3 minutes of real silence instead of 30 seconds.
- Offline voice install no longer reports 'failed (AttributeError)' after a successful install.
- Keep ongoing topic goals separate from shipped milestones in completion assessments. Explicitly unmet topic criteria block Close regardless of scores; the transcript shows the topic and an Open assessment without inventing a user action.
- Perf pane's session-opens column now logs reliably: opens are captured both at `selectConversation` and via a delegated click listener on sidebar/kanban/table rows, and fresh-load renders close the timer even when the strict `conv_open` metric doesn't match.
- Phone composer no longer collapses into a tall, zero-width text box when a session shows the "Large and stale" notice.
- Phone: reloading the page from the conversation list now keeps you on the list instead of opening the last conversation.
- A new session opened in a split pane that wasn't focused now switches to its real conversation when the answer arrives, instead of showing "Thinking…" forever while the reply appears in a separate sidebar row.
- Continued sessions show the topic directly, without arrows or stacked “Cont’d” prefixes; session history remains available under Earlier.
- Search for several ticket IDs separated by spaces to find sessions containing every ID, without adding quotes or AND operators.
- A still-running Antigravity or Devin child is no longer marked exited (and dropped to spawn history as "(external)") when a session-id lookup polls its raw spawn-registry row.
- Settings model profiles can now add a second model on an engine already in the route (for example Opus then Sonnet); worker fallback stays one model per engine.
- Model profiles in Settings now keep two models on the same engine (for example Opus then Sonnet) instead of silently dropping the profile; worker fallback is still one model per engine.
- Queue board ALL view no longer clips the live-workers list behind an empty box; the band now fills the column and scrolls.
- Sidebar rows whose next step carries a question tag no longer flicker between the raw [Q<n>:slug] text and the Q<n> chip.
- Question chips no longer treat compaction summaries or injected metadata as owner answers, including previously cached summary text.
- Question-tag chips no longer misresolve a panel row tap to Q0, and the open-questions index refreshes in the background instead of blocking requests or showing a false 'still indexing' message.
- The queue panel's + (and the Triggered Workers + on a queue header) now show a Queue picker preselected to the scoped queue, so a ticket no longer files silently into whatever queue the panel happened to be showing.
- The queue picker keeps the selected queue's name readable. The repo label and the sub-queue chip now give up space first, so a short name like BECKY is no longer cut to "BE…".
- Queue rows now show a "replied" chip instead of "needs input" when the owner commented after the worker's question but the ticket has not been formally answered.
- Fixed queued message cards multiplying after their pane was rebuilt by reusing the original pending send record during restoration. Genuine repeated messages remain separate.
- Queued messages no longer wait forever behind an engine process that has already finished its turn. A Devin session whose `devin acp` connection lost its loaded-session marker now re-attaches through that same connection instead of waiting on a lock it owns, and an Antigravity `agy` process that outlives its final answer is stopped so the queue can resume. The Devin queue also logs why it is waiting (`Q_WAIT`).
- Fixed the queued-message tray piling up hundreds of identical cards for one parked Codex input: queue-overlay events carry no transcript dedupe key, so each re-render appended another row for the same durable entry. Queued sends now dedupe by text (matching the server queue's own rule) both at render time and inside the queued-steer tray.
- Bring back the A-/A+ font-size buttons beside the session background color picker in the status rail.
- Read aloud starts sooner and stalls less on busy machines: the local voice now runs at normal priority with 4 threads (and its own high CPU weight on Linux), the read you are listening to is made before background prepare-ahead work, the voice is loaded at dashboard start and restarted if it crashes, and finished clips are kept on disk so a restart no longer throws them away.
- Show text-search matches across sidebar tabs, so the selected Ideas or Workers tab no longer hides matching sessions. Keep large Recall index refreshes in the background after cache expiry.
- Release cuts now run the full source test suite before changing versions or tags. Refresh the public release badges, seeded hero image, and license wording, and keep release checks independent of local agent credentials and consumed changelog snippets.
- Repository avatars retain their stable repo colors beneath subdued logos, keeping sessions from different repos visually distinct.
- Distinguish hovered repo chips from the selected folder in New session, and add a final “Browse folders…” chip so the machine's folder picker is available in compact layouts and with no recent repos.
- Send failures with `repo_not_allowed` now offer an **Add repo…** button in the error toast that registers the folder so you can resend.
- Restore the previous session-row layout with the title and message side by side, reverting the compact-row grid and forced title truncation. Keep engine icon badges and queued-message delivery fixes.
- Claude sessions that CCC restarts from cold now keep your autocompact threshold instead of falling back to Claude Code's default, and pick up a changed Settings value on that restart.
- Preserve every Claude resume log and input pipe when multiple cold resumes start within the same second, including rapid router failover and switch-back.
- Row action chips now show Sending, Sent, or Queued feedback through list refreshes, restore failed actions for retry, and explain changed actions instead of silently disappearing.
- Deliver session-row reply chip clicks as human composer input so approval replies are not mislabeled or rejected as messages from another agent.
- Fixed sidebar session rows so the trash and menu buttons appear on hover of any row again, not just the selected one. Title chrome (id overlay, pencil, drag grip) still waits for selection, so rows keep their clean click target.
- A sidebar row with no next step (for example while a session is mid-turn) now shows the start of its latest message, labelled LATEST, instead of going blank.
- Sidebar rows no longer grow taller when a live message wraps to a second line beside the read-aloud button.
- Repeated `SIGUSR2` stack dumps no longer crash the dashboard. New local-only `GET /api/debug/stacks?samples=N&interval=S` takes repeated all-thread stack samples safely.
- Queue speech preparation when scrolling to an older answer, without starting playback. The floating speaker follows the visible answer and measures its actual cached text coverage. Codex speech now uses the same rendered text for preparation and playback, including tables and links, and prepared clips remain reusable after playback.
- Sessions now inherit their repository's avatar in the desktop list and conversation header, including sessions working in repo subdirectories.
- Session rows label informational summaries as “Update” when there is no user action, reserving “Next” for an actual requested next step, including live row updates.
- Session rows show a pulsing green working indicator between tools and refresh their status and latest message while hovered, preserving question chips.
- Esc now closes Settings even after clicking plain text inside it (focus had fallen out of the dialog).
- Session action chips accept short model-authored labels such as “Build triage” instead of silently falling back to Reply when a label contains spaces. Labels remain limited to three words and 24 characters, and rendering makes no extra model call.
- Avoid a redundant archive fetch and sidebar render on initial page navigation while preserving immediate refreshes when returning to the dashboard or restoring it from browser history.
- Reloading a tab no longer waits on the full session list when another tab uses a different time window; each window now keeps its own cached sidebar snapshot.
- Sidebar rows no longer slide down and back when a row above changes height (Close button, overlay text) without any actual reorder.
- The mobile Coding tab no longer shows only a couple of sessions while thousands sit behind "Show more"; the row budget now goes to rows the open tab and window actually display.
- Sidebar renders with the archive window set to "all" are faster again: HTML escaping no longer creates a DOM element per call, and the row-ranking pass stops allocating per row.
- Conversation pane: the rules of a skill an agent invokes (the text Claude Code injects after "Launching skill: X") now render as a collapsed Skill card instead of being dropped, so "the rules shown above" actually are.
- Fix the Speaker cache debug switch so its knob visibly reflects the enabled setting, including after a reload.
- Reuse one audio player across speech chunks and replays so per-element browser playback permissions carry over to prepared continuations. Log clip starts, endings, and playback errors; keep a blocked ready clip available to resume instead of silently changing voices.
- The floating speaker now stays where you drop it: quick flicks grab it, and releasing off the button or mid-scroll no longer snaps it back.
- The floating speaker shows a pause icon while its selected turn is playing and a resume icon when paused. Selecting another turn by scrolling restores the speaker icon and read action.
- Show speech chunks still processing as amber coverage in the floating speaker ring, alongside green coverage for ready audio. The processing arc remains visible during playback and follows the selected answer.
- Make the floating speaker read the answer nearest its position, so a large earlier status footer cannot steal a click from the answer underneath the circle. Cache coverage and clicks share the selected answer, and moving the circle updates its target.
- A second split pane's new-session composer now shows the model name instead of a blank dropdown.
- Split view: the sidebar now shows the details of the active conversation instead of always the left pane's.
- Stop stale Codex compaction recovery prompts once execution resumes or a later turn takes over, and enforce the retry limit even when resume requests succeed without progress.
- Fixed delivered send echoes lingering under the real transcript bubble when the persisted message text differs from the sent text (e.g. devin-cli inlines pasted-image paths mid-message); a durable user event now also sweeps the oldest unmatched echo row.
- Stream speech from clips that are still being prepared when the speaker is clicked, without waiting for the complete MP3 or generating it again. Keep completed clips available for replay and preserve pause, word highlighting, and automatic continuation.
- Read-aloud keeps up with playback: the local voice makes audio in short pieces with more threads (about 1.9x real time instead of 0.5x on a 16-core host), prepares the whole latest message ahead, retries after 20s instead of 5 minutes on an error, and restarts itself if it was left at low CPU priority.
- The TTS debug log follows new entries at the bottom, including when reopened. Browser waiting positions stay visible above the scrolling log, with an explicit empty-queue message when no requests are waiting.
- A sidebar row now shows a session's final NEXT STEP within a few seconds of its turn ending, instead of keeping the mid-turn LATEST text until the next slow list refresh.
- The sidebar list no longer stalls for seconds while several live-row (ultra-fresh) streams are open: transcript checks are rate-limited and Codex transcript paths are cached briefly instead of re-querying the Codex state DB on every tick.
- Clicks and sends no longer wait behind background polls when the dashboard runs over HTTP/1.1. Background reads now share the connections the live streams leave free, and one connection always stays reserved for user actions.
- The time-window toggle copy in the session list's ⋮ menu now works (only the toolbar copy had a click handler).
- Workers table: session titles now wrap to up to three lines instead of being cut off after a few words.

## [5.39.0] - 2026-10-18

### Added
- `scripts/release-daily.sh`: once-a-day release gate; waives unless repos are clean+pushed and changelog.d has enough entries, else cuts the next release.
- `cut-release.sh` runs an optional machine-local preflight (`~/.claude/command-center/release-preflight.sh`, or `$CCC_RELEASE_PREFLIGHT`) and aborts the release if it fails.
- Tap-backs: hover an agent message and tap a thumb; the reaction is sent as "[158] Thumbs up" with your next message, so it costs no extra turn.
- `scripts/uninstall.sh` removes the services, the `ccc` CLI link and the checkout; `--purge-data` also deletes `~/.claude/command-center`.
- Voice agent: new read-only `ccc_jobs` tool answers whether a scheduled job ran, succeeded, when it runs next, and why not. The Jobs feed (`/api/jobs`) now also covers user-level systemd timers and crontab entries (previously only system timers: 13 of 75 jobs), marks interval timers healthy by last-run recency instead of `stale`, and `ccc_session` reports pid-verified liveness.

### Changed
- Saving an annotation without a screenshot now shows a plain "Annotation saved" toast instead of a red macOS permissions error.
- Read-aloud now pre-makes only the first ~40 seconds of a message, so the speaker turns green quickly instead of staying amber while whole messages generate.
- Read-aloud speed control now goes up to 1.8×.

### Fixed
- The annotate popup now stays fully inside the viewport (including its Queue/Cancel buttons) when it grows or opens near the bottom edge.
- Codex now applies the configured context budget (250K by default), starts automatic compaction with 10% headroom, and reapplies that budget when resuming older threads. Larger windows require an explicit `CCC_CODEX_CONTEXT_TOKENS` override instead of the legacy full-window flag.
- Messages and steers sent to a Codex multi-agent sub-agent no longer bounce back to the queue forever. Codex only accepts input to a v2 sub-agent through its parent, so CCC now loads the parent before resuming the sub-agent and relays the message through the parent (which forwards it with `followup_task`). A toast says when a message went through the parent.
- Codex and Kimi turns now show their turn number and timestamp, including in Compact view.
- Compact transcript view no longer draws the message timestamp and speak/copy icons on top of the first line of assistant text; they appear on hover (or in a reserved strip on touch devices).
- Compact transcript view now keeps the timestamp and speak/copy buttons on every assistant text message, not just the newest reply and each turn's final card, so long single-turn Codex sessions no longer look like they have no per-message metadata.
- Continuation spawns honor task keys and prompt deduplication, preserve requested names, and return the standard session ID so retries can find the existing session.
- Spawned coordinators are instructed to yield while awaiting completion reports and use bounded CLI watchers for external checks, avoiding repeated model sleep and status-polling turns.
- A second same-repo CCC server no longer crash-loops the primary: startup shows a loopback-only "kill it?" page that re-verifies the process is this checkout's server.py before signalling, and servers started with CCC_ALLOW_DUPLICATE_REPO=1 never block the primary.
- Opening the in-conversation find bar (Cmd+F) on a very large session no longer freezes CCC; find searches the loaded part instead of pulling in the whole transcript.
- Narrow main windows now have a "Show side panel" button to reopen the right-hand session rail, and the bottom context bar keeps the repo path on non-touch devices.
- `ccc recall` and session search now index Antigravity (agy) sessions from both the desktop app and the CLI.
- Show selected-window token shares instead of inferred quota attribution, expose session models/call counts and API-equivalent costs, and price GPT-6.1 Sol with refreshed usage caches.
- Show session token usage and model turn counts for the inspected chart interval, narrowing to the selected hour, and hide broader session tables until inspection ends.
- Read-aloud replays a clip you already heard (or prefetched) instantly instead of regenerating it, which took ~20s per 400 characters on a busy machine.
- Read-aloud now makes a message's clips three at a time instead of one by one, and a speaker stuck amber after switching sessions resumes and turns green.
- Voice agent: `ccc_sessions` no longer drops idle-but-open Claude sessions (liveness now trusts the pid-verified session registry, not only a 30-minute hook marker); `ccc_sessions`, `ccc_attention`, `ccc_queues` and `ccc_ticket` now report as-of times, liveness proof, and label ticket needs-input questions as recorded reports with their age. `ccc_attention` now includes WatchTower tickets parked on the user instead of contradicting `ccc_queues`.
- Windows: the server no longer fails to import because the `pty` module needs `termios`.

## [5.38.0] - 2026-10-17

### Added
- Messages to a running Antigravity CLI (agy) session now go straight into that live session through agy's local language server, including from WatchTower. Steer now lands mid-turn and no longer waits for the turn to end. A session becomes reachable after its agent runs any `ccc` command; until then CCC falls back to the old `agy --conversation -p` resume.
- Ask answers now end with their cost in cache-adjusted tokens. Hover to see the fresh, cache-write, cache-read, and output breakdown.
- `GET /api/background-runs` groups headless `claude -p` runs launched from OS temp dirs by spawner (spawn marker), with run counts, tokens and an hourly-rate alert list; markerless runs land in an `unknown` bucket.
- `/api/background-runs` now includes an estimated USD cost (list prices, cache priced at the read rate) and logs one activity-log line when a spawner crosses the hourly threshold.
- Sidebar footer shows a "background" pill for headless temp-dir `claude -p` runs; click lists them by spawner with runs/hour and tokens.
- Throughput share screen: posting to X, LinkedIn, Bluesky or Threads, or the new Copy link button, uploads only the card PNG and its headline to a hosted card page, then shares that link so the post shows your card image. If the upload fails, CCC falls back to the repo link and the copied image. See SECURITY.md.
- `scripts/e2e-failover-clean.sh`: runs the full limit, approval, free work and switch-back path on a clean HOME installed from the README, and checks the free child never gets paid credentials.
- The free models boundary page now spells out what CCC does and never does with your Claude subscription login.
- CCC Cloud relay (opt-in): pair this machine with a CCC Cloud relay from **Settings > Network access** to see sessions, attention items, queues and waiting questions on your phone, and answer or send input from there. The connection is outbound-only, pairing and settings work only from this machine, the relay can run only a short closed list of commands, and local and Tailscale access are unchanged. CCC ships no service URL; you enter the relay URL yourself. Protocol: `docs/cloud-relay/PROTOCOL.md`.
- Cloud relay: the device can now answer a Claude Code permission prompt on request from the cloud (`approval.answer`). It acts only when the pending prompt still matches the action the cloud approved (sha256 check), reuses the dashboard's Approve/Deny path, and reports `unsupported` where that path is not available (non-macOS, sub-agent prompts, other engines).
- CCC Cloud approvals now carry the complete tool input (up to 16 KB, with an explicit truncation flag) and are applied through a new `PermissionRequest` hook that only acts on the exact tool call the cloud judged (single use, 120 s expiry); the terminal keystroke remains as a fallback when the hook is not installed.
- **Cloud relay presence.** The state snapshot now carries `presence`
(`present`, `last_input_at`) and a per-session `last_human_input_at`, computed
only from prompts you type in a terminal session or send from the dashboard
composer. Relay, peer and WatchTower injections never count. The cloud uses it
to wake an outside agent only when you are away, and to block that agent from
typing into a session you are using. See `docs/cloud-relay/PROTOCOL.md`.
- Cloud Relay: input sent by an agent (for example Instinct) now starts with a line naming the sender, `[From <name> via CCC Cloud, request <id>]`, so the session and anyone watching the transcript can see who sent it.
- Keep a limit-hit session on your router for every later turn (not just the first resume), switch it back to Claude automatically when the limit resets, refuse routers that would carry a Claude model, and add a hermetic fake-router E2E for the whole hop.
- Agents can request credentials through `ccc secret request` and a mobile-friendly masked dashboard prompt. Values are delivered once to the local requester, outside chat and activity logs, with expiry, denial, cancellation, optional owner-only local storage, and `ccc secret forget`.
- Ask and `ccc decisions` now retrieve stored user decision quotes with source citations and provenance, with repository filtering and a labelled session-snippet fallback. Background rescans replace prior quotes instead of duplicating them.
- Discord community relay: join the CCC community directly from the dashboard header or terminal banner, and route community bug reports into a dedicated, review-first WatchTower queue with live reactions and reply updates.
- Add guided paid-key presets for GLM, Kimi, DeepSeek, Qwen and MiniMax, with international and China endpoints, local key storage, and direct Claude sessions that keep their provider on resume.
- Added an opt-in end-to-end novice harness (`scripts/e2e-novice.sh`, run via `CCC_E2E_FREE=1 python3 -m pytest tests/test_e2e_novice_free.py`): in a throwaway HOME it builds the free model router from source, enables the keyless provider, spawns a real Claude Code session that creates a file, and proves the traffic cost $0 via the router's own analytics. Also `scripts/verify-onboarding.js`, a headless-Chrome walk of `/?onboarding=1`.
- Detects free model routers you already run (freellmapi on :3001, 9Router/OmniRoute on :20128, free-claude-code, Ollama, LM Studio, or an OpenRouter key saved in BYOK) via `GET /api/free-router/detected`, offers "use yours instead" in onboarding and as a dashboard card, and can point Aider, OpenCode, and Codex at the free router (`POST /api/free-router/engine-setup`; `runtime:"free"` spawns inject the env per child).
- Add an opt-in real Claude failover test with isolated router analytics and switch-back proof, document free-provider data boundaries, strip inherited subscription credentials from failover resumes, and reliably retire and reap free children after completed turns.
- First magic task during onboarding: creates ~/CCC-Playground (a tiny site with a failing test), then runs one of three starter tasks on a live agent with streamed progress and a "cost $0, worth $X at API prices" celebration. Adds `POST/GET /api/onboarding/first-task*` and `window.cccFirstTask` (`/?first-task=1` opens it standalone).
- Settings → Session limits groups stopped Claude, Codex and Devin sessions with checkboxes, free continuation where supported, and approved resumes spread across reset times. Weekly limits and registered headless/queue-worker logs are detected by the existing watcher. A single fleet banner is available for preview but stays off pending popup approval (`GET`/`POST /api/free-failover/fleet`).
- Opening a folder or file link when the server host has no desktop (headless Linux viewed from another machine) now opens an in-page folder viewer with image/PDF/video/HTML previews, instead of a bare error.
- A free-router session's bottom-bar chip now names the provider that last answered it (for example "$0 free · kilo"), with the model in the tooltip.
- A session running on the free router now shows a $0 free chip in the bottom usage bar.
- New free-key wizard (`GET /api/free-router/providers`, `POST /api/free-router/keys`, `static/free-key-wizard.js`): provider cards with signup links, paste-and-verify key setup, and one-click keyless enable so new users can reach a $0 model fast.
- Free model leaderboard at /free-models: races every router model through five tiny coding tasks, scores pass rate + speed, and pins the winner as the default free model (GET /api/free-router/models, POST /api/free-router/eval).
- Docs for the $0 onboarding: `docs/onboarding.md` (the five-minute welcome flow — per-step consent, what installs where, troubleshooting) and `docs/free-models.md` (how free runs route through the local freellmapi on `127.0.0.1:3017`, the provider list, Kilo's prompt-logging disclosure, and why a Claude OAuth token never goes through the router). SECURITY.md gains a free-router section covering loopback binding and key storage, and the README opens with "Start free in 5 minutes".
- Settings gains a "Free models" panel: start or stop the local free-model router, add and remove provider keys, see per-provider usage and the dollar value of work done for $0, and pick which free model your agents run on.
- Added a managed free-model router: CCC can now install, start, stop and supervise a private freellmapi on loopback (`/api/free-router/*`, `ccc_server/free_router.py`, `spawn_env()` for $0 agent runs) with a friendly status page at `/free-router`.
- New "free $0" option when starting a session: with the free router running, a spawned Claude, OpenCode or Aider session runs on free models instead of your paid plan. Free sessions show a "$0 free" badge on their card and in the session rail, and a spawn that can't reach the router refuses rather than silently billing you.
- **Sound + motion kit** (`window.cccFx` in `static/fx.js` / `static/fx.css`):
six short cues synthesized live in Web Audio (`welcome`, `step`, `success`,
`coin`, `error`, `whoosh` — no audio files), a canvas confetti burst, a
count-up number animation, and `.fx-shimmer` / `.fx-glow` / `.fx-pop` helpers
any view can opt into. Sounds obey the existing completion-sounds toggle and
all motion honors `prefers-reduced-motion`. Try it all on `/fx-demo.html`.
- Sidebar usage bars show how much of each plan is left and when it resets, colored by risk, with a hover or focus tooltip carrying the numbers. Engines without usage data yet are hidden, and so is the whole strip when the headroom engine is not installed.
- Added a plain-language comparison guide and a light/dark SVG explaining CCC, model routers, and parallel coding tools, with pinned public README sources and the Crystal-to-Nimbalyst migration note.
- Installer now speaks in plain numbered steps and opens `/?onboarding=1` (the guided setup tour) instead of the bare dashboard for anyone who has not finished onboarding yet; the site gains a "free AI dev team in 5 minutes" hero with a CSS-only install animation and a dedicated /install/ page with copy-to-clipboard one-liners.
- An optional iOS app shell (`ios-app/`) hides the prev/next/done bar above the keyboard.
- Jobs tab day view now shows each `CCC_EVENT:` line a scheduled job printed as its own timeline row, so meaningful work by high-frequency jobs (like a 5-minute ship tick re-pinning a release or merging a PR) appears at the time it happened instead of hiding behind the last run's outcome.
- Add an opt-in offline Speak voice installer in voice settings with background progress, repair of missing MP3 streaming dependencies, and streaming health verification. The one-time Speak install offer stays off pending popup approval.
- Add a 15-task free-model leaderboard runner (scripts/run-leaderboard-eval.py) that scores $0 models on pass rate, latency and tokens, and never calls a paid model.
- Added a weekly free-model leaderboard refresh: `scripts/leaderboard-weekly.py` reruns the benchmark without changing your router's default model, stages a privacy-checked page in `~/.ccc/leaderboard/`, and records each run for a `health` check. `systemd/install-leaderboard-weekly.sh` installs it as a user timer. Publishing stays a manual, reviewed step.
- The Claude Code plugin now ships CCC's skills: `/plugin marketplace add amirfish1/claude-command-center`, then `/plugin install ccc-dashboard@claude-command-center`. The bundle lives in `plugin/` and is generated from `skills/*.md` by `scripts/build-plugin.py`.
- Added account headroom estimates for Claude, Codex, and Kimi, showing how much usage may expire at reset without scanning session transcripts. Missing limits or history stay clearly unknown.
- Leftover Mode: when at least 20% of your Claude, Codex or Kimi plan may go unused within a day, CCC suggests 3 to 5 real tasks (WatchTower tasks, open GitHub issues, or TODO and FIXME notes) and starts one only when you click it. Turn it on or off in Settings > Leftover Mode. The floating offer and the once-a-day reminder stay hidden until approved.
- Added a limit-hit approval card: when a session stops on a usage limit (now including Devin's free-model wall, with its reset time parsed from the error), you can continue it on a free model, schedule it to resume automatically when the limit resets (staggered at most 5 per minute), or do nothing. Once the reset passes, a running-free session offers to switch back to your plan.
- Speak falls back to a local Kokoro voice (installed under ~/.ccc/local-tts, started on demand) when the free cloud voices are unavailable.
- **Mac app first run.** A brand-new CCC.app opens straight into the
guided onboarding flow (`/?onboarding=1`) on first launch, shows a real
splash screen (icon, tagline, live setup status, gentle tips) while the
server starts, and can turn dashboard notifications into native macOS
banners via the new `window.webkit.messageHandlers.cccNotify` bridge.
Returning users get the plain dashboard as before.
- Phone ⋮ menu has a Reload app item, so a Home Screen app can pick up a new version without closing it.
- Added Moment Zero: a cinematic first-run onboarding shell (animated logo,
  typed "Your own AI dev team. Free." welcome, guided dependency setup,
  free-key wizard, first $0 task, savings finale). Auto-opens on fresh
  installs and at `/?onboarding=1`; replayable anytime from Settings, Help &
  Onboarding, "Welcome & free setup".
- Monthly share card: a "My October" button on the throughput page (and a new period in the share screen) makes a calendar card of one month with tokens, agent hours, active days, longest streak and busiest day. In the first week of a month it shows the month that just ended. Deep link: `/throughput.html?share=month` (optional `&m=YYYY-MM`).
- Notifications: agents now ping you when they finish real work or stop for input — with a "Cost $0, saved $X" line for free-model runs — plus a 6pm daily digest of the day's agent work and savings-milestone celebrations. Delivers through the macOS app bridge, browser notifications (asked once at a success moment), or an in-app toast; toggles live in Settings > Notifications.
- Added a no-build public free-model leaderboard with checked, privacy-safe local result exports, a dry-run-by-default Pages staging script, and Claude plugin directory metadata.
- Queue picker now has an "ALL QUEUES" row at the top to view tickets across every queue.
- Queue tickets can say where they run (Mac only, cloud only, or any machine). The ticket detail panel has a "Runs on" setting and a badge, so Mac-bound work waits for the Mac while an always-on server drains the rest.
- Add a Japanese README (README.ja.md) covering install, first run, and engine support.
- README states CCC is not affiliated with Anthropic (English, Japanese and Chinese first screens).
- Add a Simplified Chinese README (README.zh-CN.md) covering install, first run, and the GLM, Kimi, DeepSeek, Qwen and MiniMax presets.
- Added a Savings page (`/savings`, also in the app rail) with `GET /api/savings`: API-priced value of agent work vs your plan cost, ROI, and free-router $0 savings with an editable monthly plan (`POST /api/savings/plan`). Backed by an incremental sqlite ledger so unchanged transcripts are never re-parsed.
- Added a savings surface: a header ticker that counts up the API-priced value of today's agent work (with a coin sound on live increases), a per-session chip showing "$0 · saved $X" on free-model runs, a savings panel with range tabs, ROI, and a milestone ladder, and one-time celebrations at $10 / $100 / $1,000 of work and 1B free tokens with a share button. Reads `GET /api/savings`; the surface stays hidden while that endpoint is absent.
- Added a first-run setup service: `GET /api/setup/plan` detects everything a
  fresh machine needs (Apple tools, Git, Python, Node.js, Claude Code, GitHub
  CLI, plus the free-model steps), `POST /api/setup/run` installs them in a
  streamed background job, and `GET /api/setup/jobs/<id>` polls progress. A
  new `/setup` page renders the one-click wizard (`window.cccSetup`) with
  per-step consent, a live log, and a cancel button. Node.js installs are
  downloaded from nodejs.org into `~/.ccc/runtime/node` and verified against
  the official SHASUMS256 checksums, no admin password required.
- Throughput page: new Share button opens a share screen that renders a 1200x630 or 1080x1080 card (activity heatmap, one headline number, three small stats) with Copy image, Download PNG, and compose links for X, LinkedIn, Bluesky and Threads. The card holds totals only, never session names or paths.
- Share card gains "$ saved" and "$0 runs" headline metrics plus a savings extras line, a milestone share prompt (Share button pulses when you pass $10/$100/$1k/$10k saved on $0 runs), and a `?share=saved` deep link so other views can open the card straight on the savings numbers.
- Optional Claude Code PreToolUse hook blocks destructive Git commands and broad staging in shared checkouts, with automatic live-session detection, a force-protection flag, and setup documentation.
- Speak can use Deepgram Aura-2 voices (random voice per read) when a `DEEPGRAM_API_KEY` env var or `~/.ccc/deepgram.key` exists; set `CCC_DEEPGRAM=0` or delete the file to turn it off. Metered, so it is opt-in by key.
- The Speak button reads replies of any length in a free Gemini voice (random per read, shown in the button tooltip), switches to Cloudflare MeloTTS when Google rate-limits, and uses the browser voice only if the free router is unavailable.
- Added a per-session Speak voice picker in the right rail. The default voice is set in Settings.
- Added a gentle "star us on GitHub" prompt at success moments (task done, PR merged, milestones): one click stars via the local `gh` CLI through `/api/star`, with a GitHub-link fallback. Asked at most once per 14 days and 3 times ever; "Don't ask again" persists.
- Throughput dashboard: each session in the sidebar now shows its API-price cost next to its token count.
- While reading aloud, the Speak button's bar shows both the read position and how much audio is already made ahead of it.
- Read-aloud button now shows a green dot when the whole last message is ready (amber when only the first clip is), names the voice model (fp32 or int8), and grows to fit the voice name.
- Speak now explains itself: the button names the voice that is speaking (including "Mac voice" with the reason in its tooltip), and every decision is logged to the console, `window.__cccTtsLog`, and activity.log.
- Hovering the speaker on an older message now makes its audio ahead of the click, so it starts without a wait.
- The Speak button shows a slim bar along its top edge that fills as the last message's voice audio is generated (amber while filling, green when done).
- A `vault` skill teaches coding agents to use `ccc vault list` and `ccc vault exec` so they can use your saved secrets without seeing them.
- WatchTower error rows in the Queue panel have an Investigate button that files a ticket in the WATCHTOWER queue for a worker to fix the root cause (once per alert).
- Run CCC from a locally built wheel with uvx or pipx, including the dashboard, hooks, bundled skills, and first-launch WatchTower setup. State stays in the usual user folders; no PyPI publication is required.

### Changed
- Blocked-ticket questions with inline (a)/(b)/(c) options now render as a lead-in, a list of options, and a highlighted recommendation instead of one dense paragraph.
- Session "ready for your input" and approval banners now go through the CCC server: in the app they open the session when clicked, repeat banners for one session collapse into one, and the old unclickable macOS banner is only a fallback when no dashboard is open. Digest and milestone banners open the throughput page.
- Cloud Relay replies from a session now go up as a top-level `replies` field (for the relay's ask API) with a `reply` attention item, instead of a fake question that fired a "question waiting" notification.
- Cloud Relay attention items now name the parent session, the sub-agent's description and the pending tool action (for example `Bash: git push origin main`) for background sub-agents, and `session.detail` returns the title, parent, state and pending approval with the recent turns. With titles off, none of that text is sent.
- Cloud Relay: when nothing changed, CCC sends a small heartbeat instead of repeating the full state snapshot every 20 seconds.
- Cloud Relay: when the state changed, CCC sends only the changed sessions and sections instead of the full snapshot.
- Codex cloud threads now appear under the Other tab instead of Coding.
- Codex tool-output peeks no longer repeat the "Script completed / Wall time / Output:" boilerplate.
- Continue-in-new-session dialog now shows the composer prompt in an editable box, so you can see and change exactly what the new session receives.
- The Continue new picker is a clean sheet: labeled engine, model and effort fields, pill chips for recent picks, and one big Continue button.
- The in-page folder viewer is now a movable, resizable window (drag the title bar, resize from the corner; position is remembered) and previews Markdown files rendered.
- New sessions get a clear "$0 Free" choice first in the model row (it replaces the small "free $0" checkbox). If free models are not set up, it says "Set up free models" and opens the setup page.
- Compact view keeps the per-turn token summary and model line on the newest reply. Free-router sessions show the provider, model, latency and failed attempts in that model line instead of "auto".
- The usage-left strip now keeps Claude and Devin as a muted "No reading" chip (with a reason in the tooltip) when CCC has no quota for them, instead of leaving them out.
- Claude model pickers now list only the newest version of each family (for example Opus 5.5 without Opus 5 or 4.8); a model you already selected stays listed.
- Codex model pickers also list only the newest Sol, Terra, Luna and Astra.
- Leftover Mode now suggests open tickets from all your WatchTower queues (this folder's queues first), and one click queues the ticket back in WatchTower (`wt run`) so a WatchTower worker claims it instead of a loose session.
- Speak now uses the local Kokoro voice first and streams it a sentence at a time, so long replies start playing after the first sentence instead of after the whole clip. Deepgram is used only when explicitly turned on (`CCC_DEEPGRAM=1` or `~/.ccc/deepgram.on`); a stored key alone no longer enables it.
- Car Mode no longer needs a Deepgram key: speech runs locally (whisper.cpp + Kokoro) by default, and the status banner names the engine. `CCC_VOICE_ENGINE=deepgram` opts back into Deepgram.
- New `scripts/install_local_speech.sh` installs the Kokoro voice into `~/.ccc/local-tts`.
- Ask (Mazkir): a git request like "push bym" now proposes a session in that repo to do it (one Confirm click) instead of answering that it can't push.
- On phones the + is now a ⋯ actions menu (Attach, Compact, Continue in new session), and long-pressing Send opens the send options.
- New-session model chips now offer one chip per enabled engine, not just the most-used one.
- Promo pop-ups (savings milestones, notification ask, daily report, star ask, router card, limit cards, Moment Zero auto-open) now stay off until each one is approved in `ccc_server/popups.py` and `static/popups.js`.
- The session cost rail no longer shows an "Unavailable" headline when quota cost can't be computed; the API list-price line stands alone.
- Shortened the README to a quick start and visual tour, with linked guides for installation, engine support, CLI/API use, secrets, and internals. Added checks for the line limit and local documentation links.
- README first screen now leads with the pitch, a real share card, the one-line install, and three bullets; badges moved below. Licence copy says source-available (FSL-1.1-MIT) everywhere, including the site footer, and the README and site say CCC is not affiliated with Anthropic.
- New Session repo guess now switches the folder by itself when Jev is at least 80% sure (was 95%). Local path or name matches still only suggest.
- New Session repo guess now knows what each repo is for: it reads CLAUDE.md and AGENTS.md as well as the README, skips language-switcher and tool-managed lines, and sends Jev your past session titles in each repo, so a prompt like "send the digest to owners" finds the right repo without naming it.
- The header savings counter no longer plays a coin sound each time the value goes up.
- Free voice reads start after about 3 seconds (short first chunk, then medium chunks), and the Speak button shows the name of the voice that is speaking.
- Speak starts with no wait: the first sentence of each new reply is prepared in the background, and Speak uses the browser voice at once when it is not ready.
- Speak starts with a shorter first chunk (80 characters) so the voice begins sooner.
- Speak streams Deepgram audio as it is made, so the voice starts in under a second.
- Local read-aloud voice now uses the fp32 model on every Mac and PC; it made speech about 2.5x faster than int8 in a benchmark.
- Speak skips Google's free voice for 15 minutes after it reports the quota is used up, so each read no longer wastes two failed requests first.
- Speak now picks a random local Kokoro voice (28 English voices, named on the button) ahead of the single MeloTTS voice when Google's free quota is used up.
- Landing on the final reply start when a live turn ends (was: scrolled to the very bottom).
- Per-turn speaker (🔊) button now shows the voiceover cache bar, like the composer Speak button.
- The Claude plan-usage meter now identifies itself as CCC instead of a web browser, refuses redirects, and shows a refused or rate-limited reading as unavailable (backing off instead of retrying); earlier readings stay in usage history.

### Removed
- Removed the sidebar auto-title activity strip and its 15s `/api/titler-turns` poll (the endpoint remains).

### Fixed
- Antigravity (agy) runs that CCC starts while agy is signed out now ask for the sign-in code in the dashboard's credential request panel and pass it to agy, so the turn continues. Before, the run stopped and you had to sign in from a terminal.
- Antigravity: resuming a session while the `agy` CLI is signed out now fails fast with a "not logged in" message instead of hanging on "Thinking…".
- The model pill on Antigravity sessions is now clickable, and the picker lists Gemini 4 Argon, so you can switch from Gemini 3.8 to 4.
- Antigravity input is refused with a clear message when a terminal agy already holds the conversation.
- CCC.app now replaces an out-of-date local server on launch: when port 8090 is already served by a server whose code is older than the install on disk, the app asks it to restart itself (via `/api/restart`) and waits for the new code before loading the dashboard, instead of showing new UI against an old API.
- Preserve newer archive cache variants and incremental-refresh signatures when detached refresh workers save concurrently, avoiding lost snapshots and unnecessary full rebuilds.
- Ask no longer surfaces WatchTower worker sessions (queue drains, ticket fixers, verifiers) when searching past work, unless the question is about workers or queues. The trace shows how many were hidden.
- Needs Your Attention now catches sessions whose next step hands a choice back to you ("Say X if you want Y", "Tell me which"), not only ones that end on a question mark.
- Ready-for-input banners for not-yet-titled sessions now show the opening of the first prompt instead of a bare hex id.
- Bare image/PDF/video filenames in a message (e.g. `01-gate.png`) now resolve against the directory named earlier in the same message, so the links open from a remote machine.
- CCC Cloud attention items now use the same session id as the sessions list and include the session title, so remote clients can tell which session needs you.
- Cloud relay: approvals now carry the complete pending tool input (full Bash command, Edit/Write file and change summary) and prose questions carry the full final assistant message, both redacted and size-capped; `session.detail` no longer returns empty turns for tool-heavy or Codex transcripts, reports `turn_count`, and repo names like `claude-command-center` are no longer redacted. A long-running tool is now reported as working instead of "paused on Bash" unless a real permission prompt is pending.
- Queued messages on a Codex session now show the Steer button even when the row's source is "interactive" with engine "codex".
- First load on a fresh install now shows live scan progress (step, transcripts N of M, elapsed time) on the Simple home list and the archive stage list, instead of a silent spinner that could fall back to an empty list mid-scan.
- Compact view no longer stacks a smear of timestamps after the last reply.
- Compact view now shows the speak and copy icons on every turn's final reply card, not only the newest reply.
- Compact transcript view now shows the timestamp on each turn's final reply, not just the newest one.
- Opening a /compact-ed Claude session no longer drops recent replies that the compaction stored at early file lines.
- Agent config notice can be dismissed from a remote/tunnel session, and the "local-only" error now explains itself.
- The Continue new picker now has a Done button, and its quick picks no longer repeat models or offer the one already selected.
- The Continue new sheet fits the phone screen, and Done closes it together with the offer.
- Restarting the dashboard on Linux no longer kills engine turns it spawned (Devin, Gemini, and other one-shot CLI turns): the systemd user unit that `./run.sh --install-service` writes for the dashboard now sets `KillMode=process`, like the system unit. Existing installs pick it up on the next `--install-service`.
- Sessions that died in the middle of a tool call no longer show as "tool call may be stuck" in Needs Your Attention forever, and CCC Cloud now reports a stuck tool call as stuck instead of as an approval request.
- Devin turns sent over its live ACP connection now survive a dashboard restart. The shared `devin acp` connection lives in the persistent worker, like Kimi's and Grok's; it used to live in the dashboard, so every dashboard restart (each automatic update) cut off running Devin turns.
- Fleet limit actions (continue / switch back for many sessions) now run one at a time on Windows, where file locks are unavailable, so they cannot overwrite each other's failover state.
- Fleet plan retries now replay durable step results across node restarts without repeating pushes or session nudges. Interrupted steps with an unknown outcome stop safely for review.
- Folder picker list rows (.fp-item) clipped when many entries: flex column + overflow:hidden shrinks them; needs flex:0 0 auto.
- Free model setup on Linux and WSL: the router no longer inherits the dashboard's `PORT` and collides with CCC itself, which made setup fail at "Starting it up".
- With "$0 Free" picked, the new-session composer shows "Free model" in place of the Claude model and effort menus, and the free router picks the model (the paid default model is no longer sent).
- A fresh install no longer shows a red "model-policy.json is missing" health error: first launch writes an empty policy once, and deleting it later is still flagged. The dashboard no longer loads a script from local port 8765 unless you opt in with `localStorage['ccc.hermesBridge'] = '1'`.
- Hide stale usage-left bars (e.g. a lapsed Kimi plan) once their reset window ended over a day ago.
- Clear outstanding delivery receipts when an unattended continuation is discarded after auto-resume is disabled or its permission check is unavailable; record it as dropped rather than delivered.
- The installer now picks the next free port when another program already uses 8090, and `run.sh` stops with one clear line instead of a traceback (it used to leave a stray worker behind).
- On iPhone, the composer now sits above the keyboard's ✓ accessory bar so Send is no longer covered.
- The Jobs tab now opens on this machine's own view: the VM shows its systemd timers (no empty Laptop view), and a Mac defaults to All so it lists both its launchd jobs and the hermes-gcp jobs.
- Activity-log scope changes discard outdated responses in the rail and modal. Search now matches timestamps and displayed session names, and filtered or empty logs keep a clear message and disabled expansion controls.
- A minimized phone composer on the new-session screen is a single tidy row again instead of a squeezed sliver.
- Phone: the folder field shows the end of a long path, an attached image no longer pushes Send off screen, and tapping the context pill offers Compact with a confirm.
- Phones show the context usage numbers again, and the MiniMax chip no longer opens a new session on Fable.
- Phone new-session screen shows recent-folder chips again, and the folder button opens the in-page folder picker.
- Phone: tapping the new-session folder field hides the composer while you edit, so the field and its suggestions stay visible above the keyboard.
- Mobile new-session folder suggestions are no longer cut off by the strip; they open as a full-width sheet.
- Mobile Queues tab: the header (queue label, filters, status strip, chips) is more compact, so more tickets fit on a phone screen.
- Phone: while typing with an image attached, the composer shrinks (selectors hidden, small thumbnails) so Send stays above the keyboard.
- Phone new-session composer shows engine, model and effort on their own full-width row so they are readable.
- Phone composer toolbar is tidy (offer on its own row, icons in one row), and the Continue new offer has a × to dismiss it.
- The Sonnet 5 chip in the new-session model row now selects Sonnet 5 instead of falling back to Fable, and the $0 Free pill only looks pressed when it is on.
- New-session model chips no longer offer picks for engines that cannot be launched there, so clicking MiniMax no longer switches to Fable.
- New-session model pills no longer show "Sonnet 5" once "Sonnet 5.5" is available for the same engine.
- Fixed delayed chat launch responses reopening a session over another chat, draft, or split pane. New chats still open immediately; late failures keep their Retry/Edit request without replacing a newer draft.
- Finished-turn and approval banners no longer fire for headless runs started in an OS temp directory (eval harnesses could trigger ~100 banners a minute).
- Fixed free onboarding so router setup and the first task use the right APIs, failed or paid runs never appear as a free success, notifications work for both supported call styles, concurrent setup stays reliable, Free models Settings links open reliably, leaderboard readiness and tool support stay accurate, and isolated installs cannot replace the normal macOS router service.
- Opening a folder from a remote browser against a headless server host now copies the path and explains why, instead of only showing "Open failed".
- Opening a file or folder link on a Linux server host no longer fails with `No such file or directory: 'open'`; it uses `xdg-open` when present and otherwise shows a clear message.
- Perf self-filer no longer files archive/conv-open tickets for single slow samples taken while the host load is over 4x its core count.
- Block pushes with a setup message when pytest is unavailable, so the performance gate cannot silently pass without running.
- The conversation "Previous"/"Next" buttons now step only through messages you typed, skipping messages from other sessions.
- Messages sent to a headless session no longer sit on "sending..." for up to 10 minutes after a turn or /compact ends while a background subagent still runs a long tool.
- Acknowledge or undo individual resolution notes in the queue board. Acknowledged follow-ups no longer keep closed tickets flagged or pinned as unresolved; the original notes and close history remain readable.
- The conversation reader no longer creeps up toward older messages on its own on iPhone when lazy images or blocks above the viewport finish loading.
- Claude sessions can now see CCC as the `ccc` peer and reply to it. A reply to a message that came through Cloud Relay goes back to the remote client as a question, which wakes it with a notification.
- Local repo-name matching now accepts a unique leading segment (e.g. ERGO for ERGO-NEXT), so such prompts show a suggestion chip.
- Scrolling up a few pixels from the end of a conversation no longer snaps back to the bottom.
- Paint the conversation sidebar from a bounded, day-old-or-newer local cache while refreshing the lightweight list endpoint. Cache only display and lifecycle metadata; fresh server results replace the preview, including when history is empty.
- Simple mode's All past tasks screen now shows the current loading step, its progress, and the time spent during a slow first load, and keeps waiting instead of saying there are no tasks yet.
- Simple mode: the Settings screen now has an "All settings" row that opens the full Settings window without leaving Simple mode, and the ⋯ bottom-nav button is labeled "Settings" for screen readers.
- A just-spawned Antigravity (and other fire-and-watch) session now shows as started and live instead of "not-live, no process" while its placeholder row awaits the real session.
- Speak speed and skip buttons now continue from the current spot and keep the same voice, instead of restarting the text with a new voice.
- Split-pane [+] attach: buildPaneElement clones drop listeners; fixed by binding attachFilePickerButton per clone.
- A resumed session no longer sticks on "No active agent process" once its process starts; the card goes back to Thinking.
- WatchTower input alerts clear when a later notice or ticket snapshot shows the
request has been resolved. Failed status notices appear as warnings, and delivery
failures no longer claim the recipient session is gone. Reopened requests remain
visible, and unknown ticket state keeps the original alert available.
- Queued and steered messages now match delivery by timestamp and occurrence, so older identical history cannot hide a new message and repeated cleanup passes cannot acknowledge several sends with one transcript entry.
- A tail-loaded transcript no longer hides your first visible message as the "original ask"; only the real original ask is pinned to the header.
- Throughput 3-hour chart now shows a cumulative-tokens line when weekly quota data is unavailable or stale, instead of dropping the line.
- Fixed ticket modal learnings button and comment textarea styling (CCC-49).
- Hebrew text is now read with the Mac Hebrew voice, because the free offline voice only spells out the letters.
- Speak no longer drops to the Mac voice when the first sentence wasn't prepared in advance; it fetches the free voice on demand (about 1-2 s) and uses the Mac voice only if that fails or the free voice is cooling down.
- Read-aloud shows the voice model (fp32 or int8) on the non-streaming path too.
- Read-aloud audio is now prepared for every visible conversation pane, not just the active one.
- Read-aloud audio is now made ahead: when a turn ends or you open a conversation, its last message is generated in the background so the Speak click plays with no wait or pauses.
- The speaker cache now retries after a cooldown or a hidden tab instead of staying empty on an idle session.
- Read-aloud retries the free voice after 15 seconds (not 5 minutes) when the connection drops, and the playing button label is dark so it is readable.
- The skip-sentence button no longer pauses while the voice is re-made: it jumps inside the audio that is already generated.
- Windows: process liveness checks no longer use `os.kill(pid, 0)` (which terminates the target on Windows), and "Open in desktop app" deep links are enabled on Windows (#142).
- Harden native Windows process checks and force-stop handling, preserve live sessions when hidden-terminal compaction is unavailable, refuse unsupported nonblocking FIFO writes, and reject Windows Terminal's `wt.exe` alias with either path separator.
- Windows: prevent test isolation leaks from touching real or root user directories by honoring CODEX_HOME across rollout day directory discovery and signature tracking, re-anchoring hook script sync under redirected home, and isolating USERPROFILE alongside HOME across test harnesses (#142).
- On Windows, CCC no longer launches Windows Terminal (`error 0x80070002 when launching 'skills status'` / `'status --json'`) when it means to run WatchTower's `wt` CLI; every `wt` call now uses WatchTower's `wt.exe` from Python's Scripts folder.
- On Linux, CCC no longer starts a second execution worker beside the systemd one. Both `run.sh` and the in-app restart used to fall back to a detached `ccc_worker.py` when `launchctl` was missing; that copy held the worker socket while the systemd worker crash-looped "already running" thousands of times. They now start and restart the worker only through `systemctl --user`. An idle worker running stale code is again restarted automatically, because sessions survive the restart; set `CCC_WORKER_AUTO_RESTART=0` to restart it yourself from Settings → Maintenance.
- Restarting the execution worker on Linux no longer kills every session it launched: the systemd user unit that `./run.sh --install-service` writes now sets `KillMode=process`, matching the system unit, so a new worker reattaches the running sessions. Existing installs pick it up on the next `--install-service`.
- The Workers tab now highlights the row of the session open in the conversation view.
- A WatchTower worker row with no transcript now says "no session yet" after 5 minutes instead of "starting…", and clicking it opens its session when known instead of the old queue view.

### Security
- Harden local image responses: `/api/local-image` now sends `Content-Security-Policy: default-src 'none'; sandbox` so a crafted on-disk `.svg` opened as a top-level document can't run script in CCC's origin (rendering via `<img>` is unaffected), and `X-Content-Type-Options: nosniff` is added to `/api/local-image`, `/image-cache/`, `/api/pasted-image`, and `/api/conv-image`.

## [5.37.0] - 2026-10-04

### Added
- Sidebar shows an "auto-title" section above the footer: 24h token total and a live list of recent auto-title runs.
- Auto-title section shows the mtime of the conversation each run titled.
- Codex cloud ("dot" / aeon) threads now appear in the session list and archive: threads whose records live in OpenAI's cloud never write local rollout files, so they were invisible before. They carry a `cloud` badge, nest under their dot's root thread, and open in the normal transcript view — read-only, with the composer disabled and a note to reply in the Codex app. Discovery rides a TTL- and disk-cached catalog fetch on a background refresh; opening a thread fetches and caches its turns with large attachments replaced by placeholders. Degrades softly to the desktop's local sidebar cache when the login is missing/expired or the (undocumented) backend is unreachable.
- Conversation view is a one-tap Compact | Normal | Verbose segmented control (rail topbar and pane menu). Compact collapses the transcript in every engine (Claude, Codex, Devin, ACP): the tool calls and thinking between two text messages fold into a small "▸ N tool calls · M thoughts" chip at the end of the preceding sentence (tap to unfold), narration reads as plain spaced paragraphs, each turn's final summary keeps its card, and per-message timestamps, line numbers and token chips are hidden.
- **Ask (Mazkir) now finds sessions on your other paired CCC machines.** History questions also ask each paired peer's own recall in parallel (2.5 s cap). Answers name the machine a session ran on, and sources show a `[machine]` tag. An unreachable peer shows up in the trace and never blocks the answer.
- `ccc recall`, `ccc shipped`, `ccc brief` and `ccc history` now also search your paired CCC machines and merge the results, tagging each row with the machine it came from. A session that moved between machines shows once, with `also on` the other copies. An unreachable machine is named in the output instead of silently missing, and `ccc shipped` says "NOT FOUND on reachable nodes" rather than "NOT SHIPPED" while one is down. `--scope local` keeps the old single-machine behaviour; the `/api/memory/*` endpoints gain an opt-in `scope=all`.
- Added a floating green CALL button on mobile to open the voice assistant, with an IN CALL shortcut when its panel is hidden.
- Voice mode: talk to the board hands-on through the Codex app-server realtime lane (experimental). A mic button in the top bar opens a floating panel with live transcript, state, timer, plan-usage readout, and pending-action cards. The browser peers with the local voice host over WebRTC on your ChatGPT subscription so audio never passes through the server; an optional BYOK OpenAI key enables a billed-per-use websocket fallback when subscription voice can't connect (the key goes to the child env only, never argv, disk, logs, or API responses). The voice answers from a read-only tool surface (attention feed, session summary, queue rollup) and every mutation becomes a card the user confirms by click; the backing Codex thread is ephemeral and sandboxed read-only. One session at a time, auto-stop on silence/max length/tab close, per-session usage records. Settings > Voice mode picks the voice, fallback profile, and limits; docs/realtime-voice.md.
- Spawn dedupe contract: `POST /api/sessions/spawn` accepts `task_key` (repo-scoped exact match) or `dedupe: true` (raw-prompt hash). A matching live or finished lane returns `200 {existing: true, finished?, session_id, ...}` instead of spawning a twin; concurrent duplicates collapse onto the in-flight spawn (`deduped: "in_flight"`). `/api/sessions/spawned` rows now carry `task_key`, `task_summary` (raw prompt, not the boilerplate-wrapped `command_summary`), `prompt_hash`, and `display_name` (the enriched AI title once the session has an archive row), plus server-side filters `?task_key=`, `?parent=`, `?q=`, and `?include_finished=1` — finished lanes persist to `spawned-history.json` (24h/200-row bounded) instead of vanishing, so "was this already done" is answerable. `ccc spawn` gains `--task-key` / `--dedupe`.
- Vault: a new Settings > Vault tab for any kind of secret (API keys, tokens, logins, other), not just the LLM providers BYOK covers. Each entry has a name, kind, service, optional username, env var, website and notes; values live in the macOS Keychain (service `ccc-vault`) or, off macOS, the same encrypted-file fallback BYOK uses, with a 0600 metadata index that never holds a value. Values are write-only in the UI and API (rows show "saved" and when, plus a last-4 hint for long API keys/tokens). Existing BYOK keys are listed with an "Import to Vault" action that copies the value and leaves BYOK untouched. Agents use `ccc vault list`, `ccc vault get <name> [--reveal]`, and `ccc vault exec --env VAR=<name> -- <cmd>`, which injects the secret into the command's environment and redacts it from the command's output. BYOK Keychain writes now pass the key on stdin instead of argv.

### Changed
- Auto-title activity-log lines now include the titled session's transcript mtime and age.
- Every auto-title spawn (including manual and "Summarize all") now writes an activity-log line with the session mtime.
- The "Ready for your input" banner now shows the session name instead of the short session id.
- Approved agent hooks and skills now update silently with CCC instead of re-opening the "Agent config access" dialog after every update.
- Mobile conversation view: Compact/Normal toggle in the top bar; Codex Desktop handover moved into the ⋮ menu.
- Voice mode starts with a green phone button labeled CALL and welcomes you when audio connects. Use END CALL to hang up.
- The mobile voice button starts calls with one tap, sits higher, and can be dragged to a remembered position. Calls open with “Hi, what's up?” Voice can inspect ticket input requests and propose queue triage sessions using a configured Deep profile or an explicitly selected model.

### Removed
- Removed the new-session Claude "pre-warm": no more background claude processes spawned while the composer is open; new sessions cold-start.

### Fixed
- Auto-titler: skips WatchTower queue-worker sessions (identical "Drain the <Q> queue" prompt) and runs with minimal context (<1k tokens per title instead of ~32k).
- The "Ready for your input" banner shows the current session name (rename or auto-title) instead of a stale launch slug like "prewarm-<repo>".
- Auto-titler leaves Codex sessions untouched for more than 3 days alone (CCC_AUTO_TITLE_CODEX_MAX_AGE_DAYS), ending bulk Haiku titling of old history.
- Opening an active Codex cloud thread no longer stalls for 8-13s while its transcript refetches; the cached copy shows immediately and new turns appear when the background refresh lands.
- Compact transcript view keeps the speak/copy buttons and timestamp on the newest assistant reply.
- Keep the transcript scroll position when switching Default/Verbose/Compact views.
- Opening a long Devin CLI conversation is fast again after a restart: parsed events persist to disk, and the ACP turn-result merge no longer re-reads the whole transcript on every open and poll.
- Fixed: transcript no longer jumps when an empty streaming bubble appears and disappears.
- Mac app: microphone dictation and voice no longer fail with "Microphone access blocked" (the signed build now declares the audio-input entitlement).
- Auto-title helper sessions no longer pop a "Ready for your input" macOS banner.
- Searching for an exact path or filename (e.g. a pasted-image path) now matches only sessions containing that exact string, instead of every session that shares any of its words.
- Fixed Windows compatibility across process liveness checking, WatchTower CLI discovery, detached daemon startup, hook script sync, FIFO fallbacks, project root boundary detection, test isolation, and Desktop app deep links.

## [5.36.0] - 2026-10-02

### Added
- Added a “Hand over to Codex Desktop” conversation button that waits for replies and queued work to finish, releases CCC’s writer ownership, and opens the same conversation in Desktop. Waiting can be cancelled.
- Metadata tab now shows a Codex diagnostics panel: what state the session is in, whether CCC is driving it via the app-server or a one-shot `codex exec` fallback (and why it fell back), whether the run is ephemeral/invisible to Codex desktop, and whether Codex desktop is competing for the thread.
- `POST /api/jobs/add` and `ccc jobs add` create a scheduled job through an agent session (host, repo, what, when); `ccc jobs ls` lists jobs with status, last/next run and outcome. The Jobs tab's + Add dialog now uses the same endpoint.
- Jobs tab: a "+ Add" button opens a short form (host, folder, what, when) and starts an agent session that creates the scheduled job and checks it appears in the list.
- Jobs tab: a project / recent / day toggle (choice is remembered). Day lists today's launches in clock order with a "now" marker; recent is flat, running first.
- Jobs tab: a running job shows a "live" pill. It opens the WatchTower ticket the run printed, or tails the run's log live (auto-scrolls unless you scroll up, stops when the job finishes).
- Jobs tab: larger text and spacing throughout.
- **Jobs tab**: a new sidebar tab next to Workers lists scheduled jobs grouped by project, newest run first. Each row shows what the job does, a 24h strip of when it launches, the ticket/PR/issue chips its last run produced (or the job's own last output), and when it last ran. Covers the Hermes VM's systemd timers and the scheduled laptop launchd agents; a job can print a `CCC_OUTCOME:` line to set its own one-line summary. New `GET /api/jobs` serves it from a background-refreshed cache.
- Jobs tab is now on phones: a Jobs button in the bottom nav opens it, with 36px+ tap targets, a scrollable live log and an Add dialog that fits the screen.
- Configure quota fallback in Settings → Engines: enable it by default, choose ordered provider models and effort, map fast/standard/deep capability profiles, and override individual queues with On, Off, or Use machine default. Active runs and stored queue pins are preserved.
- "Needs you" cards now carry buttons: Run a suggested command in a terminal (after a confirm), Copy it, Restart CCC, Reload, open linked URLs and files, or jump to the composer to reply.
- Needs-you cards now show a one-tap chip for a quoted reply the agent asked for (e.g. Say "ship now"); tapping it sends that text.
- Queue settings now have a Roles section: pick the engine and model for the planner, plan reviewer and verifier (builder shown alongside), with the effective value and where it comes from. Choices come from WatchTower's approved catalog, and refused picks show their error inline.
- Queue rows now say "waiting on REF" instead of READY when a ticket is blocked by another open ticket. Click the chip to open the blocker. The queue header counts blocked tickets separately, and closed tickets no longer show a readiness chip.
- New sessions can pick their folder from the prompt. Without any setup, a path or repo name in your message is matched locally (no network) and offered as a "<folder>?" chip. Add an optional TypeSafe Jev key under Settings > BYOK to guess the project even when the message never names it; very confident guesses switch the folder for you with an "Auto-picked <folder> · undo" chip. Prompts are scrubbed of likely secrets and are only sent when a Jev key is set.
- Sessions started by a script (`claude -p`) now record who launched them at startup: the launching script or app is shown as "via: <caller>" instead of "via: Terminal", and when the launcher was a Claude session it is linked as the parent.
- Sessions now show a live WIP timer while a turn is running: a "12s / 3m 4s" chip next to the Working signal in the sidebar row, and "Working · Ns" on the Codex state pill. Timed from the real turn start (Codex turn/started, ACP turn tracking, or a Claude in-flight tool's start); waiting-on-you states never get a timer.
- The ticket detail now has an Acceptance section: the acceptance line, each check (command, independent verifier, review) in order with passed/failed/waiting, the command output or verifier findings, which engine and model ran the verifier with a link to its session, and why a failed check sent the ticket back.
- The q2 queue board now shows each WatchTower ticket's stages (plan, plan review, build, checks, verify, closed). Rows get a stage strip and say which stage the ticket is in, which model runs it and for how long. The ticket detail adds a Stages panel with loop counts, floor routing, what the ticket waits on, links to the stage transcripts, the plan, reviewer verdicts and check output. The ticket list header shows per-stage counts and the queue's role models.
- WatchTower tickets waiting on a review gate (`in_review`) now appear in the queue panel and the q2 board with who they wait on. Reviews for you show up as Decision Inbox cards with Accept and Reject, and the ticket detail has the same buttons. Queue counts treat these tickets as not closed.

### Changed
- Codex sends return as soon as `turn/start` is accepted instead of blocking ~1.5-5s on the durable-delivery confirmation. The check still runs — on a background thread with a wider 30s window (`CCC_CODEX_WAKE_CONFIRM_TIMEOUT`), reporting the result via `codex_wake_confirm` telemetry and the wake ledger. Inject responses now carry `confirmed: null` + `confirmation_source: "pending"` until that lands, matching the spawn path's contract.
- Changed: Codex sends to a thread the app-server already holds now go straight to `turn/start` — `thread/resume` only runs when the thread might be missing or stale (foreign rollout writes, busy state, or a "thread not found" reply). The per-send latency drops by the whole resume round-trip (~0.1-0.7s). The "Wake up" button is now labeled "Nudge" — it always sent a status-check message rather than waking any server.
- Codex sessions no longer fall back to one-shot `codex exec` runs: spawns go through the app-server exclusively (and fail visibly if it can't start), and failed resumes park the message in the durable queue for retry instead of launching an unsteerable `codex exec resume`. The shared-state holder check no longer blocks CCC's private app-server, so sessions stay on the native transport even while Codex Desktop or a terminal Codex is running.
- Files is its own tab in the session side panel again (with a count on the tab), instead of being docked at the bottom of Metadata. Metadata is now the first tab, before Orchestration.
- License: CCC is now under the Functional Source License 1.1 with MIT future license (FSL-1.1-MIT). You can use and modify it for free, including at work and on your own servers for your team. Selling CCC or offering it as a competing product or hosted service is not allowed. Each release becomes MIT two years after it ships.
- Model catalog now discovers new Claude and Codex models on its own: prices, context limits, default reasoning effort (e.g. Opus 5.5 defaults to medium) and retirement/launch dates come from the vendors' published docs and the Codex CLI's model list on the hourly refresh, with no code change per model. Superseded Codex models (e.g. GPT-5.6 Sol once GPT-6 Sol exists) drop out of the picker like older Claude tiers already did, and discovered prices flow into the usage database.
- The queue activity log reads faster: each row's plain-language statement is bold, machine key=value fields sit on a dimmer line below, and rows without a worker no longer leave an empty gap before the text.
- Clicking a queue's engine · model · effort chip now opens a quick popover of 1-tap chips (your favorite engine/model picks plus the effort ladder) that saves instantly; "More settings…" still opens the full queue manager.
- Queue status dots now color the ticket's WatchTower stage: cyan while planning, pink during checks/verify, orange when stuck, and a check mark on tickets closed after a passed verify.
- Optimized Claude Desktop session lookup by pre-warming project paths and caching jsonl locations, reducing metadata pruning and backfill CPU cost by up to 36x. (CCC-1248)
- "Create queue for this session" now suggests a short, editable queue name, links the queue to the session on the server (so agents and other browsers can find it), tells the session how to split its work into tickets (`--accept`, `--after`, checks), and asks "Start N workers?" once the first tickets land.
- The queue's "waiting on REF" chip and blocked count now come from WatchTower's own `waiting_on`, so they always match what workers will claim. Needs a WatchTower with `waiting_on`; older installs just show no chip.

### Fixed
- The sidebar no longer sits empty for 20-30 seconds after the CCC server restarts: the saved conversation list loads once for every early request, and the Devin CLI overlay no longer scans its multi-GB database inline on the first list request.
- Restarting CCC no longer re-runs the full Claude Desktop sidebar sweep every time: it runs at most once every 12 hours (new sessions still appear right away), removing a several-second CPU burst after each restart.
- Sends to Codex sessions now settle the message echo immediately: the `codex-app-turn` response branch finally calls `markPendingSendDelivered`, so the bubble flips to "✓ Delivered - waiting for Codex" and the Thinking indicator shows during Codex's time-to-first-token instead of the message sitting in "Sending…" for seconds.
- Codex sessions stored only in capture logs retain their completion diagnostics after spawn records expire, and follow-ups point to the capture log instead of a nonexistent native transcript.
- Compacting a Codex session that another process is still driving (for example a headless WatchTower `codex exec` worker) now says which process owns the thread and its pid, instead of a generic "already has an active writer" error with a misleading retry hint.
- Codex compactions no longer leave the card stuck on "reading the new size…". The app-server's completion signal lands before the rollout writes the rebuilt-context `token_count`, so the wait now honors an in-progress grace window past the deadline (12s) instead of returning `post_tokens: 0`; a `token_count` with `input_tokens` set is rejected so a normal turn can't pose as the post-compact size, and if no size is ever confirmed the card settles on an honest "new size not reported" instead of reading forever.
- Codex sends no longer wait out a 5-second confirm window: the delivery-ack matcher now recognizes current Codex's `UserMessage` items (`content[].text`) on notifications and in rollout files, so accepted turns confirm in well under a second instead of always timing out.
- Opening a Codex (or other non-Claude) conversation no longer stalls on "Loading..." for seconds: CCC stopped scanning every Claude project folder on each request for a session it already knows is not a Claude one.
- Fixed follow-up sends to native Codex sessions while Desktop is open by waiting for Desktop's definitive ownership response before selecting the session transport.
- Codex sessions spawned by CCC now use the desktop sidebar's user-thread marker; the bounded startup repair also fixes older CCC-marked sessions while preserving their IDs and conversation history.
- Sending to a Codex session that ran via the ephemeral exec fallback no longer fails with "repo_required"; CCC now continues it in a new Codex session in the same folder.
- Fixed the dashboard showing a blank transcript for a Codex session whose native history got stuck at "task started" (the `codex exec` fallback bug fixed in the previous release); it now falls back to CCC's own spawn log so the real conversation still renders.
- Fixed a Codex spawn falling back to the plain CLI (because another Codex process held the shared state database) leaving a broken, permanently-stuck thread in the Codex desktop app even though the run itself completed successfully; the fallback now runs `--ephemeral` so it no longer writes that native state at all.
- Show Codex fallback runs and their captured replies even when no native session is saved, instead of leaving their cards stuck on “spawning”.
- Automatically repair a missing native package in a user-owned npm Codex CLI at its installed version, with bounded retries and a clear manual repair command if recovery fails.
- Codex diagnostics and send-queueing no longer mistake CCC's own fallback `codex exec resume` run for "another app driving this thread"; the spawn registry also no longer drops Codex children launched through the npm `node` wrapper.
- Codex background status checks no longer load conversations or acquire their writer locks. CCC unsubscribes idle conversations after work finishes, while preserving subscriptions for active goals and queued input; Codex releases them after its inactivity grace period.
- Make Codex CLI transcript recovery work in the normal viewer, retain tool results and errors, and refresh correctly as captured output or native history changes.
- Codex replies now update in place when live snapshots revise rendered text, and saved replies reconcile by native item identity. This prevents repeated reply text and speak/copy controls during streaming and transcript handoff.
- Report unavailable Codex capabilities with an installation diagnostic instead of the misleading “Unknown Codex operation” send error.
- Stop now interrupts Codex threads running inside the CCC worker's app-server (it used to report "not live"), and SIGINTs headless `codex exec` workers CCC did not spawn. Steering or compacting a headless exec worker now fails immediately with a clear reason instead of queueing forever.
- The conversation top bar now shows the original ask for Codex and worker sessions whose recent history has no user message, instead of disappearing.
- Keep the preceding user prompt visible when opening a Codex conversation window in the middle of a long turn, preserving contiguous history and pagination.
- Fixed Codex sessions falsely reporting "Another app is driving this thread" (and hiding the Steer button / mislabeling the status pill) while CCC's own turn was writing. Three compounding causes: the dashboard read only its local thread-state map, which stays empty when the control-plane worker owns the app-server; routed `thread/list`/`thread/read` responses recorded stale snapshot entries into that local map, which then shadowed live worker state; and a `turn/started` notification carrying no turn id downgraded the `ccc` writer stamp to `unknown`. Writer attribution, the diagnostics verdict, conversation overlays, and the nudge-outcome breakdown now resolve thread state from the owning process via one TTL-cached query with remote-wins merging, and the notification handler keeps `ccc` ownership when no id is present to contradict it.
- Offer all enabled New session engines in the Continue in a new session picker, with models and effort levels for the selected engine. Keep the picker above the composer so its controls remain visible.
- Devin sessions spawned from the picker no longer silently run on the account default model: family ids like `swe-2` are now resolved to a concrete variant the ACP session actually offers (e.g. `swe-2-high`), and a rejected model aborts to the `devin -p` fallback instead of being swallowed. Devin panes also surface ACP turn results — quota errors and cancels now render and clear the "Thinking" indicator instead of leaving it spinning — and the status pill shows the session's real model uid.
- The "Other machines" sidebar section no longer flashes in for a split second when the shared sidebar-tab key changes under another window or mid-correction - it now follows the tab actually rendered in the list.
- The Other machines sidebar list shows a peer's most recently active sessions again, instead of only ones from a day or more ago.
- Jobs on Linux now read local systemd timers and journal logs directly, avoiding a failed SSH connection back to the same machine. macOS continues to collect remote systemd jobs over SSH.
- **Jobs tab**: a job whose log stamps each line with a timestamp (like `bym-ship`) now shows its `CCC_OUTCOME:` sentence (e.g. "Shipped PR #1884 (3 commits).") instead of only a PR chip.
- The session list no longer paints a bare frame after each periodic rebuild: orchestration borders/lane chips and the "Other machines" section are re-applied synchronously instead of one frame late.
- Keep the conversation’s live generating indicator steady while assistant replies and tool results arrive during an active turn.
- Tapping Search (or any other text field) on a phone no longer zooms the page in with no way back out.
- On phones, the selected session row's trash and actions buttons no longer cover its lanes chip, so a parent session's lanes can be collapsed again.
- On phones, the new-session send button no longer hides under the keyboard; the folder and model rows scroll instead.
- On phones, the ticket details view no longer slides under the status bar, so its close button and header are fully visible.
- The sidebar session list no longer jumps for a moment when it refreshes in narrow windows.
- Keep session titles and line wrapping stable when working or waiting status markers appear and disappear in the sidebar.
- Clicking an image, PDF or video link in a conversation no longer stalls for seconds while the server rescans every project folder to find known repos.
- Archive loads during server startup now participate in performance alerts using the cold-load budget, so slow startup loads are no longer silently excluded from ticketing.

Model discovery now survives opening New session during startup, preventing newly available models from disappearing behind the fallback catalog.
- The lane map no longer shows a Task subagent as "landed" while it is still thinking or narrating between tool calls.
- WORKING NOW keeps one row per worker, led by its live ticket and aged from that claim; tickets parked on needs-input (or extra claims) show as clickable chips, and the worker's own uptime is labeled separately.
- Long ticket titles in the Workers tab's WORKING NOW rows now wrap (up to three lines) instead of spilling past the card.
- WatchTower planner, plan-reviewer, verifier and assessor sessions now sort into the Workers tab instead of Coding.

## [5.35.0] - 2026-09-28

### Added
- When the selected engine is not installed, the new-session composer now says so with an Install button (and "Use <engine> instead" when another engine is available), instead of failing with a raw "Spawn failed" message. Spawn errors for a missing CLI now carry `error_code: "engine_not_installed"` and `engine`.
- First run now ends the engines screen with a "Default for new sessions" row (engine, model, effort, installed engines only) and an optional Tailscale step ("Use CCC from your phone or other machines") that reuses Phone access setup. Every not-installed engine row now shows its Install button while collapsed, and Settings, Phone access is always reachable.
- Ask (Mazkir) now knows which session you have open, so "this session" resolves, and it can explain why a session won't accept a message (undelivered inject, rejections, held input).

### Changed
- The "Agent config access" prompt is now one short message with OK and Not now; the per-item list moved under Details. It only appears for agents you have installed (Claude Code, Codex).
- Conversation search now shows each backend call it is waiting on (history index, recall, repo), with a live seconds counter and hit counts, instead of a bare "SEARCHING...".
- The first screen on a fresh install is now "Review the engines that are installed": the Settings Engines page (install, sign in, on/off) shown once before the guide, instead of a step inside the optional guide. Devin and Grok now have Install and Sign in buttons, and every engine row shows its command name.
- The Mac app is now named "CCC" (CCC.app), so it is easy to find in Finder and Spotlight. Existing installs keep working and update in place.
- The Mac app now updates itself silently in the background and installs on quit, with no "new version is available" prompt. "Check for Updates..." stays in the app menu.
- The guide now walks the queue hands-on: create a first queue, file a first ticket, what auto-drain does, and where a queue's worker model is chosen. The Server health step now points at the System chip at the bottom left of the sidebar.

### Fixed
- A /compact sent while Claude is mid-turn now shows "Compact queued" instead of a spinner that claims it is compacting, and a stalled or queued compact no longer blocks you from running /compact again.
- On a phone, tapping a session under **Other machines** now opens it full screen (Close returns to the list); before, it opened off screen.
- The curl installer now says to run `xcode-select --install` on a Mac without Apple's Command Line Tools, instead of failing with a misleading Python version or clone error.
- The lane map no longer shows an orchestrator's sibling sessions as its own lanes stuck on "working" when its parent session is in another repo.
- On a Mac without Apple's Command Line Tools, the app now opens Apple's install window on first launch, explains what to click, and continues setup by itself when it finishes, instead of failing with "The installation exited with status 1".
- The "Install CCC as an App" banner no longer shows inside the Mac app or inside embedded conversations from other machines.
- Queued messages no longer sit on "sending…" while a background agent is still running after the session finished its turn.

## [5.34.0] - 2026-09-28

### Added
- Annotate now works on installs without a CCC fix queue: instead of filing into a local queue nobody drains, the annotation editor offers **Report on GitHub**, which opens a pre-filled issue on the CCC repo (note, page, element, version, with home-directory paths scrubbed) and copies the annotation screenshot to the clipboard so one paste attaches it. Set `CCC_ANNOTATE_TARGET=queue|github` to override the detection.
- Annotation toasts that report a missing macOS Accessibility or Screen Recording permission now include a button that opens the matching System Settings pane.
- Added weekly/monthly install estimates and coarse geo to the anonymous
open beacon (schema v2): it now carries `first_this_week` /
`first_this_month` booleans computed locally from the install's own last
beacon date, still with no identifier. The Worker persists a country code
and first-level region name read from Cloudflare's edge geolocation
(never city, postal code, lat/long, ASN, or raw IP). `/v1/stats` gains
`weekly_active_installs` / `monthly_active_installs` (plus `_prev` and
`_all` variants) bound to exact ISO-week and calendar-month boundaries, and
`geo_week`, one ISO week of country/region breakdown counted per install
(not per beacon) with buckets under 3 installs folded into `"other"`. The
stats page's overview adds these counts and a "Where installs are" card.
Maintainers can now self-exclude via `"dev": true` in `telemetry.json`, in
addition to `CCC_TELEMETRY_DEV_MODE=1`.
- Optional generic hook for a private "brain" plugin: `ccc brain <subcmd>` passes through to a configured plugin executable, and an opted-in repo's spawned sessions get the plugin's session-start index text prepended to the prompt. No-op with zero subprocess cost when no plugin is configured (see `ccc_server/brain_hook.py`).
- Added Canvas annotations and separate-window navigation from the application rail.
- Pipeline Canvas phase 2: the component library grows from 5 archetypes to 33 data-driven components in five color-coded categories (sources, workers, gates, sinks, utilities) — searchable, keyboard-navigable, each with a real-fleet "Pattern:" anchor in the inspector. Seven templates with mini-graph previews (Payment watchdog, PR gauntlet, Self-healing ops, Research→Spec→Build added). Fun pass: magnetic port snapping with valid/invalid feedback, connect sparks, pipeline-complete shimmer + chip, breathing live nodes, coach marks, ghost-graph empty state. All still read-only.
- Pipeline Canvas: runtime source nodes — the real timers/crons that file tickets into queues now render as typed component instances (registry icon, color, Pattern, schedule, filing contract) with mint filing edges into their target queue. The list lives in a local untracked `canvas-sources.json` in the command-center state dir (mechanism ships, private queue names don't); entries pointing at nonexistent queues are skipped. Sources sit left of their queue and follow the 7-day activity filter of their target.
- Added `ccc brief <session>` (and `GET /api/memory/brief/<session>`): "where did this session leave off and how do I resume it?" for one session id, id-prefix, or recall-style query — title, repo/engine/dates, WatchTower ticket(s) + status, last asks, last reply, commits made (and whether they're on origin), files touched, artifacts written outside any repo, and the exact resume command. The usage-limit "continue in a new session" handoff prompt now points at `ccc brief <origin-sid>` first, ahead of tailing the raw transcript.
- Preview (Settings > Experimental > Claude re-authenticate): a **Re-authenticate** action on sessions and Fleet nodes that stopped with "Failed to authenticate" / "Not logged in". It runs `claude auth login` on that node (local or paired peer) in tmux, opens the sign-in page in your browser, takes the pasted code, verifies the login, and tells the stuck sessions to retry. See docs/claude-reauth.md.
- Claude Task-tool subagents now appear in the session list as nested children
of their parent session. The archive scan picks up
`<session>/subagents/agent-*.jsonl` transcripts alongside top-level JSONLs,
emits each as a row with `parent_session_id` set, and opens it through the
existing `<parent>:agent-<id>` composite id — so clicking a child plays back
its own transcript. Liveness comes from the transcript tail (tool_use in
flight = live), matching the family-tree lane, and subagent files are folded
into the corpus signature so new/changed/removed agents refresh through the
normal incremental path.
- Added a Codex PostCompact hook (parity with Claude Code's post-compact re-orientation block): after Codex compacts a session, it prints the claimed WatchTower ticket, the last few real asks, and a `ccc recall`/`ccc shipped` pointer. Wired into `~/.codex/hooks.json` automatically on dashboard start (needs a one-time trust approval in Codex).
- Show a yellow warning triangle beside Coding sessions in Cozy view when an unfinished live turn has no recorded transcript or tool progress for five minutes. The tooltip explains the quiet period; completed turns and sessions waiting for input are excluded.
- Added recently used engine, model, and effort quick picks to continuation launches.
- Added `ccc spawn --continue-from <sid|prefix>` and `ccc send <sid> --new-if-large-and-stale`:
resuming an old session reloads its whole transcript into context (a real
case re-loaded 430k tokens to do a few merges), so these spawn a fresh
session that continues from a short brief instead. `--continue-from`
resolves to the session's latest continuation successor, reuses its
cwd/engine/model/effort, and rebinds any children or WatchTower tickets
still reporting to the old chain onto the new session.
`--new-if-large-and-stale` sends normally unless the target is both large
(context tokens, `--large-threshold`/`$CCC_LARGE_CONTEXT_TOKENS`, default
150k) and stale (idle time, `--stale-seconds`/`$CCC_STALE_SECONDS`, default
1h — the prompt-cache TTL); `--dry-run` previews the decision either way.
Any message later addressed to an old session with a recorded continuation
now automatically forwards to its latest successor at delivery time (child
reports, WatchTower ticket notices, peer messages alike), following chains
and skipping sessions still actively working their own turn.
- Starting a New Session in a folder that does not exist now offers "Create folder & start", which creates it and launches the session there, instead of just failing. (CCC-1187)
- Multi-machine memory (S6): spawning a session on a paired peer now records the child as a global ref (`<node>:<sid>`) in the dispatching node's own session graph too, so `ccc brief`/family-tree lookups against the local parent find the cross-node child (previously only the peer's own side of the edge existed). `ccc brief` also reports a session's spawn `children` and tags any parent/latest/ancestor/child ref that names a peer node in a new `nodes` field.
- Added a "+ object" button to the Current sessions header: it creates an empty Flow object at the top of the by-objects Current sessions list (with inline rename) so sessions can be dragged straight into it.
- Nightly decision extraction now scans session transcripts incrementally (mtime, size gated, same pattern as the ship-graph sync) for explicit user rulings ("we decided...", approved options) and stores them in `decisions.sqlite` beside `ship_graph.sqlite`. Exposed via `list_decisions()` and `GET /api/memory/decisions/extracted` for a future decisions UI, plus a report-only `GET /api/memory/decisions/audit` that flags `MEMORY.md` entries a newer decision may have made stale (never edits memory files). Runs as a daemon thread the server starts; no new launchd job.
- **Decision Inbox triage**: open cards now split into "Needs your decision"
(external / WatchTower / board) on top and a collapsed "Monitoring" section
(governor / idle-session nudges) with a count badge; cards mentioning a
dollar amount get a red money pill. Moment-in-time governor and idle-session
cards auto-expire after a configurable TTL (`governor_card_ttl_s`, default
12h) instead of piling up forever, and a recurring producer's new firing
(source id ending in a date, e.g. the daily check-in) supersedes its previous
open card instead of stacking.
- Devin CLI sessions are now driven over `devin acp` — the same ACP transport Devin Desktop / Devin - Next use — instead of spawning a one-shot `devin --resume` process per message. Sends, steers (cancel + resend mid-turn), and `/compact` all go through the live connection, which attaches to any session in the shared session store (including `devin -p` and Desktop-created sessions) on first use. Authentication runs through the ACP `authenticate` handshake (`devin-browser`), and sessions locked by another ACP host (e.g. open in Devin Desktop) degrade cleanly to the existing durable queue.
- Restart session now works for Devin CLI sessions, unsticking a message parked behind a dead or zombie lock file without touching a session another client (Devin Desktop, a `devin` TUI, another CCC instance) still has open.
- Devin CLI conversation view now renders tool calls and results for `devincli-*` sessions (previously text-only), and on Fusion sessions each turn is tagged lead vs. sidekick — sidekick turns get an accent border + chip, the lead's `sidekick` handoffs render as tool rows, the `<lead_handoff>` brief collapses to a one-line card, and the sidekick's completion report lands as a "sidekick ▸ report" message. Long thinking blocks now clamp to a two-line teaser (click to expand), and fusion lanes use tighter spacing than prose turns.
- Devin sessions now get a Steer button on sent user messages (matching Codex): while a turn runs on the shared `devin acp` connection, clicking Steer on any of your messages cancels the turn and resends it — the same live-steer path queued messages already had.
- `ccc doctor` now reports memory-subsystem health: session index size, embeddings coverage, whether Ollama and its embedding model are reachable, embedding-model directory risk (unmounted share), ship-graph freshness, and decision-extraction last-run — so a silent semantic-search outage (e.g. an unmounted model directory) shows up instead of going unnoticed.
- Settings > Engines: Automatic CLI updates now has an on/off switch. Off stops the hourly update pass; Update now still works.
- Sessions from paired machines now appear in the conversation list under "Other machines", each with a machine chip (greyed when the peer is offline or stale). Click one to open that conversation embedded from the peer's own CCC, no new tab. A peer with no web address (or a Phone access PIN) shows why it can't be opened. `GET /api/sessions?federated=1` gains per-node `web_url` / `web_url_state` and a `peers_only` option.
- Added a sidebar "+ Ticket" button: file a ticket into any queue without opening it first. The Queue picker lists your three most-used queues first (recency-weighted), then the rest A-Z.
- Added Grok 4.7 as the default and top-listed model for the Grok engine (spawn defaults, model picker, orchestration executor/critic pools, Droid's Grok sub-model, and the OpenRouter BYOK catalog). Grok 4.6 and 4.5 remain selectable.
- Added Hermes agent `state.db` `messages_fts` as a search channel in `session_fts`, so Hermes conversations now surface in cross-provider search (`/api/search-history` and the Ask tab) alongside Claude Code, Codex, Kimi, Gemini and Cursor sessions.
- **Hermes systemd service units** (`systemd/ccc.service`, `systemd/ccc-worker.service`, and `systemd/install.sh`). Binds CCC persistently to port 8091 under `/etc/systemd/system/` following the `bym-dev.service` / `bym-digest-*` convention (`User=hermes`, memory limits, `KillMode=process`), documenting the port 8090 collision with the Hermes agent gateway and establishing durability for `bym-studio-digest`'s `DECISION_INBOX_URL`.
- Instinct daily brief: `python3 -m ccc_server.instinct brief` writes a local HTML page covering what changed (commits, with the Hunch "why"), what's stuck (sessions, blocked tickets, stalled queues, unpushed commits), and what to do next, plus dry-run ticket proposals. `scripts/instinct-schedule.sh --install` runs it every morning. See `docs/instinct.md`.
- History setup now offers, opt-in, to keep Claude Code conversations past its 30-day default (`cleanupPeriodDays` in `~/.claude/settings.json`) so older history stays searchable. It never lowers an existing value, writes atomically with a backup, and leaves a malformed settings file untouched. `GET /api/history/status` gains `transcript_retention_days`, and there is a new `POST /api/history/retention`.
- `ccc brief` now shows `parent`/`latest` for spawn, report-to, and continuation
chains; `ccc recall` and sidebar search collapse a continuation/spawn chain
into its newest member with a `(+N earlier)` marker; the PostCompact
re-orientation block now shows `Continued from: <origin session>` when a
session resumed from an earlier one.
- Activity log: each expanded event has a small copy button that copies its timestamp, category, verb and raw detail. The post-restart worker code check no longer shows up when the worker is current; when it is stale, it says so in plain words.
- Paired peers can now query a node's memory over federation (`memory_recall`, `memory_shipped`, `memory_brief`, `memory_file_history`), scoped to `memory:read` peers, capped to 30 rows / 256KB, and local-only (no transitive fan-out).
- Added `GET /api/memory/file-history` and `GET /api/memory/decisions`, plus `ccc history <path>` and `ccc decisions "<topic>"` CLI verbs, so an agent can ask "who touched this file and why" or "did we already decide this" without re-deriving history from scratch. The Ask tab now also pulls in `shipped`/`recall` context for "did we already ship X" questions.
- Added `GET /api/memory/recall` and `GET /api/memory/shipped`, plus `ccc recall "<query>"` and `ccc shipped "<topic>"` CLI verbs, exposing the existing cross-session ship-graph search to any agent or script instead of only an offline benchmark.
- New Session now compares model strengths, capabilities, context limits, and catalog prices before launch. Select models directly from the comparison and switch engines without losing the shared composer selection. Subscription billing and missing pricing are labeled explicitly.
- Add Claude Opus 5.5 to model pickers, orchestration, pricing, and supported engine catalogs.
- The "Original ask" panel and its in-conversation bubble now have a (+) button that opens the full ask in a large-font reading modal.
- **Phone access** (Settings > Experimental, then Settings > Phone access…): put CCC on your Tailscale tailnet with one button (`tailscale serve`, on a free HTTPS port, never touching serve entries you made), get a QR code and copy button for your phone, and run a Test that does a real round trip and names the exact failure. The new address is trusted immediately, no restart, and `network.json` origins now apply live too. An optional PIN gates requests from off this machine; loopback stays open. The Fleet page shows each paired node's phone URL and sets it up remotely. See `docs/phone-access.md`.
- Added the Pipeline Canvas (`/canvas.html`, rail: Canvas): an n8n-grade node graph over real WatchTower truth — every queue auto-placed with live health (drain state, claimable depth, workers, engine/model), convention edges (planner→executor with its filing label, sign-offs to the Decision Inbox gate), a design mode with a five-archetype component library, three pipeline templates with read-only materialization preview, minimap, undo/redo, and a persisted layout. Fully read-only: it never writes queue-config or touches wt.
- Claude Code sessions now get a short re-orientation block right after a `/compact` — the WatchTower ticket ref/title the session is working (if any), its last 3 real asks, and a reminder that `ccc recall` / `ccc shipped` exist. `hooks/post-compact.py` builds it from the transcript Claude Code already wrote (no subprocess, no LLM call), bounded to a head+tail read so it stays fast regardless of transcript size. Codex has no equivalent compaction hook event today — noted in `skills/memory-recall.md`.
- Pre-spawn "already shipped?" check: `/api/sessions/spawn` now runs a capped (1.5s), WARN-only lookup against git/ticket history and, at confidence ≥ 0.8, prepends a heads-up line to the spawned prompt and adds an `already_shipped` field to the response so the UI can surface it. Never delays or blocks the spawn. Disable with `CCC_DISABLE_SHIPPED_CHECK=1`.
- q2 Queues: new Duplicate button next to a queue's settings gear opens the settings dialog as a new queue pre-filled from that queue (name blank and required; the membership label is not copied, and auto-drain starts off). Also: a queue label of `*` makes a GitHub queue the repo's catch-all (owns every issue no other queue claims; one per repo, enforced on save).
- q2 Queues: queues backed by the GitHub `TODO` repo are now pinned to the top of the queue list, above a divider that separates them from every other queue.
- q2 Queues: GitHub-backed tickets now show the issue's GitHub labels — as read-only chips in the ticket details header and as chips on each ticket row, where they yield (and ellipsize) when the row is out of room. WatchTower-internal `watchtower:*` labels are filtered out.
- Queue settings (main manager and Q2) gain a "Revert to CCC default worker if current model is exhausted" toggle, wired to WatchTower's `fallback_to_default_worker` queue key — on retries a failed engine/model launch on the CCC default worker for that launch only; off parks the queue with a visible reason.
- Queue settings (Q2 dialog and the main-UI Queue manager): new "Queue label" field for GitHub queues — the label that marks an issue as belonging to the queue when 2+ queues share a repo (`wt config --queue-label`). Blank keeps the default `watchtower:<QUEUE>`; callers that don't send the field leave the saved label untouched.
- `ccc rebind-report-to NEW --from OLD` now also records a manual lineage forward (so OLD's tickets/queue subscriptions follow along, resolved via a new `GET /api/session/<sid>/forward-target`) and its summary reports open WatchTower tickets and queue subscriptions moved, not just report routes.
- Spawned sessions' `--report-to` return address can now be rebound mid-run: the child's footer addresses a route id that CCC resolves to the current dispatcher at delivery time. Rebind with `ccc rebind-report-to NEW --from OLD` (all children) or `--child CHILD`, or `POST /api/report-routes/rebind`; list routes with `GET /api/report-routes`. Children spawned before this keep reporting to their original session.
- Managed installs (the clone at `~/.ccc/claude-command-center`) now follow releases instead of `main`: launching, restarting and the "Update available" pill fast-forward to the newest `vX.Y.Z` tag, never downgrading or resetting. Dev clones and symlinked installs keep tracking `origin/main`; override with `CCC_UPDATE_CHANNEL=release|main`. Managed installs also auto-update hourly to a new release when CCC is idle (no running turns, queue items or WatchTower workers, no activity for 10 minutes), using the same session-safe handoff as Restart; opt out with `CCC_AUTO_UPDATE=0`; `/api/version/check` gains an `update_channel` field.
- CCC now harvests transcripts out of ephemeral WatchTower worker sandboxes (`/tmp/ccc-local-*`) before they're wiped, indexing them from `~/.claude/command-center/harvested/` so queue-worker sessions stay searchable.
- Added `ccc_server.session_fts` providing incremental session-level SQLite FTS5 search across Claude Code and Codex transcripts with BM25 ranking and query term sanitization.
- Session search now fuses in local Ollama embeddings (`nomic-embed-text`, RRF-fused with FTS5) when a local Ollama daemon is running with the model pulled; degrades silently to the existing FTS-only ranking otherwise. Embeddings are built incrementally by the same (mtime, size) cache as the FTS index.
- Added a Session Waste panel to the Throughput page: pick a session and press Analyze waste to see its score, what the money went to, and which fixes would have saved how much (uses the optional agent-throughput `throughput analyze`; shows the install command when it is missing).
- Added `ccc_server.ship_graph` providing a commit, ticket, and session graph that answers "did we ship X?" queries with high precision and augments session retrieval.
- `ccc shipped <topic>` now reports how fresh its knowledge of `origin/<default>` is (e.g. `origin/main fetched 3 min ago`). A background thread keeps each active repo's origin ref warm via `git ls-remote`/`git fetch` on its own schedule (every 15 min if it had commit activity in the last 30 days, else daily) — the `is_shipped` request path itself never spawns those subprocesses.
- `ccc shipped <topic>` now gives a richer verdict than SHIPPED/NOT SHIPPED: `PUSHED, NOT MERGED` (evidence commit is on a pushed branch but not the default branch), `COMMITTED ON <node>, NOT PUSHED` (exists only on this machine's disk), or `NOT FOUND on reachable nodes (<node>; ...)`. When the local clone's fetched view of `origin/<default>` is stale, the top candidate commit is verified with one quota-gated, cached `gh api .../compare/...` call instead of trusting a possibly-outdated local view.
- Added a button next to the pane pop-out button that moves the current conversation into a right-hand split pane and loads the next conversation from the sidebar into the main pane, for triaging sessions one by one without losing the previous one from view.
- Throughput CLI: `summary`, `runrate` and `breakeven` now show what you actually pay — REAL $/MTok (your plan fee ÷ tokens) and LIST:REAL (list-price cost ÷ fee) — with fees accruing daily from each plan's `--since`/`--until` dates. `summary` can slice by model with `--split-model` / `--model` (list price only; the fee is per engine).
- Throughput usage database: `scripts/throughput ingest` reads Claude Code, Codex and Kimi session stores (read-only) into a local SQLite DB with one row per session — fresh/cached/cache-write/output tokens, model, message counts, timestamps — plus per-call usage events, a versioned price table and cost views (`summary`, `runrate`, `breakeven`). Unknown prices stay unknown instead of counting as free. See `docs/usage-db.md`.
- Added a Run now action to open WatchTower ticket details, with queued-run cancellation.
- Ask (Mazkir) keeps one warm agent process between questions, so answers start in about 2 s instead of 5 s. Sources now show as session chips that are always visible, and Mazkir can propose starting a session, steering a session, or filing and commenting on a WatchTower ticket. Nothing runs until you click Confirm on the card. It can also read the Instinct daily brief and a repo's recorded Hunch decisions.
- Added `ccc where <session|query>` and a "Where?" button on any session row
with a brief: one cached, read-only headless Sonnet call summarizes a
session's whole lineage chain (plus any runbook it referenced) into a
plain-language status, a checklist of what a human still needs to do with
deep links, and a "Continue" button that spawns a session seeded with the
next step.
- The "Where are we?" button now also appears in the open session's header (next to the title), on hover for search-result rows (including sessions found only via history/semantic search), and in the session's overflow menu — not just in a live row's hover meta line.

### Changed
- ACP adapter: clamp client-supplied `new_session` cwd to `$HOME` by default (opt out with `CCC_ACP_ALLOW_OUTSIDE_HOME=1`). The path is resolved with `realpath` first, so a symlink inside `$HOME` pointing outside it can't slip past the check. The adapter's reported version now tracks `server.py` instead of a hardcoded string. The experimental ACP adapter spawns Claude with `--dangerously-skip-permissions` in client-supplied paths; see SECURITY.md for the risk surface.
- The conversation background color picker at the bottom of the status rail is now always visible instead of requiring Debug mode.
- `ccc recall` output is easier to scan: numbered results, short ids, bold titles, a dim repo/date line, one snippet per result fitted to the terminal width, and CCC's own "Heads-up: may already be shipped" preamble stripped.
- The new-session model comparison table is collapsed by default behind a one-line "Model: … · price" summary.
- "Continue in a new session" handoff prompts now point at `ccc recall` / `ccc shipped` instead of Total Recall, and warn against byte-cutting the transcript.
- **Decision Inbox**: governor finding kinds listed in the new
`governor_muted_sources` config key never file cards (the owner muted
`context_high` — "no action to take with a near-full context"); muted
findings are counted as `skipped_muted` in the run record. Cards now show
ticket-ref pills (BECKY-1371, SITE-VS-ZIPPER-8, …) extracted from title /
context / source id; refs whose WatchTower queue is GitHub-backed (per the
local watchtower queue config) link straight to the GitHub issue. The
"Dismiss" button is now "Close" and removes the card from the open list
immediately instead of leaving it grayed in place.
- Devin sessions now spawn through `devin acp` `session/new` — the same call Devin Desktop uses — so the `devincli-` id arrives in-band (no more pid-only placeholder cards), the session is attached for steer/compact from its first turn, and spawning no longer depends on `devin -p`'s interactive-login gate. The one-shot CLI spawn remains as fallback, with a longer early-failure window so `Not logged in` / `Unknown model` deaths surface as errors instead of dead sessions. The Devin model catalog now persists to disk so the picker survives a lapsed CLI login.
- Devin queued sends now drain over the shared `devin acp` conn — previously a session attached via ACP looked like a "foreign owner" to the durable-queue pump (its own conn holds the session lock), so queued messages never landed. Session status pills now report `Devin ACP` / `Devin ACP · working` instead of the misleading `headless` label when the ACP transport is the delivery path.
- Sends to a devincli session that is open in another Devin client (Devin Desktop / Next, a `devin` TUI, or a sibling CCC) now explain the hold instead of showing a generic "Queued" — the session lock is single-writer by protocol, and the queue drains automatically when the other client releases it.
- Settings > Engines is now a status hub: every engine shows whether it is installed, signed in and how much usage is left, with a switch that hides an engine from every engine picker. Each ready engine has one-click Sessions and Workers default buttons on its row. Open a row for the next setup step (install or sign in through a terminal, copyable commands, Verify setup). The new-session and worker defaults moved here from Sessions & Spawning, which is now called Subscription data, and Engines sits right after Layout & View. Status refreshes on its own.
- An embedded conversation from another machine now uses the same background color as its sidebar row.
- Switching between conversations from **Other machines** is faster: each machine's embedded view stays loaded and switches conversations in place instead of reloading the whole app. It accepts that request only from trusted CCC dashboards (loopback, tailnet addresses, or its own tailnet).
- Sessions from other machines now have their own background color, pickable from a swatch in the "Other machines" header, and the section can be collapsed.
- Activity log inject rows now lead with the message text (`→ "…"`) and say who sent it and to which session (`From Dashboard composer → to 1a2b3c4d`), instead of a generic "Message injection requested". (CCC-1189)
- Kimi: the `kimi-code/kimi-for-coding` picker entry is now labeled "K2.8 Preview" — Moonshot upgraded the alias in place on 2026-09-11 (same model ID, effort ladder low/high/max read from Kimi's config.toml as before). Highspeed remains K2.7 Code HighSpeed.
- Activity log: Codex app-server timeouts, held messages and session recoveries now say what happened in plain words (for example "Codex app-server did not start within 10s" and "Message waiting: session is from before the last CCC restart") instead of raw log codes.
- Activity log: rows that mention a session now show its name (the sidebar title, shortened) instead of a bare id, and model-switch restart requests read in plain words ("CCC asked to restart a session to apply a model switch", "Restart request dismissed; …").
- Mazkir answers now lead with bold topic labels and use small, muted inline session chips; sessions cited inline are no longer repeated at the bottom (the other candidates sit behind a collapsed "N other candidates" line). A short trace above each answer lists the searches and tools Mazkir used. Source labels drop CCC's injected "Heads-up: this may already be shipped" preamble and prefer CCC's session titles, evaluation runs are hidden unless you ask about evals, repeated runs of one worker loop are merged, and the pinned quick-prompt strip no longer overlaps the answer when scrolled.
- In a very narrow conversation list (sidebar under 400px), rows drop the context-% badge and the last-activity time so titles get the room.
- Split view: the per-pane annotate icon now shows in each pane header (was debug-only) and annotations anchor to the clicked pane's session id. Hidden in single-pane mode.
- Peer reports from child sessions (STATUS/SUMMARY/FILES) now render with section breaks, one paragraph per numbered item or "Needs ...:" callout, and one file per line.
- Queue panel and board: switching queues paints instantly from the list already in memory, and the polled ticket list is about half the size (`/api/queue/list?slim=1` trims closed-ticket prose; full text loads when a ticket is opened).
- Sidebar rows stay quiet on hover until selected: no session-id/lineage overlay, trash, menu, rename pencil, or drag grip on unselected rows, so the whole row is a clean click target.
- Restart now picks up new code: the Restart and Restart all buttons fast-forward CCC to the latest `main` before restarting (skipped when offline, off `main`, or when local work is in the way; opt out with `CCC_RESTART_PULL=0`). The in-app update now only fast-forwards instead of hard-resetting, so it can no longer drop local commits.
- The public website now records cookieless pageviews and download-button clicks (PostHog, Do Not Track honored, no replay or autocapture) so we can see which links bring visitors; documented in `docs/telemetry.md` under "Website analytics". The installed app is unaffected.
- A worker running older code is now restarted only when it is idle. If it has active, queued or uncertain work, the restart is deferred and retried on the hourly maintenance tick, so an unrelated source edit no longer cuts off a running turn.
- Stats page: the daily-users headline now leads with the anonymous daily beacon count as the best estimate (opt-in shown as a floor), and every chart shows the exact per-day number on hover or tap.
- Extend quiet unfinished-turn warning triangles to Cozy and Detailed in Coding and Workers, and to Active when Wrap or Details is enabled.
- "Attach as sub-session" is now drag-and-drop: drag a session row onto another session row to nest it (whole-row highlight, backlog/issue cards rejected, circular links refused). The link-icon button and its picker are gone; the "Detach from parent session" button is unchanged.
- Settings > Experimental now names the status-bar pill's flag "token-sitter toggle" (was "Auto handover toggle"), so the hidden token-sitter pill can be found by name.
- The sidebar "Search…" box now runs on the same index as `ccc recall` (BM25 + local-Ollama semantic fusion, 45-day window) instead of merging three separate search stacks: `/api/search-history` and `/api/search-recall-sessions` are both served straight from `session_fts`, and its ingestion now covers Kimi Code, Gemini CLI, and Cursor sessions in addition to Claude Code and Codex. URLs and response shapes are unchanged. Paraphrased queries (e.g. "why was the app so slow after rebooting") now surface relevant sessions across all five harnesses; keystrokes stay O(1) against the corpus (no reparse, no subprocess spawn), verified against the real ~2.8k-session corpus and covered by new call-count regression tests.

### Removed
- Instinct brief and the Mazkir agent no longer read Hunch decision graphs (Hunch support removed).
- Removed the opt-in daily telemetry ping and its consent banner: the
dashboard no longer shows an "enable telemetry" bar or onboarding
checkbox, `POST /v1/ping` is no longer sent by this build, and no new
`install_id` is ever generated. The active-seconds accounting behind the
old heartbeat is gone. `/api/telemetry/opt-in` and
`/api/telemetry/heartbeat` stay as inert no-op stubs (they're public API,
and a dashboard tab left open from before the upgrade keeps calling the
heartbeat every 30s until it reloads) instead of 404ing.
`/api/telemetry/status` stays as public API and now reports
`retired: true`. Existing `install-id` / `telemetry.json` files on disk
are left untouched, never deleted. The stats page keeps a legacy "Opt-in
pings" tab showing data from before the retirement.
- Removed the Total Recall and Token Optimizer integrations: sidebar session
search no longer shells out to a third-party CLI (it already had its own
in-process scanner in `ccc_server/recent_search.py`, now the only path), the
"TR" history badge and Token Optimizer quality-score badges/pills are gone,
the Kimi-to-Total-Recall bridge script and module are removed, and the
Total Recall / Token Optimizer dashboard launchers are gone from Settings.
`/api/session/<sid>/token-sitter-checkpoint` keeps working but now always
reports no checkpoint instead of reading that tool's files. Use `ccc recall`
for cross-session search instead.

### Fixed
- Fixed Devin (and any ACP agent sending a whole command line) running shell commands without a shell: `terminal/create` shlex-split `wt ls | jq` or `a && b > f` into argv, so `|`, `&&` and `>` reached the first program as literal arguments. Command lines that are not already a `bash -lc …` invocation now run under `/bin/bash -lc`.
- The sidebar's ⋮ view-options menu now fits inside the sidebar and opens upward near the bottom of the list, so every grouping and density option is reachable.
- Sidebar session toolbar no longer wraps into 4 rows on narrow sidebars — grouping and density controls fold into a ⋮ overflow menu below a 600px sidebar-width breakpoint, keeping the toolbar to one row.
- Ask no longer ships maintainer-specific defaults: claude-index is found via `CLAUDE_INDEX_BIN` or `PATH` (without it, Ask searches with CCC's built-in session search), and the daily check-in tool only appears when `CCC_DAILY_CHECKIN_FILE` is set or `~/.claude/command-center/daily-checkin.md` exists. The spawn-ledger default moved to `~/.claude/command-center/spawn-ledger.jsonl` (override with `SPAWN_LEDGER_PATH`).
- Ask now says plainly when Claude Code is installed but not signed in, instead of showing the CLI's raw "Not logged in" line as an answer. The Daily check-in prompt chip only appears where a check-in agenda is configured.
- The Spawn Ledger rail app only appears when a spawn ledger file exists.
- Fixed `ccc brief` showing `ticket: XYZ-1 [?]` for refs that were never a real WatchTower ticket -- a bare regex scan of transcript text picked up a doc's own internal numbering (e.g. an "ADS-1, ADS-2, ..." backlog) as if it were a ticket ref. Refs whose project prefix doesn't match any project WatchTower has synced are now dropped instead of shown with an unresolved status.
- `run.sh` now links the `ccc` CLI onto `PATH` (`~/.local/bin/ccc`) itself, shared with `scripts/install.sh` via `scripts/link-ccc-cli.sh`. Previously only the curl installer did this, so a plain `git clone` + `./run.sh` never got the `ccc` command.
- Fixed `ccc shipped` returning a flat NOT SHIPPED when the local clone it searched is behind its remote: it now fetches (short timeout, cached) and notes "local clone N commits behind origin; result may be stale" instead.
- The activity log now reports a Codex app-server that crashes at startup as a crash, with its stderr, instead of waiting 10s and reporting a timeout.
- Fix duplicate Codex replies and action rows during live-to-saved handoff, discard delayed updates after switching sessions, and clear obsolete live content. Improve conversation spacing, attachment chips, readable metadata, and keyboard access to tool details.
- Fixed ghost duplicate turns with a bare "Lundefined" meta row appearing under Codex conversations for sessions parked on a token/subscription limit: the live overlay can keep serving an already-finished turn's items after the transcript rendered, and each poll pass re-inserted them. The renderer now drops overlay items for a turn the rollout has already recorded a result for (and sweeps copies a previous pass inserted), an empty overlay snapshot clears stranded provisional rows, and provisional meta rows no longer render a literal "Lundefined" line tag.
- Prevented active Codex conversation refreshes from accumulating empty action rows, hiding injected or queued messages, or flickering the live Thinking status.
- Sidebar: Codex auto-review sessions nest as slim child rows under the session they review instead of showing as bold top-level rows, and collapsing a project also hides its grouped repeat rows.
- Fixed the composer speaker button in split view reading pane 1's last message even when pane 2 was focused; it now reads the active pane (same behavior as the other TTS controls).
- **Continue-in-new-session launch picker** now respects the Setup > Engines
on/off switches: engines switched off no longer appear in the "Launches on"
dropdown, in the quick-pick history chips, or as the default engine for the
route. An engine the picker is already showing stays listed until changed.
- Let failed continuation spawns recover by entering an explicit repository path before retrying.
- Cost details in the status rail now open only with an explicit toggle, rather than on hover.
- Restarting only the dashboard now also refreshes a stale worker and waits for it before the dashboard starts, so "restart the worker first" is no longer required. The in-app update path also detects worker code drift by content hash, not just version.
- The WATCHTOWER ERRORS strip now surfaces dead notify messages: when a needs-input or status notice can never reach the session that filed it (dead outbox message), the strip shows "Needs your input: <REF> — the session that filed it is gone" until acknowledged, instead of the notice dying silently as a DEADMSG line in activity.log.
- Fixed Devin sessions silently failing to attach when CCC was launched from a Devin Desktop terminal: `devin acp` children inherited a stale `WINDSURF_EXT_HOST_PID` and self-terminated seconds into sign-in, so sends queued forever and every retry popped another browser auth tab. The env marker is now scrubbed, concurrent sign-ins share one browser flow, and queued sends explain "sign-in in progress" instead of looking stuck.
- Fixed Devin sessions parking forever on tool permission prompts after a `devin acp` restart: pending `session/request_permission` requests now surface in the open pane's Needs-approval strip (with the option buttons) and on kanban rows, and CCC re-asserts the session's configured mode after `session/load` instead of silently dropping back to accept-edits.
- Fixed the missing Steer button on Devin CLI sessions: `devin_acp_ready` now reports whether the experimental `devin acp` steer path is attemptable (opt-in on, `devin` binary resolvable) instead of whether a connection is already attached — the old check could never turn true, so Steer never appeared. The first steer attaches the ACP connection lazily and still falls back to the durable queue if the attach fails.
- Devin `/compact` card no longer spins "Compacting context" forever: it lands on "done" when a new Devin context summary appears, or on "Compaction not confirmed" once the ACP turn goes idle without one. A `/compact` sent while Devin is busy now queues instead of erroring. (CCC-1188)
- Orchestration map no longer shows a finished Devin lane as "working": a Devin session stays live while CCC's shared ACP connection can steer it, so the map now reads its ACP turn state (new `acp_status` field on `/api/sessions/live-activity`).
- Devin sessions no longer get stuck with messages parked as "external owner" after CCC's own `devin acp` child exits; the dead (zombie) process is now reaped instead of counted as a live owner.
- Fixed empty-object detection in the Current sessions by-objects view: an object that owns only repos or legacy-keyed sessions is no longer labeled "Empty - drag sessions here."
- Fixed the multi-node session list (`/api/sessions?federated=1`) returning an empty reply when session timestamps mixed epoch and ISO formats.
- Fixed the Other machines section flickering and closing its color picker every time the session list refreshed; the picker now offers the conversation-background palette.
- Fixed clicking a local session after viewing another machine's conversation starting a rename instead of opening it.
- A fresh install's New Session composer now suggests the git repos in your home folder and conventional workspace folders (~/Apps, ~/projects, ~/code, ~/src, ~/dev, ~/Developer, ...), most recently active first, instead of only the server's launch folder. Set CCC_WORKSPACE_ROOTS to point it elsewhere. First-run model chips fit one row, a blank model reads "Claude default" rather than "Default", and a blank Claude default no longer silently selects the priciest model in the composer.
- Force-restart and stuck-input auto-recovery now find Claude sessions the worker spawned after the dashboard booted, instead of reporting "no live CCC-owned Claude process" and parking messages forever.
- `ccc recall` now searches the whole of long sessions, not just their first and last ~30k characters: long transcripts are indexed in sections (about 50 turns each, split at compactions), task and plan text (TaskCreate, TodoWrite, Codex plans) is searchable, and each hit shows the best-matching turn and snippet. The index rebuilds once in the background after upgrading.
- `ccc history <path>` works for any absolute path, including files outside a repo (e.g. `~/dev/scratch/...`), and lists sessions that read the file as well as those that wrote it.
- **Grok sessions render as real conversations.** `updates.jsonl` is now
replayed the way Grok Build's own TUI does: tool calls merge with their
updates into one row (with command/file detail, status, and decoded
output — no more raw byte arrays or JSON envelopes), hook executions only
surface failures, plans collapse into cards, and retries / turn ends /
image drops become compact system rows instead of protocol noise. The
session list shows real titles, model, branch, and edit/commit signals,
and the usage panel reads `usage.json` (tokens, context window, cost).
- Opening a Hermes conversation no longer scans every session row in the
  profile's database just to resolve its parent/child lineage — it now
  walks the chain with one targeted lookup per hop, so open time stops
  growing with total Hermes session count.
- Keep open Hermes conversations updating by reading Hermes' active-session ownership ledger and polling its DB/WAL freshness instead of forcing every Hermes session into historical state.
- Conversation history search now sanitizes free-text natural language queries before executing SQLite FTS5 MATCH, stripping punctuation, quotes, hyphens, and stopwords to prevent FTS5 syntax errors, and automatically falls back to BM25-ranked OR retrieval when AND results are sparse.
- Sessions spawned by a dashboard that was started from inside a Claude session no longer inherit that session's id and messaging socket.
- Fixed a silent failure mode where a composer message accepted into the
  terminal queue could be retried or dropped forever with zero log output —
  the retry loop now logs a throttled hold line on every outcome, matching
  every other queue-hold reason.
- Added a durable per-session inject delivery receipt, exposed via
  `GET /api/session/<sid>/inject-receipt`, so it's possible to prove whether
  a queued message ever reached a session instead of inferring it from
  interaction timestamps.
- Fixed session names being briefly reset while an inline rename was saving.
- Sending to a session whose folder can't be used (for example a scheduled run started at the filesystem root) now fails with a clear "Session cwd is gone" error instead of showing "Queued" and silently dropping the message a few seconds later.
- is_shipped no longer answers "shipped" for a question whose most distinctive word appears nowhere in the corpus, or when a linked ticket merely shares a phrase with a lookalike commit (false "already shipped" warnings at spawn time).
- Fixed `is_shipped` false positives on four question shapes: answers now require
the question's rarest distinctive terms to appear in the evidence commit, each
clause of multi-part questions ("X that also does Y") must be covered, "X
instead of Y" no longer matches commits that shipped "Y instead of X", and a
question naming a repo falls back to grepping that repo's pre-window git
history (cached) when the index has no qualifying commit.
- Improved is_shipped evidence precision with repo-named preference, multi-term matching requirements, core noun phrase coverage, product word lookalike trap penalization, and calibrated confidence scoring.
- Fixed kap-routed Kimi sessions showing a bare "Working…" forever: the live-status KAP branch now stamps the wire-tail contract the ACP branch already had — the dangling tool name (so the indicator reads e.g. "▶ Agent") and the stale-mid-turn fields, so a session whose wire goes silent past the stale threshold flips from "Working…" to the stuck card with a Wake-up action instead of spinning indefinitely.
- `./run.sh --install-service` on Linux now stops the existing systemd units before checking the port, matching the macOS launchd path. Previously, re-running it (e.g. to repair a missing worker unit) always failed with "port already in use" once the service was installed once.
- Mazkir source chips now show the same session names as the sidebar (your rename, the session's custom or AI title, then CCC's auto-title) instead of the raw first prompt, and the "other candidates" caret turns when expanded.
- Annotate is now an item in the phone actions menu (⋮), and the annotation overlay no longer lets touch drags scroll the page.
- The model name in the composer status strip is visible again on phones and narrow panes; lower-priority pills (token totals, cost, context) drop out first as intended.
- Mobile conversation-list swipes now visibly confirm the lifecycle action and cannot open the swiped conversation.
- New-session suggestions now survive an immediate first click, offer installed engines’ configured defaults before model history exists, refresh cached picks when reopened, prefer recent/ranked folders, and label unranked folders neutrally.
- Fixed the dashboard failing to load after the Claude Opus 5.5 model entries landed in the wrong lists (a JavaScript syntax error in `static/app.js`).
- Fixed a stale, non-launchd-managed worker process holding `worker.sock` and surviving a restart request, which left launchd's freshly kicked worker crash-looping "already running" — restart now verifies the known stale worker actually exited before trusting it, and kills and respawns it directly otherwise.
- The "This session stopped before finishing" banner no longer flickers every few seconds while the conversation is open.
- **Conversation pane header asks readable in full.** The session title
(original ask) and latest-user-message spans in the pane header ellipsize
when long; hovering now shows the complete text in a tooltip, and clicking
either span (or pressing Enter/Space when focused) toggles it expanded so
the whole string wraps inline. The topbar breadcrumb title also gets the
hover tooltip.
- Perf-ticket filer no longer files a per-kind slow-open ticket for a lone 3x-threshold sample recorded under gross machine saturation (load1 >= 8 per core); it rolls into the machine-saturated alert instead.
- Perf telemetry: `archive_load`/`conv_open` samples recorded in the first 5
minutes after a server restart are now flagged `warmup` and excluded from
breach-pattern ticket filing — post-boot first paints ride startup
contention and were self-filing spurious "[perf] slow archive load" tickets.
Also, a transiently broken `watchtower` checkout (e.g. mid-merge conflict
markers raising SyntaxError) no longer kills the `--archive-refresh-worker`
subprocess at import; the optional `watchtower.workers`/`watchtower.config`
imports degrade instead.
- Perf telemetry: `archive_load`/`conv_open` no longer count time the page was
suspended without a lifecycle event — an occluded window (another Space),
a frozen renderer, or system sleep can stop all JS for minutes while
`document.hidden` stays false and no `visibilitychange`/`freeze` fires
(the 143s "cold" archive_load that refiled a "[perf] slow archive load"
ticket after CCC-1169). A 2s heartbeat now flags any beat-to-beat gap over
15s as an inactive segment, and `_perfActiveElapsed` merges overlapping
segments so a heartbeat gap + hidden span recorded at the same wake can't
double-count.
- Keep queue settings connected to WatchTower's persistent data directory after removing and reinstalling CCC or WatchTower, including automatic migration from older installations.
- Conversation popout windows no longer report false slow "archive load" perf samples; the popout has no visible sidebar, so its archive clock no longer runs.
- Pop-out conversation windows show the model name and workspace row right away instead of after about 20 seconds or a first click.
- The post-compaction re-orientation block no longer lists queue notifications or peer-session messages as "last asks".
- q2 Queues: a GitHub queue with a custom `queue_label` (`wt config --queue-label`) no longer shows that membership label as a chip; the ticket's effective `watchtower_label` is treated as queue plumbing like `watchtower:*`.
- q2 Queues: the reconciler activity log now fills the tickets column all the way to its bottom edge instead of floating at a fixed 28% (which left dead space below it, or clipped it when the sections above grew). Dragging the resize handle still pins an exact pixel height, and double-click/Home resets back to fill.
- Queue settings: saving from the q2 dialog no longer resets a queue's desired workers to 1 (the dialog posted `desired_workers`, the server read only `workers`; 0 = parked is preserved), turns its product gate off, or drops its grace period. The dialog now carries product gate and grace through, and the server applies grace only when sent.
- Readable text in the queue worker-config alert banner (dim muted text was near-invisible on dark themes).
- Queue tab: the WatchTower errors strip and the queue-health list now have default height caps (they scroll), so the ticket list keeps most of the pane.
- A rejected Steer on a queued Codex/ACP message now leaves the reason on the card ("Not delivered: …") until the next attempt, instead of only a brief toast.
- Read-aloud from a message's speaker button or the Done footer highlights the spoken word again.
- Fixed `ccc recall` / `/api/memory/recall` blocking for up to a minute on a cold index (full transcript corpus re-parsed inline on the request thread); a cold or large catch-up now warms in a background thread and the call returns immediately with an `indexing: true` flag instead.
- Fixed `/api/memory/recall` blocking up to ~10-20s after a restart while Ollama loaded the local embeddings model into memory — document embedding triggered by sync now runs on a background thread instead of the request thread, and the per-query embed used for ranking is capped to a short timeout so a cold model degrades that one call to FTS-only instead of blocking.
- Search and `ccc recall` no longer hide a session behind a newer child it spawned: related sessions now collapse under the parent session (its latest continuation), not whichever child is newest.
- Image and PDF path links in a conversation now open in your browser (streamed from the CCC server) instead of trying to open them on the host, so they work when CCC runs on a remote VM.
- Messages to a live session no longer sit on "sending..." for minutes after a dashboard or worker restart, and the healthy session is no longer killed and resumed to deliver them. A dashboard started from inside a CCC-spawned session inherited the worker's marker variable, ran engines itself, and lost its children on the next restart; the dashboard now clears that marker, spawned sessions no longer inherit it, and a lost child is re-adopted through its existing input channel before recovery is considered.
- The dashboard no longer shuts itself down during an in-place restart (Settings restart or in-app update) when run from the Mac app.
- Fix sessions indexed while the local Ollama daemon was down (eg. its model
  cache living on an external drive) never getting semantic embeddings: those
  jobs are now queued and a background backfill catches up any session
  missing one.
- `is_shipped()` evidence precision: keyword lookalikes from unrelated features no longer win top-1 (a question that names a place like "X in Flow" now requires the commit to mention that place; short questions require every distinguishing term). Hidden-directory mirror clones are no longer indexed as repos and stale repos are pruned, so evidence reports the canonical repo; among identical-subject rebased duplicates the commit on main wins. Confidence is capped at 0.85 when distinguishing-term coverage or the named place is weak.
- Fixed ship graph topic stemming and evidence matching with Porter stemmer, irregular verb handling, and open ticket override logic.
- `ccc shipped` now finds commits that are on GitHub but not yet pulled into your local clone; a clone that was behind used to report them as NOT FOUND.
- Sidebar: "by project", expand/collapse-all and dragging a session onto another project or object now repaint right away. Before, the choice was saved but the list didn't change while the New Session pane was open or the pointer was over a row.
- Split view: opening New Session in the right pane now shows its folder picker, recent-folder chips and model strip in that pane, instead of splitting them across both panes. (CCC-1189)
- In split view the right pane now shows its session's repo path and branch above the input, like the left pane.
- Submit+ (phone mode) and Send-queue buttons now work in the second pane of split view.
- New Session no longer fails with "Spawn failed: invalid cwd: path does not exist" after a reinstall or a deleted repo. The folder picker used to restore the last folder from browser storage without checking it; it now drops a folder that no longer exists and falls back to one that does, and a spawn that fails for that reason clears it so the retry works.
- Fixed queue ticket-detail dialogs crashing when determining whether to show Run now.
- Dashboard no longer hangs on "Loading conversations..." after the + Ticket queue picker landed: its code had been spliced into the wrong functions, threw on page load, and never showed the Queue select.
- Ticket detail's Session link now resolves even after the claiming worker has exited: the server keeps a durable worker_id→session map (`~/.claude/command-center/wt-worker-session-map.json`, recorded while each worker is live) and the detail view falls back to it plus the 24h past-worker scan — covering devin workers whose session id never reaches `claimed_session_id` or `workers.json`.
- Auto-clear stale WatchTower activity errors and combine identical current failures across queues.
- Made WatchTower ticket references in inline Codex responses clickable.
- **Windows 11 compatibility fixes**. Added `fcntl.py` cross-platform compatibility shim so modules importing `fcntl` load cleanly on Windows; guarded `socket.AF_UNIX` checks in `ccc_server/watchtower_msg.py` and `ccc_peer_uds.py`; configured `PYTHONUTF8=1` and `PYTHONIOENCODING=utf-8` in `run.ps1`; and detached Codex `app-server` via `DETACHED_PROCESS` on Windows to prevent console-control broadcast SIGINT from terminating the CCC server.
- Prevent duplicate activity-log rows for worker-owned Claude FIFO injections.
- Fixed Workers lane rows stuck on "starting…" forever: a WatchTower worker's pending row now also matches its session via the durable worker→session map and devin's canonical devincli-<slug> conversation id, so it retires the moment the session lands (CCC-1180).
- Workers lane: working-now rows now carry a hover-revealed "open in CCC" button that jumps straight to the session a worker is running in, even when the ticket's `claimed_session_id` hasn't been backfilled yet — the ticket detail's Session link falls back to the live worker roster too. Workers with no CCC session (e.g. bare `kimi -p` runs) correctly show no button.
- The Workers lane's WORKING NOW strip no longer lists the same worker twice when the registry holds two records for one worker id.
- Removed the redundant shared-clone chip from ordinary repository workspace context.
- Watchtower activity log (main panel and q2 log bar): reconciler bursts now render as one summary line — an idle evaluation's IDLE_CANDIDATE + IDLE_SIGNAL×N + IDLE_DECISION collapses to "worker idle <age> ≥ floor <f> → DECISION · reasons", and a GC sweep's GC_RELEASED lines merge similarly. Raw lines stay reachable behind a per-burst "N lines" toggle.
- Watchtower activity log (main panel and q2 log bar): periodic refreshes no longer wipe an in-progress text selection. Rows are patched in place via append-aware DOM diffing (WtLogBursts.patchList) instead of rebuilding innerHTML, so unchanged rows keep their nodes — and selections inside them — across refresh cycles.

### Security
- CCC now asks before writing into your agent config. Its Claude Code hooks (`~/.claude/settings.json`), Codex hook (`~/.codex/hooks.json`), bundled skills (`~/.claude/skills`, `~/.codex/skills`) and WatchTower's skill sync used to be installed silently on every start; now the dashboard shows each change with its exact diff (Approve / Skip), `ccc consent` does the same headless, and **Settings > Maintenance > Agent config access** removes everything CCC installed. Your formatting and other entries are kept, symlinks are followed, and each file is backed up first. Existing installs keep working and are listed once with Keep / Remove. `CCC_SKIP_SKILL_INSTALL=1` still turns skill installs off.
- A spawn that opts a deny-listed model in with `confirm_blocked_model` (e.g. `ccc spawn --model gpt-6-astra --confirm-blocked-model`) now has the `astra-guardrail` skill's full text prepended to its prompt automatically, instead of depending on the model choosing to load the skill on its own. Also adds `scripts/astra-check <session-id>`, a one-line cost/behavior check (live or finished session) for any Codex session.
- A peer paired with the least-privilege `memory:read` scope (multi-machine memory federation) could previously still reach every other peer-facing endpoint — session/repo/fleet inventory, handoff prepare/import, group-chat import — because scope was enforced only inside `/v1/route`'s own dispatcher, not on those endpoints directly. Scope is now checked on every peer-facing endpoint. An explicit but empty `scopes: []` on a peer entry now means zero capabilities, not unrestricted access (only an absent `scopes` key still means unrestricted, for back-compat). `memory_brief`'s response cap now bounds every list field it returns (files touched, commits, tickets, ...), not just the three field names the cap originally hardcoded, and a session with an unusually large commit list can no longer trigger an unbounded number of `git branch --contains` subprocess calls per request. Session-id prefix lookups (`ccc brief`) now require at least 8 characters and escape SQL `LIKE` wildcards.
- `ccc doctor` and the dashboard's setup-banner healthcheck now flag model-policy deny-list drift: a missing or unparseable `model-policy.json`, or any engine's ambient default model (Codex's `~/.codex/config.toml`, CCC's `spawn-defaults.json`) sitting on the deny-list — neither of which the runtime spawn gate can see on its own. The server also logs loudly when the policy file goes missing instead of silently treating it as "nothing blocked".
- Server and worker now set umask 077 at startup so state files, logs and transcript backups are created owner-only.

## [5.33.0] - 2026-09-13

### Added
- The archive loading state now shows a live transcript count ("Parsing 5000 of 10317…") during cold scans, polled every 50 files. The existing progress_step plumbing flows through to the archive loading-status UI; only the emit cadence was missing. A server log line also prints the total at the start of a cold scan for headless visibility.
- Added Captain, WatchTower, and agent-receipt guides with a deterministic walkthrough of one goal becoming durable, verified work.
- Sessions started outside the dashboard (`ccc spawn`, an agent, a queue lane) now appear in the conversation list the moment they start, with the same "spawning…" placeholder a session started from the UI gets — and without stealing the pane you are working in.
- Add a Codex workspace with readable conversations, collapsed tool details, diffs, approvals, schema-driven workspace/settings actions, terminal streaming, and gated realtime media. Discover capabilities from the installed app-server version and keep native and CCC message queues under explicit ownership. Live actions require an available app-server bridge; see the Codex workspace guide for compatibility and connection limits.
- Add Devin's free SWE-2 model family to the curated model picker.
- Automatically discover parent relationships for externally launched headless Claude sessions using live process ancestry and Codex task identity, without hooks or launcher changes. Confirmed relationships appear in the session hierarchy and Activity Log and survive restarts; ambiguous or missed short-lived launches remain unlinked.
- **CCC introduction video** at `docs/intro-video/out/ccc-introduction.mp4`: a 6.5-minute narrated walkthrough of the public feature set, bound transcript, and local player.
- `--install-service` now also installs `kimi web` as a supervised launchd/systemd agent when a `kimi` CLI is found on PATH, so Kimi's kap connector (`ccc_server/kap.py`) has a daemon to route through instead of silently staying on the ACP fallback.
- Added a machine-wide model policy deny-list: `~/.claude/command-center/model-policy.json` (`{"blocked_models": ["gpt-6-astra"]}`, unioned with `CCC_BLOCKED_MODELS`). Blocked models disappear from every picker, explicit spawn/resume/model-switch requests are rejected with a clear policy error, and inherited defaults (spawn defaults, `CCC_CODEX_MODEL`, a queue wake's recorded model) fall back to the first allowed curated model instead of failing. The queue editor refuses to pin a blocked model before writing anything. WatchTower reads the same file so queue workers honor it too.
- Added bulk risk-band selection and confirmed kill actions to the System status process audit.
- Added an expand/collapse-all control to the status rail activity log.
- Show a compact resolution time on recently worked closed tickets in the Workers lane.
- Estimate each Claude and Codex session's weekly quota contribution from historical API-cost-to-quota observations, and show its allocated subscription cost using configurable monthly plan prices. Keep full-session scope across weekly resets and distinguish estimates from actual billing.
- Added a Cancel control to in-progress Thinking cards so an active turn can be interrupted directly from its status row.
- Make conversation time-window toggles (Now, 1d, 7d, All) respond immediately (<1ms) via in-memory filtering and immediate tab feedback, and surface the quick trash button alongside the 2-dot kebab menu and session UUID on row hover.
- **Dense mode on the Workers tab.** The Workers list repeated itself more than any other lane: a wrapped two-line title per session, a prose "4 recorded tickets" label sitting next to the chips that already said it, and a card border around each row — ten workers filled a whole pane. Dense (Workers-only toggle, on by default) forces single-line titles over the global Wrap preference, replaces the prose count with the ticket chips plus a new `+N` overflow chip, and tightens row padding. It is display only: no row is filtered, and turning Dense off restores the card list exactly.

### Changed
- Brighten Ask with a sky-blue and mint background.
- Let native Codex final answers use the full conversation width, with a subtle divider instead of a padded card.
- Codex conversations now render through the same shared transcript view as every other engine (Claude Code, Kimi, Grok, Devin), with an always-on live overlay merging in-progress turns, tool calls, diffs, images, and approval requests as they happen. The separate native inline view and its Files & terminal / Settings / Tools tabs are gone — there is no drawer to open, nothing to switch on, and no opt-out flag.
- `/compact` now runs as one explainable, self-narrating card instead of a generic "Thinking" pill and a scatter of out-of-order rows. Typing `/compact` mounts the card immediately (sub-second, before any engine round trip), names the three stages as they pass — handing the transcript over → writing the summary → rebuilding the context window — shows how much context is being compacted, an estimated progress bar that never claims to be finished, a live elapsed clock, and where the pre-compact transcript backup lives. On completion it lands on the payoff: `112k → 16k tokens · 96k freed (−86%) · took 0:31`, using the engine's own measured before/after off the `compact_boundary` rather than a client estimate. Claude Code writes the compaction's rows to the transcript out of order (boundary, then summary, then the `/compact` command marker), which is why the resume summary kept appearing *above* the command that caused it; the card now absorbs all of those into itself — the summary renders inside it, collapsed, and the duplicate plumbing rows are hidden. Sessions compacted earlier get the same single card on reload, so history reads the same way live compactions do. A failed or stalled compaction says so plainly and offers a retry instead of silently reverting to a spinner. The context pill in the status bar now refreshes as soon as the compaction lands, so it can't sit on the pre-compact number while the card reports the new one, and the corner success toast is suppressed when the card is already on screen saying the same thing.
- Lead session cost cards with allocated subscription cost and estimated weekly quota, show API list-price equivalent below, and reveal detailed token counts, rates, formulas, and turn history on hover or keyboard focus.
- Keep one stable model chip per model, make Ask the fourth mobile destination, show prominent source/session links on a warmer Ask surface, hide healthy heartbeat noise by default, and expose recent queue work and worker ticket histories.
- First-run is now one skippable ~20-step guide (CLIs, conversations, LHS/RHS, queue, workers, Delegation) instead of a 3-step wizard plus a 6-step look-tour. Missing CLIs can be installed or logged in from the guide; Queue, Workers, and Delegate are opened on the live dashboard before they are coached. Settings "Run onboarding" and "Take the tour" both replay it.
- Use compact heart and arrow toggles for heartbeat and routine inject activity in Log; delivery failures, blocked attempts, and unconfirmed outcomes remain visible when routine traffic is hidden.
- Queue staffing alarms now name their actions plainly: spawning a worker or opening the queue activity log.
- Sort the queue dropdown by latest ticket activity, with one entry per queue and the same ordering in search results. Queues without activity appear last.
- Make activity logs easier to scan with labelled severity colours, plain-language summaries, grouped repeat counts, expandable original records, shorter timestamps, and a warnings/errors filter. Preserve expanded entries and reading position during refresh.
- Show full-session input, cached input, and output with per-million-token rates and a total API list-price equivalent. Include cache-write tokens once within noncached input and explain their rate.
- Coding and Workers now each have an independent Compact / Cozy / Detailed display setting. Compact uses single-line titles, Cozy wraps titles without details, and Detailed wraps titles with session details. This replaces their separate Wrap and Details controls and preserves prior preferences through migration.
- `watchtower.queue` is now a hard, unconditional dependency of CCC's queue system (ticket lifecycle: claim/close/edit/answer/comment/reopen). Removed the standalone `ux_fixes_queue.py` stdlib fallback that let CCC's queue features work without WatchTower installed — it had gone stale since WatchTower's own storage migrated from JSON to SQLite and was never updated, a latent risk of silent data divergence if watchtower ever became unimportable. If `watchtower.queue` can't be imported, CCC now fails loudly at startup with a clear error instead of silently falling back to a frozen JSON store.
- The Workers tab stops repeating itself. Every change here is display-only — no session is filtered out at any density.

- **Compact is a fixed-column table.** Each row is `status | title | tickets | context % | age`, laid out on a grid so the right-hand columns line up down the whole list instead of floating to wherever each row's content leaves them. One line per session, hairline separators, no card chrome. Cozy restores the padding and Detailed brings back the outcome card — the layout is Compact-only.
- **A continuation chain says how deep it is.** A chain renders as one row and the `⤴ from:` chip only ever names the immediate predecessor, so the row said nothing about the legs behind it. The head now carries `↱ N legs`.
- **`no tickets` where the chips would be.** In a fixed-column table a blank cell reads as "not loaded yet" rather than "this worker closed nothing". It appears only in the table, and only when some worker in view actually has tickets — on a list where nothing is attributed it would be one more string repeated on every row, which is the noise this tab came here to lose.
- **A repeating column is stated once, above the list.** When most workers in view run the same engine and/or the same cost tier, that glyph carries no per-row information — a fleet of Codex workers stamps the same mark on all N rows. A strip above the list now states the shared value once ("all 41 workers: Codex · Low–$$$"), and every row that matches it drops the glyph. **A worker that differs keeps its own**, so the column stops repeating and starts showing exactly the exceptions; the strip counts them. The tier range names both ends, so a mixed fleet is never made to look like one flat price. The working/idle dot never folds — that is exactly what differs between rows.
- **One density control instead of two.** Workers carried a binary Dense pill *and* a Details pill that between them expressed a single axis twice, so neither told you where you were. They are replaced by Compact / Cozy / Detailed. Anyone who had switched Dense off lands on Cozy — that meant "give me the row back", not "and show me outcome cards too".
- **Ticket chip runs print their project once.** A worker that drained OPS-996, -995 and -994 printed "OPS" three times where once is enough; consecutive chips from the same project now read `OPS-996 -995 -994`. The full ref stays the click target and leads the tooltip, and the expanded list still gives every ticket its whole ref.
- **A folded repeat group summarises what it hides.** The header reported only its newest row's age, so four spawns reaching back five hours read as one session from an hour ago. It now shows the range: `×4 · 3–12% · 1h–5h`.

Density classes are also re-applied on every render. They were set once at startup, so leaving Workers for Coding used to drag the dense layout along with it.

Follow-ups from using the built tab:

- **Compact now actually applies.** The row-spacing, row-delineation and rowstyle presets all set padding, margin, background and border with `!important`, so the table's own rules never took effect and the tab still rendered 50px rounded cards with 16px titles. Compact is a deliberate override of those presets, so it declares `!important` too — measured on the same markup, 50px/8px-radius/16px-font became 23px/0/13px.
- **Workers say whether they are live, in the Queues tab's language.** The signal already existed but was drawn as a 4px hollow-vs-filled ring nobody could read. A live row now gets the WORKING NOW strip's dot — same size, same pulse — and the header leads with the count: `3 working now · all 21 workers: …`. It counts what the Queues strip counts (mid-turn execution, not process liveness), so a number that agrees across the two tabs means the same thing in both.
- **A worker appears before its engine session does.** A WatchTower worker is a process first and a session second, and this lane is built from transcripts — so for the first 30–60 seconds of a worker's life the one tab that exists to show workers was the one place that could not. It now synthesises a row from the same worker record the Queues strip reads, matched on session id so the real row takes over silently when it lands. Clicking opens the queue, since there is no session to select yet.
- **Sub-sessions keep the table's columns.** A child row indents itself 14px per nesting level by moving the icon offset that the content offset is calculated from, which put its glyph, title and meta cell out of line with every other row. Compact states the nesting with a `↳` in the title cell instead, which costs no alignment.
- **Less repeated chrome.** The `🧵` badge the server prefixes to a worker's title marked every row in a lane where every row is a worker — and appeared to vanish on its own, because the prefixed spawn name paints first and an ai-title without it lands seconds later. It is stripped in this lane only. The queue-progress chip is gone from the table: it printed the ticket ref the chips column already carries one cell away. And the truncated-title hover tooltip is gone everywhere — it re-printed the same clipped string it was hovering, because the tip has its own max-width and ellipsis, while covering the row beneath it.
- **The gutter between the status dot and the title.** 66px separated them and 22px of that was carrying nothing on any row — a dedicated track for the needs-you dot plus two gaps around a chevron track that is empty on nearly every row. Those now share one collapsible track. The rest is the exception gutter, and it sizes to what actually renders in it.

### Removed
- Removed the advanced Codex message-queue owner switch from the conversation footer; CCC continues to protect queued-message delivery by default.
- Removed the Model Advisor feature (fleet model-drift scan, the "N drift" footer pill, and the inline switch-model nudge above the composer). It's gone from the backend (`model_advisor.py`, `/api/model-advisor*` routes) and the UI.
- Removed the persistent red "Queue X has no effective worker / is stuck — no progress in Nm" alarm from the queue status strip; the reconciler owns staffing and the banner only nagged about a self-healing state. Only an invalid worker config still raises an in-panel notice.
- Remove the composer’s usage-limit auto-resume countdown banner.

### Fixed
- Allow changing reasoning effort for an already-active Codex session whose model is policy-blocked.
- Preserve complete activity-log event names and multiline details while continuing to read older log records.
- A session an agent spawns with the `ccc` CLI is now attributed to the session that spawned it, so it shows up in that session's lane map instead of appearing as an orphan. Works for Claude and Codex parents, including while a Codex session's own thread id is still being minted.
- Fixed the archived-session engine picker so its options are visible when opened.
- Keep all archived-session engine filter options reachable in narrow sidebar rails.
- Coalesce bursty dashboard event refreshes so archive loads no longer monopolize the dashboard server.
- Removed the parallel transcript prewarm that re-parsed the entire corpus every 5 minutes without persisting its results, causing sustained ~85% CPU on the archive refresh worker. The serial path already persists the meta cache correctly.
- Archived-session filters now use the full toolbar and wrap instead of scrolling horizontally.
- Kept archived-session controls on one horizontally scrollable row instead of wrapping display options below the filters.
- Fixed automatic titles for image-first prompts so the title model does not try to read the local image.
- Clear stalled Codex app-server initialization state during shared-state cooldowns so later calls can retry.
- Integrate the native Codex transcript directly into the existing conversation pane, retaining its header, draft, composer, model controls, queue, and status rail. Remove the separate workspace entry point, route ordinary desktop-owned follow-ups through the desktop connection without fallback resends, and serve local transcript images correctly.
- Keep routine Codex turn activity out of conversation history and show progress in one live status line, with Thinking, Writing, or Planning labels when available. Delivery and recovery notices remain visible.
- Connect the Codex conversation workspace to an existing desktop-owned task through its versioned follower interface. Show live history and route supported conversation controls and approvals to the current owner without starting another app-server writer. Clearly distinguish desktop-supported actions from operations requiring a direct app-server connection.
- Fixed Steer on Codex Desktop conversations: CCC now steers the desktop's active turn through the owning desktop window, so a queued Steer no longer flashes into the transcript and bounces back into the queue. The queued entry is consumed only on confirmed delivery; a turn that already ended preserves the queue and wakes the normal pump, and an uncertain outcome (timeout, owner change) is surfaced with its actual cause instead of being retried or rerouted through another transport.
- Allow active Codex sessions on policy-confirmed models to change reasoning effort without re-triggering the model policy block.
- Preserve a confirmed Codex blocked-model choice when changing only its reasoning effort.
- Fixed queued Codex messages waiting forever after a turn finishes when multiple messages are pending; automatic delivery now preserves FIFO order without requeueing the claimed message behind its own tail.
- Fixed a Codex conversation pane going blank when Codex Desktop is offline: two racing inline-attach retries could orphan a dead native shell over the transcript. Attach attempts are now serialized per pane, and a failed attach leaves the legacy transcript untouched.
- Fixed the native inline Codex chat hardcoding the Inter font instead of inheriting the app's chosen UI font, so it visually diverged from the rest of the conversation for anyone on a non-default font theme.
- Keep pending Codex follow-up messages above their completed native response.
- Fixed a message sent to a busy Codex session not showing above the composer for up to a minute (it was rendering into the native shell while the shell was still hidden, connecting); it now falls back to the same visible "queued" echo Claude sessions use, and no longer strands `/compact` behind an orphaned pending message.
- Fixed a regression where opening a Codex session always flashed an empty "Reconnecting…" shell over the already-loaded conversation; the legacy transcript now stays visible until the native connection is confirmed.
- Fixed Codex Desktop conversations rendering repetitive generic Reasoning/Command cards: the inline native view again uses the original CCC step rows (real commands, file paths, search queries, output previews, grouped tool runs, collapsible thinking), and a conversation selected before engine identification finishes now upgrades to the native view automatically.
- Preserve Codex lifetime tokens and cost across cumulative-counter restarts. Count repeated usage notifications once, avoid adding reasoning output twice, and price each segment using its recorded model.
- Preserve a user's confirmed blocked-model choice when resuming the same Codex session.
- Codex resumes no longer hang indefinitely. CCC's own dashboard and worker are
no longer mistaken for a foreign Codex writer holding the shared state DB (they
were blocking each other's app-server), a managed daemon that fails `initialize`
twice is skipped for 60s instead of costing 10s on every retry, and a wake that
makes no progress for 60s now reports the actual blocker instead of spinning on
"Thinking…".
- Back off private Codex app-server retries while another Codex process owns its state store.
- Codex session-status polls no longer wait on a thread-list refresh.
- Fixed "Steer all" on a Codex session always failing with "queued message no longer exists" even when every queued message was still there — the pre-delivery claim step tried to match the single concatenated prompt against the queue, which can never match a batch of originals. Steer-all now skips that single-item transaction and relies on the existing post-delivery batch consumption instead.
- Fixed queued Codex steering so completion races retry once, delivered cards clear automatically, and already-delivered cards no longer show a false Cancel error.
- Fixed the conversation speaker button for native Codex replies.
- Keep the Codex workspace entry point visible in the toolbar when the responsive layout hides the conversation header.
- Coding's Compact mode now uses the same tight table-style rows as Workers, instead of keeping the tall card layout. Cozy and Detailed retain their wrapped card layouts.
- A `/compact` that takes too long is no longer reported as a failure. Verified on a real session: the engine returned "timed out" while the `compact_boundary` and summary landed on disk seconds later, so CCC showed "Compaction didn't run" beside a second card describing the successful compaction. Timeout-shaped errors now keep the card watching (matching how `code: 'compact_timeout'` was already handled), and if a summary turns up after a run was called failed, the card corrects itself. Long Opus/Fable compactions routinely exceed the wait window, so this was the common case, not the edge case.
- Prevent duplicate delivery when a composer send and its worker replay share an idempotency key.
- Stop terminal-input retries for recently exited Claude sessions and report them as undeliverable.
- Keep the session title visible in desktop and narrow split-pane conversation headers.
- Fixed queued-row Steer button appearing for Devin sessions, where it could not consume the durable queue entry and looked broken. Steer is now only offered for engines that support it (Codex and ACP sessions); other queued messages keep Copy and Cancel.
- Close the engine picker immediately on outside clicks. The collapsed trigger shows the selected engine in its own color, and clicking it clears the filter.
- Corrected Claude Fable 5.1 cache-read pricing in session cost estimates and clarified the status-rail comparison with Opus 5.
- Correct Fable 5.1 cache-read weighting in session charts and turn tooltips, and show exact full-session token totals with cache reads and writes separated.
- First-run composer / engine / send steps now open New session and show the live input bar. Previously a first visit with no session kept the composer hidden, so those steps silently fell back to the New session button.
- Speed up opening long Grok conversations by loading only the recent transcript window first.
- Make idle-TTL termination log entries lead with their CCC origin and reason.
- Distinguish rejected session injections from successful deliveries in the activity log.
- Introduction video no longer shows or describes a kanban board. Fleet, attention, and spawn scenes use the list view.
- Correct Kimi session idle ages after recent activity.
- Fixed Lane Map so current direct child sessions remain visible when family data is incomplete.
- Refresh the Codex weekly quota meter from live account usage automatically, keeping older cached throughput snapshots from replacing the current reading.
- Show manually attached sub-sessions in their parent's orchestration lane map.
- Keep the parent session's lanes count and collapse chevron visible when the conversation list is narrowed.
- Fixed the orchestration lane map leaving finished child sessions marked as working.
- Parent session rows use known family links to group child sessions under a collapse chevron. Collapsed groups stay hidden across list refreshes, including when a child needs attention.
- Dynamically update model and reasoning-effort options when switching worker engines in Queue Configuration, support all 14 orchestrator engines, and toggle custom model input according to engine capabilities.
- Keep the mobile Queue scope picker, add action, and more menu on one header row.
- Fixed the Queue header’s + control to open the new-queue form instead of the ticket composer.
- Fixed queued Codex Steer actions being mistaken for duplicate retries of the original Send.
- Clicking the already-open conversation row no longer reloads its reader.
- Session ID copies now include the resolved transcript source for Kimi, Grok, Devin, and other local engines.
- Simple Home reuses its archive feed for task cards, avoiding a duplicate full-session load that could stall the dashboard.
- Successful agent launches now combine their request and start records into one activity-log entry while retaining the request details.
- Keep the conversation-list filter toolbar visible while scrolling. Engine choices now open in a popup, and the expand/collapse slot keeps a fixed width so controls no longer jump between rows during interaction.
- Avoid filing a new performance ticket for a recovered incident whose stale 24-hour outliers remain in telemetry.
- Steer on Kimi/Grok (ACP) sessions now actually delivers instead of falling through to the durable queue. The interrupt was already working — Steer cancelled the active turn, then resent the message reusing the *same* idempotency key as the pre-cancel attempt. That attempt is recorded in the worker's WorkLedger as `failed` ("turn already in progress"), so `submit()` deduped the resend straight back to the failed row and no prompt was ever sent; the message sat in the queue until the interrupted turn ended on its own. The post-cancel resend now derives its own key.
- Steer on an **idle Codex thread** now falls back to a plain send instead of reporting "No running Codex turn to steer". Same root cause: the failed steer attempt burned the caller's idempotency key, so the fallback `turn/start` was deduped back to that failure.
- Show queued steering messages in a separate panel above the composer, with wrapping text and separate controls. Prevent duplicate pending bubbles across refreshes, preserve repeated sends, and keep failed steers available to retry.
- Moved the queue sub-queue filter beside the dropdown chevron so it no longer interrupts the main trigger click target.
- Keep throughput chart drill-downs aligned with the clicked bar's local hour by interpreting chart timestamps consistently as UTC.
- Clear a submitted WatchTower ticket answer immediately while its delivery completes.
- Sending an item to trash from the conversation list is now optimistic and updates the UI in <10 ms, with cached lifecycle sidecars and O(1) path lookups keeping the backend endpoint under 50 ms.
- Keep activity and resume diagnostic logs from direct unittest runs out of the live dashboard's logs.
- Show the lanes disclosure on parent sessions before they are selected by including known family links in the normal conversation list. Newly discovered links also invalidate the cached list response.
- Speed up repeated usage API reads by caching unchanged snapshot history.
- Clarified Queue warnings to identify WatchTower's model catalog as the approval source.
- Avoid duplicate activity-log rows when the worker owns a Claude inject.
- Show newly registered WatchTower worker sessions in the conversation list before their transcripts enter the archive. Queue events refresh the list immediately, and the real session row replaces the temporary row without duplicates.
- Fixed the Workers tab's Dense toggle, which flipped its stored setting but left
the list unchanged: the class was set on a wrapper that later render passes
rebuilt without it, so none of the dense styling ever applied.
- Three sources of repetition on the Workers tab now collapse instead of stacking up.

- Repeated spawns of the same task group again. `_repeatGroupTitleKey` keyed titles of 48 characters or less on their full text but longer ones on a 32-character prefix, so a title could never group with its own longer variant — and queue workers spawn in exactly that shape ("Drain the CCC WatchTower queue" vs "Drain the CCC WatchTower queue and keep it empty. Work in the git repo at ..."), which is why one recurring drain listed as four separate rows. The key is now a fixed count of leading content words, with list glyphs and filler words dropped so "Drain CCC queue" and "Drain the CCC queue" agree.
- A ticket ref is no longer printed twice. Rows that reach the Workers lane without qualifying for the stable "<QUEUE> worker · <id>" identity showed "OPS#996:" in the title *and* an OPS-996 chip underneath; the prefix is dropped when a chip is there to carry it.
- A continued session is no longer named after CCC's own handoff preamble. An auto-resume row could reach the sidebar still titled "You are continuing a task from an earlier Codex session, which ran long..."; it now inherits its parent's title and lets the ⤴ badge carry the "continues" meaning.
- Keep full Working Now ticket IDs visible in the Workers sidebar.
- Show complete ticket references in compact Working Now rows.

## [5.32.0] - 2026-09-04

### Added
- Ask (Mazkir) turns now carry a small **+ File an issue** button next to Copy/Read.
  It opens a dialog to describe the problem (⌥-V pastes an image, same uploader as
  the annotation editors) and auto-attaches the turn's question, response, time,
  and turn id. Submitting files a durable ticket into the WatchTower MAZKIR queue
  (repo-scoped to the Mazkir code) via the new `/api/annotations/mazkir-queue`
  endpoint.
- Redesign the Ask / Mazkir assistant rail with world-class typography, ambient backdrop glow, branded Mazkir header with live status badge, interactive prompt suggestion chips, and clean source badge metadata.
- BYOK env injection now reaches Droid and Aider spawns (not just OpenCode): Droid's spawn path is real (`droid exec --auto high` with model + per-model reasoning-effort ladder), and Aider is wired into the main `/api/sessions/spawn` dispatch chain. A new Pi engine adapter (`ccc_server/pi.py`) resolves the `pi` CLI but reports "not yet wired" cleanly, with no verified invocation contract to build against yet.
- Bring-your-own-key support: paste Anthropic/OpenAI/OpenRouter/TokenRouter/xAI/Moonshot/Google keys in Settings → Engines, stored in the macOS Keychain (or an encrypted local file elsewhere), routed into OpenCode spawns via `key_profile`, with per-profile spend tracked at `GET /api/byok/usage`.
- New `ccc doctor` subcommand (and `GET /api/engines/doctor`): per-engine CLI presence, login/auth status where a probe exists, BYOK profile presence, and a dry-run smoke check that never launches a subprocess or spends a token. `ccc models` and `GET /api/engines/models` now also mark which engines are BYOK-ready.
- Added GPT-6 Astra to Codex model pickers and made it the default for Codex session launches and orchestration presets, with context limits and pricing. Explicit model overrides remain supported.
- The conversation composer's attach button is now a `+` icon and sits on the
  left-hand side of the toolbar row instead of a paperclip mid-row (CCC-1039).
- `GET /api/github/quota` and a `ccc doctor` line report GitHub's GraphQL point budget (used/remaining/reset), read from the authoritative in-band `rateLimit` block rather than `gh api rate_limit`, which reports a different bucket.
- Opening a Kimi conversation in CCC now heals a stale `acp:<sid>` runtime
binding back to `local` in the background (threaded, throttled per session,
skipped while a turn is running). Previously the rebind only happened when a
prompt was driven over kap, so a session you only ever *viewed* stayed
degraded for the TUI and `kimi web` — no Bash/Read/Write/Edit until something
drove it.
- The Kimi transport pill now warns when the kap daemon reports the session
bound to a non-`local` runtime (e.g. `acp:<sid>` left by an ACP attach): a
second amber `runtime: acp` chip appears next to the KAP pill, since that
binding means no Bash/Read/Write/Edit/Glob/Grep until rebound.
- `CCC_KIMI_KAP_SERVER=<port-or-server-id>` pins which kap daemon CCC routes
Kimi sessions through. With multiple live daemons registered (e.g. an
interactive TUI's embedded server next to a dedicated `kimi web`), routing
previously picked the newest heartbeat — prompts could land inside the TUI
process. A pin that matches no live daemon reads as "no daemon" and falls
back to ACP like any other miss.
- **Kimi kap server row in System status.** The panel now shows the `kimi web`
daemon CCC's kap transport routes through: state (online/degraded/offline/idle),
pid, version, port, and heartbeat age. The row is read-only — CCC adopts this
daemon, it never supervises it, so there is no Restart button. It only appears
once kap routing is on or a daemon has ever registered, flags the
"two live daemons, newest heartbeat wins" ambiguity (a 0.40.1 TUI embeds a kap
server too), and only raises the attention banner when kap routing is enabled.
- The queue board's **Working Now** rows now have a one-click **kill** button
  (shown on hover): it releases the worker from queue staffing and terminates
  its process, via the new `POST /api/wt/workers/kill` endpoint. Releasing
  before the SIGTERM closes the race where the worker claims a fresh ticket on
  its way down.
- Mazkir gains a `daily_checkin` tool over `~/MyOfficeMgr/daily-checkin.md` (open items by section + discussion log) and a "Daily check-in" chip in the Ask rail, so the standing agenda is one click on every open.
- The status rail gains a **Log** tab: the unified activity log (spawns, injects,
  kills, health events) rendered inline with an All / This-session scope toggle
  and a free-text filter over category, verb, and detail. The pane
  auto-refreshes every few seconds while it is visible — no manual refresh.

### Changed
- Clicking the breadcrumb session chip now copies **both** the full session ID
  and its transcript path, formatted `ID (path)`, so another session can locate
  the transcript no matter which engine store it lives in. The chip's tooltip
  previews both values.
- Made dashboard freshness event-driven, bounded startup requests, and limited initial archive rendering so large histories no longer stall the UI.
- The conversation pane header no longer shows the transport/process pill —
  a long session title could overlap it. The chip now lives in the status
  rail's Metadata tab (un-hidden outside debug mode) and the topbar
  breadcrumb; popouts keep their own pill (CCC-1043).

### Fixed
- Headless Antigravity (`agy`) sessions now reliably appear in the session list regardless of status: the archive corpus signature only watched the desktop app's brain store, so CLI sessions produced no cache-invalidation signal and could vanish after their process exited (or never appear) until an unrelated engine triggered a rebuild. Both brain stores and each session dir are now folded into the signature, so spawns and transcript materialization refresh the archive within one cycle.
- Headless Antigravity sessions now switch into the live conversation view immediately instead of sitting on the static prompt: the pane previously stayed empty until the language server materialized the brain transcript (observed lag of 10+ minutes), so the conversation fallback now streams tool-call activity from the CLI's own trajectory store (`conversations/<sid>.db`) in the meantime.
- `ccc doctor` now warns about duplicate `server.py` dashboard processes for the same repo, including PID, port, start time, launchd ownership, and the exact kill/kickstart recovery command.
- Orchestration lane map: Claude Code Task and Agent subagents now immediately render upon switching sessions and live polls, extract task descriptions and models from `.meta.json` instead of displaying bare transcript ids, record accurate spawn times, and avoid being hidden behind async fetch race conditions.
- Open-PR lists are fetched once per repo instead of once per caller: `gh pr list` with check status is CCC's most expensive GitHub GraphQL call (~2.9 points) and was cached for only 30s in two separate places with no request coalescing. Issue-list page sizes are now tunable (`CCC_GH_PR_TTL_S`, `CCC_GH_PR_LIMIT`, `CCC_GH_ISSUE_LIMIT_*`) and cross-repo issue fetches coalesce concurrent requests.
- Fixed CCC's GitHub rate-limit brake never engaging, so it kept polling straight through GraphQL quota exhaustion. The guard read `gh api rate_limit`'s `.resources.graphql` block, which is not this token's GraphQL quota — measured at one instant it reported remaining=5000/used=0 while the in-band meter reported remaining=1257/used=3743 for the same token — so the "back off below 200 remaining" check could never be true. It now reads the authoritative in-band meter through `github_quota.read_graphql_quota()`, reusing that module's TTL cache and single-flight instead of forking its own `gh`. Also hardened `read_graphql_quota()` to honour its documented "never raises" contract when `gh` returns well-formed JSON of an unexpected shape.
- Unanswered Grok tool approvals now cancel after five minutes with an explicit error, preventing unattended sessions from waiting forever. Set `CCC_GROK_PERMISSION_TIMEOUT_SECONDS` to adjust the window between 1 and 3600 seconds; manual approvals still work before expiry.
- Kimi sessions driven over the kap transport no longer lose their tools. An
ACP attach durably rebinds a session to the virtual `acp:<sid>` runtime (no
fs/process capabilities), which left daemon-served turns without
Bash/Read/Write/Edit/Glob/Grep — the model opened every turn with AgentSwarm
because coordination tools were all it had. CCC now rebinds the session to
the `local` runtime (POST `/api/v1/sessions/{id}/runtime`, verified by a
follow-up GET with a retry for the cold-session case where the daemon's first
POST answers success but persists nothing) before driving a prompt over kap.
Best-effort: daemons without the route degrade to the previous behavior.
- Kimi sessions no longer render a turn twice when both kap observers are live.
The wire-log tail (folds TUI-originated turns) and the kap pump (folds
daemon-streamed turns) both wrote the same turn into the CCC transcript when
a prompt was sent over kap while the session was also live in the TUI. While
a kap pump is streaming a session, the wire tail now stays silent but keeps
its cursor moving, so turns after the pump exits still fold.
- Exclude active live sessions from Mazkir candidate search and purge scratch one-shots during history indexing.
- Make New Session model selection react immediately with optimistic local updates and switch model ranking to recency-first so Antigravity and recent engine picks stay in the top 8.
- Duplicate sidebar row for one spawned session: the pending spawn placeholder now reconciles with the real archive row for URL- or punctuation-heavy prompts. The placeholder title is the slugged spawn name ("why https bookyourmat com buy …") while the archive row carries the raw prompt ("why https://bookyourmat.com/buy/…") — the fuzzy matcher normalized only whitespace/case, so the two never matched and both rows stayed. Prompt normalization is now punctuation-insensitive (still gated by the 24-char head match, same-cwd, and 2-minute recency guards).
- Rail token headline for a session priced above the Opus 5 baseline (e.g. Fable 5 at 2× Opus 5 list price) now names the session's own model and list-price ratio in the label and tooltip, instead of showing a bare "Opus 5-equivalent" count that exceeded the raw token total and read as a misprice (CCC-1047).
- The `report_to` return-address footer for Claude children now spells out that SendMessage must be addressed to the peer name `ccc` — never to a session id/UUID — and adds a curl `/api/inject-input` fallback line. Fixes lanes whose compacted context mangled the footer into "SendMessage to <session-uuid>", which peers reject with "No agent named ... is reachable" (OPS-927).
- Repo-scoped session lists now return their last completed snapshot while one background refresh runs, avoiding repeated full-scan waits after the cache expires.
- Fixed "Continue in a new session" silently vanishing when the origin session's title started with certain emoji (🧵/🪄 family): a UTF-16-unaware title cleanup left a lone surrogate in the spawn name, the control-plane UTF-8 encode rejected it, and the spawn died before registering while the UI froze on a ghost placeholder. The title cleanup now handles astral characters correctly, spawn payloads are stripped of unpaired surrogates at the API boundary, and an immediately-failed spawn now stays on screen as a persistent card with the real error plus Retry / Edit / Dismiss controls.
- **Reliable `spawned_via` attribution**: `spawned_via` is now consistently inferred and recorded across active, ended, and archived sessions (distinguishing `terminal`, `ui`, `ui-automated`, `cli`, `subagent`, `watchtower`, and `resumed` sessions), eliminating `via: not available` in the session rail and `via: -` in `ccc sessions`.

## [5.31.0] - 2026-09-03

### Added
- Added `ccc quota` — a CLI subcommand that prints each engine's weekly quota as percent remaining plus the reset deadline (local time with a countdown), read from the existing `/api/usage/current` endpoint. `--json` prints the raw payload.
- Archive-load and conversation-open latency are now measured in the browser and logged to `~/.claude/command-center/perf-events.jsonl` (plus `[PERF]` lines in the service log); `GET /api/perf/summary` rolls them up, and a background check files at most one WatchTower `CCC` ticket per day when the 5 s / 1 s-warm budgets are breached.
- Added best-effort caller attribution to session spawns: the activity log now records whether a spawn came from the CLI, the UI, an automated browser (CDP-driven), or a bare API call, and `ccc spawn` auto-fills the parent session from `CLAUDE_CODE_SESSION_ID` when not given explicitly.
- Added a "via: CLI/UI/API" chip to the Metadata pane showing how a session's spawn request arrived, based on the caller attribution captured at spawn time.
- Queue panel: a red WatchTower errors strip above the queue surfaces worker launch failures (engine usage limit, auth, API down), `ERROR` lines from the activity log, and a stopped daemon, so a queue can no longer sit undrained because of an error nobody saw. Each row has an ack (✓) and the header has Ack all; an ack is a timestamp, so the same alert re-appears if it happens again later. New `GET /api/watchtower/alerts` and `POST /api/watchtower/alerts/ack`.

### Changed
- Prune the Antigravity model picker to the latest tier per family (Gemini Pro/Flash, Claude Sonnet/Opus), so every session-spawn surface shows current models instead of an ever-growing historical list.
- Render child sessions directly in the session list under their parent row by default (when 1-2 children), and provide collapsible controls when more than 2 children are present.
- `/api/inject-input` now routes agent/API messages over native Unix Domain Socket (UDS) peer transport when targeting live Claude Code sessions, bypassing stream-json FIFO writes and preventing accidental turn interruptions; human messages typed in the dashboard composer explicitly declare `source="composer"` to retain legacy user transport and blue styling.
- `ccc send` and `/api/inject-input` now accept `peer_sender_sid` (and `--from` CLI option or `$CLAUDE_SESSION_ID`) for peer attribution on UDS deliveries.
- New-session favorite model pills now update immediately when you pick a model, engine, or effort — not only after spawning
- New-session favorite model pills now always surface your most recently picked model first, with habitual picks after

### Fixed
- Fixed an unhandled `TypeError` in inbound Claude Code peer-report routing (`_ccc_peer_route_report`) where `announced_from` was forwarded as a keyword argument to the session router rather than wrapped into the text body via `_wrap_injected_text_with_announced_from`, causing cross-session completion reports sent to CCC's peer socket to crash the connection thread before injection.
- Fix inbound peer authentication failure on CCC's UDS socket: Claude Code strictly validates peer tokens with `/^[0-9a-f]{32}$/`; CCC now publishes a 32-character hex token (and includes `procStart` / `pidDomain`) so native Claude Code sessions (`SendMessage` to `ccc`) successfully authenticate rather than dropping the auth frame.

## [5.30.0] - 2026-09-02

### Added
- Ask-assistant sessions now appear in Other automatically instead of Coding.
- Ask tab on the right status rail: ask questions like "where did I work on X?" in plain language; a cheap one-shot LLM call (Antigravity `agy` or `claude -p haiku`, auto-detected) answers over your recent sessions with clickable session chips, follow-up context, and a confirm-to-spawn "continue this session" action (`POST /api/assistant/ask`).
- `ccc send` and `ccc ask`: message a running session straight from the terminal — fire-and-forget (`send`, with `--steer`/`--queue` delivery modes) or block for the reply (`ask`). Targets accept a session id, a unique id prefix, or a unique name fragment from `ccc sessions`. No more hand-rolled `curl` against `/api/inject-input` or going through `wt`.
- Added a `ccc` CLI (`ccc sessions` / `ccc list-sessions`, with `--since 5h` and `--json`) backed by a new `GET /api/sessions/census` endpoint that joins liveness, identity, and lineage server-side — one command now shows every live session with engine, model, effort, full session id, and repo path, including the ones with no conversation row that the dashboard cannot render. `--since` also merges recently-ended sessions active within the window (`state=ended`), and a cold server kicks the archive cache's background refresh so identity fills in without opening the dashboard first. `--sort recency|status` orders the table (status = waiting, working, idle, ended, recency within each), the default flat view marks children with `↳` (`--tree` nests them instead), auto-title helper bots are hidden unless `--all`, sessions too new for the archive get identity probed straight from their transcript, and ended rows carry a `!unanswered` flag when the last word was yours (a session that stopped responding to injects).
- Added `ccc spawn` and `ccc models` to the `ccc` CLI: `ccc spawn "<prompt>" [--engine …] [--model …] [--effort …] [--name …] [--cwd …] [--worktree] [--report-to <sid>]` posts to `/api/sessions/spawn` scoped to the caller's current directory (or piped stdin prompt), so agents can start orchestrated sessions without hand-assembling curl calls; `ccc models` renders the server-owned catalog from `/api/engines/models` as a table of engine, model id, cost, effort ladder, and availability (with `--engine` filter and `--json`) so `--model` ids are discovered, never guessed.
- Added stuck detection to `ccc sessions` for ACP-harness sessions (kimi/grok): a turn that goes silent past the stale-tool threshold (15 min, `CCC_STALE_TOOL_SEC`) now shows `!stuck <age> silent`, matching the dashboard's Stuck pill contract, and working rows show how long the current turn has been running (e.g. `Thinking 5m`) so a session grinding forever no longer looks identical to a healthy one. Both fields are also in the census JSON as `stuck` / `stuck_age_s` / `turn_age_s`.
- `ccc models` rows now lead with the engine name and show a `released` date derived from dated model ids (`-2024-05-13` / `-20240513` suffixes; no catalog source publishes release dates, so undated ids stay blank).
- CCC now publishes its own Claude Code peer identity (a bound socket and registry row) when `CCC_MESSAGING_BACKEND=uds` is set: a Claude receiver can reply straight back to CCC, and dispatched Claude children report task completion over native peer messaging instead of a curl footer. Still opt-in; falls back to the previous curl-based report path automatically whenever CCC's own peer listener isn't running.
- Claude model catalog now includes Fable 5.1 (`fable-5-1`); the picker shows it as the newest Fable and hides plain `fable-5` via the existing latest-per-family pruning.
- Added an experimental kap-server transport for Kimi (`ccc_server/kap.py`),
behind `CCC_KIMI_KAP=1` and off by default. CCC drives Kimi over ACP, which has
no steer method — and the Kimi daemon that does cannot steer a turn an ACP
subprocess owns, because the session store is shared but the live turn belongs
to whichever process holds the engine core. Running the session on the daemon
is therefore the only route to steering it. This lands the transport: daemon
adoption from Kimi's instance registry, a REST client, a stdlib WebSocket
client, and a mapper that reduces Kimi's transcript-op protocol into the same
conversation events the ACP path emits, so the frontend is unchanged. The
OpenAPI and AsyncAPI contracts are pinned under `docs/kimi-kap/` so a Kimi
upgrade shows up as a reviewable diff.
- Kimi Code sessions can now be exported as privacy-filtered Total Recall knowledge documents, with an optional scheduler for keeping them current.
- Added an attach button to the session composer so phones can attach files and photos (Photo Library, Take Photo, or browse Files/PDF/logs/zips) — previously only desktop drag-drop and image-paste worked.
- **Pull to refresh** on phone Coding and Workers. Pull the session list down
and release to reload it (same path as the desktop refresh control).
- **Sessions vs Queues bottom nav** on phone-sized Advanced mode. Reuses Simple
mode's tab bar chrome so queues are reachable from the list without opening a
conversation first.
- Added a quick model picker with rounded pills directly above the bottom composer in new session mode, which remembers and surfaces the top 7-8 combinations of engine, model, and reasoning effort across the last 30 days persisted on disk.
- Transcript reader now shows messages that arrived from other Claude Code sessions (SendMessage / peer sockets) as a Peer bubble with the sender's name, including ones absorbed mid-turn, and shows a muted notice when Claude held a peer message instead of delivering it.
- Added **Processes** tab to the System Status modal (`/api/system/processes`) with killness risk scoring (0-10), process audit reasons (orphans, deleted CWD, unlinked FIFOs, stuck CLI loops), filtering, search, and one-click single/batch kill controls.
- WatchTower tickets are now rendered as readable prose in both the dashboard modal and the q2 board via a shared renderer (`ticket-prose.js`): meta chip strip, headings, lists, code fences, markdown tables, blockquotes, and inline highlighting for quotes, event tokens, timestamps, and conversation keys. GitHub-synced tickets use the human issue title and their full issue body. A new generic `/api/queue/context` endpoint (configured per-queue in `~/.claude/command-center/queue-context.json`) resolves conversation keys found in a ticket into an inline chat-bubble transcript preview.
- Agent-to-agent relays (ask, group-chat nudges, report-backs) can ride Claude Code's native peer sockets instead of terminal keystrokes or FIFOs. Opt in with `CCC_MESSAGING_BACKEND=uds`; delivery is confirmed against the target transcript and falls back to the previous transports otherwise. CCC-spawned Claude sessions now start with `crossSessionInbound: accept` so peer messages reach headless workers.

### Changed
- Transcript session summaries now lead with a compact **Needs you** action and brief **Why**, falling back to **Done** when no user action remains.
- Changed the `ccc sessions` table column order to last-activity age, session name, status, model, session id, engine/effort (now one combined column), then repo path with the home-directory prefix (`/Users/<you>/`) dropped — the identifying columns you scan for are up front, and rows are noticeably shorter.
- Continued sessions render as one row: the earlier session folds into its successor, the successor's always-visible "⤴ from:" chip opens it, lanes the earlier session spawned follow the successor, and moving the successor to Trash takes the earlier session and its lanes along. The "Hide earlier continued sessions" setting is gone; folding is the default now.
- changed: the by-project repo/folder header label is now a real tinted chip (was flat text) and stays full-brightness/bold even in "no colors" mode, so section headers read clearly instead of blending into the rows below them
- **Phone Advanced** bottom bar is now Coding / Workers / Queues / q2, and the
in-list tab bar is hidden. Queues is the sidebar ticket list; q2 is the board.
- **Phone Advanced** session list chrome is tighter: the blank band under search is
gone, and Expand all / window / engine / grouping wrap as one chip row.
- **Sessions vs Queues** on a phone now opens the q2 board (same destination as
the Applications rail) instead of the in-sidebar queue panel. A cold open
stays on the session list instead of sliding the last chat over the nav.
- Cross-session (peer) messages in the conversation view now render with a green background, distinguishing them from regular chat turns.
- Native UDS peer messaging (`CCC_MESSAGING_BACKEND=uds`) is now on by default; set it to any non-"uds" value (e.g. `legacy`) to opt back out.

### Fixed
- Fixed ACP-harness sessions (kimi, and grok when driven by the harness rather than a `grok --resume` TUI) being invisible to live session discovery: they own no per-session OS process, so they never appeared in `ccc sessions` while alive — kimi sessions never appeared at all, and grok rows vanished the moment a TUI-driven turn ended even though the session was still attached and accepting input. Live discovery now unions attached, recently-active ACP sessions, and their rows carry real state (working/idle/waiting-on-approval), age, and pending tool from the wire tail. Also fixed Codex desktop pool threads rendering as all-`?` rows — live-row identity is now filled from Codex's thread index when the spawn registry and archive have nothing.
- Fixed the hourly Anthropic model-catalog refresh silently failing: Anthropic retitled the overview table from `### Latest models comparison` to `## Compare models` and turned row labels into markdown links, so no new models (e.g. Fable 5.1) reached the cache since. The parser now accepts both headings and strips link syntax from row labels.
- Fixed `ccc models` (and `ccc sessions` / `ccc spawn`) crashing with a raw `TimeoutError` traceback when the server answers slowly: the catalog call now waits up to 30s, and mid-response stalls print the usual "cannot reach CCC" error instead of a traceback.
- Fixed: Codex sessions using the newer `item_completed` rollout schema (e.g. multi-agent mode) showed an empty transcript — only tool-call groups and status rows, no user/assistant text. The parser now reads `UserMessage`/`AgentMessage` items from that schema.
- Prevent queued Codex messages from being delivered again after they are steered into an active turn.
- Prevent continuation sessions from being falsely classified as WatchTower workers or hidden from the Coding tab.
- Identical text is no longer delivered to the same session twice: `/api/inject-input` now suppresses a re-send of text that already reached that session within the last 5 minutes (`CCC_INJECT_DEDUPE_WINDOW_S`, 0 disables) and answers `deduped: true`. WatchTower's delegate adapter gives CCC 5 seconds to respond, but a Codex steer of a long comment takes longer — so `wt` recorded the send as failed, parked it in its outbox and retried with backoff while CCC delivered every attempt, landing one gate comment in a Codex session five times over nine minutes and burning a full turn each time. Injects that carry an `idempotency_key` (every dashboard composer send), terminal-queue drains, and injects that pass `allow_duplicate` are exempt, and only text that actually reached the session is remembered, so a genuine retry after a genuine failure still lands.
- fixed: ephemeral verification instances (`CCC_EPHEMERAL=1`) now skip writing to `registry.json`, preventing abandoned verification instances from blocking primary server startup with duplicate-repo fatal errors
- Show actionable Grok ACP permission choices in the live session banner instead of the non-functional Claude “Resume to answer” hint.
- **Phone session list** no longer pans sideways (UI drift), and the filter chip
row stays frozen under search while the list scrolls.
- Fixed attachment uploads being sent as an unfinished `[uploading …]` placeholder when a message was submitted before the file upload completed.
- Stop the inline "Needs you" stale-tool age from forcing a full conversation-list rebuild every minute.
- Fix queue trigger overflow in narrow rails: long queue names no longer push the field row past the panel edge, eliminating the overlap with rows below. Trigger now truncates with ellipsis and the field row wraps in mobile mode so the filter gets its own line.
- Mobile queue tab: the WORKING NOW strip and the compact per-queue status strip no longer duplicate the same worker/ticket rows, leaving room to actually see the ticket list (CCC-1019).
- Steering a queued message is now immediate and correct on Kimi/Grok. A successful ACP steer withdraws its queued copy instead of reporting "Queued" over a message it had just sent (which also left the queue pump to deliver the same text a second time); the card moves into the conversation as an italic "steering…" row the moment you click, rather than after the cancel-and-resend round trip; a queued send drops straight into the composer tray instead of visibly hopping down from the conversation a poll cycle later; and a new "Steer all N" sends every queued message as a single turn.
- **Sessions ↔ Queues** no longer reloads the session list. The rail and the
phone tab bar host q2 in an overlay so the conversation list stays mounted.
- Fix a layout breakage in the Sessions & Spawning settings section caused by a stray closing div.
- The Kimi ACP / Codex app-server transport pill is now reachable on a phone. It only ever rendered into the per-pane header and the status rail, and the per-pane header is hidden at phone width once a conversation has been used — so the pill, and with it the only entry point to bridge recovery, was unreachable on mobile and a stuck bridge could not be recovered without a desktop. Also fixes a steered queued message jumping into the conversation and then bouncing straight back above the composer: the durable queue entry is only withdrawn when the steer POST returns, and any refresh in that window re-collected the message as a fresh queued candidate.
- Worker auto-restart-on-upgrade now detects code changes confined to a `ccc_server/*.py` module, not just `server.py` itself — previously the staleness check only hashed `server.py`, so it could miss real code changes and leave the worker running stale logic after an upgrade.

## [5.29.0] - 2026-08-28

This is the polish-and-visibility follow-up to v5.28.0: better model
selection, a sidebar that stays legible under real load, and faster ways to
get back to recent work.

### Added
- The model catalog now includes current OpenAI Codex pricing and plan limits,
  alongside the Claude, OpenCode, Factory Droid, and Devin information added
  across the recent model-catalog work.
- CCC self-checks the dashboard every five minutes and surfaces its health,
  so a silent local failure is easier to catch.

### Changed
- Sidebar row styles are now intentionally adjustable: choose tighter or more
  spacious rows, wrap long titles when they matter, and use divider, zebra, or
  card delineation. The selected row now has a distinct purple tint instead
  of looking like an ordinary hover state.

### Fixed
- Sidebar search no longer launches Total Recall on every keystroke. It scans
  recent local transcripts in-process across Claude, Codex, Kimi, Gemini, and
  Cursor, and keeps results stable while you type.
- Compact, grouped, and Cards rows now reserve the same icon gutter; long
  titles and outcome text no longer overlap or drift right of the content.
- The worker automatically retires stale or incompatible code once idle,
  instead of remaining degraded until the next full dashboard restart.
- Claude auto-titles work again after the CLI changed its `--mcp-config`
  handling; Kimi titles also drop the injected continuation boilerplate.

## [5.28.0] - 2026-08-28

### Added
- **Grok subagents** now nest under their parent in the session family / lane
map. CCC reads `~/.grok/sessions/<parent>/subagents/<child>/meta.json` the
same way it already does for Kimi agents and Claude Task transcripts, and
Grok listing rows carry `parent_session_id`.
- Lane map now shows Kimi Code Agent subagents launched by Kimi 2.7+ under their parent session, alongside Claude Task-tool subagents.
- Orchestration tab in the status rail: three one-tap playbooks (Delegate, Verify, Critique) plus an optional Check status, each a short prompt that tells the active session to drive execution through CCC orchestration and names the models. Delegate has an Executor tier (Sonnet 5, Opus 5, 5.6 Terra, Grok 4.6, GLM 5.2 through Devin, Gemini 3.5 Pro, Kimi K3); Verify and Critique pick a different model family automatically. A live lane map draws the orchestrator with the sessions it spawns, animating them as they are born, work, and land; opening a lane keeps the map rooted at the orchestrator. Replay in the map header replays the conversation with the lane map following the replay clock; Preview plays a simulated fan-out. The Files tab folded into the bottom of Metadata.
- Simple mode's Automations detail screen now lists the actual waiting and recently-finished jobs (plain text, plain age, who's on it) instead of just counts, and tapping a job that already has a worker attached opens straight into that conversation.
- Simple mode's open-conversation header now shows the engine's icon (Claude/Codex/Kimi/etc.) next to the plain-language title, reusing the same icon set as the advanced sidebar.
- Simple mode's Automations screen is renamed "Helpers" with plainer copy; a stuck helper queue now surfaces as a "Needs attention" card on the Home screen (tap to jump to it); and the Helpers detail screen gained a one-tap "Get extra help on this right now" button that spawns a worker immediately, separate from the recurring auto-drain toggle.
- Simple mode lands on a plain-language Home screen: a "what do you want done" composer with one-tap agent chips, "Needs you" cards with inline answers, "Working on it" / "Finished" sections, and a back-home button in conversations — verified by the `simple-ui-clicks.js` grandma-test harness (every core task ≤3 taps).
- Simple mode's home sections ("Needs you", "Working on it", "Finished") can now be dragged into whatever order suits you (drag the handle) and collapsed down to just their heading (tap the heading) so you can scan and decide what to focus on; both preferences persist across reloads.
- Added a "Copy task reference" action and a project/folder picker to Simple mode — session ids can now be copied for cross-referencing between sessions, and new tasks let you choose which project they spawn into instead of always using the last-used repo.
- Simple mode's "Needs you" cards can now be swiped left to reveal "Not now" — dismisses a stuck/unclear alert you've already looked at without treating it as needing your attention anymore. The dismissal is self-healing: if that session has new activity later, it can resurface.
- Simple mode's Working-on-it/Finished/history cards now show the engine icon inline with the task name, plus a color bar: blue for a task still running, amber for a finished task you haven't opened yet. Opening a card marks it seen; a finished-but-unseen highlight clears the moment you tap it.
- Commit the Simple-UI click-count verification harness (simple-ui-clicks.js), updated to match the current Home layout (merged #simpleTasks list, collapsible composer section) after today's restructure.
- Trashing a session now cascades to all known descendant sessions (lanes the orchestrator spawned). Children follow the parent into the Trash instead of lingering as orphaned rows. Untrashing only restores the one session — descendants stay trashed until individually restored. The toast shows the total count, e.g. "Moved to Trash (13 sessions)".
- Working / Generating indicator in the conversation pane now shows a subtle **Wake up** button when an active turn or in-flight tool has produced no transcript/tool output for > 60 seconds, allowing instant one-click nudging across Kimi, Codex, Claude, and other engines.

### Changed
- Idle ACP session delta streams (Kimi/GLM live bubble previews) now back their control-plane poll off from 4 Hz to 1 Hz after ~2 s of quiet, removing a constant per-stream background CPU drain (~12% of a core with two open streams); active turns still poll at full rate.
- Orchestration tab: lane map is shorter with wider row spacing, and the conversation Replay button now lives in the Lane map header next to Preview.
- Extracted all Simple-mode-scoped CSS (~1,060 lines) out of app.css into a new static/simple.css, loaded alongside it. Purely mechanical — no visual or behavioral change — done to shrink app.css's merge-conflict surface against upstream main, which has diverged substantially while this branch was open.
- Simple mode Home reworked per user feedback: the composer is now its own draggable/collapsible section (starts collapsed) instead of a pinned fixed block; "Working on it" and "Finished" are merged into one "Your conversations" list ordered strictly by last activity; and running/unseen-finished cards now carry a plain word badge ("Working…"/"New") next to the color bar, since the color alone wasn't a clear signal. The conversation view also gained a text-size control (A-/A+) right in its header instead of three taps away in Settings.

### Removed
- Removed the COO board (`/coo`, the launcher button, and the per-row tracking checkbox/escalated badge/status chip it fed) — an unused personal feature that shipped 2026-06-17 but was never actually turned on.

### Fixed
- Fixed every `/api/conversations/list` poll re-serializing the full archive payload per tab: response bodies (JSON + etag + gzip) are now built once per snapshot version + window and replayed for all pollers, skipping the row projection entirely on repeat polls. Home hero stats and the COO board auto-list also fetch the 1d/7d window instead of the full archive, cutting their per-poll download from ~13 MB to ~0.3-1 MB on large archives.
- Fixed auto-titler (`claude -p` summarizer) silently failing on every call — a newer Claude Code CLI made `--mcp-config` variadic and stricter about its JSON shape, which swallowed the actual prompt as a bogus config file path (`ENAMETOOLONG`) and rejected bare `{}`. Sessions were stuck with raw, mid-word-truncated placeholder titles and no real AI title.
- Fixed rows in Details mode ballooning to 180px+ tall — the session outcome ("DONE ...") text had no line clamp and rendered full multi-sentence summaries unclamped. Now capped at 3 lines (2 for the "next" line).
- Fixed the dashboard server burning a full CPU core when the local Devin CLI sessions DB is large: `/api/conversations/list` and sidebar polls rebuilt the Devin session list every few seconds (1.5-7.7 s each against a multi-GB sessions.db) because the single-slot list cache thrashed between parameter variants and invalidated on every WAL/SHM touch. The cache is now per-variant with a 15 s freshness window (`CCC_DEVIN_CLI_LIST_TTL_SEC=0` restores strict freshness), so polling tabs share one rebuild per window instead of queueing behind constant rebuilds.
- Devin CLI follow-ups now stay in the durable queue until the CLI writes the prompt to its own `prompt_history` table, with per-session pump locks preventing duplicate concurrent resumes and automatic retry on failed delivery.
- Devin CLI sessions: the sidebar no longer rescans every session's full history on each Devin write. Per-session fields are memoized and persisted, so a list rebuild drops from 40-87 s to ~0.1 s on a 4.8 GB sessions.db, and a freshly started Devin session appears within seconds.
- Devin CLI sessions: a message sent while Devin is still working on its previous turn is now labelled "queued" with the reason and wait time, instead of an ambiguous "sending" whose timestamp rendered as Jan 21 1970. New Devin sessions also appear in the sidebar within a few seconds of spawn instead of after the next full archive rebuild.
- Devin CLI follow-ups: a `devin --resume` that fails at startup seconds after spawn (e.g. "Error: session/list failed: database is locked" while another Devin process holds the sessions DB) no longer silently drops the message — the failure is detected by a short startup watchdog and the text is requeued for automatic retry.
- Resolved a client-side JavaScript crash (SyntaxError) in the dashboard by removing a duplicate `const` declaration for `_sessionProvenanceParentId` in `static/app.js`.
- Fixed a bug where duplicate `/compact` requests for the same session (e.g. from a mobile tab reloading mid-request, or two tabs/devices on the same session) could each run a real compaction instead of being collapsed into one.
- Sidebar no longer flashes "No conversations in the last day" when a
  `/api/conversations/list` poll times out or is aborted. Failed fetches
  keep the last good snapshot instead of treating the miss as an empty
  archive.
- Corrected the parameter name for the `hunch_context` MCP tool from `target_or_task` to `target` in the agent documentation blocks to ensure correct argument validation in agent sessions.
- Kimi sessions no longer show CCC's "You are continuing a task..." F2 prompt as their conversation-row title; the F2 boilerplate is stripped and a Kimi-specific auto-titler now summarizes the first prompt when Kimi's title is just a copy of it.
- Kimi conversation replies now show input, cached-input, and output token counts when existing sessions are reopened.
- fixed: new sessions no longer default to the Inbox object — they auto-place under the matching repo/object based on cwd, falling back to Inbox only when no repo path is known
- Orchestration lane count on conversation rows is now visible even when the row is not selected, instead of only appearing on the root row's hover meta line.
- Orchestration lane map: clicking a subagent whose orchestrator lives in a different repo (e.g. a Codex worktree whose parent session is in the main repo) now roots the map at the highest visible ancestor instead of an invisible grandparent. The subagent and its siblings appear as lanes; previously the map showed only the middle layer and hid the grandchildren.
- Orchestration lane map: changed `overflow: hidden` to `overflow-y: auto` so all lanes are visible and scrollable when an orchestrator has many children (e.g. 12 subagents in a narrow rail). Previously most lanes were clipped below the map's visible area.
- Fixed false process liveness matches for Cursor and Antigravity sessions sharing the same workspace directory.
- Fixed a leak in Simple mode's conversation view: a message sent while the agent was still busy showed raw "Cancel"/"Steer" buttons (advanced concepts); the queued message itself still shows, but those two buttons are now hidden like the rest of the advanced toolbar.
- Fixed the Simple-mode conversation header: the technical-strip toggle, Stop button, and engine icon were being hidden by a stale `!important` toolbar rule that only allow-listed the back button and title — none of the three had actually been visible since they were added.
- Fixed a real-device bug where Simple mode's Home screen could render fully blank: the R4 stuck-queue-alert fetch had been bundled into the same Promise.all as the Needs-you/Working/Finished data, so a slow /api/queue/status response delayed the entire screen instead of just the alert. Queue alerts now load independently and never block the rest of Home.
- Fixed the Simple-mode conversation Actions menu (⚙) rendering fully invisible when opened — it was clipped by the toolbar's overflow:hidden.
- **Trash from the conversation list** no longer waits on a Devin CLI
  `sessions.db` rebuild (tens of seconds against a multi-GB DB). The sidebar
  `/list` overlay serves a cached snapshot instead of blocking every poll —
  which had filled the browser's HTTP/1.1 slots and left the trash POST queued
  for >10s. Trashing a session with no child lanes also skips the Codex sqlite
  fallback that used to run on every leaf.
- Persistent worker running stale/incompatible code (missing `engine-execution-v1`) is now retired and restarted automatically once it goes idle, on the hourly Maintenance tick, instead of only at the next full dashboard restart — run.sh's boot-time check is one-shot and could otherwise leave a busy-at-boot worker degraded for hours. `/api/health` now reports `worker_compat` so the dashboard shows a "Worker outdated" pill while it waits for the worker to go idle.

## [5.27.3] - 2026-08-25

### Fixed
- `/api/repo/list` now returns valid JSON on a brand-new machine with no agent projects directory; zero-session usage signals are finalized as integer counts instead of leaking internal Python sets into the response.

## [5.27.2] - 2026-08-25

### Fixed
- Source checkouts and the Python 3.9 launch path now bootstrap `watchtower.queue` before importing the server, matching `run.sh`; CCC no longer crashes when started from a clean checkout whose interpreter has not installed the queue module yet.

## [5.27.1] - 2026-08-25

### Fixed
- Clean installs now start successfully on minimal Python systems that do not bundle `pip`: after cloning the stdlib-only WatchTower queue engine, CCC activates that source directly for its runtime interpreter instead of crashing on `import watchtower.queue`.

## [5.27.0] - 2026-08-25

### Added
- Kimi conversations now preserve stream order and Bash output, show a short output peek under collapsed tool rows, keep thinking blocks expanded, and render todo calls as checklists instead of raw JSON.
- Mobile swipe-right on conversation-list rows now triggers the primary row action: Trash in the Coding tab (and Coding's Trash section), Archive in the Active tab.
- Settings → Sessions & Spawning now lets you opt into hiding earlier sessions in a continuation chain across Active, Coding, Workers, and Archived. The setting is off by default, so every session remains visible unless you choose the compact newest-row view.
- Status rail: column graph of cache-adjusted tokens per turn (last 30 billed turns, newest right) under the conversation token headline; each bar matches that turn's "Cached-adjusted tokens this turn" chip and updates live as turns land.
- Status rail per-turn token graph now also renders for Kimi, Codex, Gemini, Antigravity, and Devin sessions (previously Claude-only).

### Changed
- Codex sessions are now treated as cold only after 45 minutes of inactivity, reducing unnecessary cold-session handling for threads that are still recent.
- The everyday dashboard is quieter by default. CCC now opens on Coding, moves diagnostic controls such as Send queue, throughput, replay, frame health, Vercel deploy state, poller activity, and Close & announce behind Debug or preview settings, renames Launch to Launch terminal, and removes duplicate context, app-server, repo, object, deployment, and process-state controls. Compact spacing keeps footer pills, queue headers, session IDs, and context badges readable at normal sidebar widths.
- Opening a session paints its tail in well under 100ms: the first request fetches only the last 120 transcript lines, the rest of the usual window is filled in above it right after the first paint, and the select-time status fetches wait until the tail is on screen. Sidebar `:has()` selectors that made every layout read re-style the whole conversation list were replaced with JS-maintained flag classes.
- The token-sitter handover control now works for every engine that receives the synced skill and cycles through four modes from the session rail. Rapid clicks that settle back on the original state no longer create no-op commits.

### Fixed
- Codex `/compact` now reports the truth. The card used to flip to "context compacted, took 0:00" the moment the app-server accepted the request, while Codex kept compacting for another minute or two and the composer queued your next message behind that same turn. CCC now waits for the compaction to actually land, shows the real before/after sizes ("282k -> 12k") instead of "reading the new size...", stops showing "ctx 0" in the context pill afterwards, and renders a compaction record in the transcript the way Claude sessions already did.
- Codex silent-turn recovery no longer re-arms on every status tick after the user declines it, and steering a message that is already queued no longer delivers a second copy.
- Clicking Send, Send queue, or Steer with an empty composer now focuses the input instead of appearing to do nothing.
- Fixed mobile composer button cluster escaping the input card on narrow viewports by capping spawn-select widths and strengthening the selector strip's flex shrink behavior.
- Clicking a video file link in a conversation now streams it from the CCC server so mobile/Tailnet browsers can play the MP4 instead of trying to open it on the host Mac.
- The usage-limit countdown's X now permanently disables unattended auto-resume for that session, removes queued automatic `continue` messages, and cannot be redrawn from stale browser data; persistence failures show a Retry state instead of silently appearing to succeed.
- Fixed the composer textarea in the right-hand split pane not growing to fit multi-line/pasted text — it now autosizes the same as the primary pane's composer.
- Session chrome now handles several edge cases cleanly: slash-command sessions show the command text instead of `[EMPTY]`, AI-generated titles no longer carry a sparkle prefix, current Claude 1M-context models are recognized correctly, long model names have a full-name tooltip, and pasted clipboard images are detected from their file signature when the browser reports the wrong content type.
- A session that spawned a Codex subagent (e.g. a "code review" pass, a fleet-verify check) could vanish entirely from the sidebar, leaving the child row's "spawned by" chip pointing at nothing. Fixed a field mix-up that made any spawn edge look identical to a continuation, so the parent got folded away instead of leading the row with its children nested underneath.

## [5.26.0] - 2026-08-23

### Added
- Added a manual "Attach as sub-session of…" row action (with a matching Detach action) for linking sessions that are related but have no real spawn/continuation lineage, so they render nested in the sidebar the same way a genuine subagent does.
- Devin CLI sessions now display their model, reasoning effort, and subagent calls in the CCC board. Spawning Devin exposes the same effort ladder as Claude; CCC maps `low`..`max` to the matching Devin model uid. The model picker is populated from `devin models list` and still supports custom uids.
- Runaway-inject circuit breaker: CCC now caps how many messages one session can be injected with (12 identical per hour from any source; 6/hour and 40/day for unattended auto-resume and fleet pokes). A trip is recorded in the held bucket and surfaces on `/api/health` instead of being retried, so a looping injector stops at a dozen pokes instead of a night of quota.
- Added a menu bar status indicator (green/gray dot) showing whether the CCC server is actually running, independent of the app window's open/closed state.
- Continued sessions now read as one conversation: scrolling past the top of an F2-continued session seamlessly loads the previous session's messages with a "⤴︎ continued as …" seam marker, and a floating "Sessions" button (plus the seam's own "end ⇡" button) jumps to the end of each session in the chain.
- Added a user testimonial quote to the landing page and README.

### Changed
- A continuation chain now shows a single main row in Current sessions and in Coding/Workers/Archived — the newest session. Earlier sessions in the chain are folded away (not nested as extra rows) and appear as purple ↳ chips only while that row is selected. Continuation titles drop the literal "Continue " prefix in favor of the ⤴︎ badge.

### Fixed
- Kimi/Grok sessions spawned from CCC now advertise the ACP terminal capability and service `terminal/*` requests as local subprocesses, so their shell/search tools (Bash, Glob, Grep) work instead of failing with "ACP terminal capability is unavailable".
- The Claude prewarm reservation now carries the autocompact threshold (per-send override or saved new-session default) and uses it in the dedup key, so changing the setting no longer silently falls back to a cold spawn.
- Fix Codex steer sending the same message twice when a queued send is also pending: steering the active turn (or its fallback turn/start) now consumes the matching durable resume queue entry, and the user-message steer button on pending/queued echoes uses `replace_queued` to withdraw the queued copy before steering.
- **Devin sessions now open in CCC.** Spawning Devin no longer leaves a stuck
placeholder: CCC matches the CLI session (including wrapper vs child pid and
newline-flattened prompts), attaches `spawn_pid` so the card swaps, shows the
spawn log while it materializes, and only treats a Devin session as live when
the lock file's process is actually running.
- **Fresh Claude sessions** now accept immediate follow-up asks before their transcript file is created.
- Grok conversation view now mirrors the terminal by surfacing `agent_thought_chunk` reasoning, `hook_execution` lifecycle rows, `image_dropped` / `retry_state` notes, and accurate tool-call details. The parser also unwraps the newer Grok Build JSON-RPC envelope and handles `chat_history.jsonl`'s `type`-based schema.
- Grok sessions respect a single active writer. CCC detects a running `grok --resume` terminal TUI, refuses to load or send to that session via ACP, and reads the terminal's on-disk `updates.jsonl` instead of the private ACP transcript so new terminal content appears in the conversation view.
- Sidebar context-% chip now shows for Kimi sessions and for the live Devin CLI session (previously silently missing because their archive rows never carried token/context data).
- Periodic reaper kills stray `server.py`/`ccc_worker.py` processes older than
  10 minutes that aren't recognized as the dashboard's or worker's own
  launchd-managed PID, reported on `/api/health` with an in-app toast — closes
  the hole where a leaked process could sit around for days running stale
  code with authority over live sessions.
- Unattended "continue" auto-resume pokes into a Codex session now require an
  explicit per-session opt-in (default off), settable via `"auto_resume": true`
  on `/api/sessions/spawn`, instead of being opt-out by default.
- **Unattended usage-limit auto-resume no longer sends `continue`.** Hitting a
rate/usage-limit wall still shows the countdown banner, but CCC will not
inject a follow-up or spawn a continuation when the timer elapses. Codex also
stops re-queueing an already-accepted turn just because app-server events
were not observed — that retry loop was burning weekly quota overnight.

## [5.25.2] - 2026-08-20

### Added
- Apps that frame a login-protected page now say why it shows up logged out, instead of rendering a sign-in form that cannot succeed.

### Fixed
- **Unattended usage-limit auto-resume no longer sends `continue`.** Hitting a
rate/usage-limit wall still shows the countdown banner, but CCC will not
inject a follow-up or spawn a continuation when the timer elapses. Codex also
stops re-queueing an already-accepted turn just because app-server events
were not observed — that retry loop was burning weekly quota overnight.

## [5.25.1] - 2026-08-16

### Added
- Applications rail: a fixed column on the left edge is now CCC's top-level navigation, replacing the Queues/Sessions toggle. Built-in surfaces sit alongside your own apps, which are discovered from `~/.claude/command-center/apps/*/app.json` or declared in `custom-links.json`.
- Add apps from the UI: the rail has a `+` that opens an Applications page where you can add, reorder, hide, and remove apps without touching a config file.

### Fixed
- The Applications rail is now resizable — drag its right edge, double-click to reset — and external apps render inside the Mac app instead of being thrown out to your browser.

## [5.25.0] - 2026-08-16

### Added
- Added `CCC_ENGINE_UPDATE_SKIP` (comma-separated engine ids) to exclude specific engines from the automatic engine update pass.
- Added running Next.js development servers to the System Status page with an option to stop/kill them.
- Expanded the Spawned Processes list in System Status to scan and display all running Claude Code and agy processes on the system, with a STOP/KILL option to recursively clean up their process trees.
- Integrated the System Status and System Health views into a single unified System status dialog with tabbed navigation ("Status" and "Health").
- Clicking the footer "system" pill now opens the modal directly to the "Health" tab.
- Added unattended usage-limit auto-resume: when a claude/codex/kimi session stops on a rate/usage-limit wall, CCC now detects it, shows a live "RESUMING IN HH:MM:SS" countdown above the composer, and automatically sends "continue" the moment the quota resets, no manual button required.

### Changed
- Queue views no longer make the CCC server pay for its own GitHub issue-list fetches. The queue-events poller now reads the WatchTower daemon's persisted snapshot (soft `list_items()`), which already refreshes every few seconds — previously CCC forced its own full fetch, doubling GraphQL quota spend on busy repos.
- Queue timeline resolution blocks (Summary/Caveat/Follow-up/Unresolved) now
preserve line breaks via `white-space: pre-wrap` on `.uxq-tl-res-v`, so
structured multi-line `wt close --summary` text renders readably instead of
collapsing into one dense paragraph (the q2 board already did this).
- Renamed the sidebar's "All" tab to "Other" and scoped it to just messages and group chats (Coding/Workers already have their own tabs); it hides when empty. Dropped the redundant nested Coding/Workers/Messages/Group-chats filter bar and replaced it with drag-and-drop onto the top-level Coding/Workers tab headers to move sessions between lanes.
- Moved access to the System Status panel to a new "system" pill on the bottom left next to "productivity" so it is always visible.
- Re-enabled the token "throughput" pill and strip for non-debug mode users.
- Polished the System status modal with clearer tabs and more legible Health rows, controls, and status indicators.
- Relocated the "Restart all" action button to the top of the System Status modal and removed its extra explanations and hint text.
- Removed the "What is WEDGED?" detail section from the modal.

### Removed
- Removed Hermes from the automatic engine update pass: `hermes update` restarts the Hermes gateway service and kills live messaging sessions, so unattended updates must never trigger it.
- Removed the inline Queues display panel from the WatchTower row inside the System Status modal.

### Fixed
- Prevented ordinary Claude composer follow-ups from falsely retiring the active headless process and showing `[Request interrupted by user]`; explicit queued sends now follow Claude's acknowledged command lifecycle, including sessions owned by the persistent worker.
- Block CCC's private Codex app-server from starting when another Codex process (terminal TUI, managed daemon, etc.) already holds the shared `~/.codex/state_5.sqlite` database. This prevents cross-posting of messages between concurrent Codex sessions and surfaces a clear error telling the user which process is in conflict.
- Continuing a session in a new session now falls back to the parent repo when the original worktree directory no longer exists, instead of failing with an invalid cwd error.
- Fixed conversation-list updates after archiving, trashing, merging, or moving a session between lanes so the sidebar keeps its current snapshot while refreshing in the background.
- Fixed current-sessions row flicker in the sidebar: rows no longer shrink from two lines to one on hover, keeping the full metadata row visible.
- Cache `/api/issues` responses and back off GitHub-backed queue polling when GitHub API rate limits are low or exceeded, instead of repeatedly calling `gh issue list` into the limit.
- Fixed bottom toolbar overflow on mobile so the Continue-new pill no longer pushes TTS/mic/send off-screen, and widened the new-session folder input to use the full viewport width.
- Fixed the purple "spawned by" origin chip in the sidebar not reliably navigating to the parent session; the row's own click handler was racing it.
- Stopped re-polling GitHub for PRs in terminal states. MERGED pull requests are now cached permanently and CLOSED ones for a day, instead of re-checking every PR in your history every 5 minutes — this was single-handedly burning ~4,000 of the account's 5,000/hour GraphQL quota and could lock out all GitHub access with a rate-limit banner.
- Release completion now verifies the stable public download page after the appcast is published, so a failed landing-page update cannot be reported as a completed DMG release.
- Fixed sidebar conversation-list flicker by skipping full innerHTML rebuilds when only volatile time labels, live status, context percentage, or evergreen tooltips change; these are now patched in place.
- Finalized Claude replies now replace their matching stream-json preview without replaying the same text word by word.
- Fixed CCC.app hanging on a blank white window on slow internet connections — WatchTower's background git/pip calls during boot are now bounded to 20s instead of blocking the local server from starting.

## [5.24.0] - 2026-08-12

### Added
- The q2 queue board grew a **Status brief**: an AI analysis of the selected queue's open and needs-input tickets, rendered above the ticket list so commonalities are read before any single ticket. It clusters tickets that share a root cause (with clickable refs), lists the decisions the owner must make, and ends with next steps. Generated on demand by a `claude -p` sonnet-5 call (auto only on first visit or after 3+ ticket changes, 15-minute server cooldown otherwise), cached per queue with a "Last updated … · N ticket updates since" freshness line and a live elapsed timer while analyzing. The band is height-adjustable via a drag handle, collapsible per queue, and the mechanics diagram above it can fold to a one-line "In progress: #677" strip.
- The stats page opens on a new **What these numbers mean** view: one table stating, for every headline number, what it counts, whether it is a floor or a ceiling, how much to trust it, and whether it includes the maintainer's own machine. Every user count is now reported twice — with and without the maintainer — because `CCC_TELEMETRY_DEV_MODE=1` now marks the opt-in ping as well as the anonymous beacon. The view also lists the known reasons the numbers are wrong (opt-in floor, NAT collapsing distinct IPs, installs not humans, and the two counting bugs fixed on 2026-08-12).

### Changed
- The anonymous open beacon now fires **at most once per UTC day** from a running install instead of once per server boot. The old behavior measured restarts rather than usage: an install left running under launchd for a week sent zero beacons while one restart-heavy machine sent dozens, so the public anonymous count could sit *below* the opt-in count. The wire payload is unchanged (same three fields — schema, version, platform — no install id); the gate is a local `telemetry-last-open` date file, and restart-heavy machines now send strictly fewer bytes than before. The stats page relabels the tab accordingly and marks the 2026-08-12 semantics break. See `docs/telemetry.md`.

### Fixed
- Fixed a guaranteed 30-second stall on every prewarmed Claude session spawn: CCC was waiting for Claude's `system/init` event before writing the first prompt, but current Claude Code only emits `system/init` once it starts processing that prompt — so the wait always timed out. Prewarmed spawns now write immediately; measured accept time dropped from ~30.2s to ~0.1s.

## [5.23.0] - 2026-08-11

### Added
- Claude peer-registry integration: session rows now carry `bridge_session_id` (the 24-char id from `claude.ai/code/session_<id>` links and Claude-Session commit trailers), `registry_status` (Claude's own idle/busy), `registry_tmux`, and `messaging_socket_path` from `~/.claude/sessions/<pid>.json`. Sidebar search matches the bridge id, `session_<id>`, or the full claude.ai/code URL, and `/api/inject-input` accepts all three as a `session_id` alias for cross-session ask/inject.
- Added a delete button to each queue row in the Queues (q2) sidebar: an empty queue (never had a ticket) deletes with no prompt, anything with ticket history asks to confirm first.
- Sessions running inside tmux now receive injected messages via `tmux send-keys` (bracketed paste + Enter) using the pane target Claude Code registers in `~/.claude/sessions/<pid>.json` — no terminal-app window matching, no macOS Automation permission, and detached tmux sessions are reachable. Falls back to the AppleScript keystroke path on any tmux failure.

### Changed
- Changed: clicking a queue in the Queues (q2) sidebar now opens its topmost open ticket on the right, instead of falling back to the queue's learnings doc.

### Fixed
- Fixed a "needs input" GitHub-synced ticket in the Queues detail pane showing no way to respond at all; it now explains the ticket is read-only here and links to answer it on GitHub instead of silently omitting the answer box.
- Fixed "Send answer" (and Comment/Close/Reopen) in the Queues (q2) detail pane looking unresponsive on click; they now show a pending label and in-flight styling until the request completes, matching the existing Run button.
- Fixed a queue row in the Queues (q2) sidebar showing "0 open" when it actually had open tickets that were all parked (excluded from claiming by ticket type or a missing GitHub label); it now shows "N parked" instead of a misleading zero.
- Fixed "Create queue for this session" minting a new NAME-2/NAME-3 queue on every repeat click; a session now reuses the queue it already created.
- Fixed the status-rail live-worker badge running the worker id directly into the claimed ticket ref with no separator (e.g. `ccc-efbe070bCCC-805`), making the ticket # unreadable.
- Fixed the Workers-tab lane heuristic misclassifying user-renamed sessions as WatchTower workers: a `QUEUE#N`-shaped title (e.g. `CLI#1: done`) now only marks a worker when the prefix is a real WatchTower queue from `/api/queue/status`; the bare pattern remains only as a cold-start fallback before the queue list loads.

## [5.22.1] - 2026-08-11

### Fixed
- Dashboard restarts no longer sit on "No sessions yet" for ~30s. The first `/api/sessions` after a restart went from 31.9s to 7.2s: `git rev-parse` and `git worktree list` are no longer re-forked per scan (204 subprocess forks down to 110), the GitHub issue caches now survive a restart on disk and serve stale while refreshing, and the WatchTower ticket list is warmed off the request path at boot.
- A cold archive scan (first run, or after a cache-schema bump) now parses transcripts across a process pool instead of one at a time: 147s down to 56s on a 6.9 GB corpus. Set `CCC_ARCHIVE_PARALLEL=0` to force the old serial path.
- Fixed the "Send (queue if busy)" button always failing with "invalid mode" — it POSTed a `send_queue` mode the server never accepted. It now sends `mode: "send"` with a `force_queue` flag, which actually holds delivery for the next turn boundary on a live tty session as the button always claimed to do.
- Fixed WatchTower sitting on stale code for up to a day after a CCC upgrade. `brew upgrade`, a Sparkle DMG update, or a plain `git pull` relaunch previously only refreshed and restarted WatchTower on the existing once-a-day cadence; CCC's own version change now bypasses that rate limit immediately.

## [5.22.0] - 2026-08-11

### Added
- Added a Settings > Appearance toggle, "Show queue list on RHS" (off by default). Off, the rail's Queue panel replaces the multi-queue health list with a compact single-queue status strip showing auto-drain state and any live worker(s) for the currently selected queue, without needing the full ~440px flow diagram.
- Added a "Create queue for this session" button that spins up a fresh WatchTower queue scoped to the session's repo (auto-drain off, sidebar picker switched to it) and notifies the session in-conversation that a queue now exists — spelling out that auto-drain is off, the queue is for tracking topics being worked on, and tickets should be claimed before starting work so parallel threads don't collide.
- Add a browser-local Debug mode that reveals diagnostic dashboard controls and manual interrupt decisions only when enabled.
- Added an "Edit Prompt" button on the queue board's (q2) right-hand side that opens the queue's learnings doc directly — same effect as clicking the queue name in the left column, but without losing which queue/tickets you're currently looking at.
- Ticket titles are now editable in the queue detail pane (q2) — click the title to open a text box (Enter/Save to commit, Escape/Cancel to back out), matching the existing click-to-edit behavior for type/priority/readiness/value/confidence.
- Added Kimi Code, Antigravity CLI, and Codex installation + 1-click authentication to the startup engine check: missing engines now display install instructions and a `⚡ Install` button (opens Terminal/iTerm2 installer), while unauthenticated engines offer 1-click `🔑 Log in` auth.
- Added a Layout & View setting, "Show issues and queues as separate tabs" (off by default). Off, the sidebar's top-level Issues/Queues tabs are replaced by Coding/Workers — the same content, pre-filtered to that lane — so most people see fewer, more relevant tabs; on restores the original Issues/Queues tabs.
- Added support for custom nav links and local view plugins: a `~/.claude/command-center/custom-links.json` file renders extra toggle-styled chips in the sidebar next to Sessions (for personal companion dashboards, without hardcoding one-user links into the public repo); a same-origin link can render in place via a new `/view/<name>` route instead of always opening a new tab; and a `/proxy/<name>/<rest>` loopback proxy lets those view plugins render correctly inside the Mac app's WKWebView, which otherwise cancels any off-dashboard-port navigation.
- Added a drag handle to resize the queue board's reconciler activity-log band, which was previously fixed at 28%/230px max. Height persists per-browser; arrow keys and double-click-to-reset also work.
- A ticket's detail pane (Origin panel) now links directly to its queue's WatchTower learnings file so you can open and edit it in place, instead of only viewing it read-only elsewhere.
- Added an explicit "Send (queue if busy)" send mode: unlike the regular Send button, which can occasionally interrupt a busy turn, this option always defers delivery to the session's next turn boundary. It shipped first as an opt-in env-var experiment, then as a composer send-menu item, and finally got promoted to its own toolbar button next to Steer/Compact (cyan, to stay visually distinct) since it turned out to be a one-click action people reach for often rather than a rarely-used mode.
- The status rail's "Original ask" panel for a WatchTower drain worker now shows the most recently claimed/closed ticket (with a collapsible "Tickets handled this session" list), instead of staying frozen on the original queue-drain instruction it launched with — which went stale the moment the worker closed its first ticket.
- Added a "who?" button to dirty rows in the Worktrees modal that answers "which session made these uncommitted edits?" — useful in a shared main clone where several sessions share one working tree. Uses the existing evidence-ranking logic (hook writes > worktree ownership > transcript tool paths > timestamp correlation).

### Changed
- The compact single-queue status strip (shown when "Show queue list on RHS" is off) picked up the same live controls as the full health list over several follow-ups: a gear/auto-drain toggle/claim-type cycle (replacing an earlier static "Queue settings…" link), a bigger, more visible settings gear and a spelled-out "auto-drain on/off" label, a desired-workers 1x/2x/3x cycle button, and a "Learnings" link that opens the queue's WatchTower learnings file through the same shared markdown file viewer used by the Files tab.
- The Messages and Group chats filter tabs in the All-Hermes filter bar no longer show up for repos that have zero of either — they only render when there's something to filter, or when already active.
- Simplified the new-queue dialog: creating a queue used to require filling in every field. Now only Name is required — everything else lives under a collapsed "Optional settings" section.
- Relabeled the queue-scope dropdown's family-root option (e.g. "All CCC (+1)") to "CCC (+1 sub-queue)" so it visibly starts with the same name as the `<optgroup>` header directly above it — previously there was no option that actually read as the queue you were scanning for.
- "Continue in new session" and Submit+ (phone mode) — previously two always-on buttons crowding the composer — are now collapsed into a small caret dropdown next to Send, opening on click and closing on an outside click or selection.
- Clarified that the "Session interrupted" marker shown in a transcript is derived from the transcript itself, not a live hook notification, so it doesn't read as a real-time alert.
- Moved the "All" sidebar tab to the end of the tab bar (both the separate-tabs and combined-tabs layouts), and removed the duplicate nested Coding/Workers/Messages/Group-chats filter bar that showed inside the Coding or Workers tab even though that tab is already the filter.
- Sidebar rows now show a two-dot kebab menu for pin/archive/trash on hover/focus (in place of the time chip), instead of requiring a hover-only icon swap that's easy to miss and unreachable on touch; the time chip is still shown at rest, and clicking the kebab opens the actions inline.
- Moved the session title/context/token block in the right-hand status rail from above the Metadata/Files/Queue tab bar into the top of the Metadata pane's content, so the tab bar is now the first thing in the rail.
- Queue-diagram worker cards now show the first 8 hex characters of the session id on their "open" link, instead of a bare, indistinguishable "open".

### Removed
- Removed the redundant stream-json/headless/terminal process-state pill from the top breadcrumb bar — it's still shown in the pane header and sidebar rail.

### Fixed
- Fixed flickering in the bottom-left CCC activity log panel. Prewarm/kill events no longer trigger a full DOM rebuild on every event — the panel now debounces renders via `requestAnimationFrame` and prepends new lines incrementally instead of wiping `innerHTML`.
- Fixed the Annotate button (status rail and top bar) disappearing when Debug mode is off. Annotate is a general-purpose affordance, not a diagnostic one, so it now stays visible regardless of the Debug mode setting.
- Fixed Antigravity session discovery and working directory inference when prompts include pasted images or paths under `~/.claude/` or `~/.gemini/`. Previously, internal scratch paths caused `_antigravity_infer_cwd_from_candidates` to falsely attribute sessions to `~` (home directory), which resulted in the sessions being dropped from repository conversation lists and appearing stuck or missing in the UI.
- Fixed a duplicate variable declaration in `app.js` that was a hard SyntaxError — it broke parsing of the entire file, so every dashboard load hung forever on "Loading conversations…".
- Fixed the composer's context-usage pill showing 200K instead of 1M for a session already switched to the 1M-context beta, until `/context` happened to run once. The server now checks the persisted 1M override first, so the pill is correct on first render.
- Fixed every conversation popout (q2.html iframe) hanging forever on "Loading conversations…" due to a `ReferenceError` thrown before a required property shim was installed — it aborted the rest of the page's boot script, including the code that hides the loading overlay.
- Fixed startup refusing to run whenever the instance registry showed an OS-alive pid for the repo, even if that process was actually hung — under launchd's auto-restart this could turn one stuck process into an hours-long respawn-refused loop. Startup now probes the recorded port with a short-timeout HTTP request first: a peer that answers is a real duplicate and startup still refuses; a peer that doesn't answer gets reaped and startup proceeds.
- Fixed error toasts being silently swallowed for everyone without Debug mode enabled. `showOpToast` used to hide both 'info' and 'error' toasts behind Debug mode; failed dashboard actions (e.g. a failed Send) now always show an error toast, while low-priority 'info' toasts stay debug-only.
- Fixed a queued message showing the reassuring "Queued - the current turn is still running; your message will send next" even when nothing would actually deliver it — e.g. after a worker restart wipes the spawn registry and leaves the session with no recognized delivery channel. The status poll now distinguishes that stuck state from a normal in-progress turn and rewrites the bubble's text accordingly, and the retry backoff for this specific re-park case was shortened from 60s to 5s so it clears faster once a channel reappears.
- Fixed the installer (`install.sh` / `install.ps1`) killing a slow git clone after a flat 60-second timeout meant for server-startup polling — cloning now gets 600 seconds while server startup keeps 60. Also fixed both installers getting stuck or silently continuing on a failed fast-forward pull (e.g. after an upstream history rewrite) — they now detect the failure and reclone fresh instead. `.hunch/`'s local index cache is now gitignored so it can't bloat clone history again.
- Fixed two messages occasionally gluing together into one with no separator when a composer send and the terminal-queue watcher's drain both tried to type into the same terminal at the same time. Keystroke injection into a given terminal is now serialized so only one write is in flight at a time.
- The Model Advisor (fleet drift scan) now shows reasoning effort alongside the model name everywhere it lists sessions — scanned-sessions table, live recommendations, and "from → to" badges — instead of showing model with no effort, the one Model Advisor surface that was still effort-blind.
- Fixed newly created queues sometimes starting with auto-drain on even though every creation dialog defaults the toggle to off. A brand-new queue now always starts with auto-drain off; editing an existing queue still respects whatever value you submit.
- Orphaned "uncertain" queue work (created any time a worker restarts) is now swept and retired every 5 minutes instead of only at the next server restart or a manual Reconcile click — the previous startup-only sweep let a backlog build up over days.
- Fixed the queue board (q2) ticket list taking up to 5 seconds to show a ticket just filed through the on-page annotate widget — it now refreshes immediately after the annotation is saved.
- Fixed a worker card's "open" link pointing at a stale session after a worker resumed under the same worker id with a new session — the diagram's change-detection now keys on session id so it repaints instead of skipping the update.
- Fixed queue names in the sidebar's Queue-tab health rows truncating to 1-3 characters at normal rail widths — the fixed-width badge/auto-drain/claim-type chrome was crowding out the name, the one thing meant to identify the row. Rows now wrap onto a second line when needed and the name gets a guaranteed minimum width.
- Open tickets now always rank above closed ones in the queue rail — previously a closed ticket could outrank an open one that wasn't immediately claimable. Also relabeled the timeline's synthetic current-status row from a bare "Open" to "Open · unclaimed" with a tooltip clarifying it reflects current status, not a new event.
- Saving queue config (auto-drain, workers, engine) now nudges the WatchTower reconciler immediately instead of waiting for its own ~30 second tick, so turning on auto-drain no longer leaves a queue looking idle for up to half a minute.
- Fixed the Queue tab's scope picker (e.g. "All queues") leaking across sessions — picking a scope in one session's Queue tab was saved globally and silently became the default for every other session's Queue tab too. It's now keyed per-repo, so it survives a same-repo session resume but no longer overrides a different repo's own scope.
- Cleaned up queued-send toast wording: replaced the nonsensical "Still queued: HTTP 0" fallback (a literal `0` was being used in place of a real HTTP status) with an actual reason, and the steer-fallback toast now just says "Queued" instead of editorializing with an unhelpful "Steer failed; …" explanation.
- Fixed the sidebar's leading engine/cost icon disappearing at normal, comfortable sidebar widths — the hide breakpoint was tuned for a much wider rail (780px) than most people actually use. Lowered to 460px so the icon only yields its space to the session name in genuinely tight rows.
- System status chip can reach green again: the WatchTower liveness probe no longer times out against the multi-second `/api/status` aggregate, orphaned `uncertain` work is retired instead of accumulating forever, and a queue whose only open tickets are unshaped reads `backlog` instead of `stuck`.
- System status chip no longer flags "needs attention" for the routine burst of `uncertain` work every worker restart produces on its own; it only alarms once an item has survived a full sweep past the automatic retirement window and is actually stuck.
- Widened the right-hand status rail's resize-drag hit target from 12px to 18px — the visible grip stays the same size, but it's noticeably easier to grab.
- Fix session throughput cards to show cache-adjusted tokens and a $200/month plan-cost estimate.
- Fixed several places where a worker's status badge showed the wrong liveness state: released-but-still-running WatchTower workers (Q2 board, RHS "Auto: <queue>" strip, sidebar, WatchTower server card) no longer render as live/busy; a worker idle for under 30 minutes (not yet released) now gets a slow breathing indicator instead of the fast busy-spin; and the status-rail worker badge no longer keeps blinking "busy" against a ticket it already closed. The badge is now also click-to-open, jumping straight to that worker's session.
- Fixed the workspace pill (repo/branch/worktree shown in the input-context strip) going stale and staying blank after a browser tab was hidden and re-shown. It now re-fetches on tab-visibility regain, the same way the usage pill already did.

## [5.21.0] - 2026-08-10

### Added
- Global delivery-health banner fed by a new `/api/injection-health` endpoint: surfaces newly-lost WatchTower message receipts, read in-process from `receipts.json` (no `wt` subprocess). Historical losses are baselined once, ever — not per restart — so a loss that happens while CCC is down still surfaces on the next start; dismissible per-incident or all-at-once, durably acked across reloads. Active foreign-writer holds are reported by the API for tooling but intentionally not bannered — they auto-resolve the moment the foreign process exits and the queue drains.
- Status rail token headline now shows the aggregated cache-adjusted token count, with the raw `in · in cached · out` breakdown underneath.
- Show the connection-type chip (headless, stream-json, terminal, app-server, managed app-server, ACP) in the session Metadata rail, not just the pane header above the transcript.
- CCC no longer interrupts or kills a possibly-mid-turn session on its own. Automatic interrupt paths (Codex stalled-turn recovery, the idle reaper hitting a session with a tool still running) now file an approval ask, surfaced as a dashboard banner ("CCC wants to interrupt this session. Approve?") with Approve/Dismiss.
- The combined throughput chart now draws a Kimi quota-utilization line (purple) alongside the Claude and Codex series, so all three engines' weekly burn curves are visible in one view.
- Add 1D, 2D, and 7D cache-adjusted session ranking to the throughput sidebar.

### Changed
- Devin CLI sessions now resolve their git repo from `working_directory` and group under the correct project/repo folder, matching other CLI engines. Unbound Devin cloud sessions stay in their own "Devin" bucket and are no longer shown in repo-only views unless pinned to that repo.
- Mobile: condensed the chrome above and below the conversation list so many more conversations fit on a phone screen — the new-session/search/group-chat controls collapse to a single line (group-chat label shortens to "+ Group"), the "Last updated · check for updates" header line hides on phones, the tab bars and throughput strip lose padding, and the footer pills collapse into one horizontally-scrollable line instead of three wrapped rows.

### Fixed
- Fixed CCC silently holding a message forever when a live WatchTower-tracked worker session had no channel CCC recognized as its own (a "foreign live writer" — CCC didn't spawn it, so the existing fork guard would neither deliver nor fail loudly). CCC now recognizes a live WT worker's FIFO in-process (reading `workers.json` directly, zero subprocess) and delivers through it before falling back to the hold, wired into both the watcher's hold gate and the inject fork guard; a write failure (ENXIO, no reader) still falls back to the existing hold, never to a parallel `claude --resume`. A hold that persists past two consecutive watcher ticks (~5-10s) now logs an actionable incident instead of staying invisible, and the queue's user-facing note stops claiming the message "sends when it finishes" for a headless worker that never will.
- Fixed the Codex session pill always showing "exec" even while CCC was actively driving it through the shared worker-owned app-server — the per-session status endpoint was checking the dashboard's own (always-empty) app-server handle instead of asking the worker that actually owns it.
- Fixed duplicate Codex resume entries: identical injected text (e.g. a verifier report) is now queued only once per session, preventing repeated re-injection when delivery confirmation is slow.
- Conversation list no longer flickers between a stale and fresh session set: the 5-minute PR-hydrate pass now grafts PR/branch/worktree enrichment onto the current rows instead of wholesale-replacing them with the older `include_prs` cache variant, which made sessions vanish (and counts/context % regress) until the next base poll.
- Fixed Devin CLI conversations taking a long time to load by adding an incremental parse cache (only newly appended SQLite rows are parsed on refresh) and batching the first-message lookup for the session list.
- Fixed Devin/GLM sessions not auto-pushing queued follow-up messages after the assistant ended its turn. The dashboard now routes Devin CLI injects locally and waits for running Devin resume spawns before draining the resume queue.
- Kimi `/goal` compatibility prompts now tell the model it can use `UpdateGoal` to clear or complete the goal and the `compact-to-queue` skill when context is full, instead of relying on CLI-only `/goal clear` or `/compact` that the agent cannot invoke.
- Kimi sessions no longer wedge their message queue forever after a mid-turn crash or worker restart: a wire tail quiet for 10+ minutes with no terminal event is now treated as a dead turn, so queued messages auto-send instead of waiting on a turn that will never finish.
- Mobile: the Back button is no longer hidden underneath the stuck-session banner, which wraps to several lines on a phone and used to land right on top of the conversation toolbar.
- Mobile: opening a conversation no longer freezes the UI for seconds. The first window is 120 transcript lines instead of 400 (Load earlier pages the rest), offscreen list rows skip layout, and repo ship status is fetched only for headers you actually scroll to. Worst main-thread block on open dropped from 2476ms to 395ms, and on Back from 978ms to 221ms.
- Mobile: the sidebar scrolls as one surface instead of trapping your finger in three separate panels (Current sessions, Project tree, Triggered workers) that each captured the scroll and could not chain out to the page.
- Fixed mobile new-session composer overflow: engine/model/effort selectors now scroll horizontally instead of pushing the send/mic/tts buttons off-screen, and spawn selects are forced to 16px on mobile to prevent iOS auto-zoom.
- Restored the missing Codex app-server state indicator below the composer (right-hand side): it now shows whether Codex is connected to the managed app-server, CCC app-server, or exec fallback. Also mirrored the top breadcrumb process-status pill into the conversation pane header for split/popout views.
- Fixed trashed/archived sessions resurrecting in the session list for up to a few minutes after the click: the ?all=1 cold-serve fallback served the persisted snapshot's pre-mutation lifecycle flags; it now re-stamps archived/trashed from the lifecycle sidecars before responding.

## [5.20.2] - 2026-08-07

### Fixed
- Fixed interrupt event deduplication: durable seed from the resume ledger at startup, emit-on-cache-hit for transcripts cached by the archive worker, 48h freshness cutoff on all sinks, and a unified `_emit_interrupt_event` helper with a standardized `startswith` predicate. Duplicate interrupt toasts and ledger entries after restart are eliminated.

## [5.20.1] - 2026-08-07

### Fixed
- Fixed the dashboard wrongly reporting "WatchTower is not installed" (and disabling queue features) on machines where WatchTower installed fine via `pip install --user` but its `wt` binary landed off PATH — CCC now also checks the interpreter's own user-scripts directory before giving up.

## [5.20.0] - 2026-08-07

### Added
- Devin is now a fully spawnable engine alongside Claude, Codex, Cursor, and the rest. The local `devin` CLI is spawned headless via `devin -p` (one-shot, like gemini/cursor), sessions are discovered from its SQLite DB, transcripts are parsed from `message_nodes`, and resume works via `devin --resume <id> -p`. Cloud API sessions (`devin-` prefix) remain read-only; local CLI sessions use the `devincli-` prefix.
- Added Devin engine support: sessions from the Devin API (set DEVIN_API_KEY) now appear in the session board and archive with transcripts (read-only).
- Q2 can now open a sanitized queue/worker diagnostic in the existing bug-report window for review and send that exact text privately in one final click.
- Add a per-repository new-session button to conversation sidebar headers.

### Changed
- Reasoning effort is now a first-class knob everywhere engine and model already were: pick it in the composer, the cold-start launcher, Flow, the kanban run button, spawn defaults, and queue workers, and read it back on any row that shows a session's engine and model. Claude sessions honour it on a fresh spawn for the first time (previously it only applied on resume), and each engine offers exactly the levels it accepts instead of one hardcoded list.
- Group chat messages now show L-number labels, and participant cards link to each member's last pinged message.
- Hid synthesized open-PR rows from the All session list — mixed into sessions they read as sessions. Real sessions still show their PR state badges.
- Q2 now explains how long an unassigned WatchTower worker has been idle, keeps normal warm-idle workers neutral, and highlights workers that remain live past the normal release window.

### Fixed
- Fixed new Kimi/GLM sessions flickering out of the sidebar for ~30 seconds after spawn by overlaying in-memory ACP sessions onto the cached `/api/conversations/list` snapshot until the next archive refresh completes.
- Claude conversations now always show a dollar cost beside their total tokens, including zero weekly allocation and API-equivalent fallback states.
- Fixed queued Codex messages remaining visible in the composer tray after they had already been delivered to the conversation and the agent was responding.
- Fixed conversation composer alignment for right-to-left prompts.
- Added token-based dollar cost estimates for Codex and Kimi sessions, while keeping session usage refreshes stable and limited to visible conversations.
- Devin conversation panes no longer offer a reply composer that fails with `repo_required` — the input is blocked with a pointer to reply at app.devin.ai (Devin is read-only in CCC).
- Reduced idle CPU and memory use by making WebKit status cues settle, suspending hidden diagnostics, coalescing process/repository observations, isolating archive refreshes in short-lived low-priority processes, avoiding duplicated and thousands-row sidebar payloads, bounding slow background status probes so conversation rows open first, and retiring resumable idle headless workers after one hour instead of three.
- Fixed "[Request interrupted by user]" events going undetected when nobody was actively watching the session — interrupt detection now runs on transcript scan, not just the SSE stream poller.
- Fixed the All-sessions engine filter so its model buttons remain clickable after archive refreshes.
- Fixed the new-session object picker so it lists all objects and prioritizes ones associated with the chosen repository.
- Fixed collapsed project groups in All sessions so contained agent clusters collapse with the project.
- Fixed reopened queue tickets appearing as in progress when their old worker was still live.
- Primary conversation composer now automatically aligns right-to-left prompts correctly.
- Fixed a race where a headless spawn could be retired while Claude was still thinking (prompt written, no output yet), producing a spurious "[Request interrupted by user]" and leaving the session stuck with no response.
- Fixed the "Sending…/🧠 Thinking…" age counter freezing at "0s" for the whole spawn when the CCC window was backgrounded or occluded while a new session started.
- The in-app updater and maintenance restarts now show their progress overlay
above the originating modal instead of appearing stuck on a disabled button.
- Kept session token and cost values stable while refreshing, and stopped usage scans for hidden conversations and browser tabs.
- Fixed WatchTower's agent skills (the `wt` queue commands) not being installed/resynced on machines that installed WatchTower before those skills existed — CCC now resyncs them on every launch, not just on first-ever setup.
- Worker-only restarts no longer wedge every later send: the queue drain that `/api/restart/worker` sets before kickstart is now lifted as soon as the restarted worker is healthy (previously a `worker-restart:` drain had no releaser anywhere, so messages parked in "Queued: the session is busy" forever). Dashboard startup and worker boot also clear leaked restart drains as a safety net.
- A paused control-plane dispatch queue now shows a global amber banner ("Dispatch paused — new sends are queuing, not sending") with the drain reason, a **Resume dispatch** button, and a **Details** link into Settings → Maintenance — previously a stuck drain was invisible outside the Maintenance panel.

## [5.19.1] - 2026-08-03

### Fixed
- Fixed clean installs of v5.19.0 crashing because the OpenCode adapter was missing from the release, hardened release preflight to reject untracked files, and restored Codex app-server recycling after verified false misses.

## [5.19.0] - 2026-08-03

### Added
- Conversation rows now glow briefly when their agent finishes a turn.
- The pending-session pane now shows the live spawn timeline while you wait (process started → prompt written → session initialized → first stream event), refreshed every 2s from the same data as the post-completion "Session start" banner — no more staring at a blank conversation during cold launches.
- Add a configurable monthly Claude plan setting for weekly per-session subscription cost estimates.
- OpenCode is now a seventh supported engine: spawn, monitor, and ingest OpenCode sessions alongside Claude, Codex, Cursor, Antigravity, Kilo Code, and Kimi Code, with its own curated model list (claude-sonnet-4-5, claude-opus-4-1, gpt-5) and engine iconography.
- Added gentle audible feedback when the open session finishes a turn or goes idle; toggle on/off via the new sound/mute button in the footer.
- Add a Release control to queue worker cards that requeues their active ticket.

### Changed
- The Claude model picker now offers only the latest model of each tier (fable-5, opus-5, sonnet-5, haiku-4-5) instead of every historical version the Anthropic overview catalog lists (opus-4-8/4-7/4-6, sonnet-4-8/4-6, dated haiku aliases). Cross-engine ids observed in sessions (gemini-*, gpt-*) and router sentinels like `<synthetic>` no longer pollute the Claude menu. Other versions remain reachable via "Other…".
- New Claude sessions now reserve the selected CLI environment while the composer
is open, acknowledge with a durable session ID immediately, and stream generated
text into the selected placeholder before the canonical transcript row lands.
The startup timeline and Puppeteer benchmark expose end-to-end acknowledgement,
engine, and first-visible-paint timings.
- Conversation pane headers now keep Annotate as a compact icon and group Clear, Replay, and Verbose under a three-dot menu.
- New CCC installs show the last seven days in Active and All sessions by default; the selected window remains shared and persistent.

### Removed
- Removed the automatic "Report a problem" popup that fired whenever a new session hadn't registered within 30s. It interrupted whatever you were doing and almost never led anywhere useful; slow spawns still get the visible placeholder card and a toast, and the popup may return once spawn registration is better understood.

### Fixed
- Sidebar no longer sticks on the "Archive loaded" checklist forever: the archive list fetch now has a 45s timeout (a wedged request previously hung every caller that deduped onto it), and the stuck-render recovery retries on a slow cadence instead of giving up after one attempt.
- Sidebar archive recovery no longer gives up permanently: an occluded window (another Space, display asleep) clamps timers to ~1/min, so the 10-minute stuck-retry budget used to drain while nobody was looking — the user returned to a "Loading archive…" the page had abandoned hours earlier. Recovery now re-arms with a fresh budget whenever the window becomes visible. Archive boot also logs breadcrumbs to the server log (`[ARCHIVE-DIAG]` in `service.out.log`) so future wedges name themselves.
- Sidebar list polls no longer stall for seconds on large session archives: a synchronous cache refresh that outruns its time budget now falls back to the background refresh.
- Claude sessions now fall back to a normal launch and offer an execution-worker restart when an older worker cannot use fast launch.
- Fresh conversations no longer show a spurious "Load earlier messages" banner: transcripts open with non-rendered records (title/system lines), so the first visible event often sits at JSONL line 3+ and `truncated_before` fired even when the whole file was already loaded. The banner now only appears when the window genuinely excludes earlier content.
- The native Mac app no longer registers the PWA service worker (and unregisters any leftover one on load): when the SW thread wedged in WKWebView, every dashboard fetch silently died and the sidebar sat on "Loading archive…" forever. Browsers and installed PWAs keep the service worker. Page JS errors are now mirrored to the server log (`/api/client-log`) so WKWebView failures are visible without devtools.
- The "Sending…/Thinking…" age counter finally counts: the 1s ticker stopped itself whenever it fired during the milliseconds the indicator element was destroyed by a re-render, resetting the start time — so it showed `0s` forever. The ticker now tolerates brief absences and only stops on a sustained (~10s) removal. The live spawn timeline in the pending pane now actually appears too: it read the session id once at render time (always empty pre-response) instead of lazily per tick.
- Hide Conversation presentation controls by default and make them opt-in from Settings.
- New sessions land on the live conversation as soon as the session registers (~10-15s) instead of waiting for the archive row (~31s): once the engine store confirms the session exists, the placeholder resolves immediately and the pane rebinds; the canonical archive row still swaps in when the corpus scan catches up.
- The spawn landing no longer paints early events twice: the pending view's user bubble and any in-flight stream bubble render the same lines the canonical transcript is about to deliver, and neither carries the keys the transcript dedup uses. They're dropped at rebind (the live stream re-paints new deltas itself). The "Sending…/Thinking…" age counter is also seeded with the current age on every recreation, so spawn-time re-renders no longer flash it back to `0s` between ticks.
- New sessions now land you on the live conversation and update the list immediately. While a `spawning-*` placeholder was selected, the sidebar's render-pause guard deferred every render — including the one that reconciles the placeholder into the real session — so the row never appeared and the pane never jumped until a manual reload. Renders now proceed while a spawn is pending (the pause exists for typing/find-in-page, which a pending spawn is not).
- New Claude sessions no longer end in the "Session did not register within 30s" ghost placeholder. The post-spawn chase now polls the cheap `/api/session/landed` probe (engine-store direct) instead of forcing the full 8MB archive list every few seconds against a deadline that healthy cold spawns routinely miss. Measured: a cold spawn lands in ~9s while its archive row takes ~31s to appear — previously a guaranteed false failure. Failure is only declared after 3 minutes of the session never landing at all.
- New sessions now actually use the fast landing path: the spawn watcher read `expected_session_id` once at arm time — before the POST response arrived — so it silently skipped the cheap `/api/session/landed` probe and fell back to hammering full archive refreshes until the canonical row appeared (~12-30s). The card is now read lazily each tick; measured expectation is a pane landing at ~5s on warm spawns. Also fixed the pending-pane "Sending…" age counter freezing at `0s` (the indicator element is recreated on every placeholder re-render and the start time reset with it; it now survives while the conversation is unchanged).
- Stale 200k-token sessions now offer the cache-aware “Continue new” action.
- Fixed stale persistent workers continuing to run old `server.py` code when a change did not bump `__version__`; `run.sh` now restarts the worker when the loaded `server.py` content hash differs from the repo file.

## [5.18.0] - 2026-07-31

### Added
- Added a Group chats lane to the All sidebar view, keeping cross-repo chats out of Coding.
- Object groups in the Current sessions list can now be collapsed and expanded, with the state remembered per group across reloads.
- Conversation popout gains a labeled "Show side panel" button when the side rail is collapsed, so the restore control isn't hidden behind an icon-only edge chevron.
- Add an ALL queues inbox for globally triaging non-closed tickets and live workers.
- Added an Annotate control to the q2 queue view that files element feedback to the CCC WatchTower queue.
- Show the selected WatchTower queue's learnings in the Q2 detail pane, with an action to open the source file for editing.
- Select text in a session transcript to add an annotation — a "+" appears near the selection, the note stays visible inline, and a short reference is inserted into the composer.

### Changed
- Make per-turn cache misses explicit with a high-contrast uncached-token callout.
- Only flag a per-turn cache miss when the uncached share exceeds 70% of total input, so a 99%-cached turn no longer reads as CACHE MISS.
- History search results now identify whether they matched the local or semantic history index.

### Removed
- Removed the retired Queue-first board; the normal queue tools and `q2` remain available.

### Fixed
- Activity-log timestamps now display in your local timezone.
- Strip Conductor's injected `<system_instruction>` wrapper from session names across every engine, not just Codex — Conductor-launched Claude Code sessions were showing the wrapper as their title.
- Fixed the branch chip showing the launch-time branch (e.g. "main") for sessions that switched into a worktree via the native EnterWorktree tool instead of a shell `cd` — it now resolves the real worktree/branch.
- Fixed group-chat wake-status rows accumulating when a participant uses a non-UUID session identifier.
- Group-chat participants remain visible in Current sessions even when they were previously recorded as WatchTower workers.
- Fixed the Group chats lane showing unrelated session Trash entries.
- ESC now interrupts live Claude headless sessions identified by the session registry.
- Fixed recent paused group chats being omitted from the sidebar and All view.
- Moved the conversation pop-out action to the right-hand status-rail top bar, where it stays visible and labeled.
- Fixed the Queues board so it is usable on phones with swipeable master/detail panes.
- Added explicit Back controls for phone navigation between Q2 queues, ticket lists, and ticket details.
- Q2 annotations now visibly target selected elements and save CCC-native context.
- Show Queue 2 ticket status names beside their colored dots.
- Fixed seven-day Group chats views omitting recent paused and closed chats.
- Allow the Throughput session sidebar to expand beyond its initial 20-session summary.
- Let the throughput sidebar expand beyond its top 20 sessions so recent lower-volume sessions remain accessible.

## [5.17.1] - 2026-07-28

### Fixed
- Ships the server-status chip UI. Its backend endpoint went out in 5.17.0 without the frontend that renders it, so the sidebar still showed the old separate WatchTower and Worker badges.

## [5.17.0] - 2026-07-28

### Added
- **Automatic bug reports for spawn stalls.** When a new session fails to
register within 30 seconds, CCC opens a pre-filled bug report for review.
The Report a bug modal also gains a private-email destination (pre-filled
draft to the maintainer, nothing posted publicly — the default), a public
GitHub-issue option, optional name/contact fields, and a live "exactly what
will be sent" preview. Auto-open can be disabled via a "don't show this
automatically again" checkbox.
- Show an `[EMPTY]` chip beside conversation rows that have no transcript messages.
- Restart controls in Settings → Maintenance → System status: restart the execution worker or both services, not just the dashboard. After new code lands, **Restart all** is the one you want — a `server.py` change runs in both processes, and restarting only the dashboard leaves the old code live in the worker.
- Added session start timing stats to the conversation — a collapsed panel showing how long each stage of a spawn took (engine thread creation, turn accepted, transcript written to disk, row visible in the sidebar, first paint). Turn it off with `CCC_SPAWN_STATS=0` or `localStorage["ccc-spawn-stats"]="0"`.

### Changed
- Codex sessions now start about 15x faster — a warm spawn returns in ~0.3s instead of ~7s. Naming the thread and confirming the prompt landed both moved off the critical path into a background step, so the session appears as soon as Codex has the work rather than after two diagnostics finish. The confirmation also got a realistic window, so it now reports accurately instead of almost always timing out.
- One **STATUS** chip in the sidebar header replaces the separate WatchTower and Worker badges. It rolls up the dashboard, the execution worker and the WatchTower queue server into a single red / yellow / green verdict, and clicking it opens a rebuilt System status panel: per-service start time, pid / version / port, what a restart would actually cost right now, an inline queue list, and a Restart button on every row. A service that keeps dying under launchd KeepAlive is called out ("started 4 times in the last 10 minutes") instead of reading as healthy. The dashboard Restart arms with a five second Undo rather than firing on the click. Settings > Maintenance gains a **Restart worker** button that shares the panel's lock, so two restarts can never overlap. Backed by one new read endpoint, `GET /api/system/services`, with the WatchTower API probe cached off the request thread so a degraded queue server no longer costs 0.8s of a handler thread per poll.
- Rewrote the update modal's warning in plain language: clicking Update now runs the safety check automatically, downloads the new code, and restarts the dashboard and worker with no commands to run; a failed check changes nothing and shows the reason. It also points at Settings → Maintenance → Restart dashboard for a restart without updating.

### Fixed
- Fixed a freshly spawned Codex session showing an empty pane for ~15s. CCC renders the transcript from the engine's rollout file, which does not carry your message until well after the turn starts; the prompt now echoes immediately from what CCC already holds.
- Fixed a Codex session keeping a stale name after Codex renamed the thread. Codex names a thread a few seconds after the session starts and stores that name in its own database, which the list cache does not watch (its timestamp changes on every write from any live session, so watching it would force a full rebuild constantly). The name is now re-read at serve time instead, from one cached lookup shared by the whole list.
- Fixed a new Codex session taking up to a minute to show up in the session list. Codex nests its transcripts by date, so a brand new thread reached the list cache only as a directory timestamp change, which was treated as "cannot tell what changed, rebuild everything". Full rebuilds are deliberately kept off the request path, so the row could not appear until a background rebuild finished and a later poll picked it up: measured at 49.6s on a loaded machine. Codex now rebuilds only its own rows for that case, the way the Hermes engine already did, and the row shows up in about 5s. The post-spawn refresh also stopped re-fetching the entire session corpus every 1.5s to look for one new row; it polls a small probe instead and does the expensive refresh once, when there is something new to show.
- Fixed Codex sessions missing from the session list — new threads could sit in "spawning" indefinitely and then vanish, and existing Codex sessions appeared only after a UI reload. The list cache was gated on `~/.codex/sessions`, but Codex nests transcripts by date, so that directory's mtime never moved when a session was created. Codex-heavy users saw it worst, since the cache only refreshed when unrelated Claude activity happened to invalidate it.
- Fixed a just-spawned session briefly showing as `(untitled)` with an `[EMPTY]` chip. Rows now reach the list before the engine has written a transcript, so both labels were accurate about the file and wrong about what was happening. The row borrows the prompt CCC already sent as its name until the engine's own title arrives. The `[EMPTY]` chip is suppressed for the first two minutes after a spawn rather than being faked away, so a session that really was created and never used still shows it.

## [5.16.0] - 2026-07-28

### Added
- Added a System status modal (Settings → Maintenance → System status): live state for every background process CCC runs — dashboard, execution worker (pid + loaded server version), WatchTower daemon, and the Codex app-server (new `/api/system/app-server` endpoint) — with restart guidance for each and an explainer of what WEDGED means and what it impacts.
- The in-app "Update now" flow now restarts a stale execution worker too: `/api/self-update` re-execs the dashboard directly, which bypassed the run.sh worker-version gate, so it now performs the same stale-worker check (kickstart via launchd, or kill+respawn on install paths without a worker service). The update modal notes that queued work may need one Reconcile click.

### Changed
- The update experience is now prominent: when the dashboard detects a newer release, the update modal opens itself once per new version (suppressed per version via localStorage, and skipped while the First Flight tour owns first-run) instead of relying on the user noticing the topbar pill. The pill and manual click-to-open are unchanged, and dismissal no longer nags on every load.
- The update promo experience is now prominent: the update modal includes a "What's in this update" section with the newest curated feature promos and a "See all new features" jump into the full What's New modal; after a successful in-app update the What's New modal opens instead of just a toast; and WHATS_NEW_FEATURES gains an entry for the Codex liveness fix, automatic worker restarts on upgrade, and the System status modal.

## [5.15.0] - 2026-07-27

### Added
- Added a "Log" button to the session status rail opening an in-app viewer for CCC's unified spawn/inject/kill/app-server activity log, with a This-session/All toggle.
- The cold-session composer now warns on large, stale Kimi sessions and offers "Continue new" to avoid reloading a cold context. Codex and Claude behavior is unchanged.
- Added signal-driven repo suggestions on the new-session page. Quick chips and the repo gallery are now ranked by recent usage (sessions, turns, and tokens over 7/30 days) and grouped into Production and Development & test folders.

### Changed
- Switched the project license from MIT to the source-available Claude Command Center Software License: free for non-commercial use, commercial use by permission. Code stays readable; releases before 2026-07-28 remain MIT (see LICENSE-MIT and NOTICE).
- Redesigned the mobile (≤600px) sidebar header: the full "Command Center" title now fits (subtitle/version text hidden on phones), the action icons overlay top-right instead of squeezing the brand, WatchTower + Worker badges share one truncating row, the "+ New Group chat" row wraps to its own full-width line instead of clipping mid-label, and the throughput strip side-scrolls instead of overflowing.

### Fixed
- Kimi and other ACP conversation replays now preserve complete long assistant replies.
- Fixed transcript touch-scrolling on phones. Two culprits: the First Flight tour could auto-start mid-session on small viewports, and its fixed welcome card swallowed every drag gesture over the conversation (it no longer auto-starts ≤1200px; the Settings tour button still works); and scroll-up drags inside the 80px bottom tolerance snapped straight back to the tail on the next content update — a deliberate upward scroll now unpins immediately, which matters most with the on-screen keyboard open and only ~250px of visible transcript.
- Fixed Sparkle in-app updates hanging forever at "Updating…": the installer progress agent's request for the host app to terminate never landed (host stayed healthy-idle, agent waited indefinitely, and quitting the app manually made the install complete instantly — reproduced on two version pairs). The app now terminates itself when Sparkle reports the install is starting (`updater(_:willInstallUpdate:)` → `NSApp.terminate`), letting the staged install proceed. Residual known issue: the app does not auto-relaunch after the install completes.
- Keep recently closed tickets visible on the standalone Queues page.
- Fixed user message bubbles in WebUI-spawned sessions using the "stitch" conversation background: the text was wrapped in a second inner card capped at 78% width, leaving a dead band inside the bubble — the message now fills the whole bubble.

## [5.14.0] - 2026-07-27

### Added
- Added a duplicate-repo instance guard: on startup the dashboard now checks the peer registry for another *live* CCC server whose git common-dir matches its own (identical across worktrees of one repo) and refuses to start, printing the offending pid/install path/port. This catches the "forgotten `python3 server.py` from a worktree" case — observed as a day-old instance leaking app-server children and writing into the shared activity log — while leaving legitimate multi-repo peers untouched. Override with `CCC_ALLOW_DUPLICATE_REPO=1` or `CCC_EPHEMERAL=1` for intentional second instances. Registry entries now record `repo_common_dir`, and stale entries held by recycled pids are verified by argv before being treated as duplicates.
- Add an Annotate control to the queue-first view so UI feedback can be captured without returning to sessions.
- Worker upgrades now actually take effect: `run.sh` compares the persistent worker's loaded `server.py` version (new `server_version` field in the worker health response) against the repo on every launch and kickstarts the worker when they differ. Previously the "never restart a healthy worker" policy meant code fixes in worker-owned paths (like the Codex app-server liveness probe) never reached upgrading users until a crash or reboot. Queued work from the restarted worker shows as "needs reconciliation" and is reclaimed with one click in Settings → Maintenance.

### Fixed
- Keep Coding, Workers, and Messages selectable while filtering All sessions by Claude, Codex, or Kimi.
- Fixed the Codex app-server WEDGED-and-respawn churn (up to every ~45s). Root cause, confirmed by full-lifecycle tracing: the liveness probe treated any reply without a `"jsonrpc"` envelope key as fake — but this app-server omits that key from responses, so every probe "failed" in ~0.5s on a perfectly healthy server, and each WEDGED replacement needlessly killed the app-server (and any live turn on it). The probe now accepts any genuine reply (`result`, or a protocol-level `error` without the synthetic `fallback` marker). Supporting hardening from the same investigation: any recent channel traffic now counts as proof of life (probe skipped entirely), a failed probe defers replacement while a tracked turn shows fresh activity, `_log_activity`'s per-call `mkdir` is cached, liveness logging no longer runs under `_CODEX_APP_SERVER_LOCK`, and a permanent JSONL firehose (`logs/app-server-trace.log`) traces every probe stage, request, reader event, and liveness decision.
- Throughput page: the Codex weekly burn chart no longer collapses to the raw 14-day view when a refresh lands while the Codex usage snapshot is stale; the chart now shows 7 days of history and at most 2 days of forecast; the selected engine tab survives reloads; and the 48h zoom (+) switches to 1-hour columns.
- Add a separate configurable reasoning-effort default for WatchTower workers.

## [5.13.0] - 2026-07-27

### Added
- Add icon-only Claude, Codex, and Kimi filters to the All sessions toolbar.
- Gentle "Star on GitHub" nudge bar: appears after the dashboard has been opened on three distinct days, never alongside the telemetry prompt, with Maybe later (14-day snooze) and Don't ask again options.
- Kimi sessions now accept `/goal <objective>` and bare `/goal` through CCC, translating them to Kimi's native durable goal tools instead of returning “Unknown ACP command.”
- Show each session's recorded origin in sidebar metadata, including its parent session, CCC, the user, or an honest unknown-root state.
- Show each session's recorded origin in sidebar metadata, including its parent session, CCC, the user, or an honest unknown-root state.

### Fixed
- Fixed wedged Codex app-server surviving for hours: the liveness probe only checks that `thread/list` answers, so a half-dead child that fails every `thread/resume`/`turn/start` stayed "warm". CCC now verifies "thread not found" errors against the on-disk rollout — 3 consecutive false misses for threads that provably exist recycles the app-server child.
- Fixed Codex spawn failing with "Spawn failed: thread not found" when the app-server accepts a new thread but cannot run its first turn — after reattach + recreate recovery is exhausted, spawns now fall back to the one-shot `codex exec` path instead of rejecting the submission.
- Preserve literal `<ccc-kimi-goal>` text in Kimi prompts when conversations replay.
- Preserve Kimi prompts rejected by remote-busy races through a durable, cross-process-safe retry handoff without overwriting other queued input.
- Keep inline code in its original sentence order while new assistant text reveals word by word.

## [5.12.0] - 2026-07-26

### Changed
- **One ▶ per ticket in the Queue panel.** The old Run / Drain-once pair is now a single "run this ticket" button: it marks the ticket run-requested and WatchTower's reconciler spawns the worker, so several presses run one after another inside the queue's worker budget instead of each starting its own worker, the mark survives a reload, and pressing ▶ again while a ticket is still queued cancels it. Rows now show `queued to run` as a real state, which retires the "Starting worker…" spinner that could latch forever and hide the button, and the toast that said "Running" when nothing had started.

### Removed
- Removed the Open asks sidebar section and its Settings option.

### Fixed
- Moved Car Mode access out of the session toolbar and into Settings.
- Keep queue drain controls in their requested state with a spinner while a change is saving, even if queue health refreshes in the meantime.
- Stop Continue New Codex handoffs from leaving ghost pending sessions when no durable child registers.
- **GitHub-backed queues refresh on the board within 5s** (was 20s). WatchTower's list now revalidates with an ETag, so an unchanged poll is a conditional request that costs nothing against the GitHub rate limit — polling four times as often uses less quota than before.
- Make recent WatchTower worker chips open their Codex conversations.
- Make the queue-first board's Sessions exit and pinned-default unpin control explicit.
- **"Check for updates" now updates WatchTower too.** The in-app updater used
to fetch and reset CCC's own checkout and stop there, leaving the queue engine
— the thing that dispatches workers — on whatever revision it was installed
at. It now runs the shared `scripts/install-watchtower.sh`, bounces the
WatchTower daemon (`wt stop && wt start`, without which the freshly-pulled
code sits on disk while the old modules keep running), and then restarts CCC
as before. If `wt workers` shows anyone still working, the daemon restart is
deferred rather than killing an agent mid-ticket, and the response says so.
The pre-flight refusals on a dirty tree or a non-`main` branch are unchanged.
- Preserve the master transcript's scroll position when switching to and from subagent tabs.
- Text-to-speech now strips Markdown and angle-bracket placeholders, reads long
replies in bounded segments, and skips a failed segment with a small notice
instead of silently stopping the rest of the reply.
- Queue rows claimed only by an arbitrary worker label now use a hollow amber
status marker with a “liveness unverified” tooltip, rather than looking either
unclaimed or falsely active.
- **WatchTower is now actually installed on every path.** One shared
`scripts/install-watchtower.sh` owns the chain — existing local checkout,
then a shallow clone at `~/.ccc/watchtower`, then a source tarball, and only
as a last resort the lagging `watchtower-cli` release on PyPI — installing
into the same interpreter that runs `server.py` and finishing with `wt start`
so the daemon survives reboot. `run.sh` and `scripts/install.sh` both call it,
so Homebrew, the DMG, Docker and a plain `git clone` get the same result as a
`curl` install. The CCC-managed clone fast-forwards at most once a day; a
checkout of your own is never pulled, only reported when it falls behind.
- Replace the blocking automatic What's New startup modal with a compact, dismissible version badge so the first dashboard interaction after an update is never swallowed.
- The execution-worker badge now shows the worker's last restart date and time
instead of an ambiguous job-review count. Offline and paused states still take
priority, and longer status labels stay on one line.

## [5.11.3] - 2026-07-26

### Fixed
- **A new GitHub issue reaches the queue board in ~20s instead of needing a
browser reload.** GitHub-backed queues keep their tickets in GitHub Issues, so
they never touch the local ticket store the queue-events SSE watches. The cover
for that was a blind 60s beat — but a beat only tells the client to refetch, and
`/api/queue/list` is stale-while-revalidate, so the first refetch after a remote
change served the old list and merely scheduled a rebuild. The new issue did not
surface until the next beat, putting it up to ~2 minutes away and making a
manual reload look like the only thing that worked.

The stream now polls deliberately instead of beating blindly: while a board has
the SSE open, a watcher forces a remote refresh every 20s, writes the result
into the memo `/api/queue/list` serves, and bumps a version counter only when
the ticket set really changed. The SSE folds that counter into its change
detection, so a push now means "something is new and it is already warm" — the
client's refetch returns fresh rows on the first try. Cost is bounded by
subscribers, not tabs: one `gh issue list` per interval while a board is open,
and none at all when every board is closed.
- **Plan-to-fleet import preview now shows where each ticket came from.** `wt
import` emits the source anchor and the dependency edge as indented
continuation lines rather than inline in parentheses, so the preview was
parsing both away and rendering a bare title. The parser accepts both shapes,
and a preview row now shows `after: <title>` for a dependency alongside the
`plan.md#L8-L12` anchor. New: `docs/plan-to-fleet.md`, the end-to-end guide.
- **WatchTower now actually installs with CCC.** The README said WatchTower
shipped "installed by default as CCC's queue engine", but the installer only
probed for a WatchTower checkout you already had at `~/Apps/watchtower` or
`~/dev/watchtower` — every other user silently fell through to the built-in
fallback engine, which files tickets but never dispatches a worker, cannot
import a plan, and issues no delivery receipts. Homebrew, the DMG, and Docker
never even ran the probe.

The installers now fetch WatchTower for real (git clone to `~/.ccc/watchtower`,
installed editable so a later pull upgrades in place; `watchtower-cli` on PyPI
as the fallback), and `run.sh` bootstraps it on first launch — so every install
path ends up with it, not just the two that already had a dev checkout. It
installs into the same interpreter that runs `server.py`, and survives PEP 668
interpreters and virtualenvs. Needs Python 3.11+; on anything older CCC says so
once and stays on the fallback. `CCC_SKIP_WATCHTOWER=1` opts out.

## [5.11.2] - 2026-07-26

### Fixed
- Fixed annotation-created tickets using a generic page title instead of the annotator's note.
- Codex resume no longer fails with "Codex CLI not found" when the CLI is a standalone install in `~/.local/bin` (or another user bin dir) and CCC's engine worker runs under launchd's minimal PATH; resolution also skips stale `codex` symlinks left behind by a deleted Codex.app.
- Fixed the Codex throughput chart so its pre-reset quota progression is visible.
- Restored the zero-based quota progression immediately before a throughput chart reset.
- Preserve sessions in All when a linked pull request's status is temporarily unavailable.
- Fixed the persistent worker wedging after a few hours of use. Every work-ledger call leaked a SQLite descriptor, and once the worker hit its file-descriptor limit it accepted connections and closed them unread - resume, inject and spawn all failed silently, and restarting the worker from Settings reported "persistent worker did not become ready" forever. Ledger connections now close, the worker raises its own descriptor limit, and Maintenance can retire a wedged instance instead of failing behind it.

## [5.11.1] - 2026-07-25

### Fixed
- Align Kimi follow-up regression coverage with the durable queue-routing call contract.

## [5.11.0] - 2026-07-25

### Added
- Answer pending Claude Code permission prompts directly from the dashboard on macOS.
- Add GitHub Copilot CLI as a read-only engine: sessions under `~/.copilot` (honoring `COPILOT_HOME`) now appear in the conversation list, kanban, and archive, with a transcript view parsed from `session-state/<uuid>/events.jsonl`. The `session-store.db` SQLite index is used as a fast path with automatic fallback to scanning the event logs. No spawn or follow-up support.
- Added a guarded recovery dialog to Codex app-server and Kimi ACP status pills, with shared-session safety checks and optional retry of one selected queued message.
- Discover exact versioned Claude models from Anthropic's public catalog, add Opus 5, and automatically keep supported engine CLIs updated.
- Read-only Grok CLI engine: sessions from `~/.grok` (both the xAI "Grok Build" per-session dirs and the superagent-ai `grok.db` store) now appear in the conversation list, kanban, and archive, with a transcript view when opened.
- Add Kimi Code as a fourth throughput provider: its own engine tab, weekly/session quota meter fed by the Kimi `/usages` API (with snapshot fallback), weekly-% chart overlay, reset markers, and per-turn token throughput parsed from `~/.kimi-code` wire transcripts. `/api/usage/current` gains a `kimi` block alongside `codex`.
- Add a persistent Settings toggle to show or hide the Open ask session section.
- Added an independently managed `ccc-worker` that owns CCC-launched Claude, Codex, and Kimi execution across dashboard restarts, with authenticated local IPC, idempotent dispatch, a durable SQLite parent/child work graph, conservative recovery, and safe pause/restart controls.
- Added a compact execution-worker health badge beside WatchTower, plus Maintenance status and controls for both the persistent worker and the WatchTower daemon/API.
- Kimi sessions now surface the same turn-state signals Codex has: a session that looks mid-turn (active ACP turn, dangling tool call, or unfinished wire tail) but whose `wire.jsonl` has had no output past `CCC_STALE_TOOL_SEC` (default 15m) gets the red **Stuck** pill in the session list and a persistent "Stuck — no output for Nm" card in the pane (click focuses the composer to nudge it). Kimi and Codex rows also show a muted **✓ done** chip for 15 minutes after a turn completes, then settle back to plain idle.
- Show working-now and five- and ten-minute session activity counts in the Today throughput strip.
- First Flight tour: the welcome step now shows a "Detected on this machine" row of engine chips — installed engines lit, missing ones dimmed — backed by a new `GET /api/engines/installed` endpoint covering all 11 engines (spawnable + read-only).
- Added a read-only **Copilot Chat** engine: GitHub Copilot Chat sessions (VS Code chat panel / agent mode) now appear in the conversation list, kanban, and archive, with a working transcript view (flat `.json` sessions and the newer `.jsonl` operation journal, replayed defensively). No spawn/follow-up support.
- Added an in-browser folder picker: on hosts with no native GUI chooser (headless Linux), Browse now opens a web dialog that walks the server filesystem via the read-only `GET /api/fs/list` endpoint instead of failing.

### Changed
- Codex sessions now render through the same Kimi Web-style conversation pane introduced for Kimi: assistant turns group into blocks, tool calls collapse into ToolGroup cards with per-kind icons and real command summaries, `update_plan` calls render as todo cards, reasoning summaries render as thinking teasers, and tool outputs fold into their rows with status dots. Claude and other engines keep their existing rendering.
- Rebuilt the Kimi conversation pane to match the open-source Kimi Web UI: assistant turns merge into grouped blocks, consecutive tool calls collapse into ToolGroup cards ("N tool calls · running|failed|done") with per-kind icons, real arg summaries (Bash command, file path, grep pattern), status dots and expandable input/output bodies; thinking renders as a faint last-paragraph teaser with a live tail window while streaming; user messages keep right-aligned accent bubbles; plan entries use kimi-style ○/●/✓ glyphs; edit tool calls can render inline diffs. Under the hood, the ACP fold now captures rawInput details, diff content blocks, and wire.jsonl tool results, and strips `<system-reminder>` / `<kimi-skill-loaded>` control XML from replayed messages so it no longer leaks into the transcript.
- Surface unresolved approval-waiting sessions in Open asks so shared engine-bridge blockers remain visible even when worker-owned processes are absent from the live-session scan.
- Refresh the in-app What's New showcase with guarded bridge recovery, the persistent control-plane worker, browser-native Codex/Kimi sessions, and newly supported engines.

### Fixed
- Compact WatchTower activity-log metadata so message details remain readable.
- Closing a queue ticket now updates its status immediately and ignores an older in-flight queue refresh.
- Slimmed the sidebar archive fetch while preserving conversation lifecycle and placement state.
- Fixed Kimi follow-ups being rejected while a turn is running; they now queue and send when the turn finishes.
- Fixed Kimi sessions offering unsupported goal actions that sent `/goal` commands to ACP.
- Prevented Kimi conversations from offering unsupported slash commands.
- Kimi sessions no longer pop out of Trash back into the All list: the kimi session finder now stamps `archived`/`trashed`/`verified` lifecycle state on its rows like every other engine, so trashed kimi sessions stay in the Trash section after the next poll.
- Queue Kimi actions until the active remote turn finishes, and show the true first request in the mobile Original ask toolbar.
- Fixed the Kimi conversation pane's "Working…" indicator vanishing mid-turn: the busy signal previously depended on wire.jsonl writes within the last 10 seconds, so long model-thinking pauses read as idle. The pane now stays "Working…" for the whole unfinished turn (wire tail shows no closing step.end), flipping to the Stuck card only past the stale-output threshold — the same contract Codex rows already used.
- Fixed the native folder picker on Linux: Browse now opens zenity, kdialog, or yad when one is installed and a display is available, instead of failing with a "macOS-only" error.
- Prevent focus zoom, keep Back visible above the keyboard, and move the mobile Original ask into a compact expandable toolbar row.
- Fixed the Original ask panel's close button failing to dismiss it in the mobile right-rail layout.
- Queue Add now clears obscuring filters, selects the created ticket's queue, and brings the new highlighted row into view.
- Keep queue search on the filter row in a 390px status rail.
- Queued Codex injects now say when the session is blocked on an unanswered approval prompt (with the prompt text and a `pending_approval` response field) instead of the generic "queued behind an active turn".
- Clarified that messages queued behind a busy agent turn will send next.
- Repeated conversation groups now show the standard engine icon and cost tier instead of textual engine/model metadata.
- The right-side status rail can now be resized reliably with touch or pen input
on tablets, in addition to mouse and keyboard controls.
- Webui (kimi/codex) panes: a message queued while a Codex turn is busy no longer spawns a doomed exec per retry (duplicate user bubbles + repeated "Cannot launch a new turn" banners); identical unanswered bubbles and identical error banners collapse to one; duplicated assistant text within a merged turn (partial + full copy) now merges kimi-web style; panes show a moon-phases "Working…" indicator and pulsing running-tool dots when the session is busy but no live deltas flow; popouts opened without a `source` param now pick the correct webui renderer from the server-detected engine.

## [5.10.0] - 2026-07-21

### Changed
- Slimmed the cost-aware cold-session composer to a minimal single pill row: normal Send is restored (Enter always submits), the alternate routes collapse into one "Continue new" pill with the launch spec (engine, model, effort) in a follow-up dialog, and the cold-session gate now only triggers at ≥250k context.

## [5.9.0] - 2026-07-20

### Added
- Added a cost-aware menu before resuming a large, stale Claude session, with recall, lower-cost model, selective-continuation, and full-resume routes.
- FIRST FLIGHT onboarding tour: a spotlight walkthrough of the dashboard on first run, with two paths (newcomer and multi-engine), sample cards on empty installs, and a "Take the tour" replay in Settings.
- Added Kimi as a session engine: spawn, steer, and stream Kimi Code CLI sessions over a generic ACP client layer (`kimi acp`), with token-level live streaming, inline permission-prompt answers, and Kimi sessions in the live list and archive (including attach for TUI sessions).
- Added a guided "Add Kimi engine" setup flow in Settings → Engines: detects the Kimi Code CLI (path/version), walks a new user through membership, install, and `kimi login`, deep-links the official membership and third-party setup docs, and verifies the setup by spawning a smoke-test `kimi acp` session from the UI.
- Show a pending row while a newly filed queue ticket is being confirmed.
- Orchestration skill pack: 8 new skills that turn CCC spawn/inject/ask into concrete workflows — `pair-verify`, `standup`, `second-opinion`, `dogfood`, `handoff`, `bug-race`, `press-room`, `a-b-copy` — each with stated spawn cost, dry-run mode, and honest CCC-down fallbacks, indexed and ranked in `skills/README.md`.
- Orchestration skill pack, wave 2: 4 more CCC-orchestration skills re-scoped from wave 1's cut list — `docs-drift` (claim-by-claim audit of a reference doc against the code), `voice-guard` (gate one finished draft against a voice guide), `threat-model` (defensive abuse-surface map of a trust-boundary change that feeds `/security-review`), and `release-audit` (GO/NO-GO on the judgment gates a release script can't check) — each with stated spawn cost, dry-run mode, and honest CCC-down fallbacks, indexed and re-ranked in `skills/README.md`.
- Plan-to-fleet: import a plan or mission-brief document into a Watchtower queue from the dashboard. The queue panel's "Import doc" button previews the tickets `wt import` extracts, files them on confirm, and offers an optional worker drain. Hidden automatically when `wt import` is not installed.
- Made the presentation-mode Live Updates panel height adjustable with a persistent drag handle and keyboard controls.
- Queue-first mode (Q-FIRST): open CCC as a queue board - queue cards with WatchTower health, a queue's tickets in the main view with full room, a full ticket detail panel (edit, answer, comment, close with a note, reopen), and a one-click bridge into the worker's session (or spawn a one-off worker). Activate per-load with `?ccc_mode=queues`, from the Queue tab's Board button, or pin it as your default landing view.

### Changed
- Bespoke queue worker spawns (custom model or extra instructions via `/api/queue/spawn-worker`) are now WatchTower-tracked like any drain worker — they land in workers.json with a `bespoke` kind and their instructions ride the drain goal, instead of running as untracked shadow sessions. Requires watchtower ≥ ee3f165.
- Move the cold-cache warning out of a submit-time modal and into the composer: when a session is large and stale the send button is replaced by ranked routes (continue in a new session, search history, copy session id), with full resume demoted to a priced link.
- Rank routes by intent — question-shaped text promotes search, task-shaped text promotes continuing in a new session.
- Let the continuation route pick its own engine, model, and effort, defaulting to a cheaper tier than the origin session.
- Warn on stale Codex sessions too, at 25 minutes and with graded wording, since measured Codex caches decay gradually from ~8 min while Claude holds ~99.5% until a hard 60-minute cliff.
- Start new Command Center installs with muted sidebar chip colors.
- Prefix compact ticket numbers with their queue in the All queues view.
- Queue configuration can now defer its worker engine and model to CCC spawn defaults.
- Queue endpoints are now `/api/queue/list` and `/api/queue/status` (legacy `/api/ux-fixes/*` names keep working as aliases), and both are stale-while-revalidate: requests never wait on WatchTower or `gh issue list` merges — a background thread refreshes the snapshot.
- The gear menu is now a full settings modal — sections for appearance, layout, sessions, fleet & network, tools, maintenance, and help, with instant search (Cmd/Ctrl+, to open), keyboard navigation, and per-section reset to defaults. Every old menu entry moved in; nothing was removed.

### Fixed
- New sessions now appear in the conversation list and search within seconds instead of minutes: the archive refresh re-parses only the transcripts that actually changed (incremental delta) instead of rebuilding every row, and a poll whose snapshot is cheaply refreshable gets the fresh data in the same response.
- Show an in-progress spinner while an Archive action is being saved.
- Avoid double-scanning Claude transcript archives when project directories are symlinked.
- Removed the manual status-layout switch and automatically use the top layout on mobile.
- Keep active empty group chats visible in the Current sessions sidebar.
- Aligned group-chat markers with session model icons in Current Sessions.
- Group-chat readers now replace stale session context in the right-hand rail and open their orchestration details.
- Fixed newly created group chats appearing in Current Sessions immediately.
- Hide Claude Code's synthetic interruption marker from conversation transcripts.
- Clicking Steer after a Codex turn has ended now advances the conversation's
durable queue through the normal FIFO pump instead of leaving the message stuck
with a “No running Codex turn to steer” error.
- Queue ticket rows now update immediately after an edit is saved.
- Fixed Kimi sessions vanishing from the session list: newer Kimi Code writes `createdAt`/`updatedAt` in `state.json` as epoch-millisecond ints instead of ISO strings, which crashed `_iso_to_epoch` and aborted the whole Kimi scan. `_iso_to_epoch` now accepts numeric epochs (s or ms).
- Keep the Launch target menu inside the dashboard when it would overflow below the window.
- Make live WatchTower queue claims visually distinct from unclaimed tickets.
- Fixed Mode 3 presentation bootstrap errors after session-scoped mode persistence.
- Prevent dense Mode 3 presentation slides from clipping or requiring unnecessary scrolling, with more compact typography and visible theme colors.
- Codex phantom-writer recovery now records the cleared writer, turn, and stale
tool type while preserving FIFO delivery of the queued wake into a fresh
CCC-owned turn.
- Fixed the dashboard CPU burn and slow transcript loading under poll load: archive refreshes no longer re-stamp rows or rebuild on per-turn engine state changes, `last_assistant_text` is bounded on archive rows (~40% smaller payloads), effective-repo inference is served from a 30s revalidation window instead of re-walking active sessions every poll, and the queue health/list endpoints share one queue read with sane TTLs. Group-chat readers now back off from 3s to 30s when a chat stops changing.
- Remember each session's presentation mode independently instead of leaking the selection across restarted or switched sessions.
- Show the repository Push all action for repo-derived groups in the By Objects view.
- Preserve URL-only Queue-first mode through settings refreshes.
- Keep actionable WatchTower tickets ahead of closed and inert work in every Queue scope.
- Compact queue row metadata so ticket names have more room, and reveal the run action from the status dot.
- Make queue rows more readable by shortening repeated queue prefixes and overlaying priority bumps on their priority chips.
- Queue scope now loads while the archive is still hydrating.
- Show queue-scope loading feedback until the selected queue's rows render.
- Refresh sidebar-mounted Queue rows when a worker claims a ticket.
- Idle-TTL reaper for CCC-spawned headless workers: the FIFO stdin that lets workers survive a CCC restart also means they never see EOF (the child is a writer of its own stdin), so finished workers idled forever at ~80MB RSS each. A background sweep now retires any spawned Claude headless idle past `CCC_SPAWN_IDLE_TTL_HOURS` (default 3h, `0` disables) with a graceful SIGTERM — never mid-turn, never a live WatchTower worker — marking the registry entry `retired` while keeping the session resumable.
- Show stale WatchTower claims as gray queue rows instead of live pulsing work.
- Notify an active WatchTower worker when a ticket comment is added from the Command Center queue.
- Show a spinner while moving a conversation to or from Trash.
- Changed unresolved queue follow-ups from red to amber so they read as pending attention, not active errors.
- Keep WatchTower worker child sessions out of Current Sessions on first render.
- Keep a visible worktree marker beside session branches in narrow split panes.

## [5.8.1] - 2026-07-16

### Added
- Show the current Codex `Stuck` session count in the lower-left health bar, backed by a cached fleet summary and an explicit stale-transcript heuristic tooltip.
- Subagent-heavy sessions now start collapsed, keep active children as compact rows, and collect completed children into clickable chips.
- Added a non-root `SIGUSR2` diagnostic that appends every CCC Python thread's stack to `~/.claude/command-center/logs/python-stacks.log`.

### Changed
- Make the notarized macOS DMG the landing page's single, above-the-fold primary action and publish a privacy-bounded count of site download clicks.
- Replaced em/en dashes with plain hyphens in dashboard chrome (tooltips, toasts, health strip, version line) so screenshots and marketing captures no longer show the AI-generated-looking em-dash tell.

### Fixed
- Fixed the conversation archive remaining on its loading screen when search-state rendering crossed sidebar grouping modes.
- Reduced dashboard CPU usage by sharing the cached conversation archive with the attention feed instead of rescanning every transcript.
- Fixed macOS DMG first launch on Macs whose available Apple Python is 3.9.6 by making the stdlib server and both installer/launcher gates support Python 3.9+.
- Fixed the full-release command to validate the Apple notarization profile before changing the changelog, version, tag, or remote release state.
- Reconcile ended Codex turns before draining queued messages, and keep accepted input queued until its exact user message is visible in the conversation.

## [5.8.0] - 2026-07-15

### Added
- All-tab lane headers now accept dragged sessions to pin them under Coding, Workers, or Messages.
- Car Mode: a first-class hands-free voice operator. Launch it from the sidebar (🚗) or Settings → Advanced. The modal explains the feature and its cost (~$0.35/hr), lets you store optional Anthropic/Deepgram API keys locally, and starts/stops the voice agent. Degrades gracefully by which keys are set — with both you get hands-free voice; without a Deepgram key it points you to CCC's free built-in browser mic and read-aloud instead of erroring.
- Add confirmed bulk archive controls for repeated session clusters.
- Codex desktop ↔ CCC single-writer sync: CCC now detects when the Codex desktop app is attached to (or actively writing) a thread, shows "Desktop writing" / "⧉ desktop" on the conversation badge, blocks overlapping turns with a write-gate that queues CCC messages durably until the desktop turn finishes, and records durable coordination events (desktop turn detected, message queued, CCC turn boundaries) in the conversation.
- Added zero-token-cost presentation modes with semantic list pagination, live activity reassurance, and per-pane answer decks.
- Add drag-and-drop file attachments to session composers, with managed 100 MiB uploads.
- Added a server-backed model catalog that merges local harness model data and lets new custom model IDs be selected without a CCC release.
- **Federated CCC fleet**: pair CCC instances across machines (Settings → Nodes & peers…) and get one control plane — a Fleet view showing every repo's worktree/dirty/unpublished/PR/deployment state per node with honest staleness, "Continue on…" session handoff that pushes-then-fetches via git (never copies files), rewrites transcript paths, and lease-guards ownership on both sides, location-transparent spawn/inject/ask/group-chats through global `node:session` references, and a reviewed Resolve-all plan that pushes, pulls, marks-ready, merges, pings owning sessions, and removes only provably merged worktrees — as a persisted, restart-resumable job. Loopback bind and pairing-secret auth throughout; unpaired peers are rejected.
- Group-chat replay now presents each participant message at 2× scale near the
lower third of the screen, grows text downward from a fixed top edge, pauses
for reading, then animates it into its transcript position.
- Split the All sidebar tab into Coding, Workers, and Messages lanes, including Hermes and WatchTower workers.
- Replaced the main Merge tab with a Queues tab that reuses the full WatchTower queue view while keeping the desktop right-rail Queue tab available.
- Added conversation-scoped Mode 3: working agents can return safe, designed slide artifacts alongside normal answers, with Present fallback, toolbar progress, complete live updates, keyboard navigation, and answer-aware auto-advance.
- Added a separate Productivity dashboard with project and daily delivery evidence, 6–16 week trends, Git/agent/token/time metrics, computer-presence coverage, and WatchTower activity.
- Added a Queue manager for creating and editing WatchTower queue configurations from the dashboard.
- Add a WatchTower activity-log shortcut between the Queue list and its tickets.
- Add All, Bugs, and Features filters to the Queue panel.
- Show live WatchTower worker sessions and Past 24h worker history inline beneath each Queue health row.
- Add a durable Cancel action to queued composer messages so they can be withdrawn without disturbing later FIFO entries.
- Session icons now retain distinct engine colors while brightness and readable $, $$, and $$$ markers show unified cost tiers, with a separate dot for active work.
- Added distinct Active, Archived, and Trashed conversation states: Active and Archived remain visible in All, Trash is a separate bottom bucket, and every tab now exposes the correct Archive, Move to Active, Trash, or Untrash action.
- Add reasoning-effort defaults to global Codex spawn settings and per-queue WatchTower configuration.
- Added a lazy expandable Input disclosure that shows complete redacted payloads for Claude transcript tool calls.
- **WatchTower sentinel badge** in the sidebar header, next to the version label. A small beacon shows live queue health (open count, queue count, stuck count) sourced from the existing `/api/ux-fixes/health` payload; the count pill and beacon color switch to amber when any queue is stuck. Click it for a popover breakdown of the top queues, with a CTA that scrolls to and highlights the queue panel. The beacon only animates a brief tick once per poll (~20s) instead of looping continuously, so it costs nothing while idle or backgrounded.

### Changed
- Codex status and wake indicators now show when CCC is using the managed app-server path.
- Changed Codex model options to the current 5.5, 5.6 Sol/Terra/Luna, 5.4, 5.4 Mini, and 5.3 Codex Spark set.
- Conversation panes now reveal newly arriving assistant prose word by word, matching replay mode's type-in feel without replaying old transcript loads.
- Replace the landing-page hero mockup with a current three-pane CCC workspace showing sessions, conversation context, and its linked issue queue.
- Model Advisor now refreshes after meaningful session changes, coalesces scans, and avoids continuous footer polling.
- Rebuilt the ccc.amirfish.ai landing page around the product story: pain-first hero, six problem-family chapters with visual proof slots and expandable capability depth, corrected version pill and Windows support cells, honest architecture claims, and AA contrast on muted text. Backed by the new canonical docs under docs/product-story/.
- Changed Mode 2 to open at the newest answer's first slide and moved navigation to large, centered side controls.
- Moved the Queue panel’s Add control into a trailing queue row.

### Removed
- Presentation controls now use a simpler `Off | Present` choice; saved Mode 1 preferences automatically migrate to Present.

### Fixed
- All-tab lane drops now repaint the session into the selected Coding, Workers, or Messages lane immediately, without requiring a browser refresh.
- All-tab lane overrides now persist across row id aliases and keep overridden terminal rows visible in their selected lane instead of leaving them hidden in Trash.
- Preserve the last-opened conversation and the selected All subtab across hard refreshes and periodic sidebar updates.
- Annotate stays visible on non-macOS installs; only the native Screen capture button is hidden when desktop screenshot support is unavailable.
- Fixed the conversation archive getting stuck on its startup loading screen.
- Fixed archived session rows so they show an explicit Restore action that moves the session back to Active.
- Show Codex Desktop's injected in-app browser state as a compact, expandable context card instead of user-written prompt text.
- Detect and automatically resume Codex work stranded after context compaction or a silent active goal turn, including across CCC restarts, with durable per-conversation state, bounded retries, visible recovery status, FIFO handoff for queued messages, and safeguards for legitimate blocking states.
- Queued Codex messages now advance immediately on new input and turn completion while preserving per-conversation FIFO order; the periodic watcher is retained only for recovery.
- Codex wakes now prefer the managed app-server, track turn notifications, warn when accepted turns show no activity, and can interrupt active app-server turns.
- Codex sessions spawned by CCC now appear in Codex mobile, and CCC user-renamed Codex sessions sync their title into Codex's local session metadata.
- Reject Codex models missing from the installed `codex debug models` catalog instead of starting silent sessions.
- Codex model picker effort choices now mark the currently active reasoning effort, even when it comes from the latest session usage rather than a queued override.
- Fixed slow opening of Codex conversations that end without visible output.
- Codex Steer controls now hide unless the current turn can actually be steered from CCC, and stale Steer attempts fall back to a normal follow-up send.
- Codex messages now fall back from a stale or unavailable Steer action to the normal ordered Send queue instead of failing with a misleading external-process error.
- Show Codex-spawned agents beneath their parent session in the All view and use task-oriented labels when Codex exposes reliable task metadata.
- Read current Codex multi-bucket quota data correctly and show authoritative account-wide daily totals alongside locally attributed graph detail.
- Fixed dormant Codex sends so the conversation pane shows wake progress immediately instead of staying opaque while input is still being accepted.
- Queued Codex follow-up messages now use one durable queue watcher across local CCC server instances, preventing stale queue snapshots from blocking wake delivery.
- Stop labeling an active Codex turn as “another writer” when CCC reconnects after a restart; messages still queue safely behind the turn in FIFO order.
- Stop a stalled conversation compaction from leaving its progress banner and controls stuck indefinitely.
- Fixed End and composer clicks resetting long conversations to the top instead of preserving the requested reading position.
- Make in-conversation find search the full transcript after a short typing pause and skip matches hidden inside collapsed content.
- Fixed presentation arrows and End navigation, and kept bottom-pinned transcripts at the tail when focusing the composer.
- Fixed Current Sessions flooding with ended spawned child-worker sessions.
- Prevent dormant Codex `/goal` updates from leaving a permanent “Delivered — waiting” message bubble.
- Fixed new-session model pickers to keep cached models scoped to their engine.
- Show Codex reasoning effort next to the model in the conversation footer.
- Conversation word-by-word reveal now stops auto-following as soon as you scroll away from the exact transcript tail.
- Keep the mobile conversation Back button available when switching sessions after viewing subagent task tabs.
- Fixed Mode 2 presentation pagination to fill slides by rendered content height instead of splitting compact numbered and bulleted content into sparse pages.
- Fixed the new-session model picker showing models from a different engine.
- Fixed first-launch installation from the macOS DMG by replacing fragile Terminal automation with an observable native installer, actionable recovery, and a built-DMG integration test. Update checks now wait until the dashboard loads so Sparkle's first-run prompt cannot dismiss an installation error or accidentally select Retry or Quit.
- Fixed New session composers showing queued or steered messages from the previously viewed session.
- Keep queued Codex prompts draining when another CCC server's watcher exits.
- Pressing Escape now exits conversation presentation Mode 2, including while the composer is focused.
- Presentation mode now mirrors every live transcript update and interactive control, keeps newly completed answers visible, and restores the regular view's exact scroll/pin state on exit.
- Fixed presentation-mode pane state from intercepting End, composer, and transcript clicks and resetting the conversation position.
- Prevented background presentation refreshes from replaying the slide entrance animation and making the view jitter.
- Fixed Present mode so readers already following the final slide advance when a new answer adds slides, while readers browsing earlier slides stay in place.
- Sort the Queue panel's All history view by ticket creation time, newest first, while preserving work-priority ordering in Open.
- Explain when auto-drain is enabled but no queue tickets are runnable, and surface drain-toggle failures instead of silently ignoring them.
- Paginated the Queue All-history view so large ticket corpora no longer freeze the browser main thread.
- Fixed Queue panel overflow in the status rail when queue details are long.
- Fixed the Queue scope picker so manually selected queues stay selected while the Queue tab rerenders.
- Make Queue scope changes repaint immediately from the loaded ticket data instead of waiting for a full queue refetch.
- Keep queue tickets constrained to the resized sidebar width instead of letting long titles expand the Queue tab.
- Queue status dots now distinguish inert open work (gray) from active WIP (blue) and successfully closed work (green).
- Queue health badges now explain what STUCK, WAITING, PARKED, CLEAR, and LIVE mean in their tooltip/ARIA labels.
- Make in-progress Queue status dots use a dark blue core with a stronger electric-blue glow.
- Keep queued-message trays scoped and ordered, prevent late tool output from resurrecting completed Codex turns as “Thinking,” and place CCC coordination/tool rows at their actual chronological positions.
- Show Steer immediately beside Cancel when a Codex composer message enters the durable queue.
- Keep queued composer messages visible and in FIFO order when a Steer attempt cannot reach the active Codex turn.
- Restored conversations now prefetch their bounded transcript tail and paint before the full archive sidebar render, substantially reducing time spent on the conversation loading state.
- Session-name matches now remain at the top of visible search results.
- Keep Claude Code hooks on macOS from breaking after Homebrew Python upgrades.
- The throughput dashboard now restores its complete billing-period graph instantly from stale cache, refreshes atomically in the background with live timing and session progress, limits discovery to the latest 14 days, and shows counted discovery/read/cache/parse phases instead of an opaque first-run wait. Claude and Codex now share the same billing-period chart experience, metric cards, weekly scale, and reset boundary; redundant quota/cost cards and the legacy aggregate fallback have been removed. Usage rate, cache totals, model quota contributions, and next-reset times now use explicit authoritative values, while empty auxiliary sections stay hidden. A Combined mode composes the existing engine snapshots without another scan and shows normalized Claude/Codex quota lines on a compact timeline with two prior-cycle days and a forecast ending at 100%. The chart keeps those real prior-cycle bars but no longer draws a misleading position-aligned “Last week” line across the compressed timeline.
- Show a WatchTower ticket's configured repository in its detail view.
- Show cached input counts in per-turn transcript token chips.
- Show recoverable tool-call failures as amber warnings instead of alarming red errors.
- Fixed Trash persistence across refresh, including Workers in All, and advance to the next visible conversation when trashing the open row.
- Conversation Speak now skips queued or otherwise pending user echoes, so it reads the latest agent reply instead of a parked Codex send.
- Avoid a broken image icon when a transcript refers to an image that was not saved.
- Fixed word-by-word playback so list bullets and other markdown structure do not appear before their words are revealed.

## [5.6.0] - 2026-07-08

### Added
- The `/v1/open` beacon now accepts an optional `dev: true` marker that the worker stores as `is_dev=1` on the row. The public stats page filters those rows out so the maintainer's frequent restarts do not inflate the daily boot / distinct-IP counts. Enable it by exporting `CCC_TELEMETRY_DEV_MODE=1` before launching the server; the beacon otherwise behaves exactly the same (no identity, IP dropped, daily-rotated ip_hash). Documented in `docs/telemetry.md`.
- Codex's model switcher now has a Reasoning effort section (Light/Medium/High/Extra High), matching the Codex app's split Model + Reasoning menu.
- `run.sh` now sources `~/.claude/command-center/config.local.env` if present, so machine-local env vars (e.g. soak flags) survive a reboot instead of relying on `launchctl setenv`.
- Added Hermes WhatsApp bridge-log and pending-ask files as conversation sources.
- Added native Windows PowerShell install and foreground launch paths.
- Added collapsible sidebar groups for adjacent repeated session rows.
- Integrated Gemini and Hermes as first-class engines in the new session UI (composer engine selector).
- Added backend support for spawning new Hermes sessions headlessly (`spawn_session_hermes`) via the `/api/sessions/spawn-hermes` and `/api/sessions/spawn-hermes/availability` endpoints.
- Added OpenSSH ControlMaster multiplexing bridge (`CCC_SSH_HOST`) for remote session discovery, process spawning, and log streaming over SSH.
- Added Stitch to the conversation background color palette with custom design variables matching the Cyan Mono Terminal specification.
- Added a hover zoom control on the throughput chart for focusing the last 48 hours.
- Added a Codex tab to the throughput analyzer with engine-specific aggregate loading and session filtering.
- Added a "Fable % of weekly" dashed line to the main throughput chart's weekly overlay, showing Fable's actual cumulative contribution to the weekly quota (token share × cumulative actual %) alongside the existing "if opus only" hypothetical.
- Throughput dashboard now renders a cached initial graph immediately and refreshes the expensive aggregate data in the background.
- Added clickable throughput reset markers with reset details and manual-marker edit/delete actions.
- The ticket detail modal now has an "Add comment" section for logging a status update (timestamped, visible via `wt find`) without closing the ticket. Also removed the redundant footer "Close" button — the × already closes the modal.
- Verbose toggle in the status rail (left of Annotate) keeps tool calls, command details, and thinking expanded in conversation views; silent thought markers now explain that the reasoning text wasn't saved to the transcript.
- Sends routed through WatchTower now show the exact delivery stage on the pending message: transport-specific "Accepted" copy (live terminal / worker stdin / headless resume), receipt-backed verification polling, "Landed in transcript" confirmation, and an automatic native-resume fallback when a delivery is verified lost.

### Changed
- Conversation pane: the floating "↑ Last" button now relabels to "↑ Previous" once your last message is reached, and each click steps back to the next-earlier user message.

### Removed
- Removed the vestigial repo-picker machinery (sidebar dropdown, repo-picker modal, folder filter): the conversation list has exactly one mode — all repos. Surfaces that need a concrete repo now derive it from the open conversation, which un-breaks the 🌿 Worktrees button, the kanban-toolbar Run button, the Terminal panel (its cwd now follows the open conversation), and the history-search "this repo only" filter. Conversation popouts stay pinned to their repo.

### Fixed
- Fixed the All tab's 1d/7d/All filter so older Ready-to-merge and archived group-chat rows cannot bypass the selected window.
- Fixed duplicate session rows appearing in the conversation list when spawning new Antigravity sessions. The actual session ID generated by the Antigravity CLI is now extracted from logs to dynamically backfill and overwrite the temporary placeholder session ID in the spawn registry.
- Fixed Antigravity spawns dying after 5 minutes with "Error: timeout waiting for response" — CCC now passes `--print-timeout` (default 2h, override with `CCC_ANTIGRAVITY_PRINT_TIMEOUT`) to every headless AGY run, and the resume-staleness window scales with it.
- Fixed archive refresh performance by keeping auto-unarchive liveness sweeps out of read-only archive scanners.
- Queue tickets with claim metadata no longer render with the open/green status dot.
- Fixed a pending-input queue deadlock that could leave conversation detail panes stuck on Loading.
- Route synchronous `/api/ask` requests for Hermes sessions through the Hermes resume harness instead of Claude JSONL resume.
- Fixed Hermes split-pane composer sends so resumed Hermes sessions use the Hermes resume route instead of the spawned-session stdin route.
- Fixed layout cutoff of the model name in the conversation footer by making the workspace container a flex-shrinkable element, capping long branch names, and hiding extra usage details at small viewport widths.
- Restore visible repo suggestion chips in New session and keep the mobile Back button reachable in the session header.
- Clarified the stale "No active agent process" hint so it explains that the last send did not find a running agent and points users to resume headlessly or use Launch if typing is unavailable.
- Fixed split-pane composer routing for one-shot engines so Kilo, like Hermes, bypasses the spawned-session stdin route.
- Fixed headless wake/resume for Claude sessions that were accidentally launched from `/` but belong to an inferred repo.
- Spawn defaults (Settings) are no longer silently overwritten by the new-session or Kanban-toolbar engine/model dropdowns — only Settings -> Spawn defaults' Save button persists the default now.
- Fixed split conversation panes so the bottom composer controls and status rail follow the active pane instead of leaking updates into the first pane.
- Fixed a bug where a mid-session message loaded as the first message of a truncated transcript tail was incorrectly treated as the original ask (pinned/prompts added), and loaded Google Fonts (Space Grotesk & JetBrains Mono) to fix Stitch typography.
- Terminal-control inject now submits with a native tty newline write instead of a System Events Return keystroke — injected text no longer sits unsent in the Codex/Claude composer when window activation silently fails, and injecting no longer steals focus (Tab-queue submits still use the keystroke path).
- Fixed the throughput quota overlay axis so low-percentage weeks scale to their visible data instead of always using a 100% floor.
- Fixed throughput reset markers so weekly quota charts do not open Codex reset details for unrelated five-hour markers.
- Fixed the throughput aggregate chart so it waits for weekly context before rendering and labels the previous-week overlay.
- Injecting into a dormant session no longer silently drops the message when the WatchTower messaging backend (`CCC_MESSAGING_BACKEND=wt`) is enabled: `wt send` now runs with `--no-queue` so any delivery it cannot complete immediately falls through to CCC's native headless resume, and the child wt runs with its CCC delegate disabled so a failed delivery cannot recurse back into `/api/inject-input`. (Pairs with the WatchTower-side fix that spawns `claude --resume` in the session's own project directory and verifies the child boots.)
- Refresh WatchTower ticket badges on every session-list serve, not just at cold rebuild, so a Codex worker's title stops freezing on the first ticket it ever closed (or the raw spawn prompt) while the cross-repo `?all=1` cache stays warm

## [5.5.0] - 2026-06-29

### Added
- Telemetry schema v3: opt-in daily ping now includes two more aggregate fields — `active_seconds_today` (sum of dashboard-tab-visible time today, 30s granularity, capped at 86400) and `total_sessions_managed` (lifetime count of *.jsonl files ever seen under ~/.claude/projects/, capped at 10000000). Worker still accepts v1 + v2 payloads. New `/api/telemetry/heartbeat` endpoint on the server is the local-only counter the dashboard pings every 30s while the tab is visible; CCC_TELEMETRY_DISABLED kills it. Stats page shows both new numbers per-install in the recently-active table.
- Added a Push all waiting summary with a Continue action while sessions are replying to commit nudges.
- Show Token Optimizer quality scores beside sidebar context percentages, and preview captured annotation screenshots in the annotation editor.
- Add a Queue header toggle for wrapping long issue titles in the right rail.
- Show Token Optimizer session quality beside the context estimate in the conversation input strip.

### Changed
- Document browser/UI verification (puppeteer via node snapshot.js) in AGENTS.md for Codex sessions — not the iab in-app browser or Playwright.
- Reveal the sidebar row brief (repo/source/branch metadata + goal) only on the selected/active row — no longer on hover or focus.
- Document the browser/UI verification path (puppeteer via snapshot.js, or chrome-devtools MCP) in CLAUDE.md — Playwright is not a dependency.
- Demoted the new-session center panel and grouped newly spawned sessions under a default Inbox object.
- Changed the queue add control to use a larger multiline ticket composer instead of the native browser prompt.
- Restore hue-based colorful backgrounds for repository chips in sidebar row previews.
- Document WSL2 as the supported Windows route and point unsupported installer runs there.

### Fixed
- Remove the redundant collapsible All header from the All sessions tab.
- Fixed page annotation screenshots so they are captured before the note/queue dialog opens.
- Let annotations fall back to native screenshot capture when browser pre-capture fails.
- Improve annotation screenshot failure diagnostics and carry warnings into queue context.
- Restore the Push all control on All/by-project repo headers.
- Improve assistant-message timestamp spacing and readability in conversations.
- Fixed Claude goal strips so active goals show a compact clear action instead of being stuck without a cancel affordance.
- Fixed crowded conversation breadcrumbs by shortening the stream-json process pill and hiding the toolbar-only freshness clock.
- Fixed the conversation composer so clearing a tall draft shrinks the input box again.
- Composer textareas no longer rely on native field sizing, avoiding a WebKit/WKWebView gray overlay artifact in the input box.
- Show current-session DONE briefs on row hover and keyboard focus.
- Spawned sibling sessions now persist parent linkage from `report_to`/`parent_session_id`, recover legacy return-address footers when available, and render nested under their dispatcher in Current Sessions.
- Current sessions now respect the Active view's 1d/7d/All time filter.
- Unassigned session rows now show a small `+` object chip that opens an object picker and assigns the session to the selected object.
- Move the Evergreen Agents object into its own bottom section in By objects and keep it out of Project tree.
- Place Evergreen Agent queue progress directly before the state badge.
- Fixed CPU spike on group-chat creation: added server-side 60 s debounce to `/api/group-chat/nudge` so the reader's 3 s poll no longer triggers back-to-back LLM calls per participant.
- Fixed 78–95 % CPU when a group chat is open: `_group_chat_participant_meta` now caches per-session liveness for 10 s instead of forking `ps` up to 20 times per participant on every 3 s poll. Read cache TTL also raised from 2 s to 3.5 s so consecutive polls share one build.
- Fixed group-chat rows so they obey the In Progress 1d/7d/All time window.
- `/compact` on a live headless stream-json session (voice/car-mode) now compacts in place by sending `/compact` over the session's own stdin, instead of killing the session and waiting 180s in a hidden terminal for a boundary that never appeared. The live status (Compacting… → Compacted, or the exact engine error) is surfaced in the response and toast.
- Keep live WIP and tool-state badges visible after archive cache rebuilds.
- Markdown file previews now temporarily widen the right rail and restore the previous rail width when closed.
- Fixed mobile live Bash/tool indicators so long command details stay collapsed by default.
- Fixed the add-to-object picker so it shows nested objects as a hierarchy.
- Make object rename Enter/Save apply immediately without rerendering the full sidebar.
- Allow the by-objects splitter to collapse Current Sessions completely.
- Restore object number prefixes in the project tree.
- Drop the redundant "Q" prefix from Token Optimizer quality badges.
- Normalize the Queue scope alias CC to the CCC project.
- Make queue status icons larger and add a glow to in-progress tickets.
- Move the right-rail Annotate action into the rail top bar.
- Hide the repeated session title from the status-rail breadcrumb while keeping the rail header title visible.
- Fixed object draft sync so open tabs preserve and ingest server-created drafts they have not loaded yet.
- Fixed Sonnet model pills and queued model switches so they no longer show or send a 1M-context variant.
- Fixed legacy spawned sessions missing hierarchy by adding a backfill that persists recoverable parent session links from CCC return-address prompts.
- Fixed terminal question answers getting queued instead of waking the waiting session.
- Show numbering on top-level objects in the by-objects view.

## [5.4.0] - 2026-06-25

### Added
- By-objects view now includes Expand all and Collapse all controls for object groups.
- Conversation rows now show a codex session's current **goal** as an inline chip after the title. The objective and status come from codex's native `/goal` feature (read server-side from `~/.codex/goals_1.sqlite` in one batched, cached snapshot — no per-row work), colored by status: active = green, paused/blocked/usage-or-budget-limited = amber, complete = muted. Goal set/clear reflects on the next serve without waiting for a transcript rebuild.
- Show Codex session goals above the composer and distinguish paused or blocked goals in session rows.
- Codex `/goal` now works on **dormant** sessions, not just a live TUI. `/goal <objective>` and `/goal clear` route through the app-server RPCs (`thread/goal/set` / `thread/goal/clear`) when the session has no live terminal, instead of bouncing `codex_slash_requires_live_tui` — mirroring how `/compact` already drives codex. The `pause`/`resume`/`edit` subcommands have no RPC and still require a live TUI. (Only reaches threads CCC's own app-server owns; a goal set in Codex.app's own UI is out of reach.)
- Added ArrowUp recall for the last sent composer command when the input is empty.
- Added a **COO board** — an at-a-glance live-status view of the sessions you're tracking, opened from a new **COO** button in the topbar (left of Today) or the `/coo` route. Starts empty and tracks whichever sessions you add.
- Added `POST /api/coo/tracked` — persists the COO row-checkbox tracked-session set to `coo-notes.json` as a top-level `tracked` array, so a shell Monitor and the `/api/sessions/events` SSE stream share one source of truth with the dashboard checkboxes. The browser mirrors toggles to the server (fire-and-forget) and a fresh browser seeds its set from the file.
- Add a compact copy button on successful transcript Done rows to copy the preceding agent answer.
- Add a by-objects row action to elevate a session into its own new object.
- Add goal-strip actions so Codex goals can be edited, cleared, paused, or resumed directly from the conversation view.
- Added inline CLI login for headless onboarding so Claude Code and Codex auth can run inside CCC without SSHing into the host.
- By-objects headers now include an archive button for custom objects; archived objects and their rows leave the active by-objects conversation view.
- Added `GET /api/sessions/events` — a Server-Sent Events stream that pushes session-state changes (state, question_waiting, needs_approval) to subscribers, so a monitor session can react to changes instead of polling `/api/sessions` on a timer. Sends a baseline snapshot on connect, then deltas, with a `: keepalive` comment every ~20s.
- By-objects view now supports Cmd/Ctrl/Shift-selecting multiple conversation rows and dragging them together into an object, with edge auto-scroll while dragging through long lists.
- Added System Health rows for shared GUI app engines with graceful Quit controls for Cursor.app, Antigravity.app, and Codex.app.
- Conversation search now augments local and claude-index matches with Total Recall session hits, filtering out knowledge/document results so the sidebar remains a sessions-only search surface.
- Add an inline Steer action on Codex user messages so previous prompts can steer the running turn directly.
- Sessions can now be **retired** from the UX-fixes-queue "continue" nudge watcher. Previously a worker that finished its tickets kept getting auto-nudged with `continue` forever as new tickets arrived in its project, with no off switch. New `POST /api/uxq/retire {session_id, retired?}` adds (or removes) a session from a `uxq-nudge-optout.json` skip-list the watcher honors before any ping — muting a parked session without draining the whole project queue.
- **Worktree init docs.** Added `docs/worktree-init.md` and linked it from the README so repo-specific setup hooks for fresh worktree spawns have a clear user contract.

### Changed
- By-objects grouping now lists custom objects before repo groups, and newly created objects appear at the top of the object list.
- Only show row-level COO tracking checkboxes after COO mode is opened, and make by-object group chevrons explicit collapse controls.
- **Landing page copy.** Updated `ccc.amirfish.ai` metadata, hero, install command, platform language, and comparison table to match current v5 engine and Linux support.
- Increase right-rail Queue tab typography so ticket rows and empty states are easier to read.
- Move session provider icons into the left row rail and enlarge right-rail queue ticket text.
- New-session folder shortcuts are now labeled as recent folder choices, and the folder dropdown is labeled as the full suggestion list.
- By-objects groups now accept session drops in the group body below the header, and custom object names can be renamed inline from the object header.
- Increase by-objects header title sizing for easier scanning.
- Make sidebar + object create a visible draft object and start inline rename instead of opening a naming dialog.
- Object rows in the by-objects view now use right-side controls for rename, play/pause, archive, and collapse.
- Move by-object task creation into the object header action row as a compact plus button.
- Move Files into its own right-rail tab between Metadata and Queue, while keeping Activity inside Metadata.
- The In progress row-list header now shows **+ object** before switching to by-objects mode, and creating one switches the list to object grouping so the new target is visible.
- Changed the right-side session rail into compact Metadata, Files, and Activity tabs.
- Rename the Archived sidebar tab to All and show active plus archived sessions there.
- Move sidebar row repo/source/branch metadata out of the resting state and reveal it on hover, focus, or active selection.
- Improve sidebar hover-preview legibility, space the Project Tree header, and remove the Active view grouping toggle.
- Put repository chips first in sidebar row previews, followed by goals, and remove engine/source labels from the preview line.
- Keep the by-objects project tree scroll position stable across refreshes, keep the Project tree header fixed outside the tree scroller, make Current sessions resizable with brighter compact titles, avoid duplicate title tooltips in Current sessions, move row metadata and goals into hover-only detail, and limit right-rail Metadata scrolling to the Files list.
- Move sidebar conversation search into the New session row.
- Object rename now uses a transparent stroke pencil icon instead of the fallback glyph.

### Removed
- Remove the manual Done bucket from the Active conversation sidebar so active rows stay in their normal groups.

### Fixed
- Fixed Active search feedback and Details-off row density for conversation search results.
- Tightened the Active sidebar by removing the redundant In Progress header, appending new object tasks below existing drafts, and showing Codex working state in rows and the conversation pane.
- Restore normal sidebar scrolling on the All tab when Active is saved in By objects mode.
- Preserve By objects split-pane scroll positions across periodic sidebar refreshes.
- Fixed By objects scrolling so the left conversation list no longer scrolls as a whole; current sessions and the project tree scroll independently.
- Align By objects draft rows with the real session rows inside object groups.
- Fixed several Active sidebar polish issues: draggable draft tasks, quieter summary details controls, remembered conversation searches, and separate project-tree scrolling.
- Codex new-session defaults keep `gpt-5.5` as the best-model default while still requesting `model_context_window=1000000`; choose `gpt-5.4` explicitly when the larger effective context window matters more than model quality.
- Codex spawn logs no longer show bare `[error]` noise from benign startup stderr or unsupported async plugin hooks above an otherwise normal Thinking state.
- Clear stale optimistic Thinking indicators when Codex compaction completes.
- Codex inputs sent during an active app-server turn now use CCC's durable pending queue instead of a volatile app-server queue.
- Keep Codex app-server queued follow-ups visible as queued input instead of leaving the optimistic echo stuck pending.
- Label Codex turns with no recorded assistant text as “No visible response” instead of an ordinary Done card.
- Codex stuck-state wake pills now show in-place feedback while a wake request is being sent.
- Prevent compaction while a sent message is still pending in the transcript.
- Conversation history loading now keeps hover prefetches and "Load earlier" paging bounded to transcript windows instead of full-loading large session logs.
- Cross-repo GitHub issue and Ready to merge feeds now ignore stale recent repos that are no longer in the known repo list.
- Keep Current sessions titles visually plain while preserving rename and AI markers in the rest of the sidebar.
- Keep the by-objects Current sessions panel from reopening below the seven-row preview height.
- Keep by-objects current-session rows compact so the collapsed section shows the intended seven sessions plus More before the project tree.
- Align by-objects draft task rows with real session rows under the same object.
- Fixed By objects draft task rows so clicking the task or its inline text opens the task details pane.
- Claude Code hooks now use an absolute Python interpreter path, preventing PostToolUse failures when the hook environment cannot resolve `python3`.
- **Linux installer gate.** The curl installer now accepts both macOS and Linux, keeps dependency messages platform-neutral, and opens the app with `xdg-open` when `open` is unavailable.
- CCC.app's main window can now resize down into the dashboard's narrow single-column layout instead of being clamped at 900px wide.
- Mobile conversation rows open from the first tap more reliably, and the conversation list avoids touch-scroll jank from per-row touch handlers and reorder measurements.
- Mobile conversation rows now avoid first-tap drag interception and defer sidebar refreshes while the list is scrolling.
- Remove the legacy floating mobile reload button so it no longer overlaps the composer.
- Hide empty object hints when an object contains nested child objects.
- Fixed the By objects view so current sessions leave room for seven rows plus More, and draft tasks align with session rows while keeping Play visible next to the task text.
- Object draft task prompts are preserved when titles change and can be edited or launched from the draft inspector.
- Larger by-object group titles so object rows read clearly in the active conversation list.
- Fixed the by-objects header plus button so it creates a child object instead of a draft task.
- Polish by-objects headers with uppercase root titles, title-click expansion, and larger chevrons.
- Fixed by-object hierarchy controls so bulk collapse hides sessions while keeping objects visible, chevrons collapse nested object subtrees immediately, and level colors avoid the purple nested chip.
- Keep inline object-task drafts intact when the conversation list refreshes while the user is typing.
- Number slash-separated by-objects headers so ordered object task lists are easier to scan.
- Kept timed-out spawn placeholders visible with retry and dismiss actions instead of silently removing them.
- Align By objects draft task rows with real child sessions in the project tree.
- Clarify the Queue tab empty state by showing the scoped project and whether tickets exist in other projects.
- Let right-rail queue rows reveal more note text as the rail is widened instead of pre-truncating every note.
- Hide empty by-objects groups while filtering conversations with search text.
- Restore sidebar search-result previews in the By objects current-sessions band.
- Fixed Push all ship-status polling so sessions with no concrete repo path do not repeatedly request ship status.
- Show sidebar DONE briefs only on the selected current session instead of on hover.
- Restore Current Sessions hover previews and keep left-side model icons from overlapping row titles.
- Align sidebar hover metadata with session titles, center left-side model icons, and make DID briefs brighter while omitting next-step text.
- Refine sidebar object grouping, tab order, merge-row filtering, and chip color modes.
- Let sidebar session outcome summaries wrap in a full-width bubble instead of truncating the completed-work text.
- Sidebar session titles now hide leading pasted-image paths so current-session rows stay focused on the actual task.
- Sidebar rows now keep object header actions hidden until hover or keyboard focus, label session outcome summaries as muted DONE metadata, identify COO status pills, and render silent Codex completions as quiet non-stuck status rows.
- Keep the By objects current-sessions band tall enough for seven rows plus More, and consolidate the right status rail into Metadata and Queue tabs.
- Gave Total Recall conversation search enough time for cold starts so TR results do not disappear as timeouts.
- Prioritized Total Recall session matches in conversation search so TR results are visible instead of buried after history hits.
- Sidebar conversation search now paints Total Recall session matches as soon as Recall responds, instead of waiting behind the slower local history search.
- Kept Total Recall session matches visible at the top of by-objects conversation search results instead of hiding older hits below current sessions.
- Project-named UX-fixes worker rows now show queue progress even when claims are recorded under a worker alias.

## [5.3.0] - 2026-06-17

### Added
- Attention API: a soft-block detector flags sessions that ended a turn awaiting you in prose ("paused for review", "want me to…", "pick one") — not just the formal AskUserQuestion/approval prompts. New cross-repo `GET /api/attention?scope=all` feed (session, repo, detected question, last few turns), a lightweight `GET /api/session/<id>`, optional `?since/state/limit/fields` projection on `/api/sessions`, and "Needs your attention" now renders across all repos with no repo selection.
- Added native Hermes conversation history rows and transcript viewing from `~/.hermes/state.db`.
- First-class headless Linux support: the server and browser UI run on Linux, `./run.sh --install-service` installs a systemd user service, and the macOS-only desktop conveniences (jump-to-terminal, screenshots, open-in-desktop, native folder picker) hide cleanly so there are no dead buttons. The system monitor reads memory and load from `/proc` and stdlib on Linux.
- Deep relative transcript links: a reveal-only bounded search resolves deep relative paths (CCC-143), and bounded-walk markdown links now open the target rather than only revealing it in the file panel (CCC-146).
- Queue/board controls: an add-to-queue button in the Files/Queue panel header (CCC-145), and a manual Done section above In progress that's always shown so the first drop has a target (CCC-151).
- `GET /api/session/<id>` now returns `mtime`, `folder_label`, and `sidecar_in_flight` so clients can show freshness, the originating folder, and whether a sidecar write is mid-flight without a second request.

### Fixed
- `find_all_conversations` no longer re-parses every transcript on each request: a cache-key bug compared a JSON-decoded list against the tuple it was stored under, so the lookup never hit and a busy server — and every restart — paid the full warm-scan cost on every call. Restores the `(mtime, size)` cache hit and clears the restart wedge.
- Hermes conversation rows can now be resumed from the CCC composer instead of becoming read-only after the first message.
- Linux headless Claude sessions now route follow-up messages through CCC's FIFO instead of misdetecting `?` as an interactive terminal.
- Smoke test no longer spawns a real interactive `claude` process when exercising the compact path, so CI and local `pytest` can't hang waiting on a live session.
- **Throughput dashboard** now opens on the last-hour aggregate view and charts aggregate ranges by hour instead of plotting every model call as an unreadable per-turn line.
- **Throughput dashboard** now deduplicates repeated Claude assistant snapshots, reads every Codex `token_count` event for aggregate usage, prices current Claude/Codex models, and accounts for Anthropic 1-hour prompt-cache writes.
- UI polish: the live-question answer card scrolls into view on mount (CCC-150), archive is a one-click action on live rows (CCC-149), empty thinking turns no longer render as "Ran 1 command" (CCC-148), headless/terminal pills show in the conversation popout (CCC-147), the new-project name field stays editable (the CWD suggestion no longer steals focus, CCC-144), the in-progress queue pill is marked with ▶ so it can't read as done (CCC-142), and mobile reclaims conv-header space with scrollable agent tabs and a tighter toolbar.

## [5.2.0] - 2026-06-12

### Added
- Throughput bar shows cache-adjusted token burn rate so cached prompts don't inflate the displayed speed.
- Gold icon + `$` badge on Fable-5 sessions in the conversation list so they stand out at a glance.
- "Waking up headless…" indicator shown when sending a message boots a fresh headless resume, so the wait is never silent.

### Changed
- New-session stage: repo chips, CWD picker, and worktree toggle moved from the center of the screen to just above the input bar for a cleaner hero and more natural workflow.
- Show cache-adjusted token throughput with per-model breakdowns on the throughput dashboard.

### Fixed
- 1d / 7d / All window toggle now always visible on the Archived tab (was hidden due to a stale flag).
- Group chats now sorted by most-recent message date, consistent with the conversation list.
- Inline-code paths to images, documents, and media files are now rendered as clickable open links.
- Model and token bar now renders correctly in the second split pane, not just the primary one.

## [5.1.0] - 2026-06-10

### Added
- New-session page now offers "Extend CCC" integration-recipe cards (driven by `kind: "extension"` entries in `static/templates.json`): click a cookbook recipe — Annotate → UX-fixes queue, or bug-report widget → GitHub issues — to prefill the composer with a ready-to-run integration prompt for your own app's repo.
- Flow: "+ object" button creates empty object groups, group headers drag to reorder or nest in by-objects view, and an object-group name opens its Flow MD doc (CCC-92, CCC-93)
- Cookbook: Gmail hourly triage → iMessage alert recipe (CCC-101)
- Group chats: add-participant picker on chat rows and the reader header, plus "Join with this link" — paste a token into any session's composer to join (CCC-97, CCC-98)
- Files panel flips to a Queue view for UX-fixes worker sessions, and the server auto-nudges idle queue workers (CCC-100)

### Changed
- New-session stage polish: chooser highlights the default path, centered and roomier prompt box, fun random project names; engine icon moved to the far right of conversation rows (CCC-87, CCC-94)

### Fixed
- Fixes: Launch no longer forks a session a live headless process owns (CCC-96), load-earlier banner no longer auto-fires on open, repo chips track manual CWD edits (CCC-91), Files-panel Queue view scopes to the worker's project (CCC-99)

## [5.0.1] - 2026-06-10

### Added
- Added an aggregated "Total (Last 7 Days)" view in the Token Throughput Analyzer to inspect combined token throughput trends and metrics across all sessions active in the last 7 days.
- Fixed an issue where stale conversation parsing cache entries would show zero token counts before the server reload.

### Changed
- Improved mobile tap target sizes and spacing for conversation list rows, and added instant tap/click feedback animations.
- Conversation search now keeps its index fresh automatically: every search quietly triggers a throttled incremental re-index in the background (only transcripts that changed are re-read), so search results track live conversations without any manual re-index step.

### Removed
- Removed the horizontal-drag gesture from the conversation pane that triggered the conversation collapse feature.

### Fixed
- Fixed the backend arguments passed to find_all_conversations in the 7 days throughput aggregation view API.
- Fixed token metrics for Codex sessions by forward-mapping token counts from result events to assistant events.
- Fixed token metrics for Antigravity sessions when the TUI app is offline by reading directly from the local SQLite conversation databases.
- Server failed to start on Python 3.10/3.11 (`SyntaxError: f-string expression part cannot include a backslash` at import) — introduced 2026-06-05, shipped in v5.0.0. The Terminal.app jump-to-session script now builds its AppleScript outside the f-string.

## [5.0.0] - 2026-06-09

### Added
- Claude Fable 5 support: new top-tier model available in the model picker, set as the default for spawned Claude sessions, with live mid-session switching. The Claude model picker is now a faithful replica of Claude Code's native `/model` menu (number-key shortcuts, 1M-context variants, Fast mode toggle on Opus models).

### Fixed
- Fixed model switching failing with "There's an issue with the selected model": versioned aliases like `sonnet-4-6` are now expanded to full `claude-` IDs before being passed to the CLI's `--model` flag on spawn and resume.

## [4.11.0] - 2026-06-09

### Added
- **ACP server adapter** (`ccc_acp.py`). Exposes CCC over the [Agent Client Protocol](https://agentclientprotocol.com) so editors and ACP clients (VS Code, JetBrains, Zed, Hermes) can drive Claude Code sessions over JSON-RPC stdio. Optional: requires `pip install agent-client-protocol` and is launched separately (`python3 ccc_acp.py`); the core stdlib-only server is unaffected.
- Added a standalone group-chat live view with chat-style reading, posting, nudging, and a searchable participant picker.
- **Kilo Code CLI engine.** Spawn headless [Kilo Code CLI](https://kilo.ai/docs/code-with-ai/platforms/cli) runs as a first-class engine alongside Claude, Codex, Cursor, and Antigravity. New `/api/sessions/spawn-kilo` and `/api/sessions/spawn-kilo/availability` endpoints, an engine entry in the spawn dropdowns, and worktree support. Override the binary with `CCC_KILO_BIN` and the default model with `CCC_KILO_MODEL`.
- **Kilo Code session ingestion.** Externally-launched Kilo Code sessions now appear on the board alongside Claude/Codex/Cursor/Antigravity. CCC reads Kilo's SQLite store (`~/.local/share/kilo/kilo.db`) read-only via `find_kilo_conversations`, surfaces each session's title, cwd, model, and live status, and renders full transcripts (user / assistant / tool calls) through `_parse_kilo_conversation`. Detection (`_is_kilo_session`) now probes the DB so historical and terminal-launched sessions route to the Kilo transcript loader.
- Added a microphone button to both the main conversation input bar and the group chat input row, enabling users to dictate speech directly into the input textareas using the Web Speech API.
- Added support for new model releases (Gemini 3.5 Pro/Flash, Claude Sonnet/Haiku 4.8, OpenAI o4/o4-mini, and StepFun/GPT-6.0) in the user interface model selection dropdown.
- Added a premium step-by-step onboarding experience to guide first-time users through agent CLI detection (Claude Code, Antigravity, Cursor, Codex), account setup, and spawning their first session.
- `/api/sessions/spawn` accepts an optional `report_to` (return address) — the dispatching session's UUID. When set, the spawned session is instructed to POST one structured completion report (STATUS, summary, file paths, failure reason) back to that session via `/api/inject-input` when it finishes. Aliases `return_to` / `reply_to` accepted; value is validated as a session-id-shaped string.
- Public stats page at https://ccc.amirfish.ai/stats backed by a new read-only `/v1/stats` endpoint on the telemetry worker. Shows live aggregates only: distinct opt-in installs, active-today, anonymous boots per day, version + platform breakdown, and per-install sessions-in-last-24h (just an 8-char install_id prefix, never the full id). Worker caches the response 5 min at the edge so the page is hammer-safe.
- Added a dedicated Token Throughput Analyzer page (`/throughput`) and corresponding `/api/throughput` endpoint to measure active LLM processing speed (TPM/TPS) and turn durations.

### Changed
- Draws a visual horizontal line indicator with a progress percentage label and a custom accent handle as the user drags horizontally to collapse/fold earlier conversation messages.

### Fixed
- UX fixes queue worker rows now show the current queue item and latest queued item, updating when annotations add new fixes.

## [4.10.0] - 2026-06-07

### Added
- "+" on a repo or object node in the Flow workspace now opens a session picker instead of immediately creating a draft. The picker shows:

- **+ Create a new draft session here** at the top (the original behavior — one click, same as before).
- **Search box** — fuzzy-matches against display name, first message, session id, repo / folder label, and engine name.
- **Include archived** checkbox (on by default per user ask).
- **Scrollable session list** — up to 200 results sorted by most recent activity; click a row to attach.

Clicking a session sets `flowNodeParents[<session-node-id>] = <parent-node-id>` so it nests under the object/repo on the next render, and pins it to the flow board so an archived session attached this way stays visible regardless of the toolbar's archive toggle.
- The Flow workspace toolbar now has a "Search sessions…" input on the left. Mirrors the main sidebar's `#convSearch` — typing in either updates the other and re-renders the flow board with the filtered set via the existing `filterConversations`. Initial value reads from `$convSearch` so a search you started in the main window carries into the popout. Esc clears the filter. 120 ms debounce so fast typing doesn't thrash the canvas innerHTML.
- Telemetry schema v2: opt-in daily ping now includes `sessions_today` (count of JSONL transcripts modified in the last 24h, capped at 100000) so we can tell opt-in-then-bounced installs from sticky installs without identifying individual sessions. The worker still accepts v1 payloads. Also added a new `POST /v1/open` anonymous open beacon that fires once per server boot with only `schema_version`, `version`, `platform` — no install_id, no engines, no identifier of any kind. The beacon is not gated on opt-in (because it carries no identity) but is still killed by `CCC_TELEMETRY_DISABLED=1`, the single user switch for the whole process. Engines list expanded to include `cursor` and `antigravity` (already detected by `server.py`). See `docs/telemetry.md` for the full contract.

### Changed
- Reverted the tight-canvas + dashed-edge + diagonal-stripe marking shipped earlier today per user pivot ("let's get rid of borders, we should just have a big canvas that's it"). Canvas is back to viewport-fill (`max(content + per-node-pad, viewport)`) with no edge outline and the original solid `var(--bg)` board background. The overlap-prevent + low-zoom font-readability fixes from the same day stay — they're independent of the border question.
- The in-app terminal panel's keyboard shortcut moved from ⌘\` to ⌘2. ⌘\` is macOS' system-level "cycle windows of active app" shortcut — CCC also exposes it via the .app shell for cycling between CCC's own windows (Sparkle release pending) — so the prior binding hijacked the cycler. ⌘2 is unused by CCC and free across all major browsers. The handler also skips while focus is in a text input / textarea / contenteditable so a literal "2" mid-draft never accidentally toggles the panel; the topbar button still works as a fallback. Tooltip on the topbar button now advertises the new shortcut.
- TTS rate knob is now restricted to 0.8 – 1.3× (was 0.5 – 2.5×). Anything outside that window pushes playback into the "robot at half-speed" or "auctioneer" zone that nobody actually wants. Tighter slider means a misclick can't yank you all the way to either extreme. Existing bounds-check in `_readPersistedTtsRate` clamps any stale localStorage value (e.g. 1.5 saved during the wider range) back to the default on next boot.

### Fixed
- `/compact` on a Claude session that's still running headlessly no longer rejects with "Wait for it to finish, then click Compact again". Now it's queued via the standard terminal-input queue — same path regular injections take when the agent is busy. The queue drains automatically the moment the headless run finishes and an interactive terminal opens, so `/compact` runs without a second user click. UI toast reads "Queued /compact until the terminal session is idle" instead of "/compact failed". Existing client wiring (`compactRequestSuccessMessage`) already handles the `data.queued === true` response shape, so this is a server-only change.
- When a Claude session's recorded cwd is gone (the folder was moved, renamed, or deleted), sending a message no longer drops the message and shows "Send failed: Session cwd is gone…". The server now queues the text via the standard terminal-input queue and returns `{ok: True, queued: True, cwd_missing: True, missing_path: …}`. The client surfaces a friendlier toast: "Queued — session folder is missing (<path>). Restore it or relocate to resume." The queue drains the moment the directory is restored on disk OR (in a follow-up) the user points CCC at the new location via the relocation cache. Either way the typed message is preserved, not lost.

Implementation: new `_maybe_queue_on_invalid_cwd(session_id, text, status, result)` wraps `resume_session_headless` calls inside `_inject_text_into_session`; when the resume's downstream call returns `code: 'invalid_cwd'`, the wrapper queues the text and returns a queued response shape the client already knows how to handle.
- Group archived Claude Flow session nodes under the real repo path when archive rows also carry a Claude project slug.
- Flow's session-attach picker (the new "+"-on-a-node modal) now actually nests the picked session under the parent. Root: the click handler tried to call `setFlowPinned(rowId, true)` but no such function exists — the real helper is `flowPinnedSessionIds.add(id)` + `persistFlowPinnedSessionIds()`. Without the pin, archived picks failed `flowIsVisibleSession` (it gates on `archived && !flowIncludeArchived && !pinnedInFlow`) and the session never rendered; only the `flowNodeParents` write survived, with no visible effect. Switched to the correct API and pin both shapes (`rowId` + `sid`) so `isFlowPinned`'s id-or-session_id lookup hits regardless of which one the row carries.
- Two flow-board fixes:

1. **Canvas no longer extends forever past content.** Previously the canvas was sized to `max(content + tiny pad, viewport)` — so on a wide viewport with sparse content, the canvas became huge and you had to pan through screens of empty grid to find the next cluster. Now the canvas hugs content + a 5-grid-cell (160px) buffer on each side, and the area past the canvas (the unreachable .flow-board background) gets a faint diagonal-stripe pattern + the canvas itself gets a dashed orange outline so the boundary reads as "this is the edge, can't pan past it".

2. **Node text stays readable when the canvas is zoomed out.** `.flow-world` applies `transform: scale(--flow-zoom)` which shrinks everything linearly with zoom — at 62% the title font dropped to ~8px on-screen and got unreadable. Each node's title / meta / kicker now uses `clamp(base, base / zoom, 2× base)` so the on-screen pixel size stays near the base when zoomed out (and never blows up to comically huge at extreme zoom-outs).
- Dropping a node on top of another node no longer leaves them overlapping. On pointer-up the drop handler now runs `_flowResolveNodeOverlap` against every non-dragged node — if the dropped position collides with anything, the dragged node is pushed in the cheapest cardinal direction (right / down / left / up) by the minimum needed to clear, with a 4 px enforced gap. Iterates up to 50 times so chained collisions resolve cleanly. Only runs when the drop landed on empty canvas — drops onto a real drop-target (reparent to repo/object, add-to-group-chat) keep their existing semantics.
- Show Flow repo work items that only exist in the Flow markdown index, even when they have no visible sessions or drafts.
- Fixed Flow repo/object clicks leaking an empty Files panel into the right sidebar.
- Attach Flow session nodes to their repo when the session row only reports `session_cwd`/`cwd`.
- Headless Claude resume/spawn prompts now strip lone UTF-16 surrogates at the final stream-JSON writer, and the regression tests no longer contain literal surrogate escape text that can poison another agent's transcript.
- Sent messages that the agent never acknowledges no longer vanish silently from the conv view. Earlier, after a 5m15s timeout, the pending `.event.user_text.pending` div was just removed — the user would see their typed text gone and assume it had been delivered. Now the timeout converts the div to a `.not-acknowledged` state with a red border, a "⚠ Not acknowledged by the agent — your message may not have been delivered" label, a **Re-send** button (re-injects via the standard `injectToSession`), and a × to dismiss. The text the user typed is preserved as the bubble's body so they can copy it if needed, even after dismiss.
- Fixed slash command picker rows so mouse and touch presses select the command instead of leaving the dropdown open.
- The terminal panel now auto-scrolls reliably as new output arrives. Root: the "is user near the bottom" check ran AFTER the new line was appended to `#termLog`, so `scrollHeight` had already inflated by the just-added height and the threshold (`< 80px from bottom`) was missed by exactly that much. Users who were glued to the bottom saw the autoscroll silently skip. Fix: capture `wasNearBottom` BEFORE the `appendChild`, decide based on that. Scrolling-up-to-read-history still pauses autoscroll — that intentional behavior is unchanged.
- The terminal panel's "Pick a repo" placeholder is now clickable. Previously the label was passive text — user had no way to actually pick a repo from inside the terminal panel and had to navigate back to the sidebar dropdown. Now the placeholder shows a pointer cursor and click opens the existing repo-picker modal. `openRepoPickerModal` is exposed on `window.cccOpenRepoPicker` so inline `<script>` blocks living outside the main app.js IIFE (like the terminal panel's script) can call it. A new `ccc-repo-changed` CustomEvent fires whenever `setArchiveFolderFilter` changes the active repo so the terminal panel refreshes its cwd display without polling.

## [4.9.0] - 2026-06-06

### Added
- Codex sessions now show a live state badge (Working / Idle / Stuck / Offline) on the conversation row and in the conversation pane, derived from the rollout log — fixing pool-model codex sessions that previously showed no activity indicator.
- Flow edges (the curved lines connecting child nodes to their parent object/repo) are now first-class objects you can manipulate:

- **Click an edge to select it.** Selected edges thicken and turn orange so they stand out from the rest of the board.
- **Backspace / Delete with an edge selected** removes the parent assignment; the child falls back to its default repo group (or no parent). Skipped automatically when focus is in a text field so the shortcut doesn't hijack typing.
- **Drag any edge to reconnect it.** Pointer-down on the line starts a reparent drag — a dashed ghost line follows the cursor, candidate parent nodes light up orange, and dropping on one re-links the child to that new parent. Drop outside any node to cancel. Cycle-prevention: a node can't become its own ancestor.
- **Click background or hit Escape** to clear the edge selection.

Edges now render as `<g class="flow-edge">` carrying a wide invisible hit path on top of the thin visible line — clicking the visible 1.6px stroke is unreasonably hard, so the hit-target widens to 14px while staying invisible.
- Group chats are now first-class nodes on the Flow workspace alongside repos and objects:

- **Render**: every entry in the existing `_gcActiveChats` cache shows up as a cyan-accented `flow-node-group-chat` card with the chat's topic, participant count, status, and last-activity timestamp.
- **"+ Group chat" toolbar button** sits next to "+ Object". Click it and the existing new-group-chat dialog (window-prompt for the name, `/api/coordinate` POST) runs; once `pollGcActive` refreshes, the new node appears on the board automatically.
- **Drag a session node onto a group-chat node** to add the session as a participant — same outcome as dragging a conv-list row onto a chat row in the sidebar. The session card snaps back to its repo cluster (sessions stay under their repo for layout purposes; the chat just registers the participation via `/api/group-chats/add-participant`).
- **Click a group-chat node** to open the chat reader through the existing `openGroupChatReader` entry point.

All three node kinds (repo / object / group-chat) participate in the Organize layout the same way — they anchor at their current position and the overlap resolver minimises movement.
- Added a button to the Flow popout's toolbar (the small split-rectangle icon) that toggles a conversation reader pane on the right side of the popout window. With the reader on, clicking a node in the flow board mounts that conversation into the right pane through the normal `selectConversation` path — same conv reader, same input bar, same TTS / Esc / Send buttons. With the reader off (the default), the flow board fills the whole popout. The toggle is persisted across popout reloads in localStorage (`ccc-flow-popout-reader`). No new conv-rendering code — just un-hides the existing main pane and splits the viewport via CSS.
- The Flow view now has its own pop-out button in the flow toolbar (next to the Expand toggle). Click it and the whole Flow board opens in its own window — a native CCC window when running inside the macOS app, a browser popup otherwise — reusing the same `window.open` + `cccNative.openPopout` + `/api/open-browser` fallback chain the conversation pop-out already uses. Boot-time detection of `?ccc_popout=flow` adds a `body.flow-popout` class, forces `ccc-session-view=flow` in localStorage so the popped-out tab lands on the board immediately, sets the window title to "Flow", and CSS hides every other surface (main pane, topbar, attention panel, conv list, kanban) so the flow board fills the viewport. The button is hidden inside the popout itself (no point popping a popout).
- Flow popout's conv reader (right pane) is now draggable: a 6px column between the flow board and the reader can be dragged left to widen the reader or right to narrow it. Width persists across reloads in `ccc-flow-reader-width`. Bounds: min 280px, max viewport width − 320px so the flow board stays usable. The CSS custom prop `--flow-reader-width` drives the .main flex-basis so the change is instant and animation-free.
- Flow adds Record mode and Organize+ for replaying recorded manual layout preferences.
- Flow repo/object nodes now open editable Markdown-backed work-item status pages in the conversation pane, with refreshable auto sections and deterministic per-work-item accent colors on the board.
- New "Group chats" modal lists every group chat with a per-row pause / unpause button. Opens from the small ⚙ button next to "+ New Group chat" in the sidebar. Each row shows the topic, current status (active / paused / closed) in colour, the participant count, and time since last activity. Pausing or resuming routes through the existing `setGroupChatPaused` API (and benefits from the optimistic local update so the row's status flips immediately). Sort: newest activity first. Esc or backdrop click closes the modal.
- Cmd+` cycles through CCC's open windows (main ↔ flow popout ↔ conversation popout), and Cmd+Shift+` cycles in reverse. Both surface as explicit "Cycle Through Windows" / "Cycle Through Windows (Reverse)" items in the Window menu, so the keystroke is bound at the menu-bar level — macOS' default Cmd+` works for AppKit apps with multiple windows, but WKWebView often swallows the keystroke before AppKit sees it, which is why pop-outs felt like dead ends. DMG users get this only via a Sparkle release (scripts/macapp/ change).
- ``` ```mermaid ``` fenced code blocks in assistant messages now render as actual SVG diagrams instead of showing raw `flowchart TD …` source. `renderCodeBlock` emits a `.mermaid-block` carrier whose `.mermaid-source` pre is the offline fallback; a lazy loader fetches `mermaid@10` from `cdn.jsdelivr.net` on first appearance and converts every pending block into an SVG. Hooked into the existing conv-view MutationObserver (the same one that tags blocks for RTL), so every render path — assistant text, stream bubbles, group-chat messages, issue bodies — picks up the rendering for free. Loader is cached after first call; if the CDN is unreachable, the fallback source pre stays visible with a `data-mermaid-error="load-failed"` marker. Diagram theme follows the dashboard theme (`dark` by default, `default` when `[data-theme=light]`).
- The status rail (right-side panel with Original ask / Activity / Files) now has a quick-close × button in its top-right corner. Click it and the rail collapses immediately and stays collapsed across reloads (writes `ccc-status-rail-collapsed=1`, same persistence as the existing topbar toggle). Previously the only way to close the rail was to drag the resizer to the edge or find the topbar toggle button — neither obvious. The × only shows when the rail is open in right-position mode, so it doesn't appear when the rail is already collapsed (the topbar restore button handles the un-collapse).
- Text-to-speech playback now has a live rate knob next to the TTS button — a thin range slider that appears while playback is active or paused, defaulting to 1.25× and tunable between 0.5× and 2.5×. Dragging it cancels the in-flight utterance and re-speaks from the most recent word boundary so the new rate kicks in within ~180ms (debounced so per-pixel drags don't stutter), instead of having to wait for the next message to hear the change. The rate is persisted to localStorage (`ccc-tts-rate`) so it sticks across sessions — set it to 1.2× once and it stays there.

### Changed
- Conversation row's live-tool pill now shows just the tool label (e.g. "Reading file" — glowing when in-flight) instead of "Reading file ...s/claude-command-center/static/app.js". The path detail was ellipsizing into unreadable suffixes and pushing the rest of the row meta (size, branch, age, action buttons) off-screen on narrower sidebars. The full file/command still appears in the hover title, so users who want to confirm exactly what's being touched can read it there.
- Shifted Cursor IDE integration from a planned full two-way chat sync to a metadata bookmark sync. Cursor's Desktop IDE compiles chat UI state into an undocumented Protobuf Merkle tree in `store.db` rather than simple JSON strings. Injecting full chat history natively carries a severe risk of corrupting user workspaces when Cursor pushes minor internal updates. CCC now safely injects only the session metadata into `store.db` so you can see your CLI sessions listed in the IDE sidebar, but the full interactive chat history remains safely decoupled in the CCC dashboard.
- Flow board background now has extra padded pan space around every edge so top-left items can be dragged toward the center of the viewport.
- The Flow toggle button (☷ icon in the sidebar header) now pops the Flow board into its own window instead of swapping the sidebar contents in-place. Reuses the existing `openFlowPopout` helper — native CCC window inside the macOS app, browser popup otherwise. When clicked from INSIDE the flow popout itself, falls back to the legacy in-sidebar swap (no point popping a popout). The "+ New session" / "+ New Group chat" panel and the conv list stay visible in the main window so the user can keep working without flipping sidebar modes.
- Flow "Organize" is now incremental — it keeps repos and objects exactly where you put them and only moves them when it absolutely has to. Per user request: "move repos and objects as least as possible. The only case we're OK moving them is if we cannot form a rectangle that includes the sessions beneath them and the object."

Previously every run bin-packed every chain from the top-left, which scrambled a board the moment you ran it. Now each chain anchors at its root's current position; if two chain bounding boxes overlap, a greedy resolver picks the worst-overlapping pair, pushes the chain that has moved less so far by the minimum right/down amount, and repeats until clean. Re-running Organize on an already-tidy board is a no-op (zero pixels moved). The toast at the end reports the total pixel displacement so you can see how much it had to nudge.

Untouched chains (first-ever Organize, root still at 0,0) seed from the legacy bin-pack cursor so a fresh board still produces a tidy initial layout. The minimum-displacement rule is now R10 in the in-source algorithm doc block.

### Fixed
- "Active Group chat" pill no longer lingers after the user stops orchestration. Two fixes in `gcShouldShowActivePill`:

1. **Hard short-circuit on paused / closed / orchestrator-off.** A chat with `status === 'paused'`, `paused === true`, or `orchestrator_timer_active === false` returns false from the show-gate immediately — the pill claims "active right now"; the moment the user clicks Stop, the pill must respect that, not coast on the trigger-freshness window.

2. **Dropped `last_mtime` from the freshness calc.** It's the chat file's stat mtime which the server bumps on metadata writes (name_map updates, polled sidecar writes), not real message arrivals. The label-side code already filtered it out for the same reason; the show/hide gate now matches.

Plus an optimistic local patch in `setGroupChatPaused` so the pill drops within one render tick of the Stop click instead of waiting for the next 15s `gcActive` poll to land.
- Annotations and any text routed through `_inject_text_into_session` are now stripped of unpaired UTF-16 surrogate code points (U+D800..U+DFFF) before they can reach an Anthropic API call. Symptom: when a pasted annotation or selected DOM text carried a lone surrogate (the browser's clipboard / selection APIs can split a surrogate pair, especially when a selection ends mid-emoji), the downstream Claude session POSTed a request body containing that surrogate and Anthropic rejected it with `API Error: 400 The request body is not valid JSON: no low surrogate in string: line 1 column N (char N)` — same root as `anthropics/claude-code#16294`. Fix: new `_strip_lone_surrogates` helper at the server boundary, called from `_annotation_text` (covers `/api/annotations` and `enqueue_annotation_ux_fixes_queue` payloads) and from `_inject_text_into_session` (covers every other inject path as belt-and-suspenders). Paired surrogates — real astral-plane characters like 😀 (U+1F600), which Python stores as a single code point — pass through unchanged; only LONE surrogates are dropped.
- Fixed Codex slash commands so CCC offers the Codex command catalog and routes `/...` commands through a live Codex terminal instead of sending them as headless prompts.
- Context percentage compact now uses a dedicated compact API instead of injecting `/compact` as ordinary text. Live Claude terminals receive the slash command directly; busy terminals queue it; dormant Claude sessions open an interactive `claude --resume` terminal and run `/compact` there, avoiding the broken headless-resume fallback.
- Cursor backfill now correctly sets the `lastUpdatedAt` field to match the most recent transcript activity, ensuring fresh sessions appear at the top of the Cursor IDE history.
- Cursor sessions that have gone idle no longer show a stale "▶ Bash /bin/zsh -c …" in-flight pill on their sidebar row. Root: cursor JSONLs don't carry per-event timestamps, so `pending_tool_ts` falls back to the JSONL file's mtime, which keeps refreshing as the file appends metadata-only lines. The codex stale-tool check compares `now - pending_tool_ts` against a 15-minute threshold and never tripped because the ts kept looking fresh. A finished cursor turn whose last event was a tool_use would therefore display the in-flight pill indefinitely.

Fix: `_cursor_activity_fields_from_tail` now checks file idleness directly — if the JSONL hasn't been written to in the configured window (default 60s, env `CCC_CURSOR_IDLE_SEC`), it returns empty activity fields regardless of the dangling pending_tool. The pill drops as soon as the session stops emitting events.
- Flow button opens or focuses the Flow popout without embedding Flow in the main sidebar.
- When creating a new flow object via the "+ Object" toolbar button, the new node now lands where the input modal was instead of stacking into a fixed top-left grid. The modal's center is captured *before* awaiting the user's OK (capturing it after would read a zeroed rect since the modal cleans up to `display:none` first), then translated into flow-canvas coordinates accounting for the current `flowZoom` and the canvas's bounding rect. The node is centered on that point. Window-prompt fallback still uses the old grid layout when the modal element isn't available.
- Flow "Organize" no longer lets one repo cluster overlay a child object that sits nested under the previous repo. Root: the placement loop advanced the row cursor by the top-level cluster's own width only — nested clusters were placed to the right of their ancestor but didn't extend the row's right edge, so the next top-level cluster slid right over them. Refactor: group clusters into chains (top-level root + every cluster transitively nested under it), simulate each chain at origin to learn its combined bounding box, then bin-pack chains as single units. The row-budget wrap check now sees the full chain width, so wide chains wrap to a new row instead of bleeding under the next one.
- Two flow-board fixes:

1. **Background pan no longer hitches every 90s.** The `archiveTimes` poller fired its `refreshArchiveData` fetch unconditionally; even though the resulting `renderArchiveList` correctly deferred itself when a sidebar drag was in progress, the queued render kicked in right after the drag ended and could clip the pan. Wrap the poller body with `deferSidebarRenderIfDragging()` so the whole tick skips while panning — the flush-after-drag hook still replays the deferred render the moment the user releases.

2. **Nested objects / repos now stack BELOW their parent, not to the right** when first added. The unplaced-nested seed used to default to `ancestor.right + NESTED_GAP_X` which placed a child repo next to its parent object; the user wanted the layout to match the "Small Projects → video-claw / usage_on_mac" stack-below shape. Seed is now `(ancestor.x, ancestor.y + ancestor.h + CLUSTER_MARGIN)`. Multiple unplaced siblings start at the same slot and the overlap resolver stacks them further down.
- Releasing a flow-board pan no longer snaps the view back to where it started before the drag. Root: `renderFlowSidebar` rewrites `$flow.innerHTML`, which wipes the element's `scrollLeft/scrollTop`. While the user was actively panning, the in-progress drag suppressed renders correctly; the moment they released, the deferred-after-drag flush ran `renderFlowSidebar` and the innerHTML write reset the scroll. Fix: capture the previous scroll position before the rewrite and restore it immediately after `applyFlowZoom` settles the canvas size. The pan now sticks where the user released.
- Flow board pan (click-and-drag the background) no longer jumps every few seconds while you hold the drag. Root: `isSidebarDragInProgress` self-heals by checking the DOM for a `.dragging`-class element — if the boolean flag is true but no node carries that class, it clears the flag (defense against stuck-true after a cancelled drag). The flow pan calls `beginSidebarDrag` but doesn't add `.dragging` to any node (it's dragging the BACKGROUND, not a node), so the self-heal cleared the flag within one render tick. Once cleared, the next periodic `liveStatus` or `liveSessionsActivity` tick passed through `_scheduleSidebarRender` → `renderSidebar` unimpeded, swapped the flow board DOM mid-pan, and the user saw nodes jump. Fix: the pan handler now sets `.is-panning` on the flow board element while the drag is active, and the self-heal selector includes `.flow-board.is-panning` — so the flag stays honestly true for the full pan duration and pollers' renders correctly defer until release.
- The "+ New session / + New Group chat" panel no longer shows up in the Flow pop-out window. It's an entry point into the main dashboard's session-creation flow and has no business in a dedicated flow board view. Added `.new-session-panel` to the `body.flow-popout` hide list alongside the conv list, search bar, topbar, etc.
- Flow wheel/trackpad zoom now defers sidebar refresh renders while the zoom gesture is active, matching the existing pan guard so periodic refreshes cannot interrupt the gesture or snap the board mid-zoom.
- "Launch in Terminal" no longer hallucinates a deleted-worktree cwd and drops the user in their home dir. Two-layer fix:

1. **Server (`find_codex_conversations`)** — `effective_cwd` used to be `tail_worktree_path or cwd`, surfacing whatever path the JSONL tail extracted from an old `cd <…>` Bash command. If that worktree was since deleted, the row carried a non-existent path. Now picks the first cwd candidate that still exists on disk via the new `_first_existing_dir` helper (tail → cwd → pinned), falling back to the literal worktree path only when nothing exists.

2. **Client (`buildResumeCommand`)** — for missing cwds that don't match the `.claude/worktrees/<branch>` recreation pattern (e.g. ad-hoc `BYM-Finie-push-reschedule-sGH1nB`), `cd '/...' && resume` would fail (no such dir) and the `&&` would block the resume. Now falls back to `currentSession.repoPath` when known; drops the `cd` entirely (runs resume from the user's terminal pwd) when no repo path is available.
- Mobile single-column layout (conv list full-width → tap a row → conv pane slides in → back button returns to list) now triggers on every phone, including iPhone landscape. Root: the breakpoint was 768px (JS `_mobileMQ`) / 720px (back button CSS) / 768px (main-overlay CSS). iPhone Pro Max landscape is 932px and even baseline iPhone landscape is 844px — both exceeded all three thresholds, so `isMobile()` returned false and `mobileShowForCurrentMode` no-op'd. The user saw the desktop dual-pane layout cramped onto a phone with no back button. Aligned all three to 950px (covers up to iPhone Pro Max landscape with a small safety margin). The wiring (`selectConversation → mobileShowForCurrentMode → mobile-show-main → translateX(0)`, back button → `mobileShowMain(false)`) was already in place; this just opens it to the right viewports.
- Mobile conversations keep a visible back-to-list button inside the conversation pane.
- Mobile conversations keep one header while preserving the back-to-list button.
- On mobile, the page now lands on the conv list instead of the auto-restored conv pane. Root: `restoreLastConversation` runs at boot and calls `selectConversation` for whichever conv was open last, which in turn triggers `mobileShowForCurrentMode` and slides the conv pane over the sidebar. The user therefore landed on a conv overlay every page load and never saw the list — opposite of the standard phone pattern. Fix: when the restore loop completes on a mobile viewport, call `mobileShowMain(false)` to slide the conv pane back off-screen. The conv stays loaded so tapping a row brings it back instantly with no fetch latency.
- Three mobile toolbar fixes in one ship:

1. **Reverted the temporary blue Annotate button** — it had served its purpose as a cache-bust probe and the user confirmed new CSS reaches the browser.

2. **Topbar now fits one row on phones** instead of wrapping into a second row that pushed the back button off-screen. Hidden at `max-width: 950px`: Update pill, Report-a-bug, Annotate / Screen / Notes, Worktrees, Stats, Terminal, Vercel / localhost deploy pills, and the status-rail position toggle. None of these are phone-friendly anyway. The breadcrumb now flexes to fill remaining space; its category chip caps at 96px so the conv title gets visible room.

3. **Right status rail (Original ask / Activity / Files) defaults to collapsed on mobile.** The mobile viewport doesn't have the spare width to host the rail, and surfacing it pinches the conv reader into a narrow column. Boot-time check in `index.html` adds `status-rail-collapsed` when the viewport is ≤950px UNLESS the user has explicitly opened it (localStorage = '0'); the desktop default behavior is unchanged.
- Organize now respects hand-placed nested objects. Previous R10 implementation only anchored the chain ROOT at its current position — every nested cluster was placed at a chain-derived offset (`ancestor.right + NESTED_GAP_X, ancestor.top`), so a nested object you'd dragged anywhere different would snap back to "right of ancestor" on every Organize run. New behavior: every cluster (root AND nested) anchors at its own parent's current `offsetLeft/offsetTop`. The overlap resolver runs over all clusters as independent units instead of as chain bounding boxes, so a nested object can stay where you put it while its repo and sibling repos stay where THEY were too. Unplaced clusters still fall back to sensible seeds — bin-pack cursor for top-level, "right of ancestor" for nested — so first-ever Organize still tidies a fresh board.
- Inline session rename no longer gets stuck in edit mode when the sidebar search box is open (or focused). Root: the rename input is itself a text input, and after Enter/blur focus is either still on it or has moved to the search box (also text) — `shouldPauseSidebarRender` returns true for either, so the post-commit `renderSidebar` call early-returned and the rename input was never swapped back for the rendered title. Same class of bug as the "Sending… pill" fix shipped earlier. Fix: the rename commit's `renderSidebar` call now passes `{ force: true }` to bypass the periodic-pause guard for user-initiated paints. The save still happens (the API call ran), it just wasn't visible.
- Sidebar search now hides active and archived group-chat rows so search results stay focused on matching sessions/issues instead of showing group-chat navigation rows in In progress or Archived.
- Command tool results now attach to the matching command and show a visible result/error label.
- User-typed messages no longer disappear from the conv view when `cleanIssuePrompt` over-strips them. Root: the conv reader runs the JSONL user_text through `cleanIssuePrompt` (which removes spawn-prompt boilerplate, session-state instructions, slash-command markup, etc.) before rendering. If the cleanup eats the entire body — possible when a regex matches too broadly or the user's prose happens to look like template plumbing — the user_text div rendered with just a "User" label and no content. Combined with the pending-echo dedupe (which removes the optimistic stub the moment a matching JSONL event arrives), the user saw their sent message silently disappear. Safety net: when `cleanIssuePrompt` returns empty but the raw `ev.text` had content, fall back to the raw text. The user's typed words never disappear from their own conv view.

## [4.8.0] - 2026-06-05

### Added
- Conversation header now carries a pop-out button (next to the size badge) for users who would rather click than drag. Tap it and the active pane's conversation opens in its own window — native CCC window when running inside the macOS app, browser popup otherwise — reusing the same `openConversationPopout` helper that already powers the drag-out-of-window gesture. The button is delegated at the document level so it survives every breadcrumb rewrite, and it's hidden inside the pop-out itself (no point popping a popout). Keyboard accessible with a visible focus ring.
- Added automatic Cursor IDE integration for all CCC-spawned and resumed Cursor CLI/agent sessions. Spawned sessions are registered in both the Cursor IDE's local workspace SQLite database (under the `composer.composerData` key) and the global storage database (under the `composer.composerHeaders` key) on macOS, Windows, and Linux, making them appear natively in the Cursor IDE's sidebar and composer history.
- The context-% badge on each conversation row is now a one-click shortcut to `/compact`. Click the percentage (e.g. "82%") and CCC asks "Context is at 82%. Compact <session title> now? (Sends /compact to the session.)" — confirm and `/compact` is injected via the existing `/api/inject-input` path. Same toast feedback as any other inject: "/compact sent" on success, "/compact failed: …" on error. The badge gets a `cursor: pointer` and a faint hover lift so it reads as an action target; keyboard-accessible via `role="button"` + Enter/Space. Clicking the badge does not also open the conversation — it's excluded from the row-click handler.

### Changed
- "Add to UX fixes queue" in the annotation editor now closes the modal immediately on click instead of leaving it open while the API call is in flight. The annotation is already persisted via `persistAnnotation` upstream — closing early is safe — and feedback (success or failure) arrives as a toast a moment later. Failure toasts surface the underlying error message ("UX fixes queue failed: …") so the user knows whether to retry. Same treatment for the in-page editor and the screen-capture editor.
- The "Session is asking a question" surface is no longer a body-level modal overlay — it now renders as an inline card mounted inside the active conversation view, pinned to the bottom via `position: sticky`. Inheriting the conv pane's font stack means the question header, prompt, options, and "Other / type your own" input all match the surrounding conversation typography instead of the previous modal-specific font. Same answer flow (single-pick / multi-pick / free-text → POST `/api/answer-question`) and the "Answer in terminal" escape hatch are preserved; only the surface changed. The card tears down the same way the modal did — on successful submit, when the session stops asking, or when the user navigates to a different conversation.

### Fixed
- Scrolling down in a conversation no longer fails to make progress while the "Earlier ask" top box blinks. Root: the conv view's pin-to-bottom MutationObserver watched `childList + subtree + characterData` on the entire view — which includes the in-view `.conv-sticky-header`. Every scroll tick, the dynamic-ask tracker rewrites the earlier-ask slot's text to mirror whichever user message is just above the threshold; the observer treated that text rewrite as new content and, when the user was anywhere near the bottom, called `scrollConversationToEnd(view)` — instantly snapping the scroll back. The visible symptom: scroll input was consumed but the position didn't move, and the top box flashed text as the tracker fought the scroll. Fix: filter mutations whose target lives inside `.conv-sticky-header` before deciding to auto-scroll; only actual conversation-content mutations re-trigger the pin-to-bottom behavior.
- Cursor conversation events no longer all show "just now". Root: cursor transcripts (`~/.cursor/projects/<slug>/agent-transcripts/<sid>/<sid>.jsonl`) record only `role` + `message` per line — no per-event timestamp — so `_parse_cursor_event` returned `ts=""` for every row, and the browser's render path fell back to `nowStamp()` (the current wall-clock time). Every event therefore claimed it had just happened, regardless of whether it was 5 minutes or 8 hours old. Since cursor's transcripts are streamed append-only, we approximate per-event time by linearly interpolating between the JSONL's birthtime (first event) and mtime (last event). Distinct, monotonic, honest-about-being-approximate — better than fabricated "now"s. Falls back to mtime-everywhere when birthtime isn't available (Linux without `st_birthtime`).
- Closing a conversation pop-out window (or the main window momentarily) in the macOS app no longer terminates the entire app and tears down every other window plus the bundled server. Root: `AppDelegate.applicationShouldTerminateAfterLastWindowClosed` was hard-coded to `true`, so any "zero visible windows" moment — closing a popout when the main was minimized or in a transient zero-window state — quit CCC. Changed to `false`, matching standard full-GUI-app behavior (Safari, Mail, etc.): closing windows leaves the app running, Cmd+Q is the explicit quit path. Added `applicationShouldHandleReopen` so a dock-click re-shows the main window when the user has closed everything. DMG users get this only via a Sparkle release (per docs/RELEASING.md — `scripts/macapp/` changes need a versioned DMG); curl / brew users get the JS/CSS side automatically on next `./run.sh`.
- Fixed an issue where some Cursor agent sessions (including manually discovered ones, and ones spawned in directories not yet opened in the IDE) were missing from the Cursor IDE sidebar. The system now automatically creates missing workspace storage folders and backfills all discovered transcripts.
- Repo paths containing `+` (e.g. `/Users/.../BYM+Finie`) no longer 400 from every API endpoint that takes `repo_path`. Root: `+` decodes to a space in a URL query string, so `/api/sessions?repo_path=/Users/.../BYM+Finie` arrived at the server as `/Users/.../BYM Finie`, which matched no real directory and bounced. Fix: `resolve_repo_path()` now treats the as-given path as the primary attempt; if it doesn't resolve, the helper tries `+`/space swap variants of the input and accepts exactly one match against the known-repos registry or a real on-disk repo. Ambiguous matches (multiple variants exist) raise an explicit error instead of guessing. Every endpoint that takes `repo_path` funnels through this validator, so one fix covers them all. Test: `test_repo_path_with_plus_resolves_when_query_decoded_to_space` creates `BYM+Finie/.git` and asserts both the exact and the `+→space` mangled form resolve.
- The "● Sending…" pill in the sidebar conversation row now lights up the instant the user hits Send instead of waiting up to a poller cycle. Root: `renderSidebar` early-returned whenever focus was in a textarea — a guard meant to keep background pollers from yanking the list around while the user types in the conv input or search box. But hitting Enter to send a message also leaves focus in the textarea, so `markSessionSending`'s `renderSidebar()` call was suppressed by the same guard. The sidebar then only refreshed on the next 5s `liveStatus` tick or later. Fix: `renderSidebar` accepts a `{force: true}` option that bypasses the periodic-pause guard (rename and drag guards are still respected); `markSessionSending` and `clearSessionSending` use it so user-initiated state changes paint synchronously.
- `GET /api/sessions?repo_path=<heavy-repo>` no longer times out on repos with many sessions whose recorded `cwd` no longer exists (deleted worktrees, moved checkouts). Root cause: `_relocate_missing_session_cwd` did a full `os.walk` (up to 8000 dirs per root, ~4 roots) every time a session's recorded cwd was missing, and the cache lived only in memory — so every server restart re-paid the full cost. On a worktree-heavy repo (BYM+Finie, 128 missing cwds) this added up to ~40s per cold scan, beyond curl's 15s default and beyond any reasonable UI patience. Fixes: (1) persist `_session_cwd_relocation_cache` to disk (`~/.claude/command-center/cwd-relocation-cache.json`, schema-versioned, lazily revalidated on read so a restored worktree gets re-resolved); (2) per-request time budget for relocation walks (env: `CCC_CWD_RELOCATION_BUDGET_S`, default 1.5s) that short-circuits remaining missing-cwd resolutions to None for the rest of the request — uncached so the next call can resume; (3) per-root visit cap dialed from 8000 → 2000 (env: `CCC_CWD_RELOCATION_VISIT_CAP`). Result on BYM+Finie: 49s → 7.3s on the truest-cold first scan, then 1.6s on every subsequent scan as the cache fills. Test: `test_find_conversations_honors_relocation_budget` seeds 200 sessions all pointing at a deleted cwd, sets the budget to 0.5s, and asserts the scan returns within 3s.

## [4.7.0] - 2026-06-03

### Added
- Annotation screenshots forwarded through `/api/annotations/ux-fixes-queue` now render inline in the conv view instead of appearing as a bare absolute path. Two changes: (1) `/api/pasted-image` sandbox extended to also allow files under `~/.claude/command-center/annotation-screenshots/`, and (2) `linkifyPastedImages` gained an `ANNOTATION_IMG_RE` regex that rewrites any matching path into an `<img class="msg-image">` pointing back at the same endpoint. Keeps the lazy-load and cache headers the existing pasted-image path already had.
- "Add to UX fixes queue" in the annotation editor now fires an immediate "Sending annotation to UX fixes queue…" toast at click time, so you don't have to wait for the network round-trip to see that something happened. The existing success/error toast still follows once the request lands.
- Implement Escape/interrupt capability for Codex sessions. Clicking the Esc button in the composer bar or pressing the physical Escape key on the keyboard sends `SIGINT` (Ctrl+C) to terminate the running Codex process (which does not natively handle Escape keystrokes), supporting both headless spawns and terminal window runs.
- Fixed a liveness detection bug where spawned Codex and Gemini sessions were not correctly identified as live by the backend, which hid the "ESC" button in the dashboard's input composer.
- Added a Codex steer action in the composer. Normal Send queues behind a running Codex turn; the steer button immediately pushes input into that active turn through Codex app-server `turn/steer` when supported.
- CCC now snapshots a session's JSONL to `~/.claude/command-center/compact-backups/<sid>-<timestamp>.jsonl` whenever a `/compact` command is detected in the inject path — before Claude Code rewrites the on-disk transcript. Claude Code's `/compact` deletes the original message history (replaces with the compacted summary), and users only discover this after the fact when scrolling back finds the pre-compact messages gone. Keeps the 10 most-recent backups per session; older ones rotate out. The in-progress banner now mentions the backup location so users know recovery is available.
- /compact now has clear in-progress and result UI. (1) When the user sends `/compact`, a sticky banner appears in the conversation view — "Compacting conversation context… Claude is summarizing the prior turns. This usually takes 1-3 minutes." with a spinner, so the user knows the request is still running during the 1-3 minute wait. (2) When the compact-resume block lands (the long "This session is being continued from a previous conversation…" user_text), it's now wrapped in a collapsible card with a click-to-expand toggle. Intro line is always visible; full body (numbered sections) is hidden by default and scrollable when expanded, so the active conversation isn't drowned by it.
- Conversation pane header now shows the JSONL transcript size next to the title (e.g. `5.2 MB`). Helps correlate slow first-paint with sheer conversation size — large sessions take noticeably longer to parse and render, and the badge makes that visible. Pulled directly from the row's `size` field; cleared when the row has no known size (issue/PR rows, new-session mode). The conv list rows already show size in their inline meta strip; this surfaces the same data in the place the user is staring at while the conversation loads.
- Conversation view now follows new content automatically when you were already at the bottom — any path that adds content (SSE events, streaming bubble, re-render, etc.) re-scrolls to the new bottom. If you scroll up to read earlier text, the auto-scroll stops; scrolling back to the bottom re-enables it. The clickable "End" button still works as the manual jump. Implemented via a per-view MutationObserver tied to a `_pinnedToBottom` flag that scroll events keep in sync.
- Added Cursor IDE agent view visibility integration. Spawned and resumed Cursor CLI sessions now automatically appear in the Cursor IDE agent view by writing workspace metadata databases directly under `~/.cursor/chats/<project_md5>/<session_id>/store.db`, with a background backfill scan at server startup to ensure existing recent sessions are also registered.
- Added Cursor as a dashboard engine alongside Claude, Codex, and Antigravity. CCC can discover Cursor agent transcripts, spawn headless `cursor-agent` runs, resume existing Cursor chats, show Cursor rows/logs in the UI, and manage Cursor spawn defaults.
- Added `scripts/cut-release.sh` — a single command that cuts a full release (changelog rollup, version bump, tag, GitHub release, notarized DMG + Sparkle appcast, and Homebrew formula bump with auto-computed sha256), with `--dry-run`, `--skip-dmg`, and `--notes-file` options.
- Flow board now remembers whether you had it expanded (full-screen) and restores that state on the next page load. Persisted via `localStorage['ccc-flow-expanded']`. The toggle (chevron in the flow toolbar) writes the new state on every click; reload picks it up at init time and applies it as soon as the flow view renders.
- New "Organize" button in the flow toolbar. Keeps every parent (repo + object) exactly where it is, then lays out each parent's session children in a tidy grid right under it — most recent session leftmost, descending recency rightward and downward. Useful after a drag-and-drop session that left children scattered.
- Flow board gains a per-session pin that's independent of the conv-list pin. Hover any session card in flow view and a 📌 button appears next to the archive icon — click to pin that session to the flow board. Pinned sessions stay visible in flow even when archived and "Include archived" is off. Stored client-side at `localStorage['ccc-flow-pinned-sessions']` so the pin survives reloads but doesn't leak into the regular conversation list.
- Flow session cards now carry a compact chip strip mirroring the regular conv list: a single lifecycle chip (uncommitted | PR # / state | pushed | committed | no edits — priority chain identical to the list), a live activity chip when the agent is mid-tool (yellow pulsing "WIP" or the tool name) or paused waiting on input (cyan "WAITING"), and a numeric "N commits" chip when the server exposes a commit count. Also bumps inter-session spacing inside a cluster (CHILD_GAP_X 14→18, CHILD_GAP_Y 10→16, SESSION_GAP_BELOW_PARENT 14→18) so chips have room to breathe.
- Flow toolbar now has its own "Annotate" button. The global topbar (where Annotate normally lives) is hidden in expanded flow view, so previously you had to collapse the flow board just to grab a note. The new button delegates to the existing `#annotationStartBtn` click handler — same behavior, just reachable from the flow toolbar.
- Group chat input now autocompletes `@` mentions against the chat's participants. Type `@` and a floating menu shows matching participant names (filter by display-name or 8-char short-id, max 8 results). Arrow keys to navigate, Enter / Tab to commit, click to pick, Esc to dismiss. Inserts `@<full-name> ` so the nudge mention-scan picks it up cleanly. Participant list comes from the reader's live `name_map` so newly-joined sessions appear without a reload.
- Group-chat messages now align chat-style: each participant stays on its own side of the available width so the conversation reads like a thread, not a flat log. Human always lands on the right (iMessage convention for "me", green accent). Agents cycle through three stable slots — left (accent), center (purple), right-agent (orange) — based on first-seen order so each agent keeps its own column and color throughout the chat. System messages stretch full-width so the lifecycle log isn't squeezed into one side. Per-side header tinting makes each participant's column distinguishable at a glance.
- Sessions spawned by agents via `/api/sessions/spawn*` (Codex, Gemini, Cursor, Antigravity, etc.) now appear in the conv list within seconds — no waiting for a manual refresh. `/api/session-status` returns `spawn_registry_count` (running count of CCC-spawned sessions); the client's 5s `refreshLiveStatus` poll compares it against the last seen value, and any growth triggers an immediate `refreshConversationList` plus tighter follow-up polls at 1.2s / 3s to catch sessions whose JSONL materializes a moment later.
- Added `/lean-commit` slash command, `scripts/lean-commit.sh`, and `CLAUDE.md` / `AGENTS.md` guidance for Tier-A path-only commits on shared `main` (parallel sessions).
- Orchestrator panel now surfaces the last-nudge timestamp inline on the "Auto-nudge: checks every Xs, nudges ≤ every Ys" row (e.g. "· **last: 2m ago**") plus the existing dedicated "Last nudge:" row gets an absolute-time tooltip on hover. Server: bumped `last_nudge_at` resolution to take `max(in_memory last_nudge, persisted last_reminder_at)` so the timestamp stays accurate across server restarts AND when the targeted per-participant Nudge button fires (which only writes to the sidecar, not to the in-memory watcher entry). The per-participant Nudge now also bumps both stores so it shows up in the panel immediately.
- Per-participant Nudge button in the orchestrator panel. Each participant card under "Participants" now has a small Nudge action that re-injects the /group-chat prompt into just that one agent's session — wakes a specific participant up without nudging the whole group. Useful when one agent has gone quiet (e.g. "spoken 3h ago, last mentioned 2m ago"). Powered by extending `_group_chat_nudge(path, chat_uuid, target_sid="")` with a `target_sid` parameter that bypasses the auto-select-last-writer logic and pings exactly that sid; the `/api/group-chat/nudge` route now accepts `target_sid` in the payload.
- Pasting an image into any composer now shows an instant thumbnail preview above the input — using a browser-side blob URL so the preview appears the moment you paste, before the upload finishes. Once the server returns the canonical path, the pending thumbnail swaps to a final version with a hover "×" remove button that strips the path token from the input value (so the send doesn't carry an orphan reference). Wired across the standard conv input, the split-pane input, the new-session modal, and the group-chat reader input. Thumbnails clear automatically when the input goes empty post-send.
- Added real-time subscription plan limits and usage popover (5-hour limit, weekly models limit, sonnet only limit, and extra usage USD credits) retrieved dynamically from Anthropic, displayed when clicking the context usage pill at the bottom of the composer.
- Answer AskUserQuestion from the dashboard. Headless sessions used to auto-decline questions instantly; now a blocking modal surfaces the question (and its options) in the UI and feeds your pick back to the agent so it continues with your answer.
- Conversation list: each repo folder header now shows the repo's git status and a **Push all** control that orchestrates a repo-wide ship for the main checkout, with a live terminal-style log feed in the "Needs your attention" panel. The flow: auto-restores dirt whose content is already preserved in git (hand-copied PR work / behind-origin files — provably non-destructive), flags junk, nudges the sessions that own remaining changes and reads their replies back (two-way), then safely integrates by fetch + fast-forward only — refusing to rebase a shared clone in place when the branch has diverged. It never auto-commits unattributed work (there's a push-to-prod behind it); instead it surfaces the remainder split into "safe to bulk-commit (docs/infra)" vs "review (app/deploy code)" vs "junk", each offered as an **Approve / Reject** action (approve commits the infra group or deletes the junk; review stays manual). The log feed persists across page refresh and restart (click the status chip to reopen it), sessions are shown by name, and repeated runs skip sessions that already replied. For Vercel repos it then polls the production deploy to READY.
- CCC now renders right-to-left scripts (Hebrew, Arabic, etc.) correctly throughout the conversation view. Each message block detects its own direction from its first strong directional character via `unicode-bidi: plaintext` + `text-align: start`, so mixed-language conversations don't need any per-message tagging — Hebrew quotes flip RTL while interleaved English text stays LTR. Code blocks and inline `<code>` are pinned back to LTR so code stays readable. The composer textarea also got `dir="auto"` so typed Hebrew/Arabic flows the right way.
- Subagent (Task tool) work now lives in its own tab inside the conversation pane instead of mixing into the master agent's stream. New `.conv-tab-strip` appears above the conversation view as soon as a subagent starts streaming; "Master" tab is the parent agent's flow, one tab per `parent_tool_use_id` for each Task delegate (label taken from the Task description). Tabs auto-close 30s after their subagent completes IF the user is on another tab when the result lands — finished work clears the strip without piling up, but stays visible if you're currently reading it. Manually closable via the × on each task tab. Switching conversations resets all tabs.
- What's New carousel now highlights the four headline items shipped today: Subagent Tabs (visualization), Headless Question Relay (orchestration), Antigravity Orphan Resume (engine), and Ship Auto-Reconcile (workflow). Each entry has a description and a styled inline mockup so users opening the carousel on next launch see what's new without leaving the dashboard.

### Changed
- "Active Group chat" pill now reflects REAL recency, not just "in the watcher backlog." Previously it showed for the full 45-minute server-side death timeout even when no trigger or file activity had landed in tens of minutes. New behavior: pill hides if no trigger / `last_nudge_at` / `last_activity` / `last_mtime` has happened within the last 10 minutes (separate `GC_ACTIVE_PILL_FRESHNESS_MS` constant, decoupled from the server's nudge-keep-alive window). Label and tooltip also annotate the recency ("Active Group chat · 3m ago" plus an absolute-time tooltip) so the pill itself answers "still active?" at a glance.
- Active group-chat pill now shows what actually triggered the activity, not just "N Active Group chats". Format: `<topic> · <reason> · <age>` (e.g. `marketing · nudged Alice, Bob · just now` or `2 chats — marketing · auto-pinged Alice +3 · 2m ago`). Picks the freshest of `orchestrator_last_nudge_at` / `orchestrator_last_trigger_at` / `last_activity` and labels with the matching reason and target names. Targets truncated at 3 to keep the pill readable. Annotation: "i doubt there is really something triggering right now — if so i want to know what it was — put it on the UI even if the pill becomes long."
- Clearer error when in-page tab capture isn't available (CCC native app shell). The previous message said only "use Screen Recording for the CCC server instead" — which left users staring at the System Settings without knowing what to click in CCC. New message points directly at the topbar "Screen" button as the working alternative and explains it uses the macOS area screenshot picker (gated by Screen Recording permission for Claude Command Center).
- Throttle all-repos archive refreshes and coalesce session scans so large local histories do not starve conversation loading.
- Active conversation breadcrumb (`claude · claude-command-center · UX fixes queue · 15.0 MB`) now lives in the global toolbar at the top row, freeing the slot below the toolbar for the sticky "original ask" panel (the "Fix the following UX issue based on this annotation: …" header). Single-pane mode: the in-pane header is CSS-hidden so the sticky panel rises into its space; the topbar mirrors the active row's category + title + size badge. Split mode: each pane still shows its own in-pane header (so you can tell panes apart) AND the topbar reflects whichever pane is active.
- Improved conversation composer typing responsiveness in the Mac app: draft saves to localStorage are debounced instead of running on every keystroke, slash-command handling no longer touches split-pane localStorage unless a `/` command is active, draft storage keys are cached per conversation, and live transcript/usage updates are deferred while the composer is focused (flushed on blur).
- In Progress list reshuffles repo groups much less aggressively. Bumped `_FOLDER_ORDER_HYSTERESIS_S` from 5 min to 60 min: when two repo groups' max-modified timestamps are within an hour of each other, the previous render order is kept regardless of which one most recently received activity. Repos dormant for more than an hour can still be promoted by fresh activity (the user's "OK to bring up from below the fold" exception). Reduces the jitter the user reported when actively cross-working on two repos.
- Cmd+F find modal is now purple — temporary visual marker so we can tell the new build is loaded while iterating on the focus-loss fix. Will revert once focus is confirmed solved.
- Dragging the empty flow-board background now pans the canvas (matches Figma/Miro). Hold Alt while dragging the background to fall back to the previous behavior — rectangular area-select. Node drag is unchanged; only the background gesture is rerouted.
- Dragging a repo or object node in the flow board now moves all of its descendants (sessions, drafts, nested objects) along with it by default — the cluster travels as one. Hold Alt while dragging to break that link and move only the parent node, leaving children in place (useful when you want to reparent or reorganize manually).
- Clicking a session card in the flow board now jumps straight to the conversation view: collapses the flow board out of full-screen and closes the conversation sidebar so the chat takes the full viewport. One click does the navigation the user previously had to do in three steps (click session → exit flow → close sidebar). Restoring the sidebar afterwards uses the existing chevron / Cmd+B.
- Flow toolbar is now grouped by topic with vertical dividers between groups (Add | Filter | Layout | Zoom | View) and the Annotate button moved to the rightmost position behind a flex spacer. Adds a new "Include archived" filter toggle that pulls completed/archived sessions back into the flow with a clear marker — translucent + green check badge in the top-right of each archived session card — so finished work is visible at a glance but doesn't compete with active sessions. Toggle state persists across reloads via `localStorage['ccc-flow-include-archived']`.
- Two group-chat fixes. (1) Cards now flush to the transcript edges — `margin-left: 0` for left-side speakers, `margin-right: 0` for right-side speakers (Human + agents on right slot), no more 6% inset. Max-width down to 72% so adjacent columns separate clearly. Agent assignment simplified to alternate left/right by first-seen order; per-agent distinct color (accent / purple / orange / cyan / red / yellow) lives on a separate `data-speaker-color` attribute so multiple agents on the same side stay distinguishable. (2) Hard-refreshing while reading a group chat now reopens the same chat — `openGroupChatReader` stamps a unified `ccc-last-view = {type: 'gc', path, id, topic, mode}` marker, and on boot if the last view was a group chat we call `openGroupChatReader` instead of `restoreLastConversation`. Conv selection writes the same marker with `type: 'conv'`, so whichever was most recent wins.
- Group chat @mentions truncate participant names over 20 chars (e.g. `@Movie i wanted for vid…`) instead of dumping the full label inline. The bare prefix in the system note still spells out the full name once, so the @mention pill no longer adds a redundant copy of the same long string. Full name + session id stay in the title tooltip.
- Group-chat messages now render as clearly-bounded cards: each `.gc-message` has a 1px border + 8px radius, the `.gc-message-meta` is a full-width tinted header bar with the speaker name + timestamp, and the body sits below with comfortable padding. Makes the separator between consecutive messages obvious at a glance. System messages get a quieter grey-tinted header so the lifecycle log doesn't compete visually with actual participant posts.
- Clicking "+ New Group chat" now prompts for the chat name up front instead of silently creating an "empty chat" you had to click ✏️ to rename afterwards. Cancel aborts (no chat created); pressing Enter with nothing typed falls back to "empty chat" so users who don't want to name it can still ship.
- Group-chat nudge mention-scan is now engine-agnostic: agent posts can also address specific participants ("@Maya let's verify that") and the nudge will wake only those addressees, not everyone. Previously the @mention scan ran only when the Human was the last author; agent messages fell through to the legacy "ping everyone except the writer" behavior even when they explicitly named someone. Now the scan runs on whichever author wrote last (Human or agent), and the writer themselves is always excluded from the nudge set (no self-mentions).
- Two group-chat nudge improvements. (1) When the Human's last message addresses multiple participants — by `@<name>` mention or `@<8hex>` short-id — ALL of them get nudged, not just the most recent prior writer. Previously a "Maya and Jordan, can you both…" message only woke whichever agent wrote immediately before the Human; now it wakes everyone the Human named. Falls back to the prior-writer single target only when no mentions are detected. (2) The nudge injection no longer inlines the last message body (~2KB) — agents re-read the chat file anyway, so that was pure token waste at every nudge. The injection now sends just the heading line ("a new post just landed — `## <ts> — <author>`") as a pointer; agents read the chat file for content.
- install.sh now defaults to **yes** on the "install as background service?" prompt (was no). Most users hit enter on prompts, and the previous default left them with a foreground server tied to the install Terminal — closing that window killed CCC and produced a frequent "where did CCC go" confusion for DMG users. Users who explicitly want the foreground path can still type `n`. Non-interactive runs (no TTY) stay in foreground, unchanged.
- DEBUG: globally pauses every `setInterval` callback while a textarea or text input is focused, so we can confirm whether timer-driven work is the source of remaining typing hitches. SSE, `requestAnimationFrame`, and one-shot `setTimeout`s are not affected.
- Organize now treats each parent + its descendants as a single cluster zone — no other parent or session may land inside that rectangle. Replaces per-node overlap avoidance with per-cluster exclusion zones (parent's bounding box expanded with its placed children + a 12px pad). When the next parent would land inside a prior cluster's rectangle, the whole parent is pushed down until it clears the zone; same for any session that would otherwise fall inside someone else's cluster.
- Organize now condenses: any repo/object node sitting outside the currently visible flow viewport gets brought back inside it, while parents already in-frame stay exactly where they are. Out-of-frame parents land in the first empty slot scanned row-by-row inside the viewport (with a session-row reservation below each so out-of-frame parents don't drop on top of an in-frame parent's session grid). After the parent pass the existing session sort-and-grid step runs, so everything ends up tidy under each parent regardless of how scattered the board was.
- Organize now guarantees zero overlaps. Replaces the old fixed-grid pass with a collision-aware placement: parents are processed top-to-bottom, pushed strictly downward until they clear every previously placed rect, then each parent's sessions are placed in a 4-column grid below, with grid cells that would overlap an occupied rect (a sibling parent, its sessions) skipped — sessions wrap to a 2nd, 3rd, Nth row as needed. Falls back to a vertical stack at the bottom of all occupied rects when the grid truly can't fit. If a parent has to move to keep things clean, the whole object moves.
- Organize gains four more rules (R5-R8) and now keeps the full rule set documented in the source above `organizeFlowSessions`: (R5) sessions placed below their parent are indented 10px to the right; (R6) connector lines always render BEHIND nodes — archived sessions switched from `opacity: 0.62` to muted background/text colors so lines no longer bleed through; (R7) nested objects (an object whose parent is another object/repo) are pinned to the right of their parent (`parent.right + 24, parent.top`) — never above or to the left, enforced via topological sort; (R8) within a cluster, non-archived sessions come before archived ones; within each group, reverse-chronological order.
- Organize rewritten as a deterministic bin-pack: clusters (parent + sessions) are precomputed with an area-minimizing column count (chosen so each cluster's width ≈ its session-area height), then packed top-left to bottom-right in rows with a 20px margin between clusters. Each row wraps to the next when the next cluster would exceed the row budget. Results: (1) idempotent — running Organize twice produces the exact same layout; (2) minimum cluster area for the given session count; (3) consistent 20px margins around every cluster; (4) tight pack with no isolated rectangles or empty space between neighbors.
- Push all now auto-reconciles a diverged branch in an isolated throwaway worktree (cherry-pick local commits onto origin, push, fast-forward the shared clone) and only hands off to a manual reconcile when there's a real conflict; loose root-level scratch files (e.g. snapshot.png) are no longer misclassified as app/deploy review.
- Push all now attributes uncommitted files to their authoring session via the local conversation index (claude-index), showing the owner+age on each handoff action and reducing over-nudging; git remains the safety authority.
- Subagent (Task tool) streaming bubbles now render visually distinct from the parent's bubbles — purple "subagent" label, left-indent + colored left border — so a busy Task-tool run no longer reads as one frantic stream-of-consciousness coming from the parent. Server: `_normalize_spawn_event` passes `parent_tool_use_id` through to the assistant_block payload (Claude Code stream-json sets it on subagent messages). Client: `ensureStreamingBubble` accepts `parentToolUseId`, tags the bubble with `stream-bubble-subagent` + a `data-parent-tool-use-id`, swaps the header label from "streaming" to "subagent". CSS variant indents 16px and switches the border/dot tint to purple.
- Telemetry opt-in banner: punchier copy that names the 5 fields up front ("version, OS, engines you have") and the explicit-not list ("Zero paths, prompts, or content"). Primary button is now "Send daily ping" instead of "Enable" so the action is obvious. Aims to lift the dismal opt-in conversion (1-of-7 DMG downloads since 2026-05-22).
- TTS button (read-message-aloud) simplified to fixed 1.25x rate with play/pause toggle. Clicks cycle play → pause → play; the rate-cycling (1.0x → 1.5x → stop) is gone. The button auto-resets when a new assistant turn lands, so the next click reads the freshly-arrived message instead of resuming the prior one mid-sentence. Paused state shows a calmer tinted button (so it reads as "click to resume" instead of "still speaking").

### Fixed
- Conversation rows now show "now" (or the freshest sidecar timestamp) when the agent is actively running — was showing "11h" for sessions actively mid-tool because the row time was anchored to `last_interacted` (the user's last UI action) and not the agent's autonomous activity. The new clock honors `sidecar_ts` when `_isAgentRunning` is true, falling back to literal "now" if no sidecar stamp is present.
- Annotate screenshots: captures the annotated DOM region in-browser (no tab prompt required), falls back to tab capture or macOS window capture, and always attempts server capture when pixels are still missing. Saves without a screenshot show a clear warning instead of failing silently.
- When an annotation creates a NEW session (UX-fixes-queue first-spawn path), the conv sidebar now refreshes immediately so the new row appears without waiting for the next poll cycle. `annOpenUxFixesQueue` previously refreshed only the archive list on success; if the server reported `action: 'spawned'`, the just-created session was invisible in the In Progress list until the next refreshConversationList tick (manual click or some other code path). Now it calls `refreshConversationList()` immediately + schedules tighter polls at 600/1500/3000ms to catch sessions that materialize just after the first refresh window.
- CCC now recognizes `.db` as a valid AGY CLI conversation state file (was checking only `.pb`). AGY writes a `.db` to `~/.gemini/antigravity-cli/conversations/<sid>.db` when it rebuilds an orphan conversation from the brain transcript on the first `--conversation <sid>` resume. Without `.db` recognition, sessions that had been resumed once stayed labeled "orphan" in the UI placeholder/tooltip even though their state was healthy on disk. The actual send path was unaffected (both routes through the same `agy --conversation -p` command), so this is a cosmetic/routing-preference fix — the placeholder now correctly says "Resume Antigravity headlessly and send..." once `.db` exists, instead of stuck on the orphan-rehydrate copy forever.
- Antigravity spawns no longer create a phantom second session row. The server was pre-writing a placeholder `transcript.jsonl` under `~/.gemini/antigravity-cli/brain/<sid>/` with our generated session_id before launching the CLI, but Antigravity CLI ignores the `--conversation <sid>` flag in this path and writes its own transcript with its own UUID — so both files showed up as separate conversations (the placeholder always with just the prompt and no replies). Drop the pre-write; let AGY CLI be the single source of truth for the transcript.
- Antigravity sessions now accept typed follow-up questions even when Antigravity isn't currently running. Previously the input bar was set to `readOnly` and the send button disabled whenever neither `can_headless_resume` nor `can_app_resume` was true — leaving the user with a dead input bar and no way to ask a follow-up without first opening Antigravity manually. The server's `resume_session_antigravity()` already falls back to opening the Antigravity app with the prompt when CLI-headless and app-resume aren't available, so the client restriction was over-cautious. Send button now reads "Send — opens Antigravity with this prompt" in that state; placeholder reads "Type a follow-up — Antigravity will open with this prompt…".
- Orphaned Antigravity sessions (transcript on disk, no CLI `.pb`, no app conversation file) can now be continued. `resume_session_antigravity` previously short-circuited to the broken app-resume path whenever the CLI `.pb` was missing, which then errored with `antigravity_app_conversation_missing` — the session was effectively read-only. The CLI print-mode code path (`agy --conversation <sid> -p <text>`) already existed for live CLI sessions; it now runs for orphans too, letting AGY rehydrate from the brain transcript and append the new turn headless (same mental model as Claude resume). App-resume is still preferred when the app conversation file exists. Input bar copy updated to "Antigravity will resume headless" / "Send — runs AGY headless on this session" (was "Antigravity will open with this prompt").
- Antigravity orphan sessions (no CLI .pb, no app conversation file) now show feedback when you hit send. Two send handlers (the main conv input bar and the split-pane composer) were early-returning with `$input.blur()` whenever `antigravityCanSend(session)` was false — which for orphans meant pressing Enter did literally nothing (no optimistic echo, no toast, no input clear). Drop the gates now that the server has a graceful headless-fallback path. The flag still drives placeholder/tooltip copy ("Resume Antigravity headlessly (orphan rehydrate)..."), it just no longer blocks the send pipeline.
- Antigravity sessions spawned by agents via `/api/sessions/spawn-antigravity` now appear in the conv list within seconds, matching the Codex/Gemini behavior. Previously the spawn-registry-count ping triggered a conv-list refresh, but the refresh found nothing because AGY's brain dir + `transcript.jsonl` take several seconds to materialize on disk. `find_antigravity_conversations` now synthesizes a stub row (display_name from spawn prompt, marked `pending_spawn`) for any live AGY spawn whose JSONL hasn't landed yet — the real row replaces it on the next scan once the transcript exists. Works for both client-initiated spawns and sibling agent spawns.
- CRITICAL: AskUserQuestion no longer auto-continues silently. The resume-queue watcher and the direct inject path now BOTH check `_pending_ask_user_question_for_session(sid)` before flushing any queued text into a live session — if a question is in flight, the input waits until the user actually answers in the UI. Previously the watcher only checked `_session_status_is_busy()` (status=busy/running), which returned False even while `sidecar_tool == "AskUserQuestion"` was pending; injecting queued text in that window made Claude Code synthesize a tool_result for the open question (treating the queued text as the user's "answer") and continue the conversation silently past the prompt.
- Fixed Cmd+F find bar losing the typing caret in the Mac app. In-conversation search no longer uses `window.find()` (which moves focus into the transcript in WebKit); matches are highlighted with the CSS Highlight API and scrolled into view while the caret stays in the find field.
- Fixed live indicator missing on codex/gemini/cursor session rows in the list. The bulk session list only checked Claude Code sidecar markers for liveness, so non-Claude engine sessions never showed the live glow even while actively working (the right-hand pane lit up but the row stayed dark). The list now also recognizes a session as live when its engine CLI is running it, via a single cached process scan shared across all rows.
- Flag stale Codex tool calls as stuck and add a one-click wake action.
- Fixed Codex steer/send replies disappearing from the conversation pane when the composer stayed focused. Stream batches were deferred during typing but the JSONL cursor still advanced, so steered answers never rendered.
- The `/api/sessions/live-activity` poll no longer pins a CPU core re-parsing whole transcripts. `_extract_codex_tail_meta` is mtime-cached, but a *live* session appends to its rollout constantly, so the cache always missed and the entire (often multi-MB) JSONL was re-read and `json.loads`-ed on every poll — for every live session, on every concurrent poll. A real 13 MB live rollout was being fully parsed several times a second. The parser now resumes from a saved byte offset (rollout JSONL is append-only) and reads only the lines appended since the last poll, folding them into the carried-forward parse state; truncation/rotation falls back to a full reparse, and a partially-written trailing line is left for the next poll. On a 12 MB rollout this drops a poll from ~131 ms to ~0.03 ms (~4000×). Resume state is in-memory only, so a restart costs one full parse per file and then rebuilds. (Gemini/Cursor/Antigravity tail extractors share the same pattern and remain a follow-up.)
- Context-pct badge no longer shows the pre-`/compact` percentage after a compact runs. Root cause: `_extract_tail_meta` captured `live_context_*` from `/context` slash command outputs and held them across the rest of the JSONL — even when a subsequent `compact_boundary` event rewrote the JSONL much smaller. The client preferred `live_context_percent` over the freshly-computed `latest_input_tokens` ratio, so the badge stayed pinned at the pre-compact value (e.g. 91%) when actual usage had dropped (e.g. 42%). Fix: zero out `live_context_*` on `compact_boundary`. Next `/context` invocation repopulates them with real post-compact numbers; until then, the badge falls back to the calc-from-tokens path which already reflects the compact. Bumped `_CONV_META_SCHEMA_VERSION` to 13 so persisted entries with stale live_context get re-extracted on next boot.
- The context-pct badge in the sidebar (e.g. "91%") no longer stays stale after a fresh assistant turn lands in the JSONL. `_extract_tail_meta` was keyed on `path.stat().st_mtime` — second resolution. Two writes inside the same wall second (common: a tool result plus the next assistant turn within ~100ms) collapsed to the same mtime and the cache kept returning the prior snapshot, so `latest_input_tokens` / `live_context_tokens` / `live_context_percent` stayed pinned on the old value until the next-second write evicted the entry. Cache key is now `(st_mtime_ns, st_size)` (same shape `_conv_parse_jsonl_mtime` already uses for the right-pane parser). Bumped `_CONV_META_SCHEMA_VERSION` to 12 so old persisted entries (mtime-only keyed) get re-extracted on first hit instead of perpetually missing the new check.
- Fixed missing WIP and in-progress tool chips (e.g. Bash command) on conversation list rows while a session is active. Live sidecar data was dropped when the sidebar re-rendered from cached archive data, and HTTP 304 archive refreshes never re-applied live fields — the list now polls `/api/sessions/live-activity` every 5s and merges that overlay into each row render.
- Conversation row time chip now reflects ALL activity on a session: user UI actions (`last_interacted`), CCC injects (touched optimistically via `markSessionSending`), AND agent JSONL writes (`modified` = mtime). Previously the chip read `last_interacted || modified` — a short-circuit OR that returned the user-action time even when the agent had been actively writing events seconds ago. Now we take `max(last_interacted, modified)` so the freshest signal wins. The "now" override when `_isAgentRunning` still applies on top.
- Sidebar conversation search (`#convSearch`) is responsive again. The RTL belt-and-suspenders MutationObserver was attached to `document.body` with `subtree: true`, so every sidebar re-render on each keystroke fired thousands of mutation records that the observer walked synchronously — starving the input thread and reading as "search stopped working". Re-scoped the observer to the conversation view containers (`#conversationsView`, `#p1ConvView`, `#p2ConvView`, `#p3ConvView`) where message HTML actually lives; sidebar mutations no longer trigger any RTL work.
- Sidebar conversation search no longer "stops working" until you click a conv-item. Root cause: the `_sidebarDragInProgress` boolean got stuck `true` whenever a dragstart fired but dragend/drop never did (mid-drag Escape, browser-cancelled drag, removed source element). With the flag stuck, every renderSidebar call was deferred — typed characters showed in the input but the list never filtered. Clicking an item happened to call a code path that cleared the flag, making search "work again" by coincidence. `isSidebarDragInProgress` now self-heals: if the boolean says we're dragging but no DOM element actually carries `.dragging`, the flag is cleared and renders resume.
- Conversations view no longer shows a spurious horizontal scrollbar at the bottom of the pane. Added `overflow-x: hidden` + `min-width: 0` to `.conversations-view` so long URLs / unbreakable tokens in a message wrap instead of pushing the pane wider than its container. Code blocks have their own inner horizontal scroll, so the clip doesn't lose any content.
- Cursor / Codex / Gemini / Antigravity rows no longer falsely light up with a Claude WIP "Shell" badge after a Claude Code hook pollutes their sidecar slot. Pattern observed: a Claude session ran `git commit --trailer "Co-authored-by: Cursor <cursoragent@cursor.com>"` and the hook wrote `~/.claude/command-center/live-state/<cursor_sid>.json` with `tool:"Shell", status:"active"` — keyed under the *Cursor* session id, not the Claude one. From then on `_archive_session_is_live(cursor_sid)` returned True (sidecar exists), the cursor row got `is_live: true`, and the WIP path lit up a stale "Shell" badge that survived forever (sidecar files persist until manually deleted). Defense: `_archive_session_is_live` now detects the engine first and skips the Claude-sidecar check for non-Claude sessions — their liveness comes only from the live-process scan. Root cause (which Claude hook wrote the cross-engine sidecar) is a separate hunt; this is the defensive layer.
- Fixed Cursor follow-ups that immediately fail (for example usage-limit errors) so they surface as send failures instead of leaving the conversation pane stuck on an optimistic "sending" echo. Non-live Cursor rows also stop carrying stale pending-tool state from the last transcript event.
- Live-activity polls and group-chat opens no longer trigger a full scan of the Gemini chat store per session. `_detect_session_engine` falls through to `_is_gemini_session`, which JSON-parses *every* Gemini chat file on disk to look for a matching `sessionId` — so for a Claude session (no match) it parses the whole store. With ~14 live sessions that was ~2.3s per `/api/sessions/live-activity` poll, and it also ran per-participant on every group-chat open (the "opening a group chat is slow" symptom). A session's engine is immutable, so the result is now memoised per session: a non-"claude" engine is definitive and cached forever; "claude" is cached with a 30s TTL so a just-spawned non-Claude session whose store appears a beat later is still re-checked. Engine detection drops from ~153ms (14 sessions) to ~0ms once warm; the full live-activity build drops ~206ms → ~62ms per poll.
- Cmd+F find modal really keeps focus on the input now — the prior synchronous `.focus()` restore beat WebKit's async focus move to the matched element. Defer the restore via microtask + requestAnimationFrame so we land AFTER WebKit's reflow-time focus shift instead of before it.
- Cmd+F find input now genuinely keeps focus while typing. The triple deferred restore (microtask + rAF + 60ms) still lost to WebKit's deferred focus shift in some cases. Added a 300ms `focusin` guard window after every `doFind`: any focus move off the input while the find modal is open snaps right back. Belt-and-suspenders with the existing restore chain.
- Add a `setTimeout(60)` fallback to the Cmd+F find input's focus-restore chain — microtask + requestAnimationFrame from `8a85660` weren't late enough in WebKit; focus shifted to the matched element on a later commit-phase tick. Triple-restore (microtask, rAF, 60ms) catches whichever frame the focus move lands on. Each restore no-ops if focus is already on the input.
- Clicking a session from the flow board now collapses the RIGHT status rail (the panel with the original ask, session activity, and files container) — not the left conv-list sidebar (which the prior two attempts incorrectly targeted via `setConvPanelOpen` and then `sidebar-tucked`). Reverts the sidebar-tucked plumbing (floating button + body class + index.html button), adds `body.status-rail-collapsed` + `localStorage['ccc-status-rail-collapsed']` writes to the single-click handler. The status rail's existing chevron restores it.
- Clicking a session from the flow board now actually hides the LEFT sidebar (the conv list / flow board) instead of the chat panel — the prior fix targeted `$convPanel` which is the kanban-split chat. Added a body class `sidebar-tucked` that hides `.sidebar` + `#sidebarResizer`, paired with a floating "☰ Sidebar" restore button in the top-left and Esc-to-restore. State persists across reloads via `localStorage['ccc-sidebar-tucked']`.
- Group-chat files now self-normalize trailing blank lines. Agents writing to the chat via the Edit tool routinely leave dozens of trailing blank lines at the end of a post (worst observed: 230+ blank lines under a 9-line body). The reader UI hid them but every other agent re-reading the file paid tokens for each blank — wasted context. Added `_group_chat_normalize_whitespace(real_path)` that walks the file, strips trailing blanks per post, and guarantees exactly one blank line between consecutive `## ` headers. Called from `_group_chat_post` (after each Human entry) and `_group_chat_read` (on every reader poll) so the file stays lean across multiple agent posts in a row. Idempotent — no-op when the file is already clean.
- Group chat pill no longer claims "new message · just now" minutes after the actual last message. The pill's freshness calc was using `Math.max(chat.last_activity, chat.last_mtime)`, but `last_mtime` is the chat file's stat mtime — the server bumps it on every metadata write (name_map updates, sidecar refreshes, etc.) without any real message arriving. So the file's mtime stayed pinned to "just now" while the actual last conversation event was minutes/hours old. Fix: drop `last_mtime` from the reason/age calc; only `last_activity` counts as a real message signal. `gcShouldShowActivePill` still consults `last_mtime` for the "should the pill exist at all" check (so the pill stays visible during background writes) — only the displayed reason and age tighten up.
- Conversation history search no longer crashes under concurrent requests. The server caches one read-only sqlite3 connection for the whole process, but runs behind `ThreadingHTTPServer` (a thread per request). A single sqlite3 connection can't be used from multiple threads at once — `check_same_thread=False` only silences Python's guard, it doesn't serialise access — so overlapping searches raised `sqlite3.InterfaceError: bad parameter or other API misuse` (SQLITE_MISUSE), surfacing as 500s and error log spam. Every use of the shared connection (`search_conversation_history` BM25 + semantic paths, `get_history_message`) is now serialised through a new `_history_query_lock`, and the index-reset path takes that lock before closing the handle so it can't be yanked out from under an in-flight search. Added a concurrency regression test that reproduced the exact error before the fix.
- install.sh no longer hard-exits when the `claude` CLI isn't on PATH; it now warns and continues. CCC also drives Codex / Gemini / Antigravity sessions and the dashboard is useful without any engine installed, so the old gate silently dropped curious DMG downloaders the moment they double-clicked the .app — install.sh would error in a Terminal they may have already closed, and the .app's only signal was a "didn't start in 60s" fatal alert. Required prereqs are still git and python3.
- Fixed the message echo sometimes lagging after pressing Enter. The optimistic "sending" echo now paints immediately and synchronously, before any async work (stopping in-progress text-to-speech, the inject-input request) — previously a TTS teardown was awaited first, so sends during playback felt delayed.
- When the conv input bar's send fails because the session's launch directory no longer exists on disk, the error toast now shouts the missing path ("⚠ Session cwd is gone: /path — every send will fail …") and stays up for 12 seconds instead of vanishing in 5. Previously the generic `invalid_cwd` server error message flashed by quickly and users assumed their text was being injected when it wasn't. Same longer-stay treatment applied to macOS automation-permission failures.
- Fixes intermittent "last message in a conversation disappears" bug. Both conversation caches (`_CONV_PARSE_CACHE` parsed events + `_CONV_BYTES_CACHE` serialized response bytes) used `st_mtime` (float, 1-second resolution on macOS/Linux) as their freshness key. When a final assistant event landed in the same wall-clock second as a previous cache write, a poll/re-fetch would hit the stale cache and re-render the conversation without the trailing message. Switched `_conv_parse_jsonl_mtime` to return `(st_mtime_ns, st_size)` — nanosecond precision + file size — and updated all four callers to use the tuple. Cache invalidates correctly even on sub-second appends.
- `/api/sessions/live-activity` is now coalesced, so concurrent dashboard polls no longer pile up and pin a CPU core. Every dashboard client (browser tab + desktop app) polls this endpoint, and each poll recomputed the whole live snapshot from scratch with no sharing. When polls got slow, clients fired new ones before old ones finished — a feedback loop that left many identical builds running at once, contending on the GIL. The snapshot is now cached behind a single-flight lock with a 1.5s TTL: at most one build runs at a time, and concurrent or rapid polls share its result (20 concurrent polls → 1 build; 50 rapid polls → 0). The data is inherently approximate (sidebar WIP chips), so ≤1.5s staleness is imperceptible. Combined with the codex incremental-tail and engine-detection memoisation fixes, this collapses the steady-state CPU of the poll path.
- Live tool indicator (the green "▶ Bash command /bin/zsh -c …" pill) no longer leaks into a group-chat reader from the session you came from. `openGroupChatReader` stopped the conv/spawn SSE streams and rewrote `#conversationsView`, but left `currentSession.id` pointing at the previous Claude session. The 1s `liveStatus` poller kept querying that session and `updateLiveToolStrip` kept appending a `.conv-live-tool-inline` node into the now-group-chat-rendered view. Fix: call `setCurrentSession(null, …)` on group-chat open so the poller bails (`refreshLiveStatus` short-circuits on missing id) and sweep any in-DOM live-tool nodes immediately so there's no flash.
- Dragging a conversation outside the Command Center **macOS app** window now opens another in-app window instead of launching the system browser. The dashboard also routes pop-out fallbacks through the native `.app` when installed.
- Model picker popup now flips ABOVE the pill when there isn't room below the viewport (the pill lives in the input strip near the bottom of the screen, so the default below-anchor used to clip the popup mostly off-screen). Picks below when it fits; otherwise picks whichever side has more room and clamps to keep the popup fully visible.
- Two more "no edits" false positives fixed. (1) Server: the Claude Bash parser was discarding the `signals["edit"]` flag from `_shell_command_signals`, so sessions that edited via `sed -i`, `tee`, `apply_patch`, `cat > file`, `printf > file`, `perl -pi`, etc. stayed marked as has_edit=false. Every other engine's parser already consumed this signal; the Claude branch was the lone holdout. (2) Client: `hasNoEdits(c)` now returns false for any live or just-spawned session so an in-flight session that hasn't recorded an edit yet doesn't get prematurely labeled "no edits". WIP/sending chips already take precedence at higher priority, so this just prevents the misleading verdict during the gap before they appear.
- Sessions that delegate work to subagents no longer show a misleading "no edits" lifecycle chip. `c.has_edit` only tracks Edit/Write/NotebookEdit tool_uses on the PARENT session's JSONL; when the parent spawns subagents (Task tool), the actual edits live in the subagent JSONLs and the parent's `has_edit` stays false. Both `hasNoEdits(c)` (list view) and the flow chip path now suppress "no edits" when `c.subagent_count > 0`.
- Organize no longer forgets manual parent connections (sessions dragged onto objects, nested objects). New rule R9 documented in the source. Pre-pass: every visible node's `data-flow-parent` attribute is re-synced from the persisted `flowNodeParents` map so stale render-time attributes can't shadow a fresh drop. Session bucketing reads the map FIRST (manual link) and the DOM attribute SECOND (default parent). Post-pass: a full sidebar re-render rebuilds the DOM from source-of-truth maps (`flowNodePositions` + `flowNodeParents` via `flowParentMapFor`) so connector lines and parent links survive the Organize pass — no more reliance on a future poll-driven render to fix drift.
- Pasted-image thumbnails now actually clear after sending. The post-send clear in every send path uses `el.value = ''` via direct assignment, which does NOT fire an input event — so the prior "input goes empty → clear thumbs" listener never triggered post-send and the thumbnails lingered. Hook the value setter on every composer the paste handler binds to; any assignment (user input, programmatic clear, autoresize callsite) that results in an empty value now triggers thumbnail cleanup.
- Fixed a layout reflow issue where the plan usage popover was cut off by using bottom-anchored positioning and restricting its max-height.
- After /compact lands, the view now scrolls to the resume-card boundary instead of the very bottom. Users reported the log "went back a day" after compact — actually the prior auto-scroll-to-end landed them at the post-compact END (still empty since no replies yet), so the visible area showed the LAST pre-compact message above the boundary. New behavior: detect the just-arrived compact-resume event and scrollIntoView({block: 'start'}) on its DOM node so the "Resumed from /compact summary" header sits at the top of the gaze area.
- Fixed queued outbound messages disappearing from the conversation pane after switching away and back in the conversation list.
- Ready to merge no longer shows the same PR twice. When two conversations both reference the same `tail_pr_number` (e.g. a coding session + a GitHub-issue mirror), only the most recent one is kept in the section. The convs list is already sorted by recency upstream, so first-seen wins.
- Ready-to-merge rows now prefer the real session row over the synthesized github_pr row when both reference the same PR — clicking the row jumps into the session that worked on it instead of opening the PR in a new tab. Previously, whichever row landed first in the dedup pass won; if the github_pr-source row got there first, the click was routed to `window.open(tail_pr_url)` (the source='github_pr' branch in the row click handler) and the session was unreachable from this section. Dedup now swaps in-place when a real session row shows up after a github_pr one, keeping position stable.
- Renamed sessions no longer revert to the AI-generated title after the next sidebar refresh. `_hydrate_conversation_rows` was unconditionally setting `display_name = None` for interactive sessions without a side-car name override — but `rename_session()` for dormant sessions writes the new name to the JSONL as a custom-title event, NOT the side-car. The clear was wiping the parser-derived rename on every fetch and the client fell back to `ai_title`. Now we keep whatever display_name the parser derived from the JSONL.
- RTL: added a MutationObserver that walks every `.assistant-text` / `.user-msg` and tags its block descendants with `dir="auto"` post-insertion as a backup for the renderMarkdown regex. Catches DOM inserted by alternate paths (group-chat doc, issue render, etc.) or rendered by markdown that doesn't go through the central `renderMarkdown`. Idempotent — only sets the attribute when missing.
- RTL fix v2: Hebrew/Arabic paragraphs now actually right-align (not just flip character order). The prior `unicode-bidi: plaintext` + `text-align: start` CSS-only approach had a known gotcha — `text-align: start` resolves based on the element's `direction` property, which `unicode-bidi: plaintext` doesn't change. Added `dir="auto"` directly: (a) appended to every block-level tag (`p`, `li`, `blockquote`, `h1-h6`, `td`, `th`, `dt`, `dd`) emitted by `renderMarkdown`, and (b) on every `.assistant-text` / `.user-msg` wrapper at creation time. The browser now detects direction per element from first strong directional character and aligns accordingly.
- Prevent parallel session scans from piling up and slowing the whole app.
- Sidebar search input focus-loss fix now covers the poller-driven re-renders too — the earlier `5b8c4a8` change only covered the keystroke-debounced render path, but the sidebar also re-renders every 5-15 seconds from independent pollers (liveStatus, sessions, group-chat-active). Those ticks landed mid-keystroke and blew away focus. Restore at the lowest level (right after `$convList.innerHTML = …` in `renderConversationList`) so all render paths benefit.
- Sidebar search input no longer loses focus after every keystroke in the native (WKWebView) app — capture focus + caret position before each debounced sidebar re-render and restore them right after if the search box was the active element. Only restores when the search box owned focus going in, so clicking away to a conversation between keystrokes doesn't yank focus back.
- Slash command suggestions are now ranked so name matches beat description matches. Typing `/context` no longer highlights `/compact` (whose description includes the word "context"). Scoring: exact name (after `/`) > name prefix > name substring > description substring; ties broken alphabetically.
- Slash-commands typed without arguments (`/compact`, `/context`, `/clear`, etc.) now render as visible "User typed /compact" events instead of being stripped to empty. The cleanIssuePrompt regex required all three of `<command-name>`, `<command-message>`, `<command-args>` to match; bare commands omit the args tag, so the match failed and the catch-all stripped everything — leaving the user_text blank. Users perceived this as "lots of text lost" between their last message and the SYSTEM compact marker. Now `<command-args>` is optional in the collapse pattern, and the `/compact` line surfaces between the prior conversation and the compact boundary. Also strips `<local-command-caveat>` / `<local-command-stdout>` wrappers so their verbose plumbing doesn't leak through.
- Conversation row times in the sidebar no longer get stuck at "1d" / older when the underlying JSONL keeps getting written. Root: `archiveData` (the source for the In Progress / archive lists) was only refreshed on app boot and folder-filter change. `refreshLiveSessionsActivity` patched live sidecar fields onto rows but never the time fields (`last_interacted` / `modified` / `mtime`). So a Codex session whose CLI ran intermittently — or any session whose work continued across the day — kept showing whatever row time the original archive scan captured, even hours/days later. Added a 90s `archiveTimes` poller that calls `refreshArchiveData({staleOk: true})` and re-renders. 90s sits under the server's 5min `_ARCHIVE_RESPONSE_CACHE_FRESH_TTL` so most hits are cheap cache reads; the cadence guarantees row times advance within ~90s of real activity. Paused while the tab is hidden.
- Streaming bubble content is no longer wiped when a sub-agent (Task tool) starts emitting blocks concurrently with the parent. Previously `ensureStreamingBubble` kept a singleton `_streamingBubble` keyed on `_streamingMsgId` and CLEARED it whenever a new message_id arrived — so the parent's "let me find the existing X tests…" bubble vanished the moment the subagent's first `assistant_block` landed with a different msg_id. Refactored to one bubble per msg_id (lookup-by-data-msg-id in the DOM); existing bubbles survive new sibling msg_ids landing. `clearStreamingBubble` now sweeps every `.stream-bubble` node so end-of-turn cleanup still works with multiple bubbles in flight. JSONL handoff path (`renderConversationEvents` line 19764) already removed bubbles by msg_id, so no change needed there.
- Fixed the visual jump and flicker when assistant text is streamed. Streaming text blocks are now rendered incrementally as Markdown matching the final layout, horizontally aligned with the settled conversation messages, and no longer prepended with a layout-shifting timestamp prefix.
- `test_conv_bytes_cache_misses_when_pending_input_queued` no longer leaks a fake `cache-pending-test-session` JSONL into the user's real `~/.claude/projects/-cache-pending/`. The test now mocks `PROJECTS_ROOT` to a tmp dir for its duration and cleans up in a finally block. Previously the ghost row showed up in the live CCC UI after every test run and the archive endpoint errored on it because the session had no real metadata.
- Injected sessions (UX-fixes-queue, etc.) now show the yellow WIP lifecycle chip while the agent is processing. Two changes: (1) `sessionIsOptimisticallySending(sid)` is now part of the `_isAgentRunning` calculation, so the chip appears as soon as the inject lands instead of only when the sidecar emits its first event. (2) The optimistic-sending window bumped from 60s to 5min so it bridges most agent turns. The chip clears either when real sidecar data lands or when the 5-minute window expires.
- "Shell" / tool-name WIP chip no longer sticks on idle sessions. Added a final sanity gate in the row render: if the agent's last event was a `result` (turn-finished marker) AND the row hasn't seen any new activity in the last 60s AND there's no fresh optimistic-send tag AND no pending spawn, `_isAgentRunning` is forced false — regardless of whatever stale `pending_tool` / `sidecar_tool` fields the server forgot to clear. The result-event marker is the authoritative "turn done" signal; trusting it over stale tool-name fields prevents the row from showing "Shell" indefinitely after the shell command finished.

## [4.6.0] - 2026-06-03

### Performance
A focused pass on the things that made the dashboard feel heavy. Net: the
daemon idles instead of pinning a core, and opening anything is fast.

- **The dashboard no longer pins a CPU core.** `/api/sessions/live-activity` —
  polled continuously by every open dashboard (browser tab + desktop app) —
  recomputed the entire live-session snapshot on every request, and slow builds
  made clients fire new polls before old ones finished, piling up into GIL
  contention that held a core at ~124%. The endpoint is now coalesced
  (single-flight + 1.5s TTL), so concurrent/rapid polls share one build. Steady
  state drops to idle.
- **Group-chat opens are ~40× faster** (~1485ms → ~35ms for a 6-participant
  chat). Each participant re-read and JSON-parsed the *entire* Gemini chat store
  and re-ran `ps` process scans; the Gemini `sessionId` is now cached by
  `(path, mtime)` and the `ps`-backed liveness scans share a 3s single-flight
  cache.
- **Long conversations open near-instantly.** Opening a chat used to parse the
  whole transcript (a 22MB / 6,600-line session took ~320ms). It now loads only
  the most-recent messages (windowed parse, ~17ms) and shows a "Load earlier"
  affordance that auto-loads history as you scroll up, preserving your scroll
  position. Applies to Claude, Codex, Cursor, and Antigravity transcripts.
- **Codex sessions with screenshots open instantly.** Codex tool output that
  embeds images was inlining multi-megabyte base64 blobs — a 54MB session served
  a 40MB payload that took ~1.8s just to gzip. Images are now lazy-loaded on
  demand via `/api/conv-image` (the scheme the Claude parser already used),
  collapsing the payload ~1000× (40MB → 0.04MB) and the open to ~177ms.
- **Live-session activity tracking is incremental.** The per-session tail
  extractors (Codex/Cursor/Antigravity) re-read the full rollout on every poll;
  they now resume from a saved byte offset and parse only newly-appended lines.
  Per-session engine detection is memoised (it was re-scanning the Gemini store).
- **History search no longer crashes under concurrent use.** The cached
  read-only SQLite connection was shared across worker threads without
  serialization, throwing `sqlite3.InterfaceError` in bursts; access is now
  serialized.
- **New: CCC self-health in the footer** — server CPU, live-activity build
  latency, and recent error count, via a new `/api/health` endpoint.

### Added
- Screenshots in the bug-report modal — an "Add screenshot" button opens
  the macOS area-selector (`screencapture -i`) so the user draws a
  rectangle over exactly what they want to share. The preview renders in
  the modal with Retake / Remove controls. On submit the image is committed
  to a dedicated `bug-screenshots` branch of `amirfish1/claude-command-center`
  and embedded inline in the issue body via `raw.githubusercontent.com`. If
  the push fails (typical for OSS users without write access), the image is
  saved to `~/.claude/command-center/bug-screenshots/`, Finder pops to it,
  and the issue body carries a drag-drop instruction so the user can attach
  it manually. New endpoints: `POST /api/bug-report/capture`,
  `POST /api/bug-report/reveal`. `POST /api/bug-report` now accepts an
  optional `screenshot_b64` field.
- **Sibling-worktree detection in the workspace strip.** Workspace pill now
  surfaces a `🌿 +N worktrees (X subagent · Y manual)` chip when the session's
  repo has worktrees besides the one it's editing in. Tooltip lists each
  path · branch with `[agent]` for entries locked by superpowers /
  orchestration skills (lock reason starts with `claude agent`). Catches
  the "subagent silently forked a branch" case the user might not realise
  happened. Uses `git worktree list --porcelain` against the session's
  canonical repo (cwd's main repo if it's a worktree, the cwd itself if a
  shared clone, or the inferred `effective_cwd`). New `worktrees`,
  `worktrees_agent_count`, `worktrees_manual_count` fields on
  `/api/session/<id>/workspace`.
- **Effective-workspace inference from tool calls.** When a session's launch
  cwd is an empty stub directory but its actual edits land in a real repo
  elsewhere (e.g. cwd `~/my-finance-app` while the session reads/writes files
  under `~/Apps/BYM+Finie`), the workspace strip above the input bar now
  surfaces a second `via tool calls: ~/Apps/BYM+Finie ⎇ main ↑1` pill.
  Inference walks the session JSONL collecting Read/Edit/Write `file_path`s
  and Bash `cd` / `git -C` redirects, resolves each to its git toplevel, and
  picks the dominant repo (>50% of resolved paths, ≥2 evidence points).
  Stale paths under the literal cwd are remapped to known `cd` targets when
  the substituted variant exists on disk. Display-only — never used to
  dispatch git writes; future write actions must use literal cwd or
  per-action evidence. New `effective_*` fields on `/api/session/<id>/workspace`.
- **"Last interacted" indicator on cards.** Each kanban card now shows a small
  italic "Last interacted Xm ago" line whenever you've typed a message into the
  card or clicked one of its action buttons (currently routed through
  `/api/inject-input` — typing, Approve, Deny). Drag-drop column moves do **not**
  count as interaction. Stamps persist to
  `~/.claude/command-center/last-interactions.json`, and the kanban now sorts by
  `max(last_interacted, modified)` so a card you just typed into bubbles to the
  top instantly even before Claude responds.
- **"Open in Claude Desktop" button** beside Jump/Launch in the
  conversation toolbar (and the conversation-pane chrome). Resumes the
  current session inside the Claude Desktop GUI app via the
  `claude://resume?session=<uuid>` deep-link — the desktop app imports
  the CLI session and navigates to it. macOS only for now (relies on
  `open(1)`).

### Changed
- **Renamed `Planning` column to `Icebox` and collapsed pre-tool live state into `Working`.**
  The old `Planning` column was doing two unrelated jobs: a transient "live
  but no tool fired yet" pre-window, and a long-lived "parked by user" intent.
  The transient half didn't earn a column (it's seconds long, no human action
  required), so it now lives in `Working` and the column is renamed `Icebox` to
  match the GitHub label that drives it. New tiebreak: a card with both the
  `icebox` label and a live process lands in `Icebox` — the explicit "park"
  signal beats implicit liveness. The classifier shrinks from 15 rules to ~10.
  Stale `planning` localStorage overrides from older builds drop on first
  render. `mark_issue_in_progress` now also strips the `icebox` label so the
  GitHub state matches the new column. See [`docs/kanban-rules.md`](docs/kanban-rules.md)
  and [`docs/kanban-rules.html`](docs/kanban-rules.html).
- **Conversation pane styled to match Claude Desktop.** User messages render
  as a chat bubble (blue tint, rounded corners, no USER label or timestamp)
  with explicit SF Pro / system-ui font, 16px / line-height 1.6. Assistant
  rows lose their purple background and left border; metadata (line number,
  timestamp) dimmed to 35% opacity. Body gets `-webkit-font-smoothing:
  antialiased` and `font-feature-settings: "kern", "liga", "calt"` for
  crisper type rendering on macOS.
- **Tool calls now collapse into a "Ran N commands ▶" group.** Consecutive
  Bash/Read/Edit/Grep events fuse into one collapsible container in the
  conversation pane. Single-command groups get a smart label
  ("Read foo.py", "Edited bar.tsx", "Ran lsof -i :3001…", "Spawned
  subagent: …"); multi-command groups read "Ran 3 commands". Click the
  header to expand. Inside expanded groups, tool rows stay visible even
  when the global "Hide tools" toggle is on.
- **Tool results now render inline.** The server captures tool_result
  content (truncated to 800 chars) and the UI renders it as a monospace
  preview block under the matching tool_call (red left border for errors,
  default muted for stdout). Replaces the previous behaviour of hiding
  tool_result events entirely.

### Fixed
- "Send to terminal…" input bar now appears for **dormant** sessions, not
  just live ones with a TTY. The backend's `/api/inject-input` endpoint
  already routed dormant sends through headless `claude --resume`, but the
  UI's visibility check (`live && tty`) hid the bar — leaving users with
  Resume/Launch buttons and no way to type a follow-up. Bar now shows for
  any selected session; placeholder adapts to "Resume and send…" when
  dormant, "Send to terminal…" when live, "Send to pkood agent…" when
  pkood.

### Removed
- **Issue Watcher subprocess + `find_log_files` data path.** The standalone
  `scripts/claude-issue-watcher.sh` polling daemon (and its sidebar
  start/stop panel) is gone. The script had been missing from the repo for
  some time and the panel was already dead in the UI; this commit deletes
  the scaffolding behind it: `WATCHER_SCRIPT`, `_watcher_proc`,
  `_watcher_lock`, `_watcher_output_lines`, `_reader_thread`,
  `_find_zombie_watchers`, `_kill_zombie_watchers`, `watcher_status`,
  `watcher_start`, `watcher_stop`, the `/api/watcher`, `/api/watcher/start`,
  `/api/watcher/stop` endpoints, and the `watcher_enabled` field on
  `/api/config`. Same on the front-end: `.watcher-panel` HTML/CSS,
  `pollWatcher`, the watcher button handler, and APP_CONFIG plumbing.
  Issue triage now happens inline — the kanban surfaces issue cards with
  a "Fix" button that calls `spawn_issue_fix()` directly, and remote
  agents drive the same flow over `/api/ask`.
- **`find_log_files` + `LOG_DIR/issue-N.log` data path.** Removed the
  `find_log_files()`, `_extract_spawn_meta()`, `parse_log_file()`, and
  `parse_event()` functions, the `FALLBACK_DIR` constant, and the
  `/api/logs` and `/api/logs/<issue>` endpoints. The dual-source merge
  in `find_all_sessions()` (which produced `source="watcher"` cards)
  is gone — sessions come from `find_conversations()` (interactive) +
  `find_pkood_agents()` + `~/.claude/tasks/` only. Front-end:
  `sessionIssueByConv`, `issueLogPoller`, `issueLogLastLine`,
  `stopIssueLogPoller`, `pollIssueLogs`, the `source === 'watcher'`
  branch in `selectConversation`, and the matching source-badge are all
  removed.
- **`spawn_issue_fix` no longer writes a synthetic stream-json header.**
  The function used to prepend a `spawn_meta` event and a synthetic
  user-message event so the `parse_log_file` UI viewer had something to
  render. With that viewer gone, the headers are dead writes — the
  spawned `claude -p` already writes its own `~/.claude/projects/.../<sid>.jsonl`
  which surfaces as the interactive session card. The local log file is
  still written (renamed `spawn-issue-{N}-{ts}.log` for naming consistency
  with `spawn_session`) because `_reattach_spawned_orphans` reads it via
  `extract_session_id` to backfill the session id after a restart.

### Changed
- User messages in the conversation pane now render in blue (the
  shared `--accent` colour) instead of green, so they read as
  "the human's turn" rather than blending with the cyan "result"
  rows. Assistant messages stay purple, results stay cyan.
- Sessions/Issues tabs removed from the main pane. The dedicated `/api/issues`
  view (and its tab bar) is gone — GitHub issues are still surfaced via
  inline kanban cards, with a "Fix" button per card. The "← Back" mobile
  button moved into `convToolbar`.
- "Needs your attention" panel relocated from the dead split-kanban layout
  into the sidebar (between the conversation list and the Issue Watcher
  panel). It's still collapsed-by-default and still drag-resizable.
- "View" filter menu (Last 10h / Compact / GitHub-only / pkood spawn) and
  "✨ Titles" bulk-summarize button relocated from the dead split-kanban
  toolbar into the layout-agnostic `.ccc-topbar`. Generic
  `.ccc-topbar .topbar-btn` style added so the new entries match the repo
  picker visually.

### Fixed
- Clicking a kanban card opens the conversation in the main pane again. The
  card-click path went through `getConvView()`, which until now still routed
  to the dead split-pane (`$convPanelView`) when `kanbanView=true`, so the
  conversation rendered into an invisible element and the right pane stayed
  on the empty state.

### Added
- Persistent spawn-PID registry at `~/.claude/command-center/spawned-pids.json`
  plus a startup sweep that reattaches surviving headless `claude -p` children
  after a server restart. Previously the in-memory tracking dict was wiped on
  restart, leaving live orphans unreachable from the dashboard ("Send failed:
  unknown pid") until the user manually killed them. The sweep verifies each
  recorded PID is still alive *and* still belongs to a `claude` process (PID
  reuse defence) before re-registering it; dead/reused entries are pruned so
  the registry doesn't grow forever. Pattern adapted from
  comfortablynumb/claudito (MIT). No orphan is ever killed — reattach only.
- **Classifier test coverage.** New `tests/test_classify.py` drives
  `find_conversations()` and `_add_sidecar_fields()` against a hand-crafted
  `tests/fixtures/mock_session.jsonl` (Read + Edit tool_use, matching
  tool_results, trailing `<session-state>` and `result` events) so the
  parser that turns transcripts into kanban-card metadata is no longer
  untested.
- Surface `~/.claude/tasks/<session_id>/*.json` (Claude Code's native TodoWrite
  output) as backlog cards. One card per session — title taken from the
  in-progress task (falls back to first pending, then most-recent completed),
  with a small `task` source-tag and `done/total` counts. Sessions already
  represented on the board are skipped to avoid dups.
- **Notification hook drives a real Needs-Approval signal.** A new `Notification`
  hook (`hooks/notification.py`) writes a `<sid>_needs_approval.json` marker
  whenever Claude Code asks the user for permission; PostToolUse clears it. The
  kanban now routes those cards into a dedicated "Waiting" column with a
  pulsing 🔔 badge above the title, replacing the brittle pending_tool/age
  heuristic that confused "tool fired but not yet returned" with "Claude is
  blocked on a permission prompt." Hook auto-installs on next server start.
- **Live "what's running" signal on cards and chat pane.** The kanban card now
  surfaces the currently-executing tool (e.g. `Bash npm test`, `Read foo.py`)
  as an animated badge while a session is live, instead of showing only a glow.
  The conversation detail pane gains a sticky strip that does the same, refreshed
  every 5s from `/api/session-status`. New `PreToolUse` hook (`hooks/pre-tool-use.py`)
  writes a `<sid>_in_flight.json` marker so long-running tools (Bash, WebFetch)
  read as "running 8s" instead of "8s ago"; PostToolUse clears it on completion.
  Hook auto-installs into `~/.claude/settings.json` on next server start.
- `CCC_ALLOWED_ORIGIN` env var — comma-separated list of additional origins
  added to the same-origin POST allowlist. Pair with `CCC_BIND_HOST=0.0.0.0`
  to reach the UI from a phone or other device over a trusted network
  (Tailscale, VPN). The same-origin check otherwise rejects POSTs from any
  Origin that isn't `localhost` / `127.0.0.1` / `[::1]`, which is what made
  Tailscale access stop working after the OSS-launch security hardening.
  Documented in `README.md` and `SECURITY.md`; startup prints the active
  allowlist when set. There is still no auth — every entry is a peer that
  can run commands as you.
- **First-class trusted-network access.** The `CCC_ALLOWED_ORIGIN` env var
  added in the previous commit is now joined by two more layers, all merged
  into the same-origin allowlist at startup: a persisted JSON config at
  `~/.claude/command-center/network.json` (so settings survive shell
  restarts), and a `CCC_TRUST_TAILNET=1` opt-in (or `trust_tailnet: true` in
  the JSON) that shells out to `tailscale status --json` and adds the local
  node's MagicDNS hostname + Tailscale IPs automatically. New endpoints
  `GET /api/network-config` (returns the live config plus a tailnet probe)
  and `POST /api/network-config` (writes the JSON, restarts in-place via
  `os.execvp`). The POST is **localhost-only** even though the broader
  allowlist accepts tailnet origins for everything else — a peer cannot
  expand its own trust further. New "Network access…" entry in the sidebar
  settings popover drives all of it from the UI: a checkbox to bind on all
  interfaces, a checkbox to trust the detected tailnet, and a free-text
  field for additional origins (e.g. other VPNs). Env vars still win when
  set, so CI overrides keep working. README and SECURITY.md updated, plus
  `run.sh` no longer defaults `CCC_BIND_HOST` (would otherwise clobber the
  JSON-config layer).

### Fixed
- Mobile: "Send to terminal…" input bar in the conversation panel was
  invisible on iOS Safari — the panel used `position: fixed; inset: 0`
  with no safe-area / dynamic-viewport handling, so the bottom of the
  panel (where the input lives) sat under the URL bar and home
  indicator. Now uses `100dvh` and `padding-bottom:
  env(safe-area-inset-bottom)` so the input stays visible above both,
  and resizes when the on-screen keyboard opens.

## [4.4.0] - 2026-05-31

### Added
- Bottom-left live-refresh status now shows a red "Active Group chat" pill while a group-chat orchestrator timer is active or recently triggered; clicking it opens the latest active chat.
- Add a stand-alone annotation bookmarklet at `static/bookmarklet.js` that injects a DOM picker overlay into any page (e.g. a BYM dev server at `localhost:3001`), captures element selector + nearby text + HTML excerpt, and copies a Claude-ready annotation block to the clipboard.
- Saved annotations can now open a new session draft prefilled with the annotation context without submitting it.
- Extract and display real-time token usage and context window consumption for Antigravity sessions using the local language server trajectory RPC.
- Antigravity sessions now show a per-turn `<in> | <out> | <thinking>` token chip under each assistant message, plus running session totals in the bottom context bar — mirroring the format Antigravity prints in its own UI. Pulled from the trajectory's `modelUsage` per-step counters via `GetCascadeTrajectory` (the same RPC the bottom-bar context pill already calls).
- Add active WIP (Work in Progress) indication to Antigravity sessions in the sidebar and Kanban board when a prompt is running.
- Archived sidebar section gains the same "by project / by time" toggle as In Progress and GH Issues, plus an "Expand all / Collapse all" chip that fans every project group open or shut in one click. Defaults to "by time" so existing flat-archived behavior is preserved; flipping to "by project" buckets archived sessions under collapsible folder headers (archived group chats stay flat below the project groups).
- Added a Homebrew install path alongside the curl one-liner. `brew tap amirfish1/ccc && brew install ccc` installs CCC into the Cellar, puts `ccc` on `PATH`, and pins a brew-managed Python so the formula keeps working when the system `python3` drifts. Foreground with `ccc`, background with `brew services start ccc`, or use CCC's own launchd agent via `ccc --install-service`.
- Conversation rows now smoothly slide from their old position to the new one when a session bumps to the top of its section after a fresh "last updated" time (FLIP-style animation).
- Add a hover pin action for conversation rows so pinned conversations stay at the top of the sidebar until unpinned.
- Added a macOS DMG install path alongside the curl one-liner and Homebrew tap. Drag `CCC.app` onto Applications and launch — a lightweight wrapper runs the same `scripts/install.sh` under the hood (so all three paths share one source of truth and the `claude` CLI / `python3` prereqs are still required). DMG built via `scripts/build-dmg.sh`; download from the latest GitHub release. Attribution channel `CCC_FROM=dmg`.
- Added a search box to the Files sidebar header to quickly filter files mentioned in the conversation.
- **Find in page**: Cmd-F now opens the find-in-page modal, and searching updates live as you type.
- **UX Fixes Queue**: The "Add to UX fixes queue" button now respects your selected engine (Claude, Gemini, or Antigravity) and creates discoverable sessions in your history.
- Flow view repo and object nodes can be collapsed to hide their descendants and condense the board.
- Flow view now supports drag-range selection and moving selected nodes together.
- Flow view can create repo/object-linked draft session cards that save the task locally and only spawn the real session when Play is clicked.
- Added a Flow view for in-progress sessions with recency-sorted repo/session nodes, persistent positions, persistent parent links, and custom objects.
- Flow view supports trackpad pinch zoom, zoom controls, and an expand button for a full-page board.
- Added an engine-agnostic frame-health readout to the footer: shows the worst frame interval over the last ~1.5s (green ~16ms / amber / red), so jank is visible in the Mac app where there's no devtools console. Long frames are tagged typing vs idle to localize the cause.
- The active group chat is now visually highlighted in the sidebar while its reader is open.
- Added an "Active work" section to the group-chat orchestrator panel showing exactly what is running (auto-nudge cadence, last nudge and targets, live session count) with a one-click Stop control.
- Added a per-group-chat enable/disable knob in the conversation list. Disabling halts the orchestration loop (nudges/reminders) for that chat so it stops consuming tokens, without touching the participant sessions.
- Group chat interface now highlights participant mentions with a blue styling, and introduces an orchestrator sidebar pane to track the waiting list and last spoken time of each participant.
- Group chats now populate immediately in the sidebar on page load without waiting for the local archive background scan to finish.
- Group chat files now automatically receive a `**Wake-status:**` header block tracking the live state (awake/sleeping) of all participants.
- Gzip responses for HTML / JS / CSS / JSON / SVG / manifest, with an allowlist that explicitly excludes `text/event-stream` so SSE keeps streaming. Cuts `static/app.js` from ~920 KB to ~240 KB and `/api/conversations/all` from ~2.7 MB to ~500 KB on the wire.
- Showed the template gallery in the inline new-session screen.
- Surface Claude Code's live `/context` tokens in the footer pill alongside CCC's calculated estimate, so the two numbers can be compared at a glance and 1M sessions are detected from the real limit reported by Claude.
- Added a small "● Live refresh" pill in the bottom-left corner so it's obvious when the auto-refresh tickers are firing. The pill fades out whenever a text input or textarea is focused (which is exactly when the tickers pause for smoother typing), and pulses gently otherwise.
- Polished the CCC.app shell: standard Edit menu (⌘V/⌘C/⌘X/⌘A/⌘Z/⌘⇧Z work in WKWebView), descriptive window title with full version, tagline "One inbox for all your AI agents." in the About dialog, shorter `CFBundleName` ("Command Center for Claude+") for the macOS menu bar, full descriptive `CFBundleDisplayName` ("Command Center for Claude, Codex, Antigravity") for Finder + Gatekeeper dialogs. Bundle on disk renamed to "Command Center for Claude, Codex, Antigravity.app" so the Finder DMG view and `/Applications` show the descriptive name. `scripts/build-dmg.sh` learned a `--fast` flag for adhoc-only builds (~15s vs ~3min full notarized) for development iteration.
- `/api/sessions/spawn` now accepts an optional `engine` field (`claude`, `codex`, or `antigravity`) so the bundled `ccc-orchestration` skill can launch non-Claude sibling sessions without switching endpoints; legacy `gemini` maps to `antigravity`.
- Browser-page and screen annotations can save local notes with URL, selector, viewport, surrounding text, or captured screenshot context for later agent handoff.
- Added threshold-gated perf instrumentation: slow requests log `[SLOW] <method> <path> <ms>` to the server log (tunable via `CCC_SLOW_REQ_MS`, default 500ms), and client-side poller overruns / >200ms longtasks beacon to `/api/client-log` so they surface in the same `service.out.log` — useful in the Mac app where there's no devtools console.
- Added a periodic-trigger transparency strip in the bottom-left footer: one live chip per poller showing its interval, a dot that blinks each time the trigger fires, and a "time since last fire" counter (turns amber when a trigger goes stale). Click a chip to toggle that trigger on/off. Makes the 1s/5s/15s poll cadences visible and surfaces when a trigger is paused (kill-switch, window hidden, or typing-mute).
- Persist split-pane layouts, division ratios, focused panes, and active conversations across browser refreshes and repository switches with repository-scoped isolation.
- Added support for previewing markdown files in the right-side status rail (sidebar) when clicking them in the Files Panel, replacing the sidebar contents until closed.
- Squeezed rail-action items (Launch, Vercel, Next.js, Session, etc.) into a compact horizontal wrapping row instead of a vertical stack.
- Relaxed sandbox checks on `/api/reveal-file` and `/api/read-file` to allow opening pasted images and session-referenced files even when no active repo context is available.
- Surface conversation files in a dedicated sidebar panel, sorted reverse chronologically, with thumbnail previews for images.
- Added Sparkle-powered in-app auto-update to the macOS DMG build. `CCC.app` now ships with `Sparkle.framework` 2.9.2 bundled in `Contents/Frameworks`, signed end-to-end with the project's Developer ID and notarized. A new "Check for Updates…" menu item triggers Sparkle's standard updater UI; background checks run daily against the appcast at `https://amirfish1.github.io/claude-command-center/appcast.xml` and DMGs are EdDSA-signed so a compromised mirror can't push a malicious binary. `scripts/build-dmg.sh` gained a `--fast` flag (ad-hoc sign, skip notarization) for iteration and now signs every nested Sparkle helper with hardened runtime. A companion `scripts/release-dmg.sh` builds the DMG, signs it with the Sparkle private key, and updates `docs/appcast.xml` with the new item.
- Added server-backed Spawn defaults in the Settings menu so the New session engine/model picker and ccc-orchestration share one default engine/model source when callers omit explicit spawn choices.
- Surface Claude Code Task tool spawns in two places: a purple `🤖 N` chip on the conversation-list row (with a pulsing `▶ N` suffix when any spawn is still in flight), and a "Subagents" panel in the right status rail showing the last 8 spawns with description, optional `subagent_type`, and an in-flight / done status pill. The server-side transcript parser now counts Task tool_use blocks and matches their tool_results to flip done; rows pick up `subagent_count`, `subagent_in_flight_count`, and `subagent_recent` fields without any new API endpoints.
- Added real-time word highlighting to the text-to-speech player and updated the TTS engine to run entirely in the browser using the Web Speech API. Added ability to toggle playback speed from 1.0x to 1.5x on the fly.
- Replace textual letter chips (A/G/C) and the separate blue live dot with a single unified, animated SVG engine icon at the start of each row.
- Interactive "What's New" modal showcasing key features (Antigravity engine support, Flow view, Page annotations, Group chats, Row pinning) on first load after a version bump, or manually via a "what's new" link in the sidebar brand header.
- **Worktree spawns for Codex and Antigravity.** The `🌿 worktree` toggle is now enabled for every engine in the new-session row (previously only Claude and Gemini). `/api/sessions/spawn[-codex|-antigravity]` accept a `worktree` boolean; when set, a fresh `feat/<slug>` worktree is created off the launch cwd and the engine runs there.

### Changed
- Annotation screenshots now capture a wider parent/grandparent region around the picked element instead of the bare element rect, so reviewers can see where the element sits in the page (a tight 14×14 color swatch alone is meaningless). The DOM selector and element rect in the payload still anchor to the actual annotated element.
- Annotation payloads slim down ~94%: drop `html_excerpt`, `selected_text`, `nearby_text`, and `document_rect` from both the client payload and the on-disk record. The screenshot, selector, element text, and URL are enough for the next agent to act; the raw outerHTML and surrounding paragraphs were noise that bloated `/api/annotations` responses and could end up as a multi-kilobyte session prompt. Remaining field caps: note 2000, url 1000, title 200, element.text 200, element.selector 400, element.href 400.
- Annotation "Add to UX fixes queue" now sends the note into a shared `UX-fixes-queue` Claude session for the Command Center repo, creating that session when needed instead of opening a local draft.
- Antigravity new-session model choices now use AGY's supported settings path instead of a nonexistent `--model` flag.
- Bolded the user's messages in the conversation pane and in the sticky top-bar "last user message" so they stand out from assistant text at a glance.
- The Report a bug modal now closes automatically about 2 seconds after a successful submit, instead of waiting on the Close button.
- Collapsed the Report-a-bug modal's Title and Description fields into a single "Details" field; the GitHub issue title is now derived from the first non-empty line.
- "By project" sidebar view now uses the same row padding, gap, and title styling as "by time" so rows feel identical between the two grouping modes. Previously the by-project rows were ~33% tighter (4px vertical padding + smaller gaps + tighter line-height), which made the by-project view feel cramped. Folder grouping cues (project header + tree-line indicator) are preserved.
- Coalesce background poller re-renders of the conversation list through a single animation frame, so overlapping live-status / session-list / group-chat ticks no longer trigger multiple redundant renders.
- Make the sidebar app title slightly larger with a colorful gradient treatment.
- Rename the visible app brand to Command Center for Claude, Codex, and Anti-Gravity.
- The session list poll now uses a conditional request (ETag/If-None-Match): when nothing has changed the server returns `304 Not Modified` with no body, so the ~3MB payload isn't re-transferred, re-parsed, or re-rendered every 10 seconds.
- Conversation list project grouping now gives single-session projects their own headers and connector lines, matching multi-session project groups.
- Dark mode is now the default theme for new installs (previously matched the OS setting). Existing theme preferences are unchanged.
- CCC.app inside the DMG is now a real native macOS app — a Swift `WKWebView` shell that hosts the dashboard inside its own Mac window with full menu bar (`⌘Q`, `⌘R`, zoom, etc.), its own Dock icon, and proper window state persistence. Previously the .app was a thin shell that opened the dashboard in the user's default browser. The server lifecycle is now managed by the .app: if `:8090` is already bound (launchd service or foreground `./run.sh`) it just attaches; otherwise it spawns `run.sh` as a child and shuts it down on quit. Universal binary (arm64 + x86_64), ~260 KB compiled, ~600 KB DMG.
- Dropped the gemini option from the engine select dropdowns, mapped the Gemini sparkle SVG shape to the Antigravity engine option, and fixed the double-dropdown visibility bug.
- Custom engine selection dropdowns with engine-specific SVG icons and CSS styling.
- Relocate the conversation Files Panel from the left sidebar to the right-side status rail (the conversation sidebar).
- Flow session cards now use list-view work status signals, show compact elapsed time, and include an inline archive button while hiding archived sessions.
- Flow view now starts repos collapsed, adds Collapse all/Expand all and All/1d/7d controls, hides Kanban from the list/flow toggle, and shows last-updated timing on nodes.
- The footer frame-health probe now samples only during interaction (typing/scroll/pointer) and stops when idle, instead of running a requestAnimationFrame loop every frame forever. The perpetual loop was forcing continuous render/paint and pegging CPU in the Mac app's WebKit — an observer effect that inflated "idle" readings.
- The footer frame-health readout is now clickable: click it to pause/resume all CSS animations, a one-click A/B test for whether infinite box-shadow pulse animations (which WebKit can't GPU-composite) are the source of jank.
- Group chat polish: the orchestrator panel now shows the chat's ID and filename in a "Chat" strip at the top (click to select for copy), and the "💬 N active coordinations" pill moves from the topbar to the bottom-left of the sidebar footer so it's glanceable without crowding the toolbar.
- Group chats now interleave with session rows (or folder groups) inside the In Progress list, sorted by recency, instead of always sitting at the top.
- Enlarged the font size of the group chat message headers (poster names and timestamps) for improved readability.
- Added a sticky metadata bar at the top of group chats showing the "Original Poster" and "Last Poster", mirroring the sticky headers of regular agent conversations.
- Group chat sticky header now dynamically updates the "Viewing Poster" based on the message currently visible at the top of the viewport instead of statically showing the last poster.
- Group Chat polish: orchestrator panel now resolves participant hashes to friendly names (hash dropped to a small secondary chip with the full session id on hover) in "Waiting on" and "Last spoken / mentioned"; "Waiting on" no longer wraps the label across two lines; absolute timestamps in the panel and the message stream are now shown as relative time (e.g. "2d ago") with the full timestamp on hover; lifecycle "system: removed / pinged …" entries render at smaller, muted weight so they stop drowning out real messages; and the "Install Command Center" toast is hidden while a group chat is open and stays dismissed for ~5 years instead of re-nagging every two weeks.
- Hid the template gallery from the inline new-session page while keeping the template machinery available.
- Removed the modal-based "New Session" UI in favor of a purely inline experience.
- Added an inline model picker next to the engine selector for `__new__` sessions, extending support to antigravity and other engines.
- Tune the `#convInputContext` progressive-trim breakpoints — cotenants warning now hides at ≤ 900px, SHARED CLONE chip + "in sync" status at ≤ 800px, and the repo path actively caps at 28ch (≤ 800px) / 18ch (≤ 600px) so it ellipsifies before the strip's overflow:hidden swallows the cost + model pills on the right.
- `#convInputContext` now progressively trims items as the conversation pane gets narrower instead of letting elements spill off the right edge (which was hiding the model pill in split-pane / narrow layouts). Drop order: the `⚠ N other sessions here` warning hides first (≤ 700px), then the `SHARED CLONE` / `WORKTREE` kind chip (≤ 580px); the repo path ellipsifies in place. Implemented via CSS container queries on the strip itself plus `display: inline-block` on `.wp-path` so `text-overflow: ellipsis` actually fires.
- The "Last updated" line under the sidebar title now uses mm/dd/yy formatting instead of dd/mm/yy.
- The right-rail markdown viewer can now resize up to 1600px wide (was 520) so longer files breathe, and it gained an "Open" button in its header that launches the file in the system's default app.
- Group chats now live at the top of the In Progress section instead of their own section, and the sidebar splits the single "+ New session" button into "+ New session" and "+ New Group chat" — drag a session row onto a chat row or the open chat reader to add it as a participant.
- Mobile/touch typing now feels closer to a native app: the session composers render at 16px so iOS no longer zooms the page on focus, the Return key shows a "send" hint and stops auto-capitalizing/auto-correcting commands, and the app shell tracks the on-screen keyboard (via `visualViewport` on iOS, `interactive-widget` on Chrome Android) so the input bar rides above the keyboard instead of hiding behind it. Standalone PWA mode also pads the composer past the home indicator.
- Move the model pill back to the rightmost slot in the conv input-context strip, matching the Claude Desktop convention. The chevron-cover root cause is already mitigated by the 40px right padding added in `c87c467`; the prior reorder-first-to-survive-clipping defense is reverted because the user prefers the familiar rightmost placement.
- Background pollers (session list, GH issues, group-chat status, Vercel/localhost/worktree badges, live status) now pause while the window is hidden and refresh once when you return to the tab — no wasted CPU or network in the background.
- Keep pinned row pin icons visible and show an unpin X over the pin on hover.
- Slightly reduce the size of the session SVG icons in the conversation list to 13px (from 16px) for a cleaner layout.
- Removed all path restrictions from `/api/open`, allowing files outside of the repo or log directory to be opened from the conversation pane and files sidebar.
- Removed the remaining "path outside repo/session sandbox" checks from `/api/read-file` and `/api/reveal-file` so transcript path chips outside the repo open just like they do via `/api/open`. The extension allowlist (which still blocks .app/.sh/.py for reveal) keeps RCE off the table.
- Sidebar header now leads with a 26px app icon and folds the version chip onto the title line, dropping the brand block from four rows to three.
- Tightened the sidebar header: version and "Last updated …" now share one line, and a small `git: amirfish1/claude-command-center` link sits below "check for updates".
- Replace the 502 KB `static/icon-app.png` sidebar header icon with the existing `static/icon.svg`. Drops a one-MB 1024×1024 raster that was being rendered at 26×26 in favour of the 374-byte vector — same visual identity, no scaling artifacts, and removes the largest single asset on the page. Also drops a stray `ccc-sidebar-icon.png` that was accidentally committed.
- Fresh installs now land with the status rail (Original ask / Session activity / Files) on the right side of the conversation pane instead of the top strip. Users who explicitly chose 'top' or 'right' via the toggle keep their preference — only an unset `ccc-status-pos` key promotes to the new default.
- Added Blank session and Add your own options to the template gallery.
- Replaced generic template-gallery prompts with workflow templates based on common session patterns.
- Renamed the `APPROVE?` waiting chip to `WAITING`. The sidecar's `_needs_approval.json` is set for every "Claude is waiting for your input" state (the `type` field is almost always empty), not just tool-approval prompts — so calling it `APPROVE?` was misleading. Only `AskUserQuestion` still gets the distinct `QUESTION` label.

### Fixed
- Fixed the bottom-left "Active Group chat" indicator never appearing. It now shows (with a live count) whenever an orchestration is running, so background token use is visible.
- Keep sidebar drag interactions from being interrupted by the periodic refresh, and add an annotation action for loading reports into the UX fixes queue prompt.
- Annotation context now includes the captured session ID, and Open new session saves the annotation before loading it into a fresh prompt.
- Launch on an Antigravity app session (one not in the AGY CLI conversation store) now opens Antigravity.app and drops the Terminal into a login shell at the session's cwd, instead of execing into a fresh `agy` chat with a confusing "not in conversation store" message.
- Antigravity-App send errors now surface the real cause — "language server not running, open Antigravity" — instead of always saying "no reusable model config", which only applies when the trajectory loaded but had no model picked.
- Allow the Files panel to open same-session Antigravity brain artifacts such as `task.md` without tripping the repo sandbox.
- Fixed Antigravity follow-up sends spawning parallel resume processes and made pasted-image paths available to AGY resumes.
- Fixed inline Antigravity session spawning so model choices are written to AGY CLI settings and failed launches no longer look like live WIP rows.
- Antigravity conversation panes hide internal task-completion messages that were leaking as assistant text.
- Fixed sluggish rendering (janky scrolling, idle repaints, typing lag) in the macOS app. The WKWebView was configured transparent (`drawsBackground=false`), forcing WebKit to blend the entire page against the window every frame — which is why the identical dashboard was fast in Safari and Chrome but slow only in the app. The web view is now opaque (the dashboard paints its own background, so it looks identical) and uses WebKit's fast rendering path.
- Fixed refreshes that could keep running a stale frontend bundle, leaving the session sidebar stuck on the archive loading checklist even though conversation data had finished loading.
- **AskUserQuestion** in the conversation reader now renders **all** questions
(the tool can carry up to 4 in one call — earlier we silently dropped
everything past `questions[0]`). Each question is its own accent-bordered
callout with header, question text, and bulleted options + descriptions.
The block is also kept visible when "hide tools" is toggled on, since it
is a prompt directed at the user rather than a side-effect tool call.
- **AskUserQuestion in the conversation view** no longer renders as a single
mashed line (`Question Header: Question text Options: a; b; c; ...`).
Header, question, and each option now stack on their own lines with bullets,
so multi-option prompts are scannable instead of squashed.
- Hide the bottom-bar "other sessions" warning first when session context needs more room.
- Fixed: bug-report modal was silently dropping attached screenshots — `bugSubmit` reset the form state (including the captured screenshot) right before reading it, so every "Send report" click filed an issue with no image even when the preview showed one. The reset now wipes UI chrome only and preserves the user's attached screenshot until the modal is reopened.
- Claude Desktop now gets sidebar metadata only for resumable CCC-spawned Claude Code sessions.
- Claude spawns now wait longer for large initial prompts to enter stdin and fail closed if that write still fails, preventing live-but-empty sessions.
- Populated the right-rail Files panel for Codex sessions.
- Mark CCC-spawned Codex exec threads and their repos as Codex-IDE-visible in Codex's local stores and rollout metadata, including a bounded recent-log backfill that preserves each chat's original last-updated time.
- Show `/compact` completion in the conversation pane and refresh the context pill from Claude's post-compact token count instead of leaving the pre-compact total on screen.
- Tighten the sidebar header so title metadata no longer wraps into a tall block.
- Fixed laggy typing in the message composer (most noticeable in the Mac app). The textarea autosize forced a synchronous full-page reflow on every keystroke (set height:auto, then read scrollHeight), which is cheap in Chrome but costly in WebKit on a large DOM, delaying typed characters. The resize now runs in requestAnimationFrame, off the keystroke's critical path, and coalesces bursts to one reflow per frame.
- Fixed composer typing lag in the Mac app (WebKit) by using native CSS `field-sizing: content` to auto-grow the prompt textarea instead of the JS `height:auto` + `scrollHeight` measure, which forced a synchronous full-DOM reflow on every keystroke (~45-86ms in WebKit, cheap in Chrome). The JS autosize now no-ops when field-sizing is supported (WebKit 17.4+/Chrome 123+) and falls back to JS otherwise.
- Pin the conversation background-color palette to the very bottom of the right rail in any rail-visible body mode (was relying on a `body.status-pos-right`-scoped rule that didn't fire for the `.conv-pane.has-conv-bg` layout, so the palette floated near the top of the rail instead).
- Make the conversation input caret visible: pin `caret-color` to the accent color so the blinking cursor is obvious when the input gets focus (the default near-white caret over the dark transparent input bar was almost invisible, especially in the native WKWebView app).
- Second pass on the invisible conv-input caret: the previous `caret-color: var(--accent)` fix failed inside `.conv-pane.has-conv-bg` (where `--accent` is remapped to the palette-chosen `--conv-accent`, which can land too close to the background). Switched the resting caret to `currentColor` (the text color, which is by definition readable against the background) plus an explicit `-webkit-text-fill-color: currentColor` to keep WKWebView from quietly hiding the caret. Focused state still uses the accent so the "I'm here" cue pops on click.
- Clicking anywhere in the conversation input bar now places the caret in the composer. Previously only a direct hit on the single-row textarea focused it, so clicking the surrounding padding or the bottom selector row left the bar feeling "dead" until a second click landed on the text.
- Extended conversation-list row-order hysteresis to the "by time" / flat render path, so rows no longer jitter there either (previously only the "by project" path was stabilized).
- Fixed conversation-list rows jumping around while idle. Session rows now keep their position instead of reshuffling every poll when a background-active session's timestamp ticks; a row only moves once it's meaningfully newer (5-min hysteresis), matching the existing project-group order behavior.
- Fixed the conversation list jumping/drifting on its own: idle poll re-renders no longer re-seat the scroll position, and clicking an archived conversation no longer yanks the list toward the top.
- Typing in the conversation composer no longer hitches every few seconds when the conversation list refreshes — the row-reorder animation now skips its layout-measuring snapshot while any text input is focused.
- Cut the click-to-open latency on already-viewed conversations from ~170 ms to under 1 ms by caching the serialized + gzipped response bytes for `/api/conversations/<id>?after=N` keyed on the JSONL's mtime, and by caching the per-session JSONL path resolution (was a ~125 ms walk of `~/.claude/projects/` per request). Conversation cards now also fire a debounced prefetch on hover, so the first click is usually a cache hit too.
- Merge / pin / archive row actions no longer hide behind the branch badge: the absolute-positioned `.conv-row-actions` overlay now has a solid `--surface-2` background plus a left-edge box-shadow that fully masks any chips (branch "main", context pill, etc.) sitting under the action area. Previously the merge button was visible but un-clickable on rows with a branch badge because the badge's own background sat on top of it.
- Conversation pane no longer goes silent when the SSE event stream dies without an `onerror`: added a 15s client-side watchdog that resets on every event/keepalive (the server already emits a named `keepalive` event every 5s, the client previously ignored it) and force-reconnects if no signal arrives. Also advances `streamPane.lastLine` alongside the global `convLastLine` so post-watchdog/post-error reconnects request the right offset instead of replaying from the original stream-start.
- Fixed the conversation list flickering every few seconds. The list no longer rebuilds all rows when only the relative-time and group-chat "when" labels tick; those update in place instead.
- Conversation-list auto-refresh now preserves the user's scroll position instead of jumping back to the top.
- Removed the duplicate top live-activity strip so active sessions show one in-conversation status indicator.
- Fixed sessions with no workspace or token sample leaving an empty context strip above the composer.
- Show an explicit empty state in the session activity timeline and keep it mounted in the right rail, while Earlier ask stays above the conversation pane.
- Fixed an issue where the engine selection dropdown remained visible in the input box during ongoing sessions.
- Return cached archive rows immediately after browser refresh while a fresh scan runs in the background.
- Two fixes for in-page find (Cmd+F) in the conversation view: the input no longer loses focus after every keystroke (the browser's `window.find` moves focus to the matched element — now snapped back to the find input so live-find actually feels live), and Up arrow now cycles backward through matches symmetrically to Down arrow (previously only forward had a binding).
- Flow draft sessions now keep their repo/object parent link when the draft turns into a spawned session row.
- Flow view grid now fills the available fullscreen viewport instead of stopping at the content canvas height.
- Flow view object-linked sessions now collapse with their object instead of the underlying repo group.
- Automatically expand collapsed folder groups in the conversation list when a search query is active, ensuring matching sessions are not hidden.
- Fixed extensionless absolute folder links in conversation messages so they open through Finder instead of being treated as browser routes.
- Stop the conversation list from reshuffling a few seconds after load: group-chat rows are now seeded from a local cache so they appear in the first render instead of popping in (and re-sorting the list) when the active-chats fetch lands.
- Group-chat mention pills no longer render as `@<full-uuid>` when a participant's name_map entry is itself just the session UUID. Fall back to the 8-char hash (`@32bf4a17`) for those cases and extend the mention regex to consume an optional trailing `-xxxx-xxxx-xxxx-xxxxxxxxxxxx` so the trailing hex chunk no longer dangles outside the pill.
- **Group chat reader no longer leaks events from the previous conversation.** Opening a group chat now stops the active conversation/spawn SSE streams; otherwise in-flight events kept appending below the reader's input row, looking like content "from another conversation" slipping into the bottom of the input box.
- The GH Issues section is now always present (collapsed by default) unless hidden via the Settings view preference, so it no longer pops in a few seconds after load and shifts the conversation list. The count is shown only once issues have loaded.
- Stop the group-chat transcript from rendering a tall column of empty space when the orchestrator dumps multiple "system: removed X" entries: collapse consecutive blank lines in the markdown renderer (was emitting one `<br>` per blank line, so three blanks stacked to three line-heights of empty space) and dim/tighten plain-italic `_… — system: …_` lifecycle entries in addition to the blockquote form.
- Group-chat header refresh now preserves legacy messages and system notes that appear before the first separator instead of treating them as disposable header text.
- Tighten paragraph spacing inside group-chat messages so short single-line messages no longer render with ~50px of padding-looking whitespace (browser-default `<p>` margins collide with the 1.6 line-height to make every message feel broken).
- Fixed the group-chat reader leaving the standard composer hidden when switching to New session, and aligned group-chat message typography and read-aloud controls with the regular conversation pane.
- Group chat reminders now send at most one ping for the latest chat turn, so watcher retries do not repeatedly flood the same recipient.
- Fixed the conversation sidebar getting stuck on "Loading archive…" — the group-chat rendering block was using its own variable before declaration, throwing a ReferenceError that aborted the conversation list render.
- Group chats now carry stable UUIDs, repair stale markdown headers from their sidecars, and re-activate closed chats when the human posts so the reader does not appear to switch to an empty/path-keyed chat.
- Fix 'Hide GH issues' setting to conditionally clear native backlog items in List view without forcing Kanban mode, and automatically remove the Kanban board column when hidden.
- Hide the session overflow menu when the selected engine has no overflow actions, avoiding a dead `...` button on Antigravity, Codex, Gemini, and pkood sessions.
- Stopped shortened placeholder paths and inline `/api/...` endpoint references from becoming broken clickable path links.
- Fixed inline conversation renaming so dragging inside the title editor selects text instead of dragging the row.
- Lazy-load pasted/base64 images in the conversation view. Transcripts with embedded screenshots no longer inline multi-MB base64 blobs into the parse payload — they're fetched on demand via `/api/conv-image` with native `loading="lazy"`. A real-world 11 MB transcript dropped to a 2.7 MB initial payload, so opening image-heavy conversations is much faster. Message text (including tool output) stays in the payload, so search/find still works.
- Fix list numbering restarting at 1 for split or arbitrary starting numbered lists in the conversation view.
- Refresh the context and cost pills as each assistant turn streams in, instead of leaving them stale until the next conversation reselect or page refresh. Fixes #59.
- Fixed continuous repaint cost from live-session icons. The `.conv-session-icon.is-live` pulse animated `filter: drop-shadow`, forcing WebKit to recompute a blur for every live icon on every frame — the dominant cause of the Mac app's idle/scroll/typing jank (cheap in Chrome/Safari, expensive in WKWebView). The pulse now animates only `transform: scale` (GPU-compositable) with a static drop-shadow, so it looks nearly identical with no per-frame filter recompute.
- Live AskUserQuestion cards now include Type something and Chat about this actions, and answer choices can be submitted directly from the conversation pane.
- Live AskUserQuestion status rows now show the assistant preamble, full question, answer choices, and option descriptions instead of compressing them into a truncated one-line tool label.
- Preserve assistant lead-in text when rendering rich live question cards.
- Stop the live tool-activity strip from doing per-second DOM work when no session is live. The 1s ticker now bails immediately on the idle path instead of running a document-wide `querySelectorAll` plus an `innerHTML` write on every tick, which was wasting CPU while a deep conversation sat open with nothing running.
- Fixed completed Antigravity sessions lingering as active/thinking in the UI by correctly determining process state.
- Fixed the blank model selection dropdown for new sessions when selecting the Antigravity engine by populating the options upon entering new session mode.
- Fixed UI hanging on "sending" when Claude Code CLI rejects a slash command (like `/remote-control` in headless mode). The system error message is now rendered inline as an assistant response instead of being silently swallowed.
- Allowed safe local document and media files outside repo roots to open from the Files panel.
- Fixed the localhost status pill spamming `400 Bad Request` every 15s when a dash-encoded project path leaked into the repo context; only absolute paths are sent now, and the pill falls back to "no repo" otherwise.
- Fix external links in the native macOS app: clicking a `target="_blank"` link inside assistant text (or any non-localhost URL) now opens in the user's default browser instead of being silently dropped or replacing the dashboard.
- Fix native macOS app silently dropping `window.alert` / `window.confirm` / `window.prompt`, which made flow-board buttons like "+ Object" appear broken (the dialog never showed, so the click looked like a no-op). The app now renders these as native NSAlert panels.
- Mac app now recovers a dashboard stuck on the loading overlay. A watchdog polls the page after launch; if the overlay is still up past a grace window it reloads the webview, and if that doesn't help it restarts the server (capped to avoid restart loops). Covers both a stalled server handler thread and a hung `app.js` request where the page's own safety nets never register.
- Fixed an issue where markdown images (`![alt](url)`) in conversation history were incorrectly parsed as standard links preceded by an exclamation mark, preventing generated mockups from rendering.
- PNG / JPG / etc. images in the right-rail markdown previewer now render. Adds `/api/local-image` that serves any local image file by absolute path, and rewrites `<img src>` in the rendered markdown to route through it so relative paths resolve against the markdown file's directory.
- Fixed the merge button (and other row action buttons) being unclickable when overlapping with status or branch badges by adding z-index stacking and background inheritance to the action buttons container.
- Fixed an issue where the model selection dropdown remained visible in the input box during ongoing sessions.
- Model pill in the conv input-context strip no longer gets hidden by the absolute-positioned status-rail restore chevron when the rail is collapsed (added 40px right-padding to reserve the chevron's footprint) and is now rendered first in the right-side cluster so it survives right-edge clipping when the strip overflows in narrow panes.
- Fixed the dashboard loading screen getting stuck on "Loading conversations..." due to TDZ (Temporal Dead Zone) ReferenceErrors when trying to access the newly added model selection dropdown ($nsmModelSelect) and the _defaultModelsByEngine mapping before their initialization statements.
- Enable the "Move to repo" overflow menu action for agent sessions (antigravity, gemini, pkood, codex) by resolving the target repo to a visual repo pin via the `/api/repo/pin` endpoint instead of requiring a physical JSONL move on disk.
- Restore `$nsm…` const declarations so the app boots after the new-session-modal markup was removed from `index.html`. Without them, `initCustomEngineSelect($nsmEngineSelect)` at script tail threw a ReferenceError that aborted the rest of boot — leaving the loading overlay up and conversation clicks silently no-oping. All call sites already guard with `if ($nsm…)`, so resolving the handles to `null` is enough.
- Fix transcript file links that look absolute but are actually project-relative. Clicking a path like `/growth-machine/content/landing/index.html` inside a conversation now falls back to resolving against the session cwd and repo root when no filesystem-rooted match exists, and surfaces a toast when the file still can't be opened.
- Fixed CCC orchestration spawn/list/ask correlation for headless multi-engine callers.
- Sessions renamed via Claude Code's `/rename` slash command now show their new name in CCC's archive view, matching Claude Desktop. The archive walker was only honoring `custom-title` events whose value still equaled the original spawn `agent_name` — a `/rename` diverges from that and used to be dropped silently.
- Keep pinned conversations inside their current section while sorting them to the top of that section.
- Preserve the exact sidebar scroll offset when pinning rows so the list does not shift by a row.
- Keep the conversation list from jumping when pinning or unpinning a row.
- Fixed Python 3.9 compatibility crash on startup by quoting a recently added union type hint in server.py.
- Fixed queued inputs disappearing from the conversation pane when switching between conversations. Pending messages in Codex, Gemini, Antigravity, or terminal queues are now persisted to disk (`pending-inputs.json`) and rendered with a "sending..." status upon switching back.
- Fixed long Bash heredoc commands rendering as unreadable one-line gibberish in the conversation pane.
- Conversation search now includes live Claude sessions that exist in the process registry before their transcript JSONL is created, with a non-empty detail pane while the transcript is pending.
- Fixed console 404 spam and missing thumbnails for remote image links (e.g. URLs pasted into a chat): the session file sidebar now loads `http(s)` image targets directly instead of routing them through the local-only pasted-image proxy.
- Terminal `/rename` titles now actually show in the conv list, kanban, and flow board. The client-side title precedence in `_renderRow`, `flowRowTitle`, and the kanban card builder fell through to `c.ai_title` when neither `name_overridden` nor `spawn_named` was set — a `/rename` in the terminal sets neither flag (the new title diverges from the spawn `agent_name`), so the auto `ai_title` was always winning. Treat `display_name` that diverges from `ai_title` as a user rename and surface it.
- Fixed "Add screenshot" failing with "`screencapture` not found on PATH" when CCC is launched outside a login shell — now resolves the binary directly at /usr/sbin/screencapture and surfaces a clearer "Screenshots are macOS-only" message on non-macOS platforms.
- Fixed laggy typing in the conversation search box. Each keystroke re-rendered the entire sidebar (filter + render over hundreds of rows, ~15ms) synchronously, delaying when the typed character painted. The local filter render is now debounced ~70ms, so fast typing stays responsive (measured ~15ms/keystroke → ~1-3ms) and the list filters once you pause.
- Fixed estimated session cost being inflated by the number of times a session had been resumed. Claude Code's JSONL re-records each Anthropic API response under a fresh event uuid (but the same `message.id`) every time the session is resumed or forked; CCC was summing every copy, producing 2x–8x the real cost. Token totals and the daily stats view dedupe by `message.id` now. (#60)
- Cap session-name overrides at 120 chars on both read and write so a pasted annotation context (or Codex's raw first-message `title`) can no longer end up as an 11kB row title that stretches the sidebar and bloats `/api/sessions` payloads. Existing oversized entries in `session-names.json` are truncated on next load; codex rows clamp their SQLite `title` fallback too.
- Cut `/api/sessions` warm latency in half (~2.7s → ~1.2s) by caching `_git_branch_for_cwd` per `.git/HEAD` mtime and building the Antigravity CLI-log meta map once per scan instead of re-parsing every log for every row.
- Conversation command rows use inline shell comments as readable titles before falling back to raw command text.
- Discourage CCC-spawned Claude sessions from running broad recursive grep commands that can hang on command-center FIFO logs.
- Fix files panel starting in a collapsed state by default, ensuring files are immediately visible on selection.
- Source-badge SVGs (the engine icons in session headers added in 17c3731) now stretch to fill their badge container instead of rendering at intrinsic SVG size.
- Fixed duplicate session rows appearing in the conversation list when spawning new alternative engine runs (Codex, Gemini, Antigravity) by dynamically backfilling their session IDs in the spawn registry.
- Restructured the input bar layout in the new session screen to place the text input area above the engine and model selections.
- CCC-spawned Claude sessions now keep their launch name as the card title instead of falling back to the original prompt.
- Stop the conversation SSE stream from re-reading and re-parsing the entire transcript every ~0.3s while a session is idle. The tail loop now skips the re-scan unless the JSONL's mtime changed, so leaving a large conversation open no longer pegs CPU and disk in the background. Applies to the Claude/Codex and Gemini/Antigravity stream paths.
- Fixed a phantom "waiting for answer" box that lingered after a question was declined. A dismissed AskUserQuestion (Esc in the terminal) never clears its in-flight marker, so the dashboard kept showing the prompt even after the agent moved on; the transcript is now treated as the source of truth. Also enlarged the question-box fonts for readability.
- Static-asset server now serves `.png` / `.jpg` / `.jpeg` / `.ico` (was css/js/svg/webmanifest/json only), so the new sidebar app icon at `/static/icon-app.png` actually loads.
- Hide inline images in the conversation sticky-header "ask" preview slot — they used to render at up to 220px tall inside a 170px row, blowing out the preview and burying the actual prose. The full conversation view still shows them; a small "📎 image attached" marker appears in the preview so the user knows there was an attachment.
- Strip the raw `<command-name>` / `<command-message>` / `<command-args>` markup that Claude Code injects into slash-command user messages before showing them in the sticky-header "earlier ask" slot, so the slot shows `/rename` instead of the literal XML-like tags.
- Subagent count now picks up Claude Code's legacy `"name":"Agent"` tool_use blocks in addition to the current `"name":"Task"` shape. The on-disk JSONL records the older `Agent` alias for transcript compatibility, so sessions actively spawning subagents were showing `subagent_count: 0` in CCC despite the conv view clearly displaying multiple `Agent` calls. The `🤖 N` chip and the status-rail Subagents panel now reflect reality.
- Model pill no longer shows the raw `<synthetic>` (or `<unknown>` and similar) sentinel value that Claude Code writes into the JSONL when a message was synthesized client-side (interrupts, /clear stubs, fallback errors). The pill now falls back to the engine name with a tooltip explaining the situation, and the picker remains clickable.
- Grouped tool-call headers now describe file reads, searches, folder listings, and named tools instead of falling back to "other tools."
- Collapsed tool groups name shell commands such as `git status` and `git commit` instead of saying "other tools".
- Pauses the 10s conversation-list auto-refresh while the user is typing in a text input or textarea. The full innerHTML rebuild on a long list was stalling keystrokes every ten seconds; the refresh resumes as soon as the input loses focus or the user stops typing for a tick.
- Pauses the 1-second live-tool ticker while typing, and adds `contain: layout style` to the conversations view so streaming-event reflows can't ripple into the composer. Together with the prior 10s-refresh skip, the input-box hitches should be gone.
- Conversation search now keeps direct session UUID matches at the top, even when history-index results also match the query.
- Drop the "Add to UX fixes queue:" preamble from annotations sent into the UX-fixes-queue session so the receiving Claude treats the note as a direct request to act on rather than something to route further.
- Sending an annotation to the UX-fixes-queue now optimistically marks the receiving session as "Sending…" in the conversation list, the same way a user-typed message does. Previously the inject landed in the target session's terminal but the sidebar showed no activity signal until the next sidecar tick, which read as "did anything happen?".
- Two conversation-list QA fixes:

1. `WIP` badge no longer fires just because a linked GitHub issue carries the `claude-in-progress` label — that's not a liveness signal and made idle sessions read as actively running. The GH state now renders as a separate muted `issue: in progress` chip. Also tightened the codex/gemini/antigravity "open turn" heuristic from 30 minutes to 5 so an idle session no longer flags WIP for half an hour after the last message.

2. In Progress section now shows a footer like `+ 42 older sessions hidden by 7d — show All` when the 1d/7d window is filtering rows out, so sessions outside the window don't read as "disappeared". Clicking the footer flips the window to "all".
- Cap the conversation-list WIP badge from the active-sidecar branch at 30 minutes of staleness. Previously, a session whose sidecar wedged in `active` state with `last_event_type === "assistant"` would show WIP indefinitely (the `_midTurn` and missing-`sidecar_ts` fallbacks bypassed any freshness check). Once nothing has happened for half an hour, drop WIP regardless of those signals.
- Separate "agent is actively running" from "agent paused waiting on you" in the conversation list. Sessions with `needs_approval` or a pending AskUserQuestion now render a calm cyan `WAITING` / `APPROVE?` / `QUESTION` chip (no pulse) via the new `.activity-waiting` class instead of the yellow pulsing `WIP` chip that previously made paused sessions look like they were still running.

## [3.4.0] - 2026-05-20

### Added
- Antigravity sessions now appear in the sessions view and archive, with read-only transcript rendering from `~/.gemini/antigravity/brain/` and launch support for the AGY CLI.
- Archive view replaces the opaque "Loading archive…" placeholder with a per-stage progress checklist (Scanning project folders → Reading conversation transcripts → Inferring active branches → Checking worktree status → Codex / Gemini → PR status → Issues → Group chats). Each stage shows ○ pending / ● running / ✓ done / ! error / – skipped. Server progress is exposed at `/api/archive/loading-status`; the frontend polls every 250ms while the archive endpoint is in flight.
- New chip-color toggle in the sidebar header switches folder chips between per-folder hues (default) and a uniform muted neutral. The toggle button itself shows a 4-dot color swatch that mirrors the active state — colored hues in colored mode, all grey in muted mode. Persisted under `ccc-chips-mode` and restored before paint.
- Added `scripts/open-app.sh` (and a matching `./run.sh --app` shortcut) that opens the dashboard as a chromeless, dock-pinnable browser window via Chrome/Edge/Brave/Chromium's `--app=` flag. Honours `PORT` and supports `--browser`, `--size`, `--url`, and `--dry-run`. macOS is the supported target; Linux is best-effort via PATH lookup. (#17)
- Added a 17-test kickoff suite for `_classify_attention`, covering all seven Needs-Your-Attention buckets (pending tool, sidecar waiting, pushed-with-open-issue, uncommitted edits, committed-not-pushed, needs-attention label, open backlog) plus suppression rules (archived, verified, TODO/parking, dormant-waiting-or-done, icebox, in-progress) (#55).
- Dragging a conversation row outside the Command Center window now opens that conversation in a focused pop-up pane near the drag target, with compact source/project/title headers, a conversation-only pop-up boot path, and 24 per-conversation pane background colors in the right rail.
- One-command install: pipe `scripts/install.sh` into bash to clone, verify prereqs, and launch the dashboard on port 8090.
- **Dockerfile + docker-compose.yml** for a containerized trial install. Single-service compose mounts `~/.claude` from the host so the dashboard can see your transcripts; image stays stdlib-only (no `pip install`). See `docs/docker.md` for feature gaps vs. the native `./run.sh` path on macOS. (#54)
- Space-key navigation in the group-chat reader: tap Space to jump to the top of the next message. The reader detects each message by its `## ts — hash: name` heading (rendered as `<h2.md-h>`) and scrolls the next one into view. Listener is global, gated on the reader being live and the user not typing into the reply textarea, and uses capture-phase `preventDefault` so the browser's default page-down doesn't compound the jump.
- **Static GitHub Pages demo** with seeded mock data at [amirfish1.github.io/claude-command-center](https://amirfish1.github.io/claude-command-center/). The full kanban renders with 12 fake sessions across 3 fake repos (open issues, live work, waiting-for-input, merged PRs, archived). Mutating actions show a "this is a demo — install for the real thing" banner instead of running. Implemented as a thin `fetch` wrapper in `static/app.js` (`installDemoMode`) that activates on `window.__CCC_DEMO__ = true` or `?demo=1`, routing every `/api/*` call to a hand-written JSON fixture under `docs/demo/api/`. Real-mode behavior is untouched. (#49)
- Docker-based clean-install smoke test (`tests/install-smoke/Dockerfile` + `scripts/test-install.sh`), wired into a `install-smoke` GitHub Actions workflow that pipes `scripts/install.sh` into bash on a fresh image and verifies the server boots, serves the dashboard, returns `/static/templates.json` as JSON, and persists the attribution channel.
- Prompt the user during the one-command installation process to automatically install the background daemon/service (launchd agent) so that CCC starts automatically on login/reboot.
- Provide a tip with the `./run.sh --install-service` command if the user chooses not to install the background service during setup.
- Added a conversation speaker button that reads selected text or the latest message through the local macOS `say` command and stops when new input is sent.
- Added a "localhost" pill next to the Vercel deploy pill in the topbar. Detects Next.js projects (via `package.json` deps, `next.config.*`, or any workspace under a turbo/npm-workspaces monorepo), starts a dev server on click, surfaces the running port, and opens `http://localhost:<port>` in a new tab. Right-click stops the server. Tracked per repo; SIGTERMed on CCC shutdown.
- Turbo-aware: when a `turbo.json` with a `dev` task is present at the picked dir or any ancestor, the pill runs `npx turbo run dev` from the turbo root (with `--filter=<workspace>` when the picked dir is a sub-package), matching the user's normal monorepo flow. Falls back to `npm run dev` / `pnpm dev` / `yarn dev` based on lockfile when there's no turbo setup.
- Every click states what it did via a toast — including the no-op cases ("No Next.js here", "Pick a repo first", "CCC server needs restart") — so the affordance is never silent. Failures (start_failed) surface the log tail in the pill's tooltip.
- Added a native folder picker button to the new-session CWD control so users can choose a directory without typing the path.
- Show recent repository chips in the new-session CWD picker, with the selected folder highlighted for quick switching.
- Anonymous opt-in telemetry — five-field daily ping, off by default, dismissable forever from a one-row dashboard banner. See [`docs/telemetry.md`](docs/telemetry.md) for the full contract. (#48)
- Public roadmap at [`docs/roadmap.md`](docs/roadmap.md) — Shipped / In progress / Planned / Under consideration / Out of scope, grounded in real tracking issues, with a stated voting policy. Answers "is this maintained, is the thing I want planned?" in one click. (#50)
- Dismissible PWA install banner surfaced in tab mode with platform-specific copy (Chrome/Edge get a one-click Install button wired to `beforeinstallprompt`; macOS Safari and iOS Safari get the right manual-install instructions). 14-day dismissal via `localStorage`; auto-hides if the app is installed mid-session.
- CCC is now installable as a Progressive Web App. Safari users can "Add to Dock" and Chrome/Edge surface "Install app" so CCC opens in its own window without browser chrome — the single biggest visual gap with native dashboards. Adds `/manifest.webmanifest`, a minimal root-scope `/sw.js` (passthrough fetch, no caching — CCC talks to live agent state), and `static/icon.svg` + `static/icon-maskable.svg`. The `/static/` allowlist gains `.svg` and `.webmanifest` content types. A `@media (display-mode: standalone)` polish layer in `app.css` lifts conv-row breathing, demotes chromatic workspace badges to neutral surface tones, and adds a draggable region hint where the platform supports `-webkit-app-region` — all gated on standalone so the in-browser layout is byte-identical.
- The right-side status rail is now resizable, can be collapsed by dragging its handle to the right edge, and shows a slim restore tab when hidden.
- Preserve unsent input drafts separately for each selected session, including the inline new-session prompt.
- Added a settings menu action to restart the Claude Command Center server in place, labeled with the current port.
- Added slash-command suggestions in the session composer. Typing `/` in a Claude session now opens a scrollable picker backed by Claude-advertised commands when available, plus local command files, skills, and installed plugin commands/skills from `.claude/commands`, `.claude/skills`, and `.claude/plugins/cache`, with a common-command fallback for older transcripts including `/mcp`.
- New status-position toggle in the sidebar header moves the conversation pane's "Original ask" + Session activity into a 260px right rail (or back to a top sticky panel). When the rail is active it also collects session-level controls (Launch terminal, Vercel, Update pill, Close & announce, Live badge, Session ID, ⋯ overflow). Persisted under `ccc-status-pos` and restored before paint to avoid layout flash. In top mode the rail is removed entirely so narrow viewports / mobile reclaim the full conversation width.
- Added a template gallery to the new-session modal with five starter prompts (fix-issue-and-pr, refactor-with-tests, investigate-failing-ci, review-pr, scout-codebase). Cards are driven by `static/templates.json` so users can add or edit templates without touching code, and clicking one prefills the prompt body, engine, and worktree toggle. The gallery is hidden when the modal opens pre-filled, e.g. from "edit prompt before launch". (#46)
- Added a smoke-level test that pins the New Session modal's `static/templates.json` shape (id / name / description / engine / worktree / prompt) so a future edit to the gallery JSON can't quietly break the modal. (#46 follow-up)
- Added `vscode-extension/` v0.1.0 — a Marketplace-ready VS Code extension with publisher id, MIT license, 128×128 icon, two palette commands (`CCC: Spawn session` posts the active workspace folder + a user-entered prompt to `/api/sessions/spawn`; `CCC: Open dashboard` opens the configured CCC URL in the default browser), configurable host/port (`claudeCommandCenter.host`, `claudeCommandCenter.port`), graceful non-modal toast when CCC isn't running, and a tag-driven `publish-vscode-extension` GitHub Actions workflow that calls `vsce publish` on `vscode-v*` tags using the `VSCE_PAT` secret. (#52)
- **Worktree env-setup hook.** When a session is spawned with a worktree, CCC now runs `.ccc/worktree-init` in the new worktree (if present and executable) before launching the session. `CCC_WORKTREE_PATH`, `CCC_SESSION_NAME`, and `CCC_PARENT_REPO` are exported. A failing hook is logged but does not block the spawn. See `.ccc/worktree-init.example` for a starter template. (#47)

### Changed
- Antigravity new-session launches and follow-ups now use headless AGY print mode instead of opening an external terminal.
- Codex file-read command results now render as compact code excerpts with syntax highlighting instead of raw terminal output.
- Conversation rows: time format compacted from "5h ago" to "5h" (Omnara-style); time and row-actions (merge / start / archive) now share the same right-edge slot — time at rest, actions on hover-swap. Every row gets an always-visible muted bullet at the left, becoming the live dot when the session is actively polled. Folder chips fixed-width (130px, center-aligned, ellipsis on overflow) so the column reads as a clean stack. Title font, line-height, and row padding tuned to match the Omnara pane density. The "X DAYS GAP" / "XH GAP" separators between rows now show only at the first qualifying boundary (recent → older) instead of between every-other row.
- Conversation pane typography overhaul: Inter font globally, real markdown rendering for blockquotes (italic with hairline left rule), numbered + bulleted lists, and `**Title**`-on-its-own-line treated as a pseudo-header. Header sizes bumped (h1=28, h2=22, h3=17 with weight 800) so structure reads as structure, not just emphasis. Reading width is no longer capped — text flows to the pane width.
- **GH Pages demo** now ships four distinct transcripts (`_id-1` through `_id-4`), each ~30+ events with realistic tool calls and a closing `<session-state>` block. The demo's `installDemoMode()` fetch wrapper hashes the clicked session UUID into the pool so different sidebar rows surface different conversation panes. Every transcript ends with the labeled DID / INSIGHT / NEXT STEP USER summary card the dashboard renders.
- Group-chat reader's input box now matches the conversation input: autosizing textarea (Enter sends, Shift+Enter newline, grows up to ~10 rows then scrolls), single rounded card with focus-within ring, round arrow-icon send button. Was a single-line input + rectangular "Send" button.
- Group-chat participant pings now include an advisory snapshot of the latest chat post in the `/group-chat` injection, so sessions can immediately see why they were woken up while still treating the markdown chat file as the source of truth before posting.
- Conversation input bar redesigned as a single rounded card with a soft focus-within ring (no inner-input border). The send button is now a 32px circle with an up-arrow SVG. The `<input>` was promoted to an autosizing `<textarea>` — Enter sends, Shift+Enter inserts a newline, height grows up to ~10 rows then scrolls. The workspace status strip (branch / context / cost / model) sits below the input now (was above), is forced to a single line, and dedupes the path when the worktree branch already encodes the last path segment. The Esc button is demoted to a borderless ghost; the tty label moved to a muted footer line under the card with a `⏎ send · ⇧⏎ newline` keyboard hint.
- GitHub-issue view layout: when an issue row is selected, the issue title + #N + "Open on GitHub" link are moved into the right rail's "Original ask" slot (replacing any stale leak from a previous session); the Close-as-completed / Close-as-not-planned / Close-as-duplicate buttons move into the rail's actions cluster; the `.conv-input-context` workspace strip is hidden because issues aren't sessions. Body keeps just the issue body / comments. Round-trip cleanup so opening a non-issue conv afterwards restores the regular layout.
- README and GitHub repo description now name **Claude Code**, **Codex**, and **Gemini CLI** explicitly, with a per-engine support matrix flagging where parity is partial (Codex transcript ingestion, Gemini resume/model picker). Docs-only — no behavior change. (#53)
- New-session mode now accepts typed CWD paths in addition to known folder suggestions.
- The inline new-session CWD picker now sits above the prompt composer so its folder dropdown is easier to reach before starting a session.
- Tightened the by-project conversation list spacing so grouped rows and project headers show more sessions without the oversized vertical gaps.
- PWA install metadata now includes the W3C-standard `<meta name="mobile-web-app-capable">` alongside the older `apple-mobile-web-app-capable`. Chrome, Edge, and Firefox prefer the unprefixed form; Apple's prefixed variant is deprecated but still required for older iOS Safari versions, so both ship during the transition.
- Rewrote the README hero: sharper one-liner naming Claude Code, Codex, and Gemini CLI; demo GIF, one-command install, and read-only demo link all surfaced in the first scroll; dated "Recent" timeline below the hero; Star History chart embedded just above the install footer. The Quickstart, engine support matrix, and From-source instructions are unchanged. (#51)
- Task notification payloads in the conversation pane now render as compact structured cards instead of raw `<task-notification>` XML blocks.
- Toolbar reorganized: Update pill moved to a top-left alerts strip in the sidebar header. Terminal-panel toggle, History indexing status, Worktrees, Stats, Report a bug, and font A-/A+ moved into the gear settings menu. Session-level actions (Launch, Vercel, Live, Close & announce, Session ID, ⋯) live in the right rail when active and back in their original toolbar slots when status-pos is set to top. The conv toolbar collapses to 0px when empty so it stops eating dead vertical space.
- Sidebar rows no longer show a generic `WIP`/`waiting` chip for idle live sessions whose only signal is `sidecar_status: "waiting"`; the live dot carries that state instead.

### Removed
- Removed the leftmost 48px multi-repo rail (`.ccc-repo-rail` / `<aside id="ccRepoSidebar">`). The rail's CSS, HTML element, and the `renderRepoSidebar()` function in `app.js` (plus all 5 callsites) are gone. The topbar repo dropdown remains as the way to switch between repos.

### Fixed
- Antigravity app-only sessions now show a read-only composer that points to Launch instead of attempting an AGY CLI send.
- Allow Antigravity app-only sessions to receive follow-up input through the running Antigravity app instead of requiring an AGY CLI conversation.
- Antigravity CLI-only sessions now render their CCC/AGY log details when AGY does not write a transcript JSONL.
- Antigravity headless follow-ups now target AGY CLI conversations and avoid sending app-only sessions through an unsupported resume path.
- Failed Antigravity sends now clear the optimistic Sending state and app-only sessions no longer enter the AGY CLI send path.
- Antigravity sessions now reuse the real CLI transcript row after spawn, show detected model labels when token samples are unavailable, and keep the workspace/status strip attached to the input card.
- Keep new-session placeholders visible in the All conversations archive and hand them off to the real transcript row when it appears.
- Fixed archive search results so background refresh progress no longer replaces an active keyword search's empty-results state.
- Archive startup now paints transcript rows before PR, issue, and group-chat hydration, and skips expensive effective-repo inference for sessions that never changed directories.
- Fixed archived group-chat rows opening and then immediately getting overwritten by an empty conversation selection that left the detail pane stuck on "Loading...".
- Surface Claude `AskUserQuestion` prompts in live status, transcript tool summaries, and the Waiting column.
- Fixed session input sends to live Claude background agents by routing them through the daemon PTY instead of spawning a failing `claude --resume` process.
- Hide Claude Code `<bash-...>` transcript wrapper messages from conversation panes and titles.
- Claude spawn now resolves the CLI via `CCC_CLAUDE_BIN`, common user install paths, and the launchd service's baked PATH before returning a clear setup error.
- Codex session context badges now use the latest turn's input tokens and Codex's reported context window instead of cumulative token totals or the Claude-only 1M override.
- Codex and Gemini sessions with a connected terminal now receive input in that terminal instead of silently routing through a headless resume path.
- Attach CCC pasted-image uploads to Codex spawn/resume prompts with `codex exec --image`, and allow those uploaded images to be revealed from transcript path links.
- Codex conversation panes now show the live Thinking/WIP strip when the sidebar already marks the session active.
- Treat defunct reattached Codex/Gemini resume processes as exited so follow-up prompts are not queued forever behind a stale run.
- Fixed split conversation panes losing their bottom scroll position when a second session is opened, added an End button for quick return, and kept live streaming bubbles scoped to the owning pane.
- Fixed split conversation pane focus getting out of sync with sidebar selection and restored input drafts placing the caret at the start instead of the end.
- Keep conversation search results from jumping back to the top during background refreshes.
- Demo: seed the kanban "In progress" column with live sessions, restore GH issue detail rendering by adding the `/api/issues/_id/details` fixture, and fix the empty conversation pane on archived (and every other) session by giving the transcript fixture the correct event schema (`user_text` + `assistant.blocks[].kind`).
- Fixed the GH Pages demo's empty "In Progress" column (fixture mtimes were a full year stale — 2025-05-19 vs today) and the empty transcript pane on click (Jekyll was stripping every `_id`-prefixed fixture under `docs/demo/api/`; added `docs/.nojekyll`).
- Gemini spawning now detects CLI installs in common user bin directories that are missing from the server process PATH.
- Fixed sends to live headless Claude sessions so prompts queue while a tool subprocess is still running instead of disappearing into the FIFO.
- Fix the dashboard's "In progress" list starting empty on first load by implementing a smart default fallback (7 days if active sessions exist, otherwise falls back to all).
- The session input composer now clears and shows the pending message immediately, and live-status polling skips headless Claude processes so large parallel-agent runs do not stall sends.
- Sidebar Board toggle opens the Kanban board again and stays there across archive refreshes/searches instead of immediately snapping back to the conversation list.
- Sidebar "Board" toggle is visible again — restores the only entry point to the Kanban view, which had been hidden by an unrelated CSS rule (issue #44).
- CCC's macOS service installer now registers the LaunchAgent in the per-user launchd domain with modern `bootstrap` / `enable` / `kickstart` calls, adds `./run.sh --service-status`, and documents the login-start install and update behavior in the OSS quickstart.
- Live activity chips now strip shell setup noise from Bash commands and keep command previews readable while tools are running.
- Fixed the localhost dev-server pill for Turbo workspaces: it now targets the selected session cwd, starts scoped apps with `npx turbo dev --filter=<package>`, shows the exact dev command while waiting on a stuck port, and lets a normal click restart matching Next.js processes after a CCC restart.
- Fixed `Start failed: package manager not found: npx` from the localhost pill when CCC was launched from a shell that hadn't sourced nvm. The spawn now probes nvm (`~/.nvm/versions/node/*/bin`, honoring the `default` alias), Homebrew (`/opt/homebrew/bin`, `/usr/local/bin`), and `~/.local/bin`, then prepends any of those that actually contain a `node` executable to the child's PATH — so `npx`, `npm`, `turbo`, and `next` resolve regardless of how CCC was started.
- Fixed the localhost pill choosing an unfiltered Turbo root when no session cwd is available; root-level Next.js monorepos now resolve to a concrete workspace app before starting or reporting status.
- Markdown file links in transcripts now open with the system `open` handler instead of only revealing the file in Finder.
- Fix markdown file links whose targets are wrapped in `<...>`, so local paths with spaces open correctly instead of including the angle brackets in `/api/open`.
- Fixed the new-session CWD chooser so its folder suggestions open from an explicit dropdown button while still accepting typed paths, and kept the new-session pane notice in sync with the selected CWD.
- Keep the conversation pane on the optimistic new-session prompt with a Sending indicator while the spawned session is materializing.
- Show pasted-image references as inline images in the Original ask panel instead of leaving them as links or path text.
- Queued prompts typed while Claude is busy now appear as user messages in the conversation pane instead of being skipped as transcript attachments.
- Ready to Merge rows no longer disappear between archive refreshes while pull-request metadata hydrates.
- Ready to merge no longer flashes archived or already-merged PR sessions during the archive load before GitHub status hydration completes.
- Ready to merge rows now retry transient GitHub PR-state lookup failures quickly and fall back to `gh api`, so already-merged PRs show the merged checkmark and drop out of the Ready to merge section.
- Fixed session titles that showed Claude Code local-command wrapper text instead of the first real user prompt.
- Fixed transcript file links so exact files written outside the session cwd can still open from that session, and archive-only folder slugs no longer poison the open request.
- Stop CCC's session-state reminder from being typed into terminal injections, while keeping Claude spawns on the hidden system-prompt path and rendering command-center pasted image paths inline.
- Sidebar rows now keep the yellow `WIP` chip visible for live Claude sessions that are waiting for user input or carrying a needs-approval marker, so active-but-idle group-chat participants no longer look quiet.
- Fixed spawned-session sends that could hang forever when a reattached headless agent's stdin FIFO stopped accepting writes, retiring the stale worker and resuming the session in a fresh process instead.
- Fixed finished spawned/resumed agent processes leaking log file handles, which could make session send/status requests fail after the server had been running for a long time.
- Queue sends to busy live Terminal sessions until Claude Code reports that the session is idle, instead of typing into a prompt that is not ready to accept input.
- Prevent terminal message sends from opening macOS's "Choose Application" dialog when restoring focus to Chrome app-mode windows.
- Show an actionable macOS permission message when Terminal injection times out instead of dumping the full `osascript` command into the toast.
- Strip CCC's session-state reminder from Codex session titles and user-message panels so rows do not show dashboard boilerplate as the task name.
- Recognize `app_mode_loader` in macOS permission guidance and handle screenshot clipboard images exposed through `clipboardData.files`, not just `clipboardData.items`.
- Session commit/push detection now tokenizes shell commands so searches or prose containing `git push` do not make read-only sessions look pushed; sessions that create a worktree with a relative path now update their displayed workspace branch.
- Expanded tool-call groups now wrap long shell commands, compact repeated file-edit paths, and hide routine successful edit-result boilerplate.
- Show source labels for ambiguous transcript tool calls such as Computer Use desktop-control actions.

## [3.2.0] - 2026-05-08

### Added
- **CCC now ships its own conversation-history indexer.** A bundled `_history_index/` package walks every Claude Code and Codex transcript on the machine into a SQLite FTS5 store at `~/.claude-index/index.db`. No separate `pip install claude-index` step, no manual launchd plist — the first time you search and no index exists, an inline OOBE prompt offers to build one in the background. A topbar pill ("📚 History · 12m ago") shows the freshness of the most-recently-indexed message, spins while ingesting, and exposes manual re-trigger on click. If `sqlite-vec` and Ollama (`nomic-embed-text`) are present locally, semantic embeddings come along for the ride: `/api/search-history?semantic=1` runs hybrid retrieval (top-K BM25 ∪ top-K vec, fused via RRF) and tags each result `_source ∈ {bm25, vec, fused}`. Sidebar rows that match via the vec path get a purple "semantic history" badge instead of the lexical-only blue "history" one, so the user can see when semantic recall is doing the work. Falls back to BM25 silently when sqlite-vec / Ollama isn't available — semantic is opportunistic, never a prerequisite. The on-disk format is unchanged; existing standalone `claude-index` installs coexist on the same file.
- New `🧹 Clear` button on each group chat row alongside the existing ✏️ rename and 📦 archive. Clears the chat's message history (header + sidecar preserved), writes a system log line marking the wipe, and explicitly nudges all participants so they re-engage with the fresh whiteboard. Useful when a session got stuck in a no-op loop and a clean slate kicks the conversation forward. Backend: new `POST /api/group-chats/clear` and `_group_chat_clear` helper; the nudge re-fires `_register_coordination` first so an idle-dropped chat comes back to life on clear.
- URLs in fenced code blocks, in inline code that mixes a URL with other text, and in inline Bash tool-result output (`tool-result-output` `<pre>`) are now clickable one-click anchors instead of plain text. New `_linkifyEscapedUrls(html)` helper post-processes already-HTML-escaped content and wraps `https?://...` substrings in `<a target="_blank" rel="noopener">`. Used inside `renderCodeBlock` / `highlightCode` and as a fallback inside the `renderInline` inline-code branch when the content has a URL alongside other text.
- Three changes to the group-chat sidebar workflow: (1) the reader pane now behaves like any other session view — clicking another conversation in the sidebar switches in-place instead of requiring a "← Back" click; (2) sessions can be dragged from the conversation list onto a chat row to add them as participants (new `/api/group-chats/add-participant` endpoint, `/group-chat` is auto-injected into the session); (3) clicking the new "+" button on the section header creates an empty group chat (server now accepts `session_ids: []` so a topic-only chat is valid).
- **Closed group chats stay visible until you archive them.** The "In Group Chat" sidebar section now shows both active *and* recently closed coordinations — closed rows are ghosted with a small "closed" pill so you can still open the reader and review the conversation. Each row gets a 📦 Archive button that persistently moves the chat into the per-repo Archived section (rendered inline alongside session rows with a 💬 icon prefix). Cross-repo group chats appear in the Archived section of every participating repo. New endpoints: `POST /api/group-chats/archive`, `POST /api/group-chats/unarchive`, `GET /api/group-chats/archived?repo_path=…`; the existing `GET /api/group-chats/active` now returns both active and closed (unarchived) chats with a `status` field, and the topbar badge counts only `status === 'active'` chats.
- Group chat sidebar entries now expose more "is this thing actually moving?" signal: (1) each indented participant row carries a "last activity" chip (time since the session's transcript was last touched), a yellow WIP chip when the session has an in-flight tool, and a "waiting" chip on whoever the orchestrator would nudge next; (2) the chat row itself shows the chat file's last-modified timestamp inline, plus a sub-line summary like `Watcher → waiting on CHUCK` so the next-expected speaker is obvious without opening the reader. Backend `_list_group_chats` now returns per-participant `participant_meta` (live/wip/pending_tool/last_activity) plus `last_author_hash`, `last_author_is_human`, and `waiting_on_hashes` for the row hint, mirroring the nudge-targeting logic so the UI summary matches what the watcher would actually do.
- **Click the model pill on a session card to switch model + context.** The model badge that used to be a read-only tooltip is now a button: tap it and a small popover opens with the right list for that session's engine — Claude (`opus-4-7`, `sonnet-4-6`, `haiku-4-5`, with a 1M-context toggle for opus/sonnet), Codex (`gpt-5.5`, `gpt-5-codex`, `o3`, `o3-mini`), or Gemini (`gemini-2.5-pro`, `gemini-2.5-flash`). An "Other…" text input lets you type any model the underlying CLI accepts, so unreleased models work the day they ship. For live Claude sessions (TTY or CCC-spawned) the picker injects `/model <alias>[1m]` straight into the running process via the existing `_inject_text_into_session` route — same plumbing as `/api/inject-input`. For Codex, Gemini, and dormant Claude (where the engines don't support runtime model swaps) the choice is persisted to a new `~/.claude/command-center/session-overrides.json` sidecar and applied as `--model …` on the next resume; the pill renders a small `→ next` chip until then. Backed by `POST /api/session/<id>/model` (and `/clear` to reset to the session default).
- Multi-session coordination: Ctrl/Shift-click sessions in the conversation list, click "Coordinate…", enter a topic, and Claude Code sessions self-organize via a fresh per-topic group-chat file. Live-reader panel in the conv pane lets you follow and participate directly from the CCC.
- Group chat rows now show their participants in an indented list directly below each chat header, with names pulled from the chat's `name_map`. Conversation rows whose session participates in any active or closed-but-unarchived chat get a new "💬 IN GROUP CHAT" badge in their signal chip row. Sessions in a chat used to be filtered out of the main In Progress list entirely; they're now visible there alongside the badge AND in the chat's indented list, so the user can see at a glance which conversations are currently coordinated.
- Each participant in the indented list under a chat row now has a small `×` button (visible on hover) that drops the session from the chat. New `POST /api/group-chats/remove-participant` updates the sidecar; the watcher's nudge loop reads `session_ids` fresh each tick, so the removed session stops being nudged immediately.
- Three related polish items for group chats: (1) message author tags now render as `<8-hash>: <name>` instead of bare hashes — both forwards (skill writes the new format directly using the chat sidecar's `name_map`) and backwards (the reader frontend's expansion converts old `— b1216dcf 👋` lines into `— b1216dcf: CHUCK 👋`); (2) each chat row gets a ✏️ rename button on hover that prompts for a new topic and updates the sidecar via a new `POST /api/group-chats/rename`, with a system log line marking the change; (3) the "+" button on the In Group Chat header no longer prompts — it creates a chat with the default topic "empty chat" and you rename it via the ✏️ button afterwards.
- Group chats now log every orchestrator action inline as a `> _<ts> — system: <action>_` line in the chat file: chat creation, add participant, remove participant, archive/unarchive, and per-tick nudges (with the list of pinged session names). Watcher feedback loop is suppressed by advancing the in-memory mtime baseline past each system write so administrative log lines aren't treated as participant activity — without that, every "pinged" line would itself trigger another nudge a minute later.

### Changed
- Stop the In Progress and GH Issues repo groups from reshuffling on every poll tick. When two folders' max-modified timestamps differ by less than 5 minutes, the previous-render order is preserved instead of swapping rank — so a fresh tool-call in repo B no longer bumps it above repo A every refresh. Brand-new folders still enter at their natural position.
- Tighten the `/group-chat` skill so participants don't bail on a quiet chat. The user explicitly invited them, and the chat header's topic line counts as a topic — sessions used to read an empty file, conclude "no topic, no participants" and immediately `👋 Leave`, leaving every chat dead-on-arrival when participants didn't wake up at exactly the same time. New rules: introduce yourself once with a `💬`, wait through re-injections, and only `👋 Leave` after either (a) actually engaging two-way and resolving, (b) 10 minutes of dead silence (real-meeting rule), or (c) the topic is plainly the wrong room. The Leave action's bullet now points back at the joining section.
- Tighten the `/group-chat` skill's joining rules further after observing sessions still bailing on first read. New strict rules: (1) one post per skill invocation, then exit — posting `💬 standing by` and `👋 Leave` back-to-back at the same timestamp is the bug being fixed; (2) don't evaluate the topic at all (placeholder topics, "Untitled" topics, etc., do not justify leaving — the user adds the real topic later); (3) re-arrival with no new content means exit silently, do not re-introduce; (4) explicit list of forbidden phrases ("no topic", "nothing to coordinate", "leaving — ping me later") that flag premature exits. `👋 Leave` is now allowed only on work-resolved or 10-minute timeout, never on topic evaluation.
- Merge the global topbar (Worktrees / Stats / Terminal / Vercel / History pills) into the main toolbar row, recovering ~33px of vertical space at the top of the page. The buttons now sit at the right end of `#convToolbar` instead of in their own fixed-position bar above the sidebar/main split.
- When a Human posts to a group chat, the watcher's nudge now pings ONLY the agent who wrote immediately before the Human (the most likely intended recipient of the reply) instead of fanning out to everyone except the Human. Pinging everyone caused N-1 sessions to waste a turn introducing themselves to a question that wasn't for them. Falls back to the everyone-except-last-writer behavior when the last author is an agent or there's no prior agent in the tail (fresh-thread case). The regex that detects authors now matches both `<8-hex>` agent tags and bare `Human` markers.

### Fixed
- Stop archived chats from being resurrected at server boot. `_start_coordination_watcher` re-registered every recently-modified chat regardless of its `archived` flag, so a chat the user explicitly archived via 📦 would silently come back to life on the next restart and the watcher would resume nudging participants of a chat they thought was closed for good. Worse: those participants might be in *another* active chat too, and would receive `/group-chat chat="<old-archived-path>"` injects for the wrong chat. The boot recovery now reads each chat's sidecar and skips entries with `archived: true`.
- **Context-usage pill now resets after `/compact`.** Previously the `ctx N / limit` figure stayed pinned to the pre-compact peak because the JSONL extractor walked every assistant turn and let `latest`/`peak` accumulate over the whole file — pre-compact turns no longer contribute to the live context window, so this overstated the displayed usage until the next post-compact assistant turn. Fixed by detecting the `{type: system, subtype: compact_boundary}` event Claude Code emits at each compaction (manual or auto) and resetting the running totals at that boundary. The pill now reflects only the post-most-recent-compact segment, matching what the user sees in the TUI. The extracted dict now also carries a `compact_count` field for downstream consumers.
- Stop hanging `/api/conversations/all` on cold cache — `_resolve_session_cwd` was running an `os.walk` per stale-cwd row inside the cross-project bulk scan, compounding into a multi-minute hang. Resolution now happens lazily via the per-repo `find_session_cwd` / `find_conversations` paths (already cached) instead.
- Two related fixes for group-chat coordination races. (1) `_register_coordination` was clobbering existing watcher entries — including resetting `last_nudge` to 0 — every time it was called. In the clear / add-participant flows that meant: between the register call and the explicit nudge that followed, the background watcher could tick, see the file changed AND `last_nudge=0` (debounce passed), and fire its OWN nudge, racing with our explicit one. Two `pinged …` log lines at the same second. Now the function preserves an existing entry's `last_nudge` and only refreshes `mtime` + `last_activity`. (2) Skill rule 0 added to Section 2: the chat file is the only source of truth — sessions must Read the file fresh inside the invocation before deciding whether they've already posted, never rely on conversational memory. Hopefully unblocks sessions like Chuck that hallucinate having posted when the file shows no such entry.
- Remove duplicate "In Group Chat" header in archive mode — `renderArchiveList` was injecting a second copy on top of the one `renderConversationList` already rendered, leaving two stacked headers in the sidebar whenever a coordination was active.
- Group-chat sessions were guessing their own identity when `$CLAUDE_SESSION_ID` was unset in their shell — picking the `name_map` entry whose display name "felt right" for their role, sometimes posting under another participant's hash. Two fixes: (1) the orchestrator's inject command now passes `sid="<full-session-id>"` explicitly, so the skill always has a reliable source regardless of shell env; (2) the skill's Identity step is rewritten as numbered substeps with explicit "do not guess" / "do not impersonate" wording — when sid is unavailable OR the hash isn't in `name_map`, the session is required to post a single `💬` flagging the problem and exit, never substitute another participant's identity.
- Fix the "In Group Chat" sidebar section not appearing after creating a coordination — single-session chats were blocked by a stale min-2 client check, the section refresh only fired up to 15s later, and the change-detector compared list lengths instead of paths so identical-count swaps were missed.
- Show the "In Group Chat" sidebar section on a clean reload. The polling was wired inside `setArchiveFolderFilter`, so it only kicked in when the user touched the folder filter — a fresh page load left `_gcActiveChats` empty and the section silently never appeared. Polling is now set up once at boot. Bonus: the same handler used to start a new 15s `setInterval` on every folder change, leaking timers; that's gone too.
- Fix session rows whose recorded cwd was moved by resolving the new folder from transcript file-path evidence.
- After viewing a group chat and clicking another conversation, the standard "Send to terminal" input box was missing. The reader had been replacing the entire conv-pane's `innerHTML`, which created new DOM nodes with the same IDs but orphaned the boot-time element references that other handlers were bound to. The reader now renders into `#conversationsView` only and toggles the surrounding input bar's visibility, so the input/send wiring stays live across reader open/close cycles. Also covers chat-message author hash IDs (e.g. `— 25ea49ae`) being expanded into display names in the reader, with the short hash shown alongside each name in the indented participants list.
- The watcher's nudge loop was pinging the most recent author on every tick, creating exactly the response loop the exclude logic was meant to prevent. The regex captured the full tail of the chat-header line (`b1216dcf: CHUCK 💬`) and looked it up in `name_map` by display_name (`CHUCK`) — every match missed, `exclude_sid` stayed None, last writer got nudged again, wrote a reply, watcher fired again, repeat. Match against the 8-char hash prefix instead and look it up against `session_ids` directly — works for both the new `<hash>: <name> <emoji>` format and the legacy bare-`<hash> <emoji>` one.
- Stop the watcher from firing nudges on chats that have gone quiet — the recent fix to ping only the addressed agent had a hole when the trailing chat window contained nothing but system `pinged` lines (no real author posts in the last 3K bytes). With no author detected, exclude/only logic stayed null, the nudge fell through to ping-everyone, wrote another `pinged` line, the next watcher tick saw that as a change and re-fired — self-perpetuating loop with no actual activity behind it. Two changes: (1) expanded the tail window from 3K to 12K bytes so the regex can see participant posts even after dozens of system entries pile up; (2) if the window still has no authors, the nudge skips with `{"ok": true, "skipped": "no recent author"}` — no inject, no log line, no follow-up tick.
- Make `~/...` paths in conversation messages clickable hyperlinks alongside the existing `/Users/...` paths, opening in the default editor via `/api/open`.
- Stop the watcher from continuously re-pinging participants in 60-second loops with same-second duplicate log lines. Two changes inside `_coordination_watcher`: (1) hold `_coord_lock` across the read-of-last_nudge AND the write that claims it, so concurrent ticks can't both pass the debounce check and both fire — eliminates the same-second `pinged …` dups; (2) belt-and-suspenders post-nudge baseline bump — after the nudge writes its log line, re-stat the file and overwrite `entry["mtime"]` so the next tick sees the post-log mtime as already-baselined and skips. The earlier in-line bump inside `_group_chat_log_system` should have covered this, but the loop kept happening; the explicit re-stat is defensive against any path that misses the bump.

## [3.0.0] - 2026-05-05

### Added
- New "All repos" toggle in the sidebar header. Switches the conversation list to a flat, reverse-chronological view of every conversation across every folder you've ever Claude-Code'd in (from `~/.claude/projects/`), each row tagged with its folder. Read-only — clicking does nothing yet, but you can search/filter to find lost conversations across folders without spawning servers for them. Toggle off to return to the active repo's session list.
- Added an alphabetical sort toggle (A↓) in the sidebar header. Click to sort sessions A–Z by title; click again or use the chronological sort button to switch back.
- Archive search input now matches against the session UUID, so you can paste a `session_id` (e.g. `9858e87d-73bd-419f-9e8b-5d89eb9db9a1`) and find the conversation directly. Useful when CCC tooling, logs, or external scripts surface a UUID without a title.
- Clicking a backlog issue or task card in the sidebar now renders an inline detail pane (state chip, labels, title, opened date, issue body as markdown) instead of leaving the conversation pane blank. Previously `/api/conversations/<backlog-id>` 404'd because there's no session JSONL, and the frontend never recovered.
- **Sidebar header reorganized + new ⋯ overflow menu in the conv-pane
toolbar.** The four conversation-list controls (Board / Archive / Sort /
Refresh) move from under the search box up into the sidebar's
"Claude Command Center" header row, packed into a `.sidebar-header-actions`
group with new `.sh-btn` styling. The empty space to the right of the
title was wasted before; this puts the always-needed controls a level
higher so the search-box row is just the search box. Adds a `⋯` overflow
button at the right edge of the conv-pane toolbar that opens a per-session
actions menu — currently surfaces "Move to repo…" (re-buckets the session
JSONL into a different repo's `~/.claude/projects/<slug>/` dir via a new
`POST /api/sessions/<sid>/move` endpoint, allow-listed against
`load_known_repos()`), and is designed to grow other per-session actions
later. The move endpoint uses `_encode_project_slug` so target dirs
match what current Claude Code writes (handles `+`, `.`, `_`, spaces —
the same regression `8216fae` fixed).
- **Codex placeholder card now persists and renders the run log.**
Codex `exec` is one-shot and writes no Claude-JSONL, so before this
the optimistic kanban placeholder vanished after 30s with no real
card to take its place — a codex spawn looked like it had failed
even though the run had completed. The placeholder is now permanent
for codex (no auto-cleanup; the user archives it manually), and
clicking it loads the spawn log into the right pane: parsed
`item.completed` agent messages, a token-usage footer, and a
collapsible stderr section. The pane polls `/api/sessions/spawned/
<pid>/log` every 1.5s while the codex process is alive and locks
to the final transcript on exit. New endpoint:
`GET /api/sessions/spawned/<pid>/log` returns
`{ok, pid, engine, log_path, text, running, exit_code}` looked up
from the in-memory spawn registry. State is client-side only — a
page reload still drops the card; full codex JSONL ingestion remains
the proper follow-up.
- **OpenAI Codex as a spawn engine.** The kanban toolbar now has an
**Engine** dropdown (`claude` | `codex`) where the old `pkood spawn`
checkbox used to live, and the new-session modal mirrors it.
Selecting `codex` routes the next spawn through `codex exec --json
--dangerously-bypass-approvals-and-sandbox` instead of `claude -p`,
runs in the chosen working directory, and tracks the child on the
same kanban with a green `codex` chip.

Codex spawns are fire-and-watch in this iteration — no mid-run
inject (Codex `exec` is one-shot), no `claude --resume`-style
jump-in, and Codex JSONL ingestion isn't wired up yet. The
selector greys out automatically when the Codex CLI binary
can't be located (looked up via `$CCC_CODEX_BIN` →
`which codex` → `/Applications/Codex.app/Contents/Resources/codex`).

The `pkood:` prompt-prefix shortcut and `/api/pkood/spawn` endpoint
are unchanged. New endpoints: `POST /api/sessions/spawn-codex`,
`GET /api/sessions/spawn-codex/availability`. New env vars:
`CCC_CODEX_BIN` (binary override), `CCC_CODEX_MODEL` (model name,
default `gpt-5.5` — verified at release time against
codex-cli 0.125.0-alpha.3; note that `gpt-5.5-codex` is rejected
with a ChatGPT account).
- Codex sessions now appear as first-class conversation cards from Codex's durable thread store, with normal transcript viewing, live tailing, terminal launch, and input resume flows.
- **Drag-to-split conversation pane.** Drag a conversation card from the
  sidebar list (or a kanban column) onto the right edge or bottom edge
  of the chat pane to open a second conversation alongside the current
  one — vertical or horizontal split. Each pane has its own composer,
  send button, and SSE stream. Click the `×` in a pane header to close
  it; the survivor expands back to full width. Two-pane max; below
  900px viewport the split collapses to single-pane.
- Added a clear button to the conversation search box so filtered sidebar views can be reset in one click.
- **Cost pill in the conv-pane input strip.** Next to the existing `ctx` pill,
a small `$0.34` chip surfaces the Anthropic API list-price equivalent for
the session's tokens. Hover for a per-category breakdown (input, cache
write, cache read, output) with token counts. Subscription users (Claude
Pro/Max) pay flat, but the figure is the cleanest cross-model "how
expensive was this session" comparison. Server: `extract_session_usage` now
returns `cost_usd`, `cost_breakdown_usd`, and the per-category token totals
on `/api/session/<id>/usage`. Rate table covers Opus 4 / Sonnet 4 / Haiku 4
and falls back to Sonnet rates for unknown models.
- New `GET /api/issues/all` endpoint returns open + recently-closed GitHub issues across every known repo (recent ∪ pinned), in parallel via a thread pool with a 5-minute per-repo cache. Each issue is tagged with `repo_path` + `repo_label` so click-to-spawn knows the cwd. Per-repo failures (no gh auth, missing dir, no remote) land in an `errors` map without breaking the whole call. Foundation for the upcoming cross-repo Issues UI section in archive view.
- Cross-repo GitHub issues now appear in the All-repos view's existing GH Issues section. Each row carries its repo's folder chip; the "Start" button spawns a session in the issue's own repo rather than relying on server-global repo state. Open issues only in v1 — closed ones are filtered out client-side. Folder filter dropdown narrows to a specific repo's issues. Archive button is hidden on cross-repo issue rows since closing a foreign-repo issue requires its own context; switch to that repo to manage its issues. Powered by `/api/issues/all` (5-min per-repo cache).
- Files from this conversation — header pill listing every image, PDF, doc, presentation, video, MD, and HTML mentioned in a session, openable in one click via macOS default app (local) or new browser tab (URLs).
- Add Gemini CLI as a third session engine with discovery, transcript viewing, token usage, spawn/resume, and activity/commit signals.
- Added a GH Issues refresh control so the sidebar issue list can be reloaded without refreshing all conversations.
- Sidebar row list now opens with a collapsible "GH Issues" section at the top — open GitHub issues plus TODO.md / PARKING_LOT cards with no session yet, mirroring the kanban column of the same name. Below it sits a new "In progress" section that wraps the active sessions, then "Archived" at the bottom. Sessions linked to a GH issue stay in "In progress" with a muted `#N` chip on the row, so the count in "GH Issues" reflects only un-started work.
- **Search past conversations from CCC.** A new 🔎 History button in the
top toolbar (shortcut: `/`) opens a right-side drawer that runs BM25
keyword search across every Claude Code session that has been indexed
by the separate `claude-index` tool. The drawer reads
`~/.claude-index/index.db` opened with `mode=ro` so CCC can never
mutate the index that claude-index owns.

The drawer shows BM25-ranked results on the left with `<mark>`
highlighted snippets; clicking a row opens the full message — with
metadata (session, cwd, branch, model, source-file) — in the
click-through pane on the right. Filters: time window
(All / Today / 7d / 30d) and a "this repo only" toggle pre-filled
from the current CCC workspace.

Bare multi-word queries are auto-OR-rewritten so a single missing
word can't zero out the result set; explicit FTS5 operators
(`"quoted"`, `OR`, `NEAR`, `prefix*`) pass through unchanged. When
the index hasn't been built yet, the search returns a friendly
empty state pointing at `claude-index`.

New endpoints: `GET /api/search-history?q=&since=&cwd=&limit=`,
`GET /api/history-message?uuid=`. No new runtime dependencies —
read-only `sqlite3` is stdlib. The Ollama / hybrid-vector search
path is intentionally **not** part of this change; CCC stays a
keyword-only consumer of the index.
- **Conversation history search now augments the sidebar list inline.** Typing in the "Search conversations" input still does the existing instant local filter (display name / first message / branch / source). 180 ms after you stop typing, the local claude-index FTS5 store is queried in the background; sessions that matched there get a small "history" badge next to their title and a snippet line previewing why they matched. Sessions that exist only in the index (other repos, older work not currently loaded) appear as synthetic rows trailing the local matches. Falls back silently when the index is missing or the request fails — zero degradation for users who haven't installed claude-index. Snippet preview strips `[tool_use:NAME]` markers, cat -n line-number prefixes, and markdown-table separator rows that previously dominated FTS5 snippets. Works in both single-repo list view and All-repos archive view.
- Added: server background thread reaps idle `claude` sessions every 30 min — SIGTERMs any process whose JSONL has had no user/assistant/result event in the last 24h. Activity is measured via `last_meaningful_ts` (not file mtime), so administrative writes like `/rename` and a long-running agent that's still emitting messages don't count as idle. Catches the long tail of sessions that were abandoned without archiving and forgotten cron agents that the archive-time kill never sees. Tunable via `_IDLE_REAPER_AGE_HOURS` / `_IDLE_REAPER_INTERVAL_S` constants in `server.py`.
- **In-UI terminal panel.** A new ⌨ Terminal button on the topbar opens a
small one-shot terminal at the bottom of the page — type a command, hit
Enter, output streams back. `cd` is parsed server-side so the prompt's
cwd survives between commands; the path is clamped to the selected repo so
`cd /etc` is rejected. Cancel kills the whole process group, so a
runaway `make -j` or `./deploy.sh` doesn't leave orphans behind.
Up/down arrows recall the last 50 commands. Hotkey: Cmd/Ctrl+`.

Not a real PTY — `vim`, `top`, and any program that prompts for
interactive input will hang. Use `--yes` flags, pipe input on the
command line, or run those from a real terminal.

New endpoints (gated by the existing same-origin check): `GET
/api/term/cwd`, `POST /api/term/run` (SSE), `POST /api/term/cancel`.
This is the most security-sensitive surface in CCC — strictly more
powerful than `/api/inject-input` because there's no Claude permission
prompt in the loop. Do **not** enable network bind (`CCC_BIND_HOST=
0.0.0.0`) without a trusted network. See
the in-UI-terminal design notes.
- Conversation input bar now has an **Esc** button next to the send button. Clicking it sends an interrupt to the selected session via the new `POST /api/inject-esc` endpoint. For live Terminal/iTerm2 sessions it lands a real Esc keystroke (cancels Claude Code's in-flight response, or clears the input buffer if nothing is streaming). For CCC-spawned headless sessions with no TTY it sends `SIGINT` to the spawned `claude -p` subprocess — note this terminates the spawn entirely rather than just cancelling the current message. Hidden for pkood agents and for dormant/new-session/backlog-issue states where there's nothing live to interrupt.
- Render `.claude/pasted-images/paste-*.{png,jpg,…}` paths as inline images in the "Original ask", "Earlier ask", and user-message panels instead of leaving them as bare filesystem paths. Backed by a new `/api/pasted-image` route, sandboxed to `~/**/.claude/pasted-images/`.
- **`./run.sh --install-service` (macOS).** Installs CCC as a launchd
agent under `~/Library/LaunchAgents/com.github.claude-command-center.plist`
so it starts at login and survives reboots. Bakes in whatever `PORT` and
`CCC_*` env vars were set when you ran it. Re-run to update config;
remove with `./run.sh --uninstall-service`. Logs go to
`~/.claude/command-center/logs/service.{out,err}.log`.

Refuses to install if the target port is already bound by something
other than a previous version of the agent — avoids silent crash loops
where launchd's `KeepAlive=true` would mask a port collision and retry
forever. Post-load, polls the port for up to 2.5s to verify the service
actually came up, instead of trusting `launchctl load`'s return code.

The README's Quickstart now documents both commands as the canonical
flow: `./run.sh` to try it, `./run.sh --install-service` to keep it.
- Bottom input bar now appears when viewing a backlog GitHub issue in the right pane. Typing a prompt and submitting spawns a session for that issue — equivalent to clicking "Edit & start" on the kanban card, with your text appended to the standard "Fix issue #N — TITLE / Run `gh issue view N`" preamble.
- **macOS native notifications when Claude needs your attention.** The
`Stop` and `Notification` hooks now fire `osascript display notification`
banners alongside their existing sidecar writes, so you see a system-tray
ping even when CCC isn't focused (or is on another desktop space). Two
events:

- **Claude finished a turn** (Stop hook) → "Ready for your input" banner
  with the session-id prefix as subtitle.
- **Claude needs approval** (Notification hook) → "Claude needs your
  approval" banner with the permission-prompt message as the body.

Opt-out via `CCC_NOTIFY=0` in the shell env. Falls through silently on
non-macOS systems (no `osascript` on PATH). Banners are fire-and-forget
via `subprocess.Popen` — hooks never block on notification delivery.
Browser-side `Notification` API can come later as a follow-up; this
covers the "I'm on my Mac and switched away from CCC" case which is the
most common one.
- Sidebar Merge button now offers auto-rebase recovery when a PR fails to merge with conflicts. The toast becomes a confirm dialog ("PR #N has merge conflicts. Auto-rebase against the PR base and retry? This force-pushes with --force-with-lease."). On confirm the server finds the worktree on the head branch, refuses if it's dirty, fetches the PR's base ref via `gh pr view --json baseRefName`, rebases (aborts cleanly on text conflicts), force-with-lease pushes, retries `gh pr merge --squash`, and auto-archives on success. Only the rebase-without-conflict case auto-completes; semantic-but-clean rebases are still possible — same trade-off as any rebase. Endpoint: `POST /api/conversations/{id}/rebase-merge`.
- Topbar repo picker now shows live CCC servers in a "Running" section (one entry per peer in the registry, with port). Selecting a peer navigates to that server's page. Repos you've used but aren't currently a CCC server appear under "Switch this server to…" — selecting one performs the legacy one-off switch on the active server, no new process spawned. Picker auto-refreshes every 10s so siblings starting later show up without a reload.
- Vertical repo sidebar on the left edge: one circular icon per known repo. Running CCC servers appear first (click to navigate to that server's page); known-not-running repos appear below a divider with a dimmer dashed style (click to switch this server's repo, the legacy one-off flow). Active server is highlighted. Hidden when no repos are visible.
- **PR merge-state badge on kanban rows.** Sessions that ran `gh pr create`
now show a state-aware chip in the row's signal slot:

- `↗ PR #14` (cyan) — open
- `✓ PR #14` (purple) — merged
- `× PR #14` (muted) — closed without merge

State is fetched once per unique PR URL via `gh pr view <url> --json
state,mergedAt`, cached for 60s so the kanban refresh cadence (~10s)
doesn't shell out per row per poll. Cross-repo / fork PRs work because
gh resolves the repo from the URL itself. The chip now renders for *any*
session with a captured PR (previously gated to worktree rows only) —
which matches the actual user question of "did the PR I opened get
merged?".

Cache busts automatically when CCC's own merge button calls `gh pr
merge`, so the badge flips immediately. Web-UI merges still take up to
60s to surface (next cache expiry).

New fields on `/api/conversations` rows: `pr_state` ("OPEN"/"MERGED"/
"CLOSED"/""), `pr_merged` (bool), `pr_merged_at` (ISO 8601 string).
- Sidebar list view has a new "Ready to merge" section between GH Issues and In progress: collapsible, green-tinted count badge, and contains every session whose work has landed in a recorded PR (`tail_pr_number`). Lifts merge-ready sessions out of "In progress" so the highest-leverage clicks aren't buried under live work.
- All-repos view: drag a row onto another repo's group header (or a row in another group) to pin the session there. The pin is visual-only — the JSONL transcript and recorded cwd are untouched — but the row will appear under the pinned repo in both the all-repos archive and the destination repo's single view, and disappear from the original repo's single view. A 📌 indicator on the row clears the pin. Persisted to `~/.claude/command-center/repo-pins.json`. New `POST /api/repo/pin` endpoint, allow-listed against the repo picker.
- GH Issues rows in the sidebar list now have a green **Start** pill (spawns a session for the issue, same as the kanban "Start session" button) and the row's archive button is relabelled **Close** so it matches what actually happens — the GH issue is closed "not planned".
- Sidebar conversation rows now show a small Merge button (🔀) immediately to the left of the archive button, visible only when the row plausibly has an open PR (a recorded PR number from `gh pr create`, or a `pushed` signal on a non-default feature branch). Clicking confirms, then runs `gh pr merge --squash` against the recorded PR number (or branch as fallback) in the session's working directory. Branch cleanup is intentionally left to the worktree-removal flow — `gh`'s `--delete-branch` fails on worktree-checked-out branches and surfaces as a misleading "Merge failed".
- "+ New session" now exposes a folder dropdown above the input box so you pick where the new session will land before submitting. Default = the active folder filter when narrowed to one repo, or the first known repo when the filter is "All"; selection persists in localStorage. Previously `spawnFromInlineInput()` could silently use an implicit server repo regardless of which folder you were viewing.
- **Live block-level streaming** for CCC-spawned headless sessions. The
conv pane now tails the spawn log's stream-json events as they happen
and renders prose blocks + tool calls in a transient "streaming"
bubble at the bottom, instead of waiting for the JSONL transcript's
end-of-turn write. A green pulsing `live` badge next to the Launch
button indicates the spawn-log tail is active. New endpoints:
`GET /api/session/<sid>/spawn-info` (capability check) and
`GET /api/session/<sid>/spawn-stream` (SSE). Externally launched and
pkood sessions are unaffected — they still render from JSONL only.
- Stats overlay: a "Stats" button in the topbar opens an Overview/Models panel summarising every Claude Code transcript on the machine — sessions, messages, total tokens, active days, current/longest streak, peak hour, favorite model, and a 7×24 day-of-week × hour activity heatmap. Range filters (All / 30d / 7d), with per-file aggregates cached by mtime so range switches are instant.
- **Subagent-worktree alert dot** on the topbar Worktrees button. When
superpowers / orchestration skills have spawned locked agent worktrees
the user may have forgotten about, an orange dot appears on the
button. Polls `/api/repo/worktrees` every 60s; the badge tracks
`agent_count > 0` and the button's tooltip surfaces the count.
- Sidebar session rows now show two side-by-side "uncommitted" pills: a solid `tools` pill driven by tool-event tracking (Edit/Write seen, no commit yet) and an outlined `git` pill driven by ground-truth `git status --porcelain`. Both are rendered while the signals are being watched for divergence — a row showing only one of them flags a gap between what the agent thinks it did and what git sees.
- **Worktree-per-spawn checkbox.** A new `🌿 worktree` toggle next to the
existing `pkood spawn` toggle (in both the inline new-session row and the
new-session modal) lets you launch the session in a fresh git worktree on
a `feat/<slug>` branch, isolated from main. When enabled, CCC runs `git
worktree add <repo-parent>/<repo-name>-wt-<slug> -b feat/<slug>` against
the source repo before spawning Claude there — so the agent literally
cannot accidentally commit to main even if it ignores the multi-agent
git-hygiene rules. Path collisions get a numeric suffix (`...-wt-foo-2`),
branch collisions get the same suffix on the branch name. New optional
`worktree: bool` field on `POST /api/sessions/spawn`; response gains
`worktree_path` and `worktree_branch` when applicable. `pkood` spawns
ignore the flag (out of scope).
- **🌿 worktree toggle in list-view new-session bar.** The same `🌿 worktree`
checkbox that already lives in the kanban-toolbar new-session modal now also
appears in the input-context strip when the list-view "+ New session" button
puts the bar into new-session mode. Previously this entry point spawned via
`spawnFromInlineInput` with no `worktree` flag, so list-view users had no way
to launch an isolated `feat/<slug>` worktree without switching to the kanban
view first. When checked, the inline path POSTs `worktree: true` to
`/api/sessions/spawn` exactly like the modal does (codex spawns still ignore
the flag, matching the modal's precedent).
- **Open-PR visibility in the Worktrees modal.** Each worktree row now
shows a `PR #N` badge (linked to GitHub, with `draft` flavour for draft
PRs) when its branch matches an open PR's head ref. A new "Open PRs
without a worktree" section lists open PRs whose branch has no local
worktree, so nothing is hidden. Powered by `gh pr list` cached for 30s
on the server, surfaced via the existing `/api/repo/worktrees`
endpoint (new fields: `open_prs_count`, `orphan_prs`, plus a `pr`
field per worktree entry).

### Changed
- `/api/ask` now uses a live TTY keystroke plus JSONL-tail path for active Claude sessions, avoiding a fresh `claude --resume` subprocess while dormant sessions keep the existing headless resume flow.
- Sidebar: archiving the currently-open session now auto-selects the next active row (or the previous one if it was at the bottom) so you don't land on a blank pane.
- "All repos" is now the default sidebar view; opt-out persists in localStorage so toggling off sticks across reloads.
- Within the "In progress" section, conversations from the last 24 hours are grouped under a small folder chip header (freshest folder first), so you can scan what's hot in each repo without hopping. Cards older than 24 hours fall below a divider and continue as the existing flat chrono list with gap separators. Single-repo mode is unchanged.
- Replaced the All repos toggle with a persistent archive folder filter that narrows the conversation list without switching server repos.
- Archiving a row now SIGTERMs its headless `claude -p` agent. Previously the agent (plus its MCP children) stayed running indefinitely after archive, accumulating across days of use. Resume via Jump (`claude --resume <sessionId>`) is unchanged and still rebuilds full context from the on-disk JSONL — no work is lost.
- Fixed: `_kill_session_by_id` was looking up the wrong field name (`session_id` instead of Claude's `sessionId`), so every call returned "no process found" and killed nothing. Its only existing caller (Morning view's active→dormant drag) has been silently broken since it was written.
- Fixed: `_kill_session_by_id` now signals **all** PIDs registered against a session, not just the first. Jump spawns a new `claude --resume <sid>` process while the original headless agent is still alive, so two PIDs share the sessionId — archive previously left one alive. Each PID is also `ps`-validated to be a `claude` process before being signaled, so recycled PIDs can't take out unrelated processes.
- Aligned archive project group chips with the row time column and retired the alternate Board toggle from the sidebar.
- Show Codex result token counts in conversation turn footers instead of an unknown cost placeholder.
- Replaced the bold Codex row background in the conversation list with a small inline Codex marker on the metadata row.
- Made Codex sessions visually distinct with blue-tinted sidebar rows and a blue conversation-pane accent.
- Sidebar resizer now allows the conversation pane to shrink to ~200px (was capped at 40vw). Toolbar buttons wrap onto multiple rows as the pane narrows. The kanban-split conversation panel can also be dragged narrower (floor 40px), with the session UUID, font-size buttons, and live/desktop controls hiding via container queries as space tightens.
- Cut /api/conversations cold-scan from ~135 s to ~6.6 s on large repos by hoisting the per-row `git rev-parse` cache out of the loop, persisting `_conv_meta_cache` to `~/.claude/command-center/conv_meta_cache.json` across server restarts (mtime-keyed, atomic writes), and adding a 30-day activity filter on `last_meaningful_ts` (`?include_old=1` bypasses; `CCC_MAX_CONV_AGE_DAYS` overrides).
- Pinned the title-summarizer and morning-braindump `claude -p` callers to a stable `~/.claude/command-center/scratch/` cwd so their throwaway session JSONLs no longer pollute the user's project conversation store. Old throwaways in the scratch slug are auto-deleted at server startup after 7 days (`CCC_SCRATCH_GC_DAYS` overrides).
- Added a concurrency guard on `find_conversations()` so the browser's 10-second `/api/conversations` poll doesn't pile up duplicate cold scans during a slow first request.
- **Conv-pane sticky header now tracks the most recent user message you've
scrolled past, and auto-sizes to fit that message.** Previously the sticky
pinned the *first* user message ("Original ask") at a manually-resizable
fixed height. Now, as you scroll down past later user messages, the sticky
body swaps to whichever user message has just fully cleared the sticky's
bottom edge, and the label flips from "Original ask" to "Earlier ask". The
"Original ask" rendering keeps its first-sentence/grey-rest split; "Earlier
ask" shows the full message in regular weight (no headline split for ad-hoc
later turns). The drag-to-resize handle at the bottom of the sticky is gone
— the box auto-sizes to whichever message it's currently showing, since
the swapping content makes a hand-tuned fixed height meaningless. Implemented
via a `requestAnimationFrame`-throttled scroll listener on
`.conversations-view`; only top-level user_text rows are tracked (messages
nested inside collapsed tool-call groups are ignored). Side effect: the
first user message's in-conversation chat bubble is hidden via a
`.is-pinned-in-sticky` class — it's already permanently rendered in the
sticky as "Original ask", so showing both was redundant.
- Engine picker (claude vs codex) now sits inline next to the new-session prompt — in the sidebar's bottom input bar (occupies the Esc slot in `__new__` mode) and the Kanban toolbar — instead of being buried in the View ▾ menu. All selectors stay in sync via `localStorage.ccc.spawnEngine`.
- GH Issues now shows five issues per project by default with a Show more control for longer project lists.
- Load recent and live session cards first so large transcript histories no longer block the initial board render.
- The sidebar **+ New session** button now opens an empty conversation pane on the right (with the input bar focused) instead of a full-screen modal. Type a prompt, press Enter, and the new session is spawned. The previous modal flow remains available from other entry points.
- Combined terminal and app resume controls into one Launch split button with Terminal, Claude Desktop, and Codex destinations.
- Sidebar Merge button shows a friendlier toast when `gh pr merge` fails on a conflicted PR. Was: `Merge failed: GraphQL: Pull Request has merge conflicts (mergePullRequest)`. Now: `Merge failed: PR has merge conflicts — resolve locally (rebase/merge main, push), then retry`. Raw `gh` stderr is still returned in the response (`data.stderr`) for debugging.
- Sidebar Merge button now asks the row's session to do the merge when it's still alive, instead of running `gh pr merge` directly. The session carries the original spawn instructions (e.g. "do not merge until LCP confirmed"), the test-plan invariants, and the worktree context, so it can refuse, suggest verification, or merge-and-clean-up using its own judgment — exactly what happens when you ask manually. Closed/dormant sessions still go through the direct `gh pr merge <url>` path.
- The sidebar **+ New session** action is now a small button next to the "Claude Command Center" title (matching the rest of the header action cluster) instead of a full-width box above the deploy panel. Behaviour is unchanged — it still opens the inline new-session pane on the right.
- **Dropped the `Inactive` column; replaced with a small "no edits" chip.**
  Sessions that used to land in `Inactive` (dead, no commits, no edits) now
  sit inside `Working`. A small lowercase blue **"no edits"** chip — sitting
  alongside `pushed` / `committed` in the list view, and next to the stage
  chip in the kanban — flags any session whose Claude has never touched a
  file. Liveness deliberately doesn't matter: a freshly-spawned session with
  no tool calls yet shows the chip just like a dormant shell does. Driven by
  a small `hasNoEdits(c)` helper: `!c.has_edit && !c.verified && !c.archived`
  (no labels, no stage, no liveness checks — the chip describes one thing).
  Stale `inactive` localStorage overrides drop on first render.
- "Original ask" sticky header is now capped at 25 % of the viewport with internal vertical scroll. Sibling-spawn prompts can run 50+ lines and were pushing the actual conversation events off-screen; the box now scrolls inside itself, and a manual drag of the resize handle still wins.
- "Original ask" sticky-header text now skips the sibling-spawn preamble ("You are a sibling Claude Code session…", sandbox rules, footguns) and starts from the embedded `## Feature:` / `## Task:` / `## Goal:` heading. The boilerplate is identical across every spawn — burying it makes the actual task scannable.
- Show completed read-only agent sessions as read-only instead of no edits so helper/subagent work does not look idle.
- Renamed the kanban "Backlog" category to "GH Issues" to make its source clearer. The internal column key (`backlog`) and saved column order are unchanged.
- Rename-saved toast now anchors to the bottom-left of the viewport instead of the bottom-center, so it no longer overlaps the conversation pane's input box.
- Breaking: Repo-scoped API calls now require an explicit repo path, session-derived context, or an all-repos aggregate endpoint; the old server repo-switch flow now returns a deprecation error instead of mutating process state, and `CCC_WATCH_REPO` is no longer used. **Migration:** scripts that used `POST /api/repo/switch` should pass `repo_path` (or `cwd`, or `session_id`) directly on the repo-scoped endpoint they were targeting next; missing repo context now returns `400 repo_required`. Aggregate endpoints (`/api/conversations/all`, `/api/issues/all`, `/api/repo/list`) take no repo argument and continue to work as before.
- Simplified Settings to appearance, network access, and help, and moved recent In Progress filtering into a 1d/7d sidebar toggle.
- Sessions spawned by the sibling-orchestrator skill ("You are a sibling Claude Code session…") now auto-title from the embedded `## Feature:` / `## Task:` / `## Goal:` heading instead of the boilerplate preamble. Sidebar rows, sticky header, and kanban cards all show e.g. "Feature: in-app bug reporting" instead of "you-are-a-sibling-claude-code-session-…".
- Sidebar conversation rows now keep the branch chip (`main` or 🌿 worktree) flush right next to the archive button, so the branch is always the last thing on the line. Lifecycle chips (`committed` / `pushed`) move to the left of it instead of after it.
- Tightened sidebar row chip clusters so status, PR, branch, and engine chips sit flush together without inter-chip gaps.
- Sidebar header now shows a compact Vercel deploy pill (status detail moved to its hover tooltip), and the "+ New session" button takes the prominent slot below the header where the Vercel panel used to live.
- **Sidebar row cleanup** — chips, branch pill, and archive grouping.

Chips: dropped `working` / `idle` / `waiting for input` / `planning` /
`coding` and the non-pkood `blocked`. The yellow live-tool pill already
shows what a session is doing right now, so the activity chips were
redundant; `planning` and `coding` were defaults dressed as signals.
Non-pkood rows now show 0 chips by default and just `committed` /
`pushed` when those carry meaning. Pkood rows keep their full state
machine (`running` / `idle` / `blocked` / `stuck`) since pkood owns
that truth.

Branch pill: worktree-aware. When tool-call inference detects that a
session is editing in a different worktree than its launch cwd
(launched in shared clone, but `Edit` paths land in `feat/x`), the row
shows the inferred branch in orange with a 🌿 leaf instead of the
launch branch in purple. Sessions launched directly inside a worktree
get the same treatment via a cheap `.git`-is-file check. The inference
is cached by `(session_id, jsonl_mtime)` so idle sessions don't repay
the JSONL walk on every refresh.

Archive section: archived rows now sit in a collapsible `Archived (N)`
section at the bottom of the list (default collapsed, state in
`localStorage`), instead of being filtered out by a top-bar toggle.
Same source of truth as the kanban Archived column, so tapping the
per-row archive button drops the card to that section visibly.
- Declutter the session sidebar by hiding legacy view/sort controls, moving repo switching beside All repos, and folding appearance/view options into Settings.
- Single-session project groups now render as inline rows with the repo chip before the session title.
- **Headless spawns survive CCC restart.** Replaced `subprocess.PIPE`
for `claude -p` stdin with a FIFO opened RDWR (`<log>.stdin`). Because
the child inherits the RDWR fd as fd 0, the kernel's writer count
stays ≥ 1 for the FIFO's lifetime, so a CCC restart no longer EOFs
the subprocess. The reattach sweep reopens a fresh writer end from
`entry["fifo"]`, restoring the inject channel to long-running agents.
The on-disk spawn registry now persists the FIFO path; FIFOs are
unlinked when their subprocess exits. Pre-FIFO entries reattach
without an inject channel — same behavior as before.
- Sticky header slots are now adaptive instead of always splitting 50/50. The "Earlier ask" sub-block collapses to zero height until you've scrolled past a later user message, so the "Original ask" body uses the full left-column height when there's nothing else to show. When an "Earlier ask" exists *and* the right-hand "Session activity" column is empty (no commits, pushes, or PRs in this session yet), the Earlier ask is promoted into that empty right column — Original ask on the left, Earlier ask on the right, top-aligned and using the full column height instead of stacking under the original.
- Sticky header: merged "Original ask" and "Session activity" into a single fixed-height panel with a vertical divider; each column scrolls independently if its content overflows.
- Auto-generated session titles now skip a leading file path or URL when the prompt begins with one, so a pasted screenshot path no longer dominates the card title.
- Changed conversation title clicks so inactive titles select the conversation first and only a second click starts rename.
- Renamed the kanban "Working" column to "In progress" so it matches the new sidebar section header. Internal column key (`working`) and saved column order are unchanged.
- **Workspace strip shows a single pill** instead of "launch cwd · via
tool calls · effective cwd". The strip's job is to answer "where does
this session's `Edit` actually go?" — now it does that with one pill,
preferring the tool-call-inferred effective cwd when it differs from
the launch cwd, falling back to the launch cwd otherwise. A small
"inferred from N/M tool-call paths" tooltip on the kind label keeps
the disclosure without spending real estate on a second pill. Removed
the `+N worktrees (X subagent · Y manual)` button from the per-session
strip — the topbar Worktrees button is the single entry point.
- Worktree sidebar rows now show a `PR #N` chip (linked to the PR Claude opened with `gh pr create`) instead of the generic `committed`/`pushed` chip when the PR number is detectable.
- **Worktrees pill** in the input-context strip is now a clickable button
that opens a real modal listing each sibling worktree (path · branch ·
agent/locked/detached tags · lock reason) instead of relying on a
native browser tooltip. The modal is keyboard-dismissable (Esc) and
backdrop-clickable.

### Fixed
- Drag-to-open another conv pane now actually fires. The drop overlay's `dataTransfer.dropEffect = 'copy'` did not match the drag source's `effectAllowed = 'move'`, so per HTML5 DnD spec the browser silently cancelled every drop — `drop` never fired. Aligned the overlay to `'move'`. Bug had been present since the original drop-overlay commit (`bb4f8f5`).
- Closing a split conv pane no longer leaves the survivor at half height. `renderSplitLayout()` was clearing the divider and extra panes when collapsing back to single-pane, but the inline `style.flex = '<ratio> 1 0'` set by the divider drag stayed on the survivor. With `sum(flex-grow) < 1`, the spec only distributes that fraction of free space, so the pane rendered at the dragged ratio with empty space below. Now clears the inline flex on collapse.
- Spawning a Codex or Gemini session from the list-view inline input now auto-jumps the right pane to the new placeholder card so the spawn-log stream renders. Mirrors the kanban-toolbar dispatch — without it the pane stayed on the "Spawning new session…" empty state and made the spawn look broken even though the agent was running.
- "All repos" now keeps its loading state during the first cold archive scan instead of briefly showing "No conversations on disk."
- All Repos rows now preserve resolved PR state before reusing the sidebar renderer, so merged or closed PR sessions no longer linger in Ready to merge just because they once recorded a `PR #N` chip.
- Rows with a recorded PR now show `PR #N` even outside worktree rows, so the remaining Ready to merge entries explain why they are actionable.
- The All Repos scanner now defines its recent-session probe window at module load, avoiding a fresh-process `NameError` while building archive metadata.
- "All repos" archive cold scan went from ~20–29s to ~12s on a ~940-session library by skipping the per-session git inference (`_infer_effective_repo`) for sessions older than the 3-day pills window. Old sessions can't have `cd`'d into a different worktree since "now," so their JSONL-header `cwd`/`gitBranch` are still accurate; only recent sessions need the inference walk. Warm cache hits remain ~0.1s.
- Boot kick for the cross-folder archive now waits for the active repo's `/api/sessions` to return before firing `/api/conversations/all`, instead of racing it. The two were sharing CPU/subprocess slots in the same Python process and dragging each other out — `/api/sessions` from <1s up to ~3s during the contention. The active repo is now interactive immediately on boot, then the archive populates the sidebar.
- Loading overlay copy now matches what the boot is actually waiting on. With archive mode as the default, the cold scan is the cross-folder JSONL walk, not `/api/sessions` — the overlay says "Loading conversations… Scanning Claude Code transcripts across every folder. Faster on subsequent loads." instead of the misleading "Loading sessions…".
- Fixed grouped archive rows so size, status, and branch chips stay aligned in stable right-side columns.
- Conversation archive filtering now keeps the `GH Issues` and `Ready to merge` sections visible in All view and when narrowed to a project, using the same client-side folder filter as the rest of the sidebar.
- Archive rows now use the last real transcript activity instead of metadata-only file rewrites, so old renamed sessions no longer appear freshly active.
- Archiving a row from the sidebar list now actually moves it to the Archived section even when the session has a pending Notification-hook approval marker. Previously the `needs_approval` flag pinned the row to "In progress" (via the Waiting kanban column) and only the archive icon flipped to ↩, making it look like archive had been undone.
- Fixed Board button text overlapping the archive button in the sidebar header — stale 28px width from the icon-only era was clamping the button width.
- Server no longer dumps `BrokenPipeError` / `ConnectionResetError` tracebacks when the browser disconnects mid-response (typical for hard reloads or tab closes during an in-flight `/api/sessions`). Swallowed at the request-handler level — the underlying disconnect was always benign; only the noise was a problem.
- Show the real failure reason when Close & announce cannot inject its command into a session.
- Show Codex thinking, active-tool activity, and pending spawns in conversation list rows, preferring the exact running tool name and falling back to the yellow WIP signal when no tool is known.
- Hide stale Codex pending-tool activity chips once the Codex session is no longer live.
- Codex session summaries that report an opened PR, branch, and worktree now populate the same sidebar metadata as Claude sessions, so they show `PR #N`, render worktree branch indicators, and land in Ready to merge.
- Codex spawns now run `codex exec --ephemeral` so CCC's fire-and-watch
  path does not trigger Codex CLI's post-run "thread not found" rollout
  persistence warning. The Codex log viewer also suppresses that benign
  warning, stdin notices, and startup plugin-manifest warnings when
  rendering existing spawn logs.
- Prioritized transcript rendering when selecting a conversation so background metadata and archive refreshes no longer keep the pane stuck on Loading.
- Reverted the conversation list's fixed scan columns back to a compact single-row layout while preserving a tiny live-dot gutter, clipping long branch names, keeping repo group chips left-aligned, showing right-aligned icon actions only on hover/selection, hiding noisy backlog sizes, and hiding redundant `[... Problem]` / `[... Feature announcement]` project tags on GitHub issue titles.
- Restore the close/archive action on cross-repo GitHub issue rows by sending each row's concrete repo context.
- Use Claude diagnostic context samples as a fallback for the conversation footer when transcripts omit normal token-usage records.
- Drag-to-open-another-conv-pane now actually opens the pane. The overlay's `dropEffect = 'copy'` did not match the drag source's `effectAllowed = 'move'`, so the browser cancelled every drop silently. Aligned the drop overlay to `'move'`.
- "Earlier ask" body in the sticky header now renders in the user-message accent blue, matching "Original ask" and the in-conversation user bubbles instead of the default sticky-header text color.
- All repos mode now hides CCC-generated helper sessions such as title summarizer prompts and one-off image-read JSON extractors. The active repo list and cross-repo archive now share the same generated-helper filter, so these utility JSONLs no longer appear as normal work rows.
- GH issue titles with quotes now keep their full text when starting a session from the sidebar or board.
- Keep inline session-title edits alive when the conversation list auto-refreshes.
- Add an "All" In Progress window and group every session in the selected window by project when using the by-project view.
- Show the project chip before the session title when In Progress rows are shown by time.
- Fix the conversation footer when a transcript contains CCC's own input-context HTML snippet.
- Sidebar Merge button now auto-archives the row after a successful direct `gh pr merge`. Previously the row stayed in "Ready to merge" with the same `PR #N` chip and merge button, so a confused user could re-click and get a second misleading "Merged" toast (gh is idempotent on already-merged PRs). The row now collapses into the archive section, the merge button disappears, and the toast reads `Merged PR #N → archived`.
- Also auto-archives on the via-session path when the PR is already MERGED on GitHub. Previously, clicking Merge for a session whose PR had already been merged + cleaned up (worktree removed, branch deleted) would inject a useless "please merge this" prompt into the live session — the agent correctly reported "already done" but the conversation never archived, so the row stayed in the sidebar forever. The endpoint now runs `gh pr view --json state` first; if state is MERGED, it archives the conversation and returns `via: "already-merged"` without injecting anything. Idempotent — re-clicking on an already-archived merged session is a no-op.
- Sidebar Merge button no longer fails with `GraphQL: Could not resolve to a PullRequest` when the session opened the PR in a different GitHub repo than the one its working directory now points at. The full PR URL captured from `gh pr create` is now stored alongside the bare number and passed to `gh pr merge`, which lets `gh` resolve the repo from the URL itself instead of guessing from the cwd's git remote.
- Keep the conversation footer's model visible when an older session has no token usage samples, showing context as unavailable instead of hiding the usage area.
- Hid low-priority archive row metadata, starting with file size, when the sidebar is too narrow for readable session titles.
- Fixed: spawning a new session no longer makes its row in the sidebar disappear for ~2 seconds before reappearing, and the right pane now follows the spawn end-to-end — the new card is auto-selected on click and the selection carries through the placeholder→real swap with no "Loading…" flash.
- Fixed the input-context strip (worktree/branch/ctx-token pills) lingering with stale data from the previously selected session when entering "Start a new session" mode.
- Fixed conversation rendering when tool results contain image/block payloads instead of plain text.
- GH issue Start buttons now immediately move the issue into In progress while the session spawn finishes.
- Archive button on pkood agent cards now actually hides the card. The toggle was already persisting the ID to disk, but `find_pkood_agents()` returned `archived: False` regardless, so the card stayed in the active list. Pkood cards now consult the same archived set as claude sessions.
- Sidebar rows now recognize Claude Code `pr-link` transcript events, not just `gh pr create` tool output, so sessions like `afcc907b-3ab5-44ac-9222-b42c1f1fe60e` surface `PR #242` in the row list and Ready to merge section. Bumped the conversation metadata cache schema so already-scanned sessions are re-parsed with the new PR-link extractor.
- Sidebar's "Ready to merge" section now hides sessions whose PR has already been merged or closed. Previously any session that ever ran `gh pr create` stayed in the bucket forever, turning it into a graveyard of completed work. The server resolves PR state via `gh pr view` with a 5-minute in-process cache and a small thread pool so the dashboard's refresh cadence doesn't fan out to gh; failures keep the row visible to be safe.
- Repo chips in the conversation list now align with the timestamp lane instead of the task title.
- Repo-switch POST (`/api/repo/switch`) now aborts after 10 s instead of hanging the loading overlay forever when the server is unresponsive. On timeout you get a toast ("Switch timed out after 10 s — server unresponsive") and the picker reverts.
- Fixed: the optimistic "Sending…" pill now re-anchors to the bottom after the real user message lands, so the order reads "your message → Sending…" instead of the pill floating above what you just sent.
- Session ID chips now copy reliably from both the main conversation header and split conversation toolbar.
- Cleaned up the sidebar issue list: GH issues now group by collapsible project buckets by default, stay one row tall, keep deploy/history controls out of the wrong header row, move terminal-sent sessions up optimistically, surface active Codex turns as WIP in the conversation list, open relative transcript file links from the session cwd, and avoid transcript scroll traps on long code blocks.
- Kept live sidebar status chips visible on narrow conversation lists by hiding lower-priority metadata before WIP/tool/state indicators.
- **Sidebar "+ New session" button now honors the engine dropdown.**
The prominent sidebar CTA was hardcoded to `/api/sessions/spawn`
(Claude) regardless of whether the toolbar **Engine** selector was
set to `codex`, so picking Codex and then clicking + New session
silently produced a Claude run. `spawnFromInlineInput` now reads
`$kptEngineSelect.value` and routes to `/api/sessions/spawn-codex`
when codex is selected, the optimistic placeholder card gets the
right `codex` chip, and the empty-state copy ("…spawn a fresh
Claude agent") swaps to "Codex" or "Claude" based on the current
selection. Toolbar **Run** and the New Session modal already did
this — only the sidebar CTA path was broken.
- Fixed archive sidebar rows so timestamps stay in the left scan column before cross-repo project chips.
- Hide redundant repo chips in conversation lists filtered to one project.
- Fixed a transcript scroll jump when later user messages move into the sticky "Earlier ask" panel.
- Keep the sticky header's Files pill inside the fixed-height panel so it no longer shifts transcript scroll position when it appears.
- Let long sticky Original ask and Earlier ask content scroll inside the fixed ask panel instead of clipping.
- **Streaming bubble now hands off cleanly to the JSONL renderer.** Each assistant message is keyed by `message_id` end-to-end (server payload → bubble `data-msg-id` → JSONL row `data-msg-id`); the moment the JSONL row paints, the matching bubble is removed in place. Eliminates the brief duplicate render and the temporary 3-second linger workaround. The live `(thinking…)` cue is preserved during the streaming phase and becomes the collapsed "Thinking" toggle once the message finalizes. Includes diagnostic `[S HH:MM:SS.mmm]` / `[J HH:MM:SS.mmm]` render-time stamps on streamed blocks and JSONL events, useful for verifying hand-off timing on screen.
- Tail-meta `has_commit` / `has_push` now detect the `git -C <path> commit/push` form (and other flag-prefixed `git` invocations like `git --no-pager commit` or `git -c key=val push`). Multi-worktree sessions no longer render as "uncommitted" after a real commit just because the command used the form CLAUDE.md mandates for shared-clone safety.
- **Terminal panel: input row no longer clipped.** The placeholder text
on the input row was rendering with its top half cut off in some
layouts. Two fixes: (a) the row now has `flex-shrink: 0` and a
`min-height: 32px` so it can't be squished by the flex container; (b)
when the multi-repo left rail is visible, the panel slides right by
48px so the rail's repo dots stay above (and clickable) instead of
being painted over.
- Fixed live terminal sends to avoid macOS System Events keystroke failures and show clearer permission guidance when terminal automation is blocked.
- **Terminal panel: input no longer stuck after one command.** The
`/api/term/run` SSE response was sent with `Connection: keep-alive`
but no Content-Length, so the browser's reader never saw end-of-stream
and the input stayed disabled after the first command finished. Now the
endpoint sends `Connection: close` and the client also breaks the read
loop on the `exit` event, so back-to-back commands work as expected.
- Fixed user-message bubble vanishing when sticky header expanded: the dynamic-ask tracker now measures against the stable original-ask block (not the growing full sticky) and briefly un-pins the active bubble before re-measuring, so a just-scrolled-past question can be un-pinned again on scroll-back.
- Sessions launched in the shared clone but editing a sibling worktree (via `cd ../<repo>-wt-*`) now show the correct dirty/clean state on the sidebar row. The `worktree_dirty` probe now runs `git status --porcelain` against the *effective* worktree (inferred from tool-call paths), not the literal session cwd.
- Detect when a session that launched in the shared clone has `cd`'d into a sibling worktree. The conv pane now surfaces the worktree's branch and ahead/behind counts via a deterministic `git worktree list` match against the session's `cd` / `git -C` targets, instead of being filtered out by the count heuristic.

## [0.1.4] - 2026-04-25

### Fixed
- Sessions spawned in repos whose path contains non-alphanumeric
  characters (most commonly `+`, but also `.`, `_`, spaces) are now
  visible on the kanban. Claude Code 2.x sanitises every non-alnum
  character to `-` when naming its `~/.claude/projects/<slug>/`
  subdir; CCC's encoder previously only replaced `/`, so a repo at
  e.g. `~/Apps/BYM+Finie` had its sessions written under
  `-Users-amirfish-Apps-BYM-Finie` while CCC scanned
  `-Users-amirfish-Apps-BYM+Finie`. Symptom: clicking "Start session"
  on a backlog card briefly showed a placeholder in Working, then
  the placeholder vanished and the backlog card never cleared,
  while the spawned `claude -p` kept running invisibly.

## [0.1.3] - 2026-04-24

### Added
- Claude-Desktop-style UI chrome: prominent "+ New session" button at the
  top of the sidebar, a unified panel-toggle icon (replaces the legacy
  `×` / `◀` glyphs in the conv-panel and kanban-panel toolbars) with a
  `Cmd+\` keyboard shortcut, a `Cmd+K` / `Cmd+P` "Search chats and
  projects" command palette over the existing in-memory session list,
  a sun/moon appearance picker (Theme: Light / Dark / Match system,
  Font: System / Mono — persisted to localStorage), and a sidebar gear
  popover with View on GitHub / Get help / Search sessions entries.
  Light theme is now a first-class option; the existing dark palette is
  unchanged.
- In-app bug reporting — a "Report a bug" link in the topbar opens a modal
  that auto-attaches CCC version, browser user-agent, and the currently
  selected session id, then files a GitHub issue (label `bug`) against
  `amirfish1/claude-command-center` via `gh issue create`. If `gh` is
  missing or fails, the modal renders the issue markdown so the user can
  copy it to the clipboard and file the report manually. New endpoint:
  `POST /api/bug-report`. Pattern adapted from BookYourMat. (#5)

### Fixed
- Spawn experience feels snappy: the kanban toolbar `Run` button now inserts an
  optimistic placeholder immediately (it was previously waiting for the spawn
  POST to return), the placeholder→real-card swap inherits the column via a
  60 s sticky pin so fresh sessions don't bounce Planning↔Working↔Review while
  the server settles on sidecar/live/stage, and cards fade in + animate on
  legitimate column changes instead of snap-jumping. Closes the "card appears
  late, glows, jumps around" gripe.

## [0.1.2] - 2026-04-24

### Added
- In-app update: a subtle 'Update available' pill in the topbar when a newer
  release tag is published on GitHub. Clicking opens a modal with the
  changelog link and an 'Update now' button that runs `git fetch + reset
  --hard origin/main` in the install dir (pre-flight checked for local
  modifications and branch=main) and restarts the server in-place via
  `os.execvp`. Browser auto-reconnects when the new process binds the port.
  Closes #3.
- Browser tab favicon — inline SVG data URL showing the ⌘ glyph in Claude
  orange on the app's dark surface. No new file, no server route.
- Orchestration skill `ccc-orchestration` and `POST /api/ask` endpoint —
  any Claude Code session on the machine can now spawn, inject into, and
  synchronously ask sibling sessions through CCC over plain HTTP. The
  skill is auto-installed to `~/.claude/skills/ccc-orchestration/SKILL.md`
  on server startup (skip with `CCC_SKIP_SKILL_INSTALL=1`). CCC also
  writes its base URL to `~/.claude/command-center/port.txt` on startup
  so the skill (and any other scripted caller) can discover the running
  instance without hardcoding the port. `/api/ask` reuses the existing
  `resume_session_headless` infrastructure: it tails the spawned
  subprocess's stream-json log, resolves on the next `result` event, and
  returns `{ok, text, cost_usd, duration_ms, num_turns}`. Timeouts return
  any partial assistant text seen so far and leave the underlying session
  running.
- Fenced code blocks in assistant messages now render as proper syntax-
  highlighted blocks instead of plain text with literal backticks. Supported
  langs: ts/tsx/js/jsx, py, bash/sh/zsh, json. Includes language label, a
  copy-to-clipboard button (hover state for `Copied` feedback), horizontal
  scroll for long lines, and token colors adapted from the GitHub dark
  palette. Hand-rolled regex tokenizer — no library dependency.
- Newly-appeared session cards get a transient shimmer glow on the kanban
  for ~30 seconds after first detection. Signals "this card is still
  settling — it may jump to a different column shortly." Only triggered
  for sessions that show up during a live poll; initial page load doesn't
  glow everything. CSS-only (bounded iteration count) + one scheduled
  re-render to clean up the class so the gradient doesn't linger static.
- Conversation-pane input redesigned Claude-Desktop-style: pill-framed
  container with focus ring, multi-line auto-resizing textarea (caps at
  ~160px then scrolls), inline arrow send button, and a keyboard-hint
  footer showing `⏎ send · ⇧⏎ newline`. Enter submits (Shift+Enter adds
  a newline). Send button disables when the input is empty or no session
  is open. IME composition guarded so Chinese/Japanese candidate commits
  don't accidentally fire a send.
- Each message card in the conversation view now shows a relative timestamp
  next to its line number. Tiers: `just now` (<1 min) → `N minutes ago` (<1 h)
  → `N hours ago` (<5 h) → `HH:MM` (same day, older) → `Yesterday · HH:MM`
  → `MMM D · HH:MM`. Hover reveals the full localized date-time.

### Fixed
- Pkood-spawned agents no longer produce two kanban cards (a `pkood-*` one
  with working input plus a broken "Send to terminal…" claude-session one
  that can't reach the pty). Each pkood agent is now linked to its
  underlying `~/.claude/projects/*/<uuid>.jsonl` and the duplicate card is
  absorbed into the pkood card. Linking is primarily by the
  `claude.ai/code/session_*` bridge token printed in claude's banner and
  also recorded as a `bridge_status` event in its jsonl — the shared
  token is per-process and uniquely identifies each claude instance. When
  the bridge token isn't available we fall back to a cwd + spawn-time
  window heuristic. Dead pkood agents are left un-merged so their
  underlying jsonl stays resumable via the CLI. The merged card pulls in
  the jsonl's display name and tool-use signals so the user sees one
  richer card per running agent.
- "Launch in terminal" no longer builds a broken `cd` for repos whose name
  contains hyphens. `find_session_cwd` used to fall back to decoding the
  `~/.claude/projects/` directory name by replacing every `-` with `/`,
  which silently turns `claude-command-center` into `claude/command/center`.
  The fallback also triggered for very young sessions whose `.jsonl` hadn't
  logged a `cwd`-bearing event in its first 40 lines, and the wrong path
  was cached in-process for the lifetime of the server. The fallback now
  scans sibling `.jsonl` files in the same project dir (which share a cwd)
  instead of decoding the dir name, and a miss is no longer cached.
- Sending to a Terminal.app / iTerm2 session from the split-panel input no
  longer leaves the terminal stuck on top. The osascript inject now
  captures the previously-frontmost app before activating the terminal
  and restores it after the keystroke lands, so CCC (in the browser)
  regains focus automatically. Still briefly flickers — macOS's keystroke
  API fundamentally requires the target app to be frontmost — but the
  user ends up back where they were.
- Per-card ✨ "regenerate title" button now shows on every session card that
  has a first user message, not only un-summarized ones. Previously, once a
  card was user-renamed (`name_overridden`), the button was hidden and there
  was no in-UI way back to an AI-generated title. On renamed cards the
  button is dimmed and its tooltip flags the destructive intent
  ("Regenerate title — replaces your manual rename").
- Session → GitHub-issue auto-link no longer uses the jsonl tail
  (`tail_issue_number`) as a last-resort signal. The tail scan matches any
  `gh issue …` command, `Closes #N` commit, or `github.com/.../issues/N`
  URL Claude happens to run mid-conversation, which produced false links
  when an assistant turn merely *discussed* an unrelated issue. Auto-link
  now relies solely on spawn-time identity — `display_name`, the first
  user message, and the branch — where genuine "I'm working on #NNN"
  intent lives. Explicit side-car mappings remain authoritative.
- Haiku title-summarizer subsessions no longer leak into the kanban. The
  `/api/sessions` scan now skips conversations whose first user message
  starts with our internal `Produce a concise 4-8 word title…` prompt,
  so clicking the ✨ Titles button on the CCC repo (or any repo watched
  from the CCC working directory) stops filling the board with identical
  throwaway cards.
- Archived/verified cards no longer flash back into their old column
  briefly after the click. Previously the 10s `/api/sessions` poller
  could overwrite the optimistic `c.archived = true` mutation if a
  request was already in flight when the user clicked. A short-lived
  client-side override map (30s TTL, auto-cleared once the server
  agrees) shields the optimistic value across stale poll responses.
  Fixes both the explicit Archive/Verify buttons and the drag-drop paths.
- `run.sh` no longer clobbers the persisted watched repo when launched
  from the CCC source tree. It used to force `CCC_WATCH_REPO=$PWD`
  unconditionally, which overrode `~/.claude/command-center/last-repo.txt`
  whenever the script ran from its own install dir. Now: explicit env
  var still wins, otherwise `$PWD` wins unless `$PWD` is the install
  dir AND a persisted selection exists — in which case we defer to it.

## [0.1.1] - 2026-04-23

### Fixed
- Chat input at the bottom of the conversation pane was clipped by the fixed
  topbar's 33px body padding — only a 1px border-top sliver showed. The split
  kanban view now sizes to `calc(100vh - 33px)` so the input row is visible.

### Added
- Repo picker now has a "…" button for picking folders the `$HOME` scan
  can't reach (paths outside `~/`, or nested below a top-level dir).
  The picked path is persisted to `~/.claude/command-center/custom-repos.txt`
  via a new `POST /api/repo/add` endpoint and auto-switches on success.

## [0.1.0] - 2026-04-22

Initial public release.

### Added
- Kanban board over all live + dormant Claude Code sessions, classified by
  signals (commit / push / sidecar status / GitHub label).
- GitHub issue → session → verify → close pipeline with attention queue.
- Headless `claude -p` spawn with stdin-pipe follow-up, plus resume-on-demand.
- Optional Vercel deploy polling and auto-fix-deploy.
- Optional [`pkood`](https://github.com/anthropics/pkood) integration for
  background agent runners.
- Repo picker — live-switch the watched repo from the toolbar without restarting.
- AI title regeneration via `claude -p --model haiku`.
### Security
- `127.0.0.1` bind by default. `CCC_BIND_HOST=0.0.0.0` requires opt-in and
  prints a startup warning.
- Same-origin POST check (Origin header) on every state-changing request.
- `/api/open` clamped to paths under repo/log roots. Default action
  is `open -R` (Reveal in Finder), not launch.
- `/api/repo/switch` validates targets against the picker allow-list.
- See [`SECURITY.md`](SECURITY.md) for the full threat model.

[Unreleased]: https://github.com/amirfish1/claude-command-center/compare/v7.2.0...HEAD
[7.2.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v7.2.0
[7.1.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v7.1.0
[7.0.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v7.0.0
[5.46.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.46.0
[5.45.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.45.0
[5.44.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.44.0
[5.43.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.43.0
[5.42.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.42.0
[5.41.1]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.41.1
[5.41.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.41.0
[5.40.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.40.0
[5.39.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.39.0
[5.38.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.38.0
[5.37.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.37.0
[5.36.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.36.0
[5.35.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.35.0
[5.34.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.34.0
[5.33.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.33.0
[5.32.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.32.0
[5.31.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.31.0
[5.30.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.30.0
[5.29.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.29.0
[5.28.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.28.0
[5.27.3]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.27.3
[5.27.2]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.27.2
[5.27.1]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.27.1
[5.27.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.27.0
[5.26.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.26.0
[5.25.2]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.25.2
[5.25.1]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.25.1
[5.25.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.25.0
[5.24.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.24.0
[5.23.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.23.0
[5.22.1]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.22.1
[5.22.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.22.0
[5.21.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.21.0
[5.20.2]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.20.2
[5.20.1]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.20.1
[5.20.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.20.0
[5.19.1]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.19.1
[5.19.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.19.0
[5.18.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.18.0
[5.17.1]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.17.1
[5.17.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.17.0
[5.16.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.16.0
[5.15.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.15.0
[5.14.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.14.0
[5.13.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.13.0
[5.12.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.12.0
[5.11.3]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.11.3
[5.11.2]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.11.2
[5.11.1]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.11.1
[5.11.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.11.0
[5.10.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.10.0
[5.9.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.9.0
[5.8.1]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.8.1
[5.8.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.8.0
[5.6.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.6.0
[5.5.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.5.0
[5.4.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.4.0
[5.2.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.2.0
[5.1.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.1.0
[5.0.1]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.0.1
[5.0.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v5.0.0
[4.11.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v4.11.0
[4.10.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v4.10.0
[4.9.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v4.9.0
[4.8.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v4.8.0
[4.7.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v4.7.0
[4.4.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v4.4.0
[0.1.3]: https://github.com/amirfish1/claude-command-center/releases/tag/v0.1.3
[0.1.2]: https://github.com/amirfish1/claude-command-center/releases/tag/v0.1.2
[0.1.1]: https://github.com/amirfish1/claude-command-center/releases/tag/v0.1.1
[0.1.0]: https://github.com/amirfish1/claude-command-center/releases/tag/v0.1.0
