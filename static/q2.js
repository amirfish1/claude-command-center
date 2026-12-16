/* q2 — standalone three-column queue board (queues | tickets | ticket).
 *
 * Take 1 is read-only on purpose: it exists to validate the master/detail
 * layout before any mutating action is wired up. It shares no code with
 * app.js, so nothing here can regress the main dashboard. It only reads
 * three existing endpoints:
 *
 *   GET /api/queue/status        per-queue depth / state / repo
 *   GET /api/queue/list          every ticket, all queues
 *   GET /api/ux-fixes/item?ref=  one ticket, with its timeline
 */
(function () {
  'use strict';

  var POLL_MS = 5000;
  var CLOSED_CAP = 50;
  var NEW_TICKET_GLOW_MS = 4500;
  var filedTickets = {};
  var closeAttempts = new Map();
  var closeResults = new Map();

  // The queue list can still be serving an older snapshot after a write.
  function preferCloseResult(item) {
    var result = item && closeResults.get(item.ref);
    if (!result) return item;
    var itemAt = touchedAt(item);
    var resultAt = touchedAt(result);
    if (itemAt < resultAt || (itemAt === resultAt && item.status !== result.status)) {
      return result;
    }
    return item;
  }
  function rememberFiledTicket(item) {
    if (item && item.ref) filedTickets[item.ref] = {item: item, until: Date.now() + 60000};
  }
  function mergeFiledTickets(items) {
    var merged = items.slice();
    Object.keys(filedTickets).forEach(function (ref) {
      var saved = filedTickets[ref];
      if (saved.until < Date.now() || items.some(function (it) { return it.ref === ref; })) {
        delete filedTickets[ref];
      } else merged.push(saved.item);
    });
    return merged;
  }
  // A poll-driven rebuild lands every 5s regardless of what the user is doing.
  // renderTickets() replaces the row list wholesale (host.innerHTML = html),
  // so a poll landing between touchstart and click destroys the row under the
  // user's finger — the browser has nothing left to deliver the click to, and
  // the tap is silently swallowed. Same bug class fixed for the conv list in
  // static/app.js (isConversationListScrollActive) and for draggable rows
  // (rowDraggableAttr); q2's ticket list had no equivalent guard (CCC-1020).
  // A short quiet window after any touch on the list is enough: real taps
  // resolve in well under it, and the next 5s poll catches up regardless.
  var TICKETS_TOUCH_QUIET_MS = 600;
  var _ticketsTouchQuietUntil = 0;
  function isTicketsListTouchActive() { return Date.now() < _ticketsTouchQuietUntil; }
  function noteTicketsListTouchActivity() { _ticketsTouchQuietUntil = Date.now() + TICKETS_TOUCH_QUIET_MS; }
  // Keep a just-finished ticket in the working list for handoff context, while
  // leaving the all-time closure history behind the explicit control.
  var RECENT_CLOSED_WINDOW_MS = 12 * 60 * 60 * 1000;

  // Reasoning-effort ladders differ per engine: Claude goes up to max, Codex
  // stops at xhigh, Kimi skips rungs entirely. The server publishes the real
  // ladders as efforts_by_engine; this map is only the fallback for a server
  // that predates that field, so an older build still offers a usable list
  // instead of one engine's ladder applied to all of them.
  var EFFORTS_FALLBACK = {
    claude: ['low', 'medium', 'high', 'xhigh', 'max'],
    codex: ['low', 'medium', 'high', 'xhigh'],
    kimi: ['low', 'high', 'max'],
  };
  var EFFORT_LABEL = {
    low: 'Light', medium: 'Medium', high: 'High', xhigh: 'Extra High', max: 'Max',
  };

  var state = {
    loaded: false,      // first successful queue fetch has landed
    queues: [],
    projects: {},       // queue name → per-project health row (why it's stuck)
    workers: [],        // live WatchTower workers — the only proof a claim is real
    pastWorkers: [],    // exited workers (24h log scan) — dead-claim session links
    workerSessionMap: {}, // durable worker_id -> session_id (CCC-1179)
    items: [],
    queue: '',
    viewAll: false,     // global inbox mode; never overloaded onto a queue name
    queueHistory: null, // all-queues open/needs_input/closed series (CCC-903)
    ref: '',
    detail: null,       // full item payload for state.ref
    showClosed: false,
    closedCap: CLOSED_CAP,   // grows via the 'show more' button
    search: '',
    offline: false,
    booted: false,      // guards the one-shot restore of the saved selection
    arm: '',            // which write form is open ('' = none)
    configs: {},        // queue -> wt config (engine/model/effort/workers)
    configDefaults: {}, // wt defaults, merged under each queue's own config
    configsOwn: {},     // queue -> only the fields that queue SET itself
    log: [],            // reconciler activity lines for the selected queue
    logQueue: '',
    logBurstOpen: {},   // expanded reconciler-burst keys in the log bar
    learningsQueue: '',
    learnings: null,    // selected queue's learnings file, loaded on demand
    learningsError: '',
    attendQueue: '',      // which queue state.attend* belongs to
    attendExists: false,  // has this queue ever had an attendant run
    attendPhase: 'idle',  // idle | working | waiting (on the owner) | done | gone
    attendSessionId: '',
    attendSessionRunning: false,  // liveness probe from the last GET -- lets the "waiting" card
                                   // show a dead session instead of looking permanently frozen
    attendStartedAt: '',
    attendLastReport: null,  // {summary, at} | null
    attendQuestion: null,    // {ref, question, options:[str], at} | null -- the ONE escalated decision
    attendError: '',         // inline error for the band (load/tend failures) -- never alert()
    attendStarting: false,   // POST /api/queue/attend in flight
    attendAnswering: false,  // POST /api/queue/attend/answer in flight
    attendRefreshing: false, // manual GET /api/queue/attend in flight (Refresh button)
    attendAnswerError: '',
    attendSkipping: false,   // POST /api/queue/attend/skip in flight
    attendSkipped: [],       // [{ref, question, skipped_at}] deferred questions -- resurface next run
  };
  var newTicketExpires = {};
  // Only one attendant can be polled at a time: the queue on screen. Torn
  // down on every queue change so a stale poll can never leak past the
  // selection that started it.
  var attendPollTimer = null;
  var attendPollQueue = '';
  // Live "Attendant working… 4m 12s" timer: anchored to the server's
  // elapsed seconds, ticked client-side every second so the owner can see
  // it isn't stuck. Same trick the old analyze timer used.
  var attendRunAnchor = 0;
  var attendTickTimer = null;

  function fmtElapsed(ms) {
    var s = Math.max(0, Math.round(ms / 1000));
    return s < 60 ? (s + 's') : (Math.floor(s / 60) + 'm ' + (s % 60) + 's');
  }

  // The ticker writes ONLY the elapsed span's text. It must not go through
  // renderAttend: the band's html string is deliberately kept constant while
  // running so the repaint-skip cache preserves scroll, selection, and any
  // in-progress free-text answer.
  function attendTick() {
    var el = document.querySelector('.q2-brief-elapsed');
    if (el) el.textContent = fmtElapsed(Date.now() - attendRunAnchor);
  }
  function syncAttendTicker() {
    var working = state.attendPhase === 'working';
    if (working && !attendTickTimer) {
      attendTickTimer = window.setInterval(attendTick, 1000);
    } else if (!working && attendTickTimer) {
      window.clearInterval(attendTickTimer);
      attendTickTimer = null;
    }
    if (working) attendTick();
  }

  function markNewTicket(ref) {
    if (!ref) return;
    newTicketExpires[ref] = Date.now() + NEW_TICKET_GLOW_MS;
    window.setTimeout(function () {
      if ((newTicketExpires[ref] || 0) <= Date.now()) {
        delete newTicketExpires[ref];
        renderTickets();
      }
    }, NEW_TICKET_GLOW_MS);
  }

  function isNewTicket(ref) {
    var expires = newTicketExpires[ref] || 0;
    if (expires <= Date.now()) {
      delete newTicketExpires[ref];
      return false;
    }
    return true;
  }

  // ── helpers ──────────────────────────────────────────────────────────────
  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  function $(id) { return document.getElementById(id); }

  // Elapsed seconds → "3h ago". Split out because the queue health rows carry
  // an age in seconds while tickets carry timestamps; both must format alike.
  function agoFromSeconds(s) {
    if (s == null || !isFinite(s)) return '';
    if (s < 0) return 'just now';
    s = Math.floor(s);
    if (s < 60) return s + 's ago';
    var m = Math.floor(s / 60);
    if (m < 60) return m + 'm ago';
    var h = Math.floor(m / 60);
    if (h < 24) return h + 'h ago';
    return Math.floor(h / 24) + 'd ago';
  }

  function relTime(iso) {
    if (!iso) return '';
    var diff = Date.now() - Date.parse(iso);
    if (!isFinite(diff)) return '';
    return agoFromSeconds(diff / 1000);
  }

  function projectKey(v) { return String(v || '').trim().toUpperCase(); }

  // Claim model, matching the main dashboard (static/app.js:35523). A ticket's
  // claim fields are just a record; they outlive the worker that wrote them.
  // The only proof that work is happening is a LIVE WatchTower worker on the
  // same queue whose session or id matches the claim.
  function hasClaimMetadata(it) {
    return !!(it && (it.claimed_by || it.claimed_at || it.claimed_session_id));
  }

  function hasLiveClaim(it) {
    if (!hasClaimMetadata(it)) return false;
    // `wt reopen` intentionally preserves claimed_session_id as a resume
    // handle for `wt discuss`, but clears the actual claim. Do not turn that
    // historical handle back into WIP when its prior worker remains live.
    var hasClaimant = !!(it && (it.claimed_by || it.claimed_at));
    if (!hasClaimant) return false;
    var project = projectKey(it && it.project);
    var claimedSession = String((it && it.claimed_session_id) || '').trim();
    var claimedBy = String((it && it.claimed_by) || '').trim();
    return (state.workers || []).some(function (w) {
      if (project && projectKey(w.queue) !== project) return false;
      var session = String(w.session_id || '').trim();
      var id = String(w.worker_id || '').trim();
      return (claimedSession && claimedSession === session)
        || (claimedBy && (claimedBy === session || claimedBy === id));
    });
  }

  // A claim whose worker is gone. NOT an error: the ticket is simply back to
  // open and the store never cleared the fields. Main CCC demotes it to open
  // rather than flagging it, and so do we.
  function isStaleClaim(it) {
    var raw = String((it && it.status) || 'open');
    if (raw !== 'open' && raw !== 'in_progress') return false;
    // Defer/reopen preserve the session link for history and resumption.
    // That link alone is not a current claim whose worker can go stale.
    return raw === 'in_progress' ? !hasLiveClaim(it)
      : !!(it && (it.claimed_by || it.claimed_at)) && !hasLiveClaim(it);
  }

  // claimed_by with no claimed_session_id: a claim label with no durable id, so
  // liveness can never be proven either way. Worth marking, not worth alarming.
  function isUnverifiedClaim(it) {
    var claimedBy = String((it && it.claimed_by) || '').trim();
    var claimedSession = String((it && it.claimed_session_id) || '').trim();
    return !!claimedBy && !claimedSession && !hasLiveClaim(it);
  }

  // Effective status. Closed wins over everything: needs_input is not cleared
  // on close, so testing it first made every closed-but-once-blocked ticket
  // read as blocked forever.
  function statusOf(it) {
    var raw = String((it && it.status) || 'open');
    if (raw === 'closed') return 'closed';
    if (it && it.needs_input) return 'blocked';
    if (raw === 'in_progress' && isStaleClaim(it)) return 'open';
    if (raw === 'open' && hasLiveClaim(it)) return 'in_progress';
    return raw;
  }

  function isLiveWip(it) { return statusOf(it) === 'in_progress' && hasLiveClaim(it); }

  // Who the ticket is waiting on (CCC-244): owner decision, external actor,
  // dependency, worker or answer delivery. Shared with the main dashboard via
  // static/queue-attention.js, so labels, colours and counts agree.
  // GitHub-backed blocks are answered on GitHub. Only an owner decision asks
  // the owner to answer; any other wait names who must act instead (CCC-244).
  function githubBlockedHint(it) {
    var a = attentionOf(it);
    if (!a || a.owner || a.key === 'gate') {
      return 'This ticket needs input, but is synced from GitHub \u2014 answer it there.';
    }
    var who = a.label.charAt(0).toUpperCase() + a.label.slice(1);
    return who + '; nothing for you to answer. Synced from GitHub \u2014 changes to the wait happen there.';
  }
  function attentionOf(it) {
    var QA = window.QueueAttention;
    if (!QA || !it) return null;
    return QA.project(it, { explain: true, liveClaim: hasLiveClaim(it) && !isStaleClaim(it), queue: (state.queues || []).find(function (q) { return projectKey(q.queue) === projectKey(it.project); }) });
  }
  function isRunQueued(it, attention) {
    if (statusOf(it) !== 'open' || isLiveWip(it) || !it.run_requested) return false;
    var a = attention === undefined ? attentionOf(it) : attention;
    // A saved request does not mean the scheduler can launch it yet.
    return !a || a.key === 'ready';
  }
  // A blocked ticket only counts as "needs input" when the owner must act.
  function blockedOnOwner(it) {
    var a = attentionOf(it);
    return !a || a.owner || a.key === 'gate';
  }

  // The store's status key is `blocked`; the word shown to a person is always
  // "needs input". Keep the key internal (it drives classes and sorting) and
  // translate at every render point, so the raw key can never leak into copy.
  var STATUS_LABEL = {
    blocked: 'needs input',
    in_progress: 'in progress',
    in_review: 'awaits review',
    // A block someone else must clear (CCC-244); the attention chip says who.
    waiting: 'blocked',
    open: 'open',
    closed: 'closed'
  };
  function statusLabel(st) {
    return STATUS_LABEL[st] || String(st || '').replace(/_/g, ' ');
  }

  // WT-5 acceptance gates: a worker's close lands a gated ticket in
  // `in_review` until its pending stage passes. Not closed (dependents still
  // wait), not claimable. Mirrors watchtower.queue.gate_stage_label.
  function reviewer(it) {
    var stage = String((it && it.gate_pending) || 'review');
    if (stage === 'verify') return 'independent verifier';
    return stage.indexOf('review:') === 0 ? (stage.slice(7).trim() || 'submitter') : 'submitter';
  }

  function resolutionAcked(res, field, index) {
    var acks = res && res[field + '_ack'];
    return !!(acks && typeof acks === 'object' && !Array.isArray(acks)
      && Object.prototype.hasOwnProperty.call(acks, String(index)));
  }

  function unresolvedNotes(it) {
    var res = it && it.resolution;
    if (!res || !Array.isArray(res.unresolved)) return [];
    // Filter against the original indexes: blank entries must not shift acks.
    return res.unresolved.filter(function (value, index) {
      return value && !resolutionAcked(res, 'unresolved', index);
    });
  }

  // Closed-list admission for the default "Recent closed" view: rows in the
  // 12h window (or carrying unresolved follow-ups) always show, and each
  // 'Show more' click widens closedCap by CLOSED_CAP to admit that many older
  // rows too (CCC-1167). `closed` arrives touchedAt-sorted newest-first, so
  // the first `budget` non-kept rows are the newest of the remainder.
  function pickShownClosed(closed, alwaysShow, closedCap) {
    var budget = Math.max(0, (closedCap || 0) - CLOSED_CAP);
    return (closed || []).filter(function (it) {
      if (alwaysShow(it)) return true;
      if (budget > 0) { budget--; return true; }
      return false;
    });
  }

  // Operational bucket, the order the main dashboard sorts by
  // (static/app.js:35571): live work, then things needing a human, then
  // follow-ups, then claimable work, then clean closes, then inert rows.
  var PRIO_RANK = { p0: 0, p1: 1, p2: 2, p3: 3 };
  function prioRank(it) {
    if (it && PRIO_RANK[it.priority] != null) return PRIO_RANK[it.priority];
    return (it && it.lane === 'express') ? 0 : 2;
  }
  function unready(it) {
    return (it && (it.readiness === 'needs-shaping' || it.readiness === 'needs-spec' || it.readiness === 'needs-rationale')) ? 1 : 0;
  }
  function isWaitingToDrain(it) {
    if (statusOf(it) !== 'open') return false;
    return !isStaleClaim(it) && it.claimable !== false
      && it.watchtower_runnable !== false && !unready(it);
  }
  function operationalBucket(it) {
    var st = statusOf(it);
    if (isLiveWip(it)) return 0;
    if (st === 'in_review' || (st === 'blocked' && blockedOnOwner(it))) return 1;
    if (st === 'blocked') return 2;
    if (String(it.status) === 'closed' && unresolvedNotes(it).length) return 2;
    if (isWaitingToDrain(it)) return 3;
    if (st === 'closed') return 4;
    return 5;
  }

  // Ticket title: the note/text with the annotation boilerplate stripped, so
  // rows show the human sentence instead of "Fix the following UX issue…".
  function titleOf(item) {
    if (!item) return '';
    // GitHub-synced tickets: the issue title is the human headline; the body
    // head (note) is often machine meta (digest markers, "Studio: …" lines).
    var githubItem = String(item.source || '') === 'github' || !!item.github_repo;
    var candidates = githubItem
      ? [item.title, item.note, item.text]
      : [item.note, item.text, item.title];
    for (var i = 0; i < candidates.length; i++) {
      // Machine markers (<!-- digest-finding-id: … -->) must never become the
      // row/detail title — strip comments before deriving it.
      var lines = String(candidates[i] || '').replace(/<!--[\s\S]*?-->/g, ' ').split(/\r?\n/);
      var kept = [];
      for (var j = 0; j < lines.length; j++) {
        var line = lines[j].trim();
        if (!line) continue;
        if (line === 'Fix the following UX issue based on this annotation:') continue;
        if (line.indexOf('Annotation:') === 0) line = line.slice('Annotation:'.length).trim();
        if (line) kept.push(line);
      }
      if (kept.length) return kept.join('\n');
    }
    return item.ref || '';
  }

  function sessionOf(item) {
    if (!item) return '';
    if (item.claimed_session_id) return String(item.claimed_session_id);
    var tl = Array.isArray(item.timeline) ? item.timeline : [];
    for (var i = tl.length - 1; i >= 0; i--) {
      var by = tl[i] && tl[i].by;
      if (by && typeof by === 'object' && by.session_id) return String(by.session_id);
    }
    // claimed_by is the worker's durable id and survives its exit; resolve it
    // through the live roster, then the 24h past-worker scan, then the
    // server-recorded map (the only source covering engines whose session id
    // never reaches workers.json, e.g. devin -p — CCC-1179).
    var claimedBy = String(item.claimed_by || '').trim();
    if (!claimedBy) return '';
    var pools = [state.workers, state.pastWorkers];
    for (var p = 0; p < pools.length; p++) {
      var hit = (pools[p] || []).filter(function (w) {
        return String((w && w.worker_id) || '') === claimedBy
          && String((w && w.session_id) || '').trim();
      })[0];
      if (hit) {
        var hsid = String(hit.session_id);
        // WT stores a devin worker's session_id as the raw CLI slug; the
        // conversation id is devincli-<slug> (CCC-1176).
        if (String(hit.engine || '').toLowerCase() === 'devin'
            && hsid.indexOf('devin') !== 0) hsid = 'devincli-' + hsid;
        return hsid;
      }
    }
    var mapped = (state.workerSessionMap || {})[claimedBy];
    return mapped ? String(mapped) : '';
  }

  // Per-queue facts derived in ONE pass over the item list. renderQueues runs
  // every poll across every queue, so filtering the full item array per queue
  // would be O(queues x items) on each tick.
  // A queue only drains the ticket types in its claim_types. Everything else
  // is inventory: real, open, and never going to be picked up here. Counting
  // those as "open" made a bugs-only queue with three feature requests look
  // like it had three tickets waiting for a worker that will never take them.
  // Untyped counts as a bug, matching WatchTower's own filter
  // (ccc_server/queue_events.py:358).
  function claimTypesFor(key) {
    var q = (state.queues || []).filter(function (x) { return projectKey(x.queue) === key; })[0];
    var t = q && Array.isArray(q.claim_types) ? q.claim_types : [];
    return t.filter(function (x) { return x === 'bug' || x === 'feature'; });
  }
  function ticketType(it) {
    var ty = String((it && (it.type || it.item_type)) || '').trim().toLowerCase();
    return (ty === 'bug' || ty === 'feature') ? ty : 'bug';
  }
  function isClaimableType(it, types) {
    return !types.length || types.indexOf(ticketType(it)) !== -1;
  }

  function queueFacts() {
    var by = {};
    var typesCache = {};
    function bucket(k) {
      if (!by[k]) by[k] = { github: 0, local: 0, needsInput: 0, review: 0, wip: 0, waiting: 0, parked: 0 };
      return by[k];
    }
    (state.items || []).forEach(function (it) {
      var k = projectKey(it && it.project);
      if (!k || k === '?') return;
      var b = bucket(k);
      if (String(it.source || '') === 'github' || it.github_repo) b.github++; else b.local++;
      var st = statusOf(it);
      if (st === 'closed') return;
      var sp = stagesOf(it);
      if (sp && sp.current && sp.current !== 'closed' && !sp.queued) {
        b.stages = b.stages || {};
        b.stages[sp.current] = (b.stages[sp.current] || 0) + 1;
        if (stageStuck(it, sp)) b.stageStuck = (b.stageStuck || 0) + 1;
      }
      if (it.needs_input) {
        if (it.block_kind === 'rationale') b.gated = (b.gated || 0) + 1;
        if (blockedOnOwner(it)) b.needsInput++;
        else b.waitingOn = (b.waitingOn || 0) + 1;
      }
      else if (st === 'in_review') b.review++;
      else if (st === 'in_progress') b.wip++;
      // Waiting = open, unclaimed, and something a worker is actually allowed
      // to pick up. `claimable === false` marks GitHub issues without the
      // queue's label: real inventory, but nothing will ever claim them.
      else if (st === 'open') {
        if (typesCache[k] === undefined) typesCache[k] = claimTypesFor(k);
        // `claimable === false` is the GitHub-label exclusion; claim_types is
        // the per-queue policy. Either one parks the ticket.
        if (it.claimable === false || !isClaimableType(it, typesCache[k])) b.parked++;
        else b.waiting++;
      }
    });
    return by;
  }

  // One definition per number, shared by the queue rows and the ticket-list
  // header. The header strings them together; the queue row scatters them to
  // its corners. Both draw the same markup, label and colour from here, so the
  // two surfaces cannot disagree about what a queue holds — which is exactly
  // what made the header claim "5 open" for a queue with 4 open and 1 blocked.
  function countParts(f, done, types) {
    f = f || {};
    // "3 open" on a bugs-only queue reads as three things a worker will take.
    // Naming the count after the claimed type makes "0 bugs" say what it means.
    types = types || [];
    // Singular for one, so a row never reads "1 features".
    var openBase = types.length === 1 ? (types[0] === 'bug' ? 'bug' : 'feature') : '';
    var openWord = openBase
      ? openBase + ((f.waiting || 0) === 1 ? '' : 's')
      : 'open';
    var stageN = f.stages || {};
    var openTip = types.length
      ? 'Open and claimable here (this queue drains ' + types.join(' + ') + ')'
      : 'Open and unclaimed';
    return {
      gated: f.gated
        ? '<span class="q2-n is-gated" title="Product-gate pitch awaiting human Ack/Nack">'
          + '<b>' + f.gated + '</b> gated</span>'
        : '',
      needsInput: (f.needsInput
        ? '<span class="q2-n is-blocked" title="Blocked on a decision only you can make">'
          + '<b>' + f.needsInput + '</b> needs input</span>'
        : '')
        + (f.waitingOn
          ? '<span class="q2-n is-waiting-on" title="Blocked on someone else (client, another ticket, a worker), not on you">'
            + '<b>' + f.waitingOn + '</b> waiting</span>'
          : '')
        + (f.review
          ? '<span class="q2-n is-review" title="Closed by a worker, waiting on its review gate (accept / reject)">'
            + '<b>' + f.review + '</b> review</span>'
          : ''),
      // CCC-1236: where gated tickets are, stage by stage, in pipeline order.
      stages: STAGE_ORDER.filter(function (k) { return stageN[k]; }).map(function (k) {
        return '<span class="q2-n is-stage is-stage-' + k + '" title="Tickets in the ' + esc(STAGE_WORD[k]) + ' stage">'
          + '<b>' + stageN[k] + '</b> ' + esc(STAGE_WORD[k]) + '</span>';
      }).join('')
        + (f.stageStuck
          ? '<span class="q2-n is-stage-stuck" title="In one stage longer than the queue\u2019s stuck threshold"><b>'
            + f.stageStuck + '</b> stuck</span>'
          : ''),
      wip: f.wip
        ? '<span class="q2-n is-wip" title="Claimed by a worker and in progress">'
          + '<b>' + f.wip + '</b> wip</span>'
        : '',
      // CCC-811: "0 open" read as "nothing here" when it actually meant
      // "nothing CLAIMABLE" — a queue whose open tickets are all parked
      // (wrong claim type, or a GitHub issue missing the queue's label)
      // still showed a flat 0 with no hint the ticket list wasn't empty.
      // Only surface the parked count as a fallback when it would otherwise
      // be the whole story (waiting === 0); once there's a real open count
      // to show, parked stays folded away as before (a second number next
      // to a nonzero one only competed with it).
      open: (f.waiting || 0)
        ? '<span class="q2-n is-open" title="' + esc(openTip) + '"><b>'
          + f.waiting + '</b> ' + esc(openWord) + '</span>'
        : (f.parked
            ? '<span class="q2-n is-parked" title="Open, but nothing here is claimable right now (wrong ticket type, or a GitHub issue missing this queue&#39;s label)"><b>'
              + f.parked + '</b> parked</span>'
            : '<span class="q2-n is-open is-zero" title="' + esc(openTip) + '"><b>0</b> ' + esc(openWord) + '</span>'),
      parked: '',
      done: '<span class="q2-n is-done' + ((done || 0) ? '' : ' is-zero')
        + '" title="Closed, all time"><b>' + (done || 0) + '</b> closed</span>',
    };
  }

  // ── auto-drain toggle ────────────────────────────────────────────────────
  // /api/queue/status is cached server-side for 15s with stale-while-
  // revalidate, so for up to 15s after a successful write the poll still
  // reports the OLD auto_drain. Rendering that would flip the control back
  // under the user's hand. So a confirmed write is held as an override and
  // only released once the server's own payload agrees with it.
  var drainPending = {};    // queue → true while the POST is in flight
  var drainOverride = {};   // queue → value we wrote and the server has not caught up to
  var typesOverride = {};   // queue → claim_types we wrote, same 15s cache lag

  function effectiveClaimTypes(q) {
    var k = projectKey(q.queue);
    if (typesOverride[k]) return typesOverride[k];
    return Array.isArray(q.claim_types)
      ? q.claim_types.filter(function (t) { return t === 'bug' || t === 'feature'; }) : [];
  }

  function effectiveAutoDrain(q) {
    var k = projectKey(q.queue);
    if (drainOverride[k] != null) return drainOverride[k];
    return !!q.auto_drain;
  }

  // Drop overrides the server has caught up with. Called on every poll, before
  // rendering, so a stale override can never outlive the truth it was masking.
  function reconcileDrainOverrides() {
    (state.queues || []).forEach(function (q) {
      var k = projectKey(q.queue);
      if (drainOverride[k] != null && !!q.auto_drain === drainOverride[k]) {
        delete drainOverride[k];
      }
      if (typesOverride[k]) {
        var live = Array.isArray(q.claim_types)
          ? q.claim_types.filter(function (t) { return t === 'bug' || t === 'feature'; }) : [];
        if (live.slice().sort().join(',') === typesOverride[k].slice().sort().join(',')) {
          delete typesOverride[k];
        }
      }
    });
  }

  // One press can change BOTH settings (e.g. off -> play/bugs on a queue that
  // was claiming everything), so they are written together and the row only
  // settles once both land.
  async function setDrainMode(queue, mode) {
    var k = projectKey(queue);
    if (drainPending[k]) return;
    drainPending[k] = true;
    renderQueues();
    try {
      var wantAuto = mode !== 'off';
      var wantTypes = (mode === 'bug' || mode === 'feature') ? [mode] : [];
      var res = await postJson('/api/queue/drain', { queue: queue, auto_drain: wantAuto });
      drainOverride[k] = !!res.auto_drain;
      // Claim types only matter while running; leave them alone when stopping
      // so the previous selection is still there when it starts again.
      if (wantAuto) {
        await postJson('/api/wt/queue/claim-types', { queue: queue, claim_types: wantTypes });
        typesOverride[k] = wantTypes;
      }
    } catch (e) {
      delete drainOverride[k];
      delete typesOverride[k];
      note('Could not change drain policy for ' + queue + ': ' + e.message);
    } finally {
      delete drainPending[k];
      renderQueues();
    }
  }

  // Drain policy as a single transport control instead of a text chip. The
  // cycle walks the two settings that decide whether anything runs here:
  //   stop  -> play (all types) -> play/bugs -> play/features -> stop
  // Both are real WatchTower settings: auto_drain (/api/queue/drain) and
  // claim_types (/api/wt/queue/claim-types).
  // stop -> bugs -> features -> all -> stop. Bugs first because starting a
  // stopped queue on everything is the broadest possible action; the narrow
  // one should be the cheapest to reach.
  var DRAIN_MODES = ['off', 'bug', 'feature', 'all'];

  // Drawn, not typed. The ▶ / ■ glyphs render at different weights and
  // baselines across fonts and never optically matched each other.
  var ICON_PLAY = '<svg class="q2-transport-icon" viewBox="0 0 16 16" width="13" height="13"'
    + ' aria-hidden="true" focusable="false"><path fill="currentColor"'
    + ' d="M4.8 3.1a.6.6 0 0 1 .92-.51l6.4 4.4a.6.6 0 0 1 0 1.02l-6.4 4.4a.6.6 0 0 1-.92-.51V3.1Z"/></svg>';
  var ICON_GEAR = '<svg viewBox="0 0 16 16" width="13" height="13" aria-hidden="true" focusable="false">'
    + '<path fill="currentColor" d="M8 10.2a2.2 2.2 0 1 1 0-4.4 2.2 2.2 0 0 1 0 4.4Zm5.6-1.4.02-.8-.02-.8 1.26-.97a.4.4 0 0 0 .1-.5l-1.2-2.07a.4.4 0 0 0-.48-.18l-1.48.6a5.7 5.7 0 0 0-1.38-.8L10.2.86a.4.4 0 0 0-.4-.34H7.4a.4.4 0 0 0-.4.34l-.22 1.58c-.5.2-.96.47-1.38.8l-1.48-.6a.4.4 0 0 0-.48.18L2.24 4.9a.4.4 0 0 0 .1.5L3.6 6.4l-.02.8.02.8-1.26.97a.4.4 0 0 0-.1.5l1.2 2.07c.1.17.3.24.48.18l1.48-.6c.42.33.88.6 1.38.8l.22 1.58c.03.2.2.34.4.34h2.4c.2 0 .37-.14.4-.34l.22-1.58c.5-.2.96-.47 1.38-.8l1.48.6c.18.06.38-.01.48-.18l1.2-2.07a.4.4 0 0 0-.1-.5L13.6 8.8Z"/>'
    + '</svg>';
  var ICON_PLUS = '<svg viewBox="0 0 16 16" width="13" height="13" aria-hidden="true" focusable="false">'
    + '<path fill="currentColor" d="M7.25 2.75a.75.75 0 0 1 1.5 0v4.5h4.5a.75.75 0 0 1 0 1.5h-4.5v4.5a.75.75 0 0 1-1.5 0v-4.5h-4.5a.75.75 0 0 1 0-1.5h4.5v-4.5Z"/>'
    + '</svg>';
  var ICON_COPY = '<svg viewBox="0 0 16 16" width="13" height="13" aria-hidden="true" focusable="false">'
    + '<rect x="5.5" y="5.5" width="8" height="8" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.4"/>'
    + '<path d="M10.5 3.5v-.5a1.5 1.5 0 0 0-1.5-1.5H3.5A1.5 1.5 0 0 0 2 3v5.5A1.5 1.5 0 0 0 3.5 10H4" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/></svg>';
  var ICON_TINY_PLAY = '<svg class="q2-tdot-play" viewBox="0 0 16 16" width="11" height="11"'
    + ' aria-hidden="true" focusable="false"><path fill="currentColor"'
    + ' d="M4.8 3.1a.6.6 0 0 1 .92-.51l6.4 4.4a.6.6 0 0 1 0 1.02l-6.4 4.4a.6.6 0 0 1-.92-.51V3.1Z"/></svg>';
  var ICON_TINY_STOP = '<svg class="q2-tdot-play" viewBox="0 0 16 16" width="10" height="10"'
    + ' aria-hidden="true" focusable="false"><rect x="4" y="4" width="8" height="8" rx="1.6"'
    + ' fill="currentColor"/></svg>';

  var ICON_STOP = '<svg class="q2-transport-icon" viewBox="0 0 16 16" width="13" height="13"'
    + ' aria-hidden="true" focusable="false"><rect x="4" y="4" width="8" height="8" rx="1.6"'
    + ' fill="currentColor"/></svg>';

  function drainMode(q) {
    if (!effectiveAutoDrain(q)) return 'off';
    var t = effectiveClaimTypes(q);
    if (t.length === 1) return t[0];
    return 'all';
  }
  function nextDrainMode(mode) {
    var i = DRAIN_MODES.indexOf(mode);
    return DRAIN_MODES[(i + 1) % DRAIN_MODES.length];
  }
  function drainModeLabel(mode) {
    return mode === 'off' ? 'Stopped - nothing runs here'
      : mode === 'all' ? 'Running - claims every type'
      : mode === 'bug' ? 'Running - claims bugs only'
      : 'Running - claims features only';
  }

  function drainControl(q) {
    var key = projectKey(q.queue);
    var busy = !!drainPending[key];
    var mode = drainMode(q);
    var next = nextDrainMode(mode);
    var sub = (mode === 'bug' || mode === 'feature') ? mode + 's' : '';
    return '<button type="button" class="q2-transport is-' + esc(mode) + (busy ? ' is-busy' : '') + '"'
      + ' data-q2-drain="' + esc(q.queue) + '" data-q2-mode="' + esc(next) + '"'
      + (busy ? ' disabled aria-busy="true"' : '')
      + ' aria-label="' + esc(drainModeLabel(mode)) + '"'
      + ' title="' + esc(busy ? 'Saving…' : drainModeLabel(mode) + '. Click for: ' + drainModeLabel(next)) + '">'
      + (busy
          ? '<span class="q2-spin" aria-hidden="true"></span>'
          : (mode === 'off' ? ICON_STOP : ICON_PLAY))
      + (sub ? '<span class="q2-transport-sub">' + esc(sub) + '</span>' : '')
      + '</button>';
  }

  // Row 1 carries only configuration (what this queue IS); the counts line
  // below carries state (what is in it right now).
  // "stuck" on its own tells the user nothing actionable. The server sets it
  // when a queue has claimable work, auto-drain on, and no live worker — but
  // there are two very different causes, and the fix differs per cause.
  // Rendered as visible text on the row, not a tooltip: a cause you have to
  // hover to discover is a cause nobody reads. Kept to one short sentence so
  // it fits the column at its default width.
  function stuckWhy(q) {
    var hr = (state.projects || {})[projectKey(q.queue)] || {};
    var sid = hr.fixer_session_id ? String(hr.fixer_session_id).slice(0, 8) : '';
    if (!hr.fixer_session_id) {
      return 'No worker ever claimed here. Nothing was spawned.';
    }
    if (!hr.fixer_live) {
      return 'Worker ' + sid + ' is gone. It died before draining the queue.';
    }
    return 'Worker ' + sid + ' is alive but has closed nothing in 10+ min. Hung.';
  }

  // GitHub mark, inline so the page keeps its zero-asset contract.
  var GH_MARK = '<svg class="q2-gh" viewBox="0 0 16 16" width="12" height="12" aria-hidden="true" focusable="false">'
    + '<path fill="currentColor" d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38'
    + ' 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53'
    + '.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95'
    + ' 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27'
    + 'c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95'
    + '.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z"/>'
    + '</svg>';

  // Repo path shares the name line now, so it has to be short. Keep the last
  // two segments; the full path stays in the title attribute.
  function shortPath(p) {
    var parts = String(p || '').replace(/\/+$/, '').split('/').filter(Boolean);
    if (parts.length <= 2) return parts.join('/');
    return parts.slice(-2).join('/');
  }

  // Queues backed by the GitHub "TODO" repo (several queues can share it,
  // split by label) are pinned above every other queue, with a divider.
  var TODO_REPO_RE = /(^|\/)todo$/i;
  function isTodoRepoQueue(q) {
    var key = projectKey(q && q.queue);
    var cfg = (state.configs || {})[key] || {};
    return TODO_REPO_RE.test(String(cfg.github_repo || '').trim());
  }

  // Sort order: the TODO-repo group first, then within each group the things
  // the user asked to float up, most-actionable first. `stuck` still outranks
  // everything else in its group — it is the only state that means something
  // is broken rather than merely busy.
  function queueRank(q, f) {
    f = f || {};
    return [
      isTodoRepoQueue(q) ? 0 : 1,
      q.state === 'stuck' ? 0 : 1,
      f.needsInput ? 0 : 1,
      f.wip ? 0 : 1,
      q.auto_drain ? 0 : 1,
      f.github ? 0 : 1,
      // Everything else equal: most recently touched first. A queue with no
      // activity timestamp at all sorts last rather than first.
      q.last_activity_seconds != null ? q.last_activity_seconds : Infinity
    ];
  }

  function itemsForQueue(queue) {
    var key = projectKey(queue);
    if (!key) return [];
    return state.items.filter(function (it) { return projectKey(it && it.project) === key; });
  }

  function queueLearningsPath(queue) {
    return '/api/queue/learnings?queue=' + encodeURIComponent(String(queue || ''));
  }

  // ── fetch ────────────────────────────────────────────────────────────────
  async function getJson(url) {
    var res = await fetch(url, { cache: 'no-store' });
    if (!res.ok) throw new Error('HTTP ' + res.status);
    return res.json();
  }

  // Keep the server's order and rows separate from the local write overlays.
  var queueListSnapshot = null;
  async function readQueueList(prior) {
    var url = '/api/queue/list?slim=1';
    var data = await getJson(prior && prior.version
      ? url + '&since=' + encodeURIComponent(prior.version) : url);
    if (data && data.ok !== false && data.delta && prior && prior.order && data.version) {
      if (data.unchanged) {
        return {items: prior.items, order: prior.order, version: data.version};
      }
      if (Array.isArray(data.order) && data.changed && typeof data.changed === 'object') {
        var previous = new Map(prior.order.map(function (key, i) { return [key, prior.items[i]]; }));
        var items = data.order.map(function (key) {
          return Object.prototype.hasOwnProperty.call(data.changed, key)
            ? data.changed[key] : previous.get(key);
        });
        if (items.every(Boolean)) return {items: items, order: data.order, version: data.version};
      }
    }
    if (data && data.delta) data = await getJson(url);
    if (!data || data.ok === false || !Array.isArray(data.items)) throw new Error('Invalid queue list');
    var order = Array.isArray(data.order) && data.order.length === data.items.length ? data.order : null;
    return {items: data.items, order: order, version: order ? data.version : ''};
  }

  var nextRefresh = 0;
  var appliedRefresh = 0;
  async function refresh() {
    var request = ++nextRefresh;
    try {
      var results = await Promise.all([
        getJson('/api/queue/status'),
        readQueueList(queueListSnapshot),
      ]);
      if (request < appliedRefresh) return;
      appliedRefresh = request;
      queueListSnapshot = results[1];
      state.queues = (results[0] && results[0].queues) || [];
      // Per-project health rows carry WHY a queue is stuck (is there a fixer at
      // all, is it alive, has it closed anything lately). The queue rows only
      // carry the boolean, which is useless to a user staring at a red flag.
      state.projects = {};
      ((results[0] && results[0].projects) || []).forEach(function (r) {
        state.projects[projectKey(r && r.project)] = r;
      });
      state.workers = (((results[0] && results[0].wt_workers) || [])
        .filter(function (w) { return w && w.alive !== false; }));
      state.pastWorkers = (results[0] && results[0].past_workers) || [];
      state.workerSessionMap = (results[0] && results[0].worker_session_map) || {};
      state.items = mergeFiledTickets(queueListSnapshot.items).map(function (item) {
        var current = preferCloseResult(item);
        if (current === item) closeResults.delete(item.ref);
        return current;
      });
      state.offline = false;
      state.loaded = true;
    } catch (e) {
      if (request < appliedRefresh) return;
      // Keep the last good render on screen and flag it, rather than
      // blanking the board every time a poll misses.
      state.offline = true;
      renderChrome();
      if (!state.loaded) renderQueues();
      return;
    }
    reconcileDrainOverrides();
    // Restore the last selection, but only once the queue list has arrived and
    // only if it still exists — a saved pointer to a deleted queue would leave
    // the board on an empty column with no way back.
    if (!state.booted && state.queues.length) {
      state.booted = true;
      var savedQueue = '', savedAll = false;
      try {
        savedQueue = localStorage.getItem(LS_QUEUE) || '';
        savedAll = localStorage.getItem(LS_VIEW_ALL) === '1';
      } catch (_) {}
      var match = state.queues.filter(function (q) {
        return projectKey(q.queue) === projectKey(savedQueue);
      })[0];
      if (savedAll) {
        state.viewAll = true;
        // Ticket ref is intentionally NOT restored (CCC-904): detail is a
        // popup now, and popping one open on page load would be intrusive.
      } else if (match) {
        state.queue = match.queue;
      }
    }
    // Default selection: first queue with open work, else the first queue.
    if (!state.queue && state.queues.length) {
      var withWork = state.queues.filter(function (q) { return q.depth > 0; });
      state.queue = (withWork[0] || state.queues[0]).queue;
    }
    if (!state.viewAll && state.queue && projectKey(state.learningsQueue) !== projectKey(state.queue)) {
      loadQueueLearnings(state.queue);
    }
    if (!state.viewAll && state.queue && projectKey(state.attendQueue) !== projectKey(state.queue)) {
      loadQueueAttend(state.queue);
    }
    // One extra tail per poll, only for the queue on screen.
    if (!state.viewAll && state.queue) await loadLog(state.queue);
    renderAll();
  }

  async function loadDetail(ref) {
    if (!ref) { state.detail = null; renderDetail(); return; }
    var panel = $('q2Detail');
    // Paint the cached list row instantly, then hydrate. The item endpoint
    // shells to `gh issue view` for GitHub-backed queues, which can take
    // 10s+ (or die) during GraphQL quota storms — a ticket the list already
    // holds must never sit behind that wait, and the pane must never stick
    // on "Loading REF…" when the fetch fails outright.
    var cached = (state.items || []).find(function (it) {
      return it && it.ref === ref;
    }) || null;
    state.detail = cached;
    state.detailFailed = false;
    renderDetail();
    // A slim list row (closed ticket, prose trimmed by ?slim=1) gets its full
    // text from the server's list memo first — milliseconds, no `gh` call.
    if (cached && cached._slim) {
      try {
        var full = await getJson('/api/ux-fixes/item?cached=1&ref=' + encodeURIComponent(ref));
        if (state.ref !== ref || $('q2Detail') !== panel || state.detail !== cached) return;
        if (full && full.item) { state.detail = preferCloseResult(full.item); renderDetail(); }
      } catch (_) { /* live hydrate below still runs */ }
    }
    var before = state.detail;
    try {
      var data = await getJson('/api/ux-fixes/item?ref=' + encodeURIComponent(ref));
      if (state.ref !== ref || $('q2Detail') !== panel || state.detail !== before) return;
      if (data && data.item) state.detail = data.stale ? preferCloseResult(data.item) : data.item;
    } catch (e) {
      if (state.ref !== ref || $('q2Detail') !== panel) return;
    }
    state.detailFailed = !state.detail;
    renderDetail();
  }

  async function loadQueueLearnings(queue) {
    state.learningsQueue = queue;
    state.learnings = null;
    state.learningsError = '';
    renderDetail();
    try {
      var data = await getJson(queueLearningsPath(queue));
      if (projectKey(state.queue) !== projectKey(queue)) return;
      state.learnings = data;
    } catch (e) {
      if (projectKey(state.queue) !== projectKey(queue)) return;
      state.learningsError = e.message || 'Could not load queue learnings.';
    }
    renderDetail();
  }

  function attendPath(queue) {
    return '/api/queue/attend?queue=' + encodeURIComponent(String(queue || ''));
  }

  function stopAttendPoll() {
    if (attendPollTimer) { window.clearInterval(attendPollTimer); attendPollTimer = null; }
    attendPollQueue = '';
  }

  // Polls every 3s only while the attendant is `running`, and only for the
  // queue that started it -- a poll for a queue the user has since left
  // would repaint state nobody is looking at, and would leak forever if the
  // user bounces between queues fast enough to never see `running: false`.
  function startAttendPoll(queue) {
    if (attendPollTimer && attendPollQueue === projectKey(queue)) return;  // already polling this one
    stopAttendPoll();
    attendPollQueue = projectKey(queue);
    attendPollTimer = window.setInterval(function () {
      if (state.viewAll || projectKey(state.queue) !== attendPollQueue) { stopAttendPoll(); return; }
      getJson(attendPath(queue)).then(function (data) {
        if (projectKey(state.queue) !== projectKey(queue)) return;
        applyAttendResponse(queue, data);
      }).catch(function () {
        // Swallow poll errors; the next tick will retry rather than
        // surfacing a flicker every 3s.
      });
    }, 3000);
  }

  function applyAttendResponse(queue, data) {
    state.attendExists = !!(data && data.exists);
    state.attendPhase = (data && data.phase) || (data && data.running ? 'working' : 'idle');
    state.attendSessionId = (data && data.session_id) || '';
    state.attendSessionRunning = !!(data && data.session_running);
    state.attendStartedAt = (data && data.started_at) || '';
    state.attendLastReport = (data && data.last_report) || null;
    state.attendQuestion = (data && data.question) || null;
    state.attendSkipped = (data && data.skipped_questions) || [];
    // A fresh GET landed -- any earlier load/tend error is stale now.
    state.attendError = '';
    if (state.attendPhase === 'working' || state.attendPhase === 'waiting') {
      // Anchor the live elapsed timer to the server's clock, so a page
      // opened mid-run still shows the true "working for 4m 12s". Keep
      // polling through `waiting` too: the attendant can give up on an
      // unanswered question and report, and the band must notice.
      attendRunAnchor = Date.now() - ((data && data.running_for_s) || 0) * 1000;
      startAttendPoll(queue);
    } else {
      stopAttendPoll();
    }
    renderAttend();
  }

  async function loadQueueAttend(queue) {
    state.attendQueue = queue;
    state.attendExists = false;
    state.attendPhase = 'idle';
    state.attendSessionId = '';
    state.attendStartedAt = '';
    state.attendLastReport = null;
    state.attendQuestion = null;
    state.attendSkipped = [];
    state.attendError = '';
    renderAttend();
    try {
      var data = await getJson(attendPath(queue));
      if (projectKey(state.queue) !== projectKey(queue)) return;  // user moved on
      applyAttendResponse(queue, data);
    } catch (e) {
      if (projectKey(state.queue) !== projectKey(queue)) return;
      state.attendError = e.message || 'Could not load the queue attendant.';
      renderAttend();
    }
  }

  // The [Refresh] click on a "waiting" question card -- lets the operator
  // check right now (e.g. after answering elsewhere) instead of waiting up
  // to 3s for the next poll tick.
  async function refreshAttend() {
    if (!state.queue || state.viewAll || state.attendRefreshing) return;
    var queue = state.queue;
    state.attendRefreshing = true;
    renderAttend();
    try {
      var data = await getJson(attendPath(queue));
      if (projectKey(state.queue) !== projectKey(queue)) return;
      applyAttendResponse(queue, data);
    } catch (e) {
      if (projectKey(state.queue) !== projectKey(queue)) return;
      state.attendError = e.message || 'Could not load the queue attendant.';
    } finally {
      state.attendRefreshing = false;
      renderAttend();
    }
  }

  // The [Tend queue] click. Optimistically flips to the running head the
  // moment the POST resolves rather than waiting on the next poll tick, so
  // the disabled-while-running button and the pulsing dot land together.
  async function tendQueue() {
    if (!state.queue || state.viewAll || state.attendStarting
        || state.attendPhase === 'working' || state.attendPhase === 'waiting') return;
    var queue = state.queue;
    state.attendStarting = true;
    state.attendError = '';
    renderAttend();
    try {
      var data = await postJson('/api/queue/attend', { queue: queue });
      state.attendStarting = false;
      if (projectKey(state.queue) !== projectKey(queue)) return;  // user moved on
      state.attendExists = true;
      state.attendPhase = 'working';
      state.attendSessionId = (data && data.session_id) || state.attendSessionId;
      state.attendQuestion = null;
      attendRunAnchor = Date.now();
      renderAttend();
      startAttendPoll(queue);
    } catch (e) {
      state.attendStarting = false;
      if (projectKey(state.queue) !== projectKey(queue)) return;
      // Shown inline in the band, not alert() -- a queue with a stale wt
      // config ("configure the queue's repo path first") is common enough
      // that a modal would just be one more click to dismiss.
      state.attendError = e.message || 'Could not start the attendant.';
      renderAttend();
    }
  }

  // Answering the attendant's one pending question: the server clears the
  // question from the state file and resumes the session by injecting the
  // answer as its next message (there is no AskUserQuestion tool in headless
  // sessions -- the question arrived over HTTP and the answer goes back the
  // same way). `text` is either a clicked option's full label or free text.
  async function answerAttendQuestion(text) {
    if (!state.queue || state.attendAnswering || !String(text || '').trim()) return;
    var queue = state.queue;
    state.attendAnswering = true;
    state.attendAnswerError = '';
    renderAttend();
    try {
      await postJson('/api/queue/attend/answer', { queue: queue, text: text });
      state.attendAnswering = false;
      if (projectKey(state.queue) !== projectKey(queue)) return;  // moved on mid-request
      state.attendQuestion = null;
      state.attendPhase = 'working';  // resumed; the poll confirms shortly
      renderAttend();
      startAttendPoll(queue);
    } catch (e) {
      state.attendAnswering = false;
      if (projectKey(state.queue) !== projectKey(queue)) return;
      state.attendAnswerError = e.message || 'Could not send the answer.';
      renderAttend();
    }
  }

  // Skip-for-now on the waiting-phase card: defers the pending question
  // instead of answering it. The server moves it to skipped_questions (the
  // next run's prompt re-escalates it, so it is never lost) and resumes the
  // attendant with a move-on directive -- one hard question must not block
  // every question behind it.
  async function skipAttendQuestion() {
    if (!state.queue || state.viewAll || state.attendSkipping || !state.attendQuestion) return;
    var queue = state.queue;
    state.attendSkipping = true;
    state.attendAnswerError = '';
    renderAttend();
    try {
      await postJson('/api/queue/attend/skip', { queue: queue });
      state.attendSkipping = false;
      if (projectKey(state.queue) !== projectKey(queue)) return;  // moved on mid-request
      state.attendQuestion = null;
      state.attendPhase = 'working';  // resumed; the poll confirms shortly
      renderAttend();
      startAttendPoll(queue);
    } catch (e) {
      state.attendSkipping = false;
      if (projectKey(state.queue) !== projectKey(queue)) return;
      state.attendAnswerError = e.message || 'Could not skip the question.';
      renderAttend();
    }
  }

  // ── render: chrome ───────────────────────────────────────────────────────
  function renderChrome() {
    var stale = $('q2Stale');
    if (stale) stale.hidden = !state.offline;
  }

  // A write that fails silently is worse than one that fails loudly: the user
  // would be left believing a toggle took effect. Surfaced in the topbar.
  var noteTimer = null;
  function note(msg, tone) {
    var el = $('q2Note');
    if (!el) return;
    el.textContent = msg;
    el.dataset.tone = tone || 'error';
    el.hidden = false;
    if (noteTimer) clearTimeout(noteTimer);
    noteTimer = setTimeout(function () { el.hidden = true; }, 6000);
  }

  // ── render: column 1, queues ─────────────────────────────────────────────
  function renderQueues() {
    var host = $('q2Queues');
    if (!host) return;
    $('q2QueueCount').textContent = state.queues.length ? String(state.queues.length) : '';

    if (!state.queues.length && !state.loaded) {
      // Never claim "No queues yet" before the first fetch has succeeded.
      host.innerHTML = '<div class="q2-empty"><div class="q2-empty-title">'
        + (state.offline ? 'Can\'t reach the queue service' : 'Loading queues\u2026')
        + '</div>' + (state.offline ? 'Retrying automatically.' : '') + '</div>';
      return;
    }
    if (!state.queues.length) {
      host.innerHTML = '<div class="q2-empty">'
        + '<div class="q2-empty-title">No queues yet</div>'
        + 'A queue is a named backlog that WatchTower workers drain. Create one from any terminal:'
        + '<br><code class="q2-empty-code">wt config -q MYQUEUE --auto-drain on</code>'
        + '</div>';
      return;
    }

    var selected = projectKey(state.queue);
    var facts = queueFacts();
    var ordered = state.queues.slice().sort(function (a, b) {
      var ra = queueRank(a, facts[projectKey(a.queue)]);
      var rb = queueRank(b, facts[projectKey(b.queue)]);
      for (var i = 0; i < ra.length; i++) {
        if (ra[i] !== rb[i]) return ra[i] - rb[i];
      }
      return String(a.queue).localeCompare(String(b.queue));
    });

    var allItems = (state.items || []).filter(function (it) { return statusOf(it) !== 'closed'; });
    var allFacts = { waiting: 0, wip: 0, needsInput: 0, waitingOn: 0, gated: 0, review: 0 };
    allItems.forEach(function (it) {
      var st = statusOf(it);
      if (st === 'blocked') {
        if (it.block_kind === 'rationale') allFacts.gated++;
        if (blockedOnOwner(it)) allFacts.needsInput++;
        else allFacts.waitingOn++;
      }
      else if (st === 'in_review') allFacts.review++;
      else if (st === 'in_progress') allFacts.wip++;
      else allFacts.waiting++;
    });
    var allCounts = countParts(allFacts, 0, []);
    var allRow = '<div class="q2-qrow q2-all-row' + (state.viewAll ? ' is-selected' : '') + '"'
      + ' role="button" tabindex="0" data-q2-all-queues>'
      + '<span class="q2-qrow-main"><span class="q2-qrow-head">'
      + '<span class="q2-qname">ALL</span><span class="q2-qrepo">Every queue</span>'
      + '<span class="q2-qrow-tr">' + allCounts.wip + allCounts.open + '</span></span>'
      + '<span class="q2-qrow-foot"><span class="q2-qrow-bl">'
      + '<span class="q2-all-workers">' + (state.workers || []).length + ' live worker'
      + ((state.workers || []).length === 1 ? '' : 's') + '</span></span>'
      + '<span class="q2-qrow-br">' + allCounts.gated + allCounts.needsInput + '</span></span></span></div>';

    var todoCount = ordered.filter(isTodoRepoQueue).length;
    host.innerHTML = allRow + ordered.map(function (q, idx) {
      var f = facts[projectKey(q.queue)] || {};
      // One divider, only when both groups exist: after the last TODO-repo row.
      var divider = (todoCount > 0 && idx === todoCount)
        ? '<div class="q2-qdivider" role="separator"><span>Other queues</span></div>' : '';
      var isSel = projectKey(q.queue) === selected;
      var c = countParts(f, q.closed, claimTypesFor(projectKey(q.queue)));
      // CCC-808: total tickets ever, not just currently-open — a queue with
      // 0 open but old closed history still has something to lose, so it
      // gets a confirm too. Only a truly untouched queue (0 and 0) deletes
      // with no prompt.
      var totalTickets = (f.waiting || 0) + (f.wip || 0) + (f.needsInput || 0) + (f.waitingOn || 0) + (q.closed || 0);
      var delTitle = totalTickets > 0
        ? ('Delete queue ' + q.queue + ' (' + totalTickets + ' ticket' + (totalTickets === 1 ? '' : 's') + ' - asks to confirm)')
        : ('Delete queue ' + q.queue + ' (empty - no confirmation needed)');
      var delBtn = '<button type="button" class="q2-qrow-del" data-q2-del-queue="' + esc(q.queue)
        + '" data-q2-del-total="' + totalTickets + '"'
        + ' title="' + esc(delTitle) + '" aria-label="' + esc(delTitle) + '">&times;</button>';
      return divider + '<div class="q2-qrow' + (isSel ? ' is-selected' : '')
        + (q.state === 'stuck' ? ' is-stuck' : '') + '"'
        + ' role="button" tabindex="0"'
        + ' data-q2-queue="' + esc(q.queue) + '">'
        + '<span class="q2-qrow-main">'
        // Row 1 — identity on the left, current work on the right.
        + '<span class="q2-qrow-head">'
        + '<span class="q2-qname">' + esc(q.queue) + '</span>'
        + ((f && f.github) ? '<span class="q2-gh-wrap" title="Backed by GitHub issues'
            + ((f.local) ? ' (plus ' + f.local + ' local ticket' + (f.local === 1 ? '' : 's') + ')' : '')
            + '." aria-label="GitHub-backed queue">' + GH_MARK + '</span>' : '')

        + (q.repo_path ? '<span class="q2-qrepo" title="' + esc(q.repo_path) + '">' + esc(shortPath(q.repo_path)) + '</span>' : '')
        + '<span class="q2-qrow-tr">' + c.wip + c.parked + c.open + '</span>'
        + '</span>'
        // Row 2 — configuration on the left, what needs a human on the right.
        + '<span class="q2-qrow-foot">'
        + '<span class="q2-qrow-bl">' + c.done + '</span>'
        // Age sits LEFT of needs-input so the needs-input count lands directly
        // under the open count, making the right edge one readable column.
        + '<span class="q2-qrow-br">'
        + (q.last_activity_seconds != null
            ? '<span class="q2-qage" title="Most recent ticket activity in this queue">'
              + esc(agoFromSeconds(q.last_activity_seconds)) + '</span>'
            : '')
        + c.gated
        + c.needsInput
        + '</span>'
        + '</span>'
        + (q.state === 'stuck' ? '<span class="q2-qwhy">' + esc(stuckWhy(q)) + '</span>' : '')
        + '</span>'
        // Spans both rows: the policy governs the whole queue, not one line.
        + drainControl(q)
        + delBtn
        + '</div>';
    }).join('');
  }

  // ── flow diagram + reconciler log ────────────────────────────────────────
  // The ticket list cannot say whether anything is actually working a queue: a
  // ticket marked in_progress proves only that something once claimed it. The
  // diagram shows the pipeline itself — backlog, watcher, worker, recently
  // done — so an idle-but-armed queue looks different from a dead one.
  var LS_LOG_OPEN = 'ccc-q2-log-open';
  // "Finished recently" window. The label is derived from it so the two can
  // never disagree about what the Closed column is actually counting.
  var DONE_WINDOW_MS = 60 * 60 * 1000;
  var DONE_WINDOW_LABEL = '1h';
  var STACK_CAP = 14;                    // drawn cards before it becomes "+N"
  // Collapsed by default, and RESET on every ticket change. Persisting "open"
  // meant one expand made every subsequent ticket boot an embedded dashboard
  // on click; the preference is per-ticket, not global.
  var convOpenFor = '';
  function convOpen() { return !!convOpenFor && convOpenFor === state.ref; }
  function setConvOpen(on) { convOpenFor = on ? state.ref : ''; }

  // Closed by default: the log is a drill-in for when something looks wrong,
  // not a permanent fixture taking a quarter of the column.
  function logOpen() {
    try { return localStorage.getItem(LS_LOG_OPEN) === '1'; } catch (_) { return false; }
  }

  // Engine / model / effort live in the queue CONFIG, which /api/queue/status
  // does not carry. Fetched separately and cached: it is small, changes only
  // when someone edits a queue, and the board polls every 5s.
  async function loadConfigs() {
    try {
      var data = await postJson('/api/queue/config-options', {});
      var map = {};
      // config-options returns only the fields a queue has EXPLICITLY set, so
      // a queue on the default engine came back with nothing and read as "not
      // configured". Merge the defaults in, the same way the settings form does.
      var defaults = data.defaults || {};
      var own = {};
      (data.queues || []).forEach(function (q) {
        own[projectKey(q.queue)] = q.config || {};
        map[projectKey(q.queue)] = Object.assign({}, defaults, q.config || {});
      });
      state.configDefaults = defaults;
      state.configsOwn = own;
      state.configs = map;
    } catch (_) { /* the strip just falls back to "not configured" */ }
  }

  async function loadLog(queue) {
    if (!queue) { state.log = []; state.logQueue = ''; return; }
    try {
      var res = await fetch('/api/wt/activity-log?queue=' + encodeURIComponent(queue) + '&lines=200',
                            { cache: 'no-store' });
      var data = await res.json();
      if (projectKey(queue) !== projectKey(state.queue)) return;  // selection moved
      state.log = Array.isArray(data.lines) ? data.lines : [];
      state.logQueue = queue;
    } catch (_) {
      state.log = [];
      state.logQueue = queue;
    }
  }

  // Log lines are parsed/collapsed by static/wt-log-bursts.js (WtLogBursts):
  // each entry is {line,date,time,queue,verb,detail,utcMs}; bursts arrive as
  // {key, members} items (see renderLogBar).
  function q2LogRowHtml(e, clusterStart) {
    if (e.raw !== undefined) return '<div class="q2-log-row"><span class="q2-log-rest">' + esc(e.raw) + '</span></div>';
    var detail = WtLogBursts.eligibilityHtml(e, esc) || esc(e.detail);
    return '<div class="q2-log-row' + (clusterStart ? ' is-cluster-start' : '') + '">'
      + '<span class="q2-log-time" title="' + esc(e.date + ' ' + e.time + ' UTC') + '">' + esc(e.time) + '</span>'
      + '<span class="q2-log-verb is-' + esc(e.verb.toLowerCase()) + '">' + esc(e.verb) + '</span>'
      + '<div class="q2-log-rest">' + detail + '</div>'
      + '</div>';
  }

  // A collapsed reconciler burst is ONE summary row — the digest is the
  // single line of reconciler thinking; the raw member lines sit behind the
  // toggle (open state lives in state.logBurstOpen so poll re-renders keep
  // it).
  function q2LogBurstHtml(key, members) {
    var rep = members[members.length - 1];
    var sum = WtLogBursts.summary(members);
    var open = !!state.logBurstOpen[key];
    var tip = members.map(function (m) { return m.line; }).join('\n');
    var workerBit = sum.worker ? esc(sum.worker) + ' ' : '';
    return '<div class="q2-log-row is-burst">'
      + '<span class="q2-log-time" title="' + esc(rep.date + ' ' + rep.time + ' UTC') + '">' + esc(rep.time) + '</span>'
      + '<span class="q2-log-verb is-' + esc(sum.verb.toLowerCase()) + '">' + esc(sum.verb) + '</span>'
      + '<span class="q2-log-rest">' + workerBit + esc(sum.text) + '</span>'
      + '<button type="button" class="q2-log-burst-toggle" data-q2-log-burst="' + esc(key) + '"'
      + ' title="' + esc(tip) + '">' + (open ? '▾' : '▸') + ' ' + members.length + '</button>'
      + '</div>'
      + (open
        ? '<div class="q2-log-burst-children">'
          + members.map(function (m) { return q2LogRowHtml(m); }).join('')
          + '</div>'
        : '');
  }

  // Everything the diagram draws, gathered once.
  function flowModel() {
    var key = projectKey(state.queue);
    var q = (state.queues || []).filter(function (x) { return projectKey(x.queue) === key; })[0] || {};
    var mine = (state.items || []).filter(function (it) { return projectKey(it.project) === key; });
    var now = Date.now();

    var types = claimTypesFor(key);
    var waiting = [], parked = [], blocked = [], working = [], doneRecent = [];
    mine.forEach(function (it) {
      var st = statusOf(it);
      if (st === 'closed') {
        var t = Date.parse(it.closed_at || it.updated_at || '');
        if (isFinite(t) && now - t < DONE_WINDOW_MS) doneRecent.push(it);
        return;
      }
      if (st === 'blocked' || st === 'in_review') blocked.push(it);
      else if (st === 'in_progress') working.push(it);
      else if (it.claimable === false || !isClaimableType(it, types)) parked.push(it);
      else waiting.push(it);
    });
    doneRecent.sort(function (a, b) {
      return Date.parse(b.closed_at || b.updated_at || 0) - Date.parse(a.closed_at || a.updated_at || 0);
    });

    var workers = (state.workers || []).filter(function (w) { return projectKey(w.queue) === key; });
    var cfg = (state.configs || {})[key] || {};
    return {
      cfg: cfg,
      q: q,
      auto: effectiveAutoDrain(q),
      github: !!((queueFacts()[key] || {}).github),
      stuck: q.state === 'stuck',
      waiting: waiting, parked: parked, blocked: blocked, working: working,
      doneRecent: doneRecent, workers: workers, types: types,
    };
  }

  function stackHtml(items, cls) {
    if (!items.length) return '<div class="q2-dg-empty">empty</div>';
    var shown = items.slice(0, STACK_CAP);
    var html = shown.map(function (it, i) {
      return '<div class="q2-dg-card ' + cls + '" style="--i:' + i + '"'
        + ' title="' + esc(it.ref + ' — ' + titleOf(it).split('\n')[0].slice(0, 90)) + '"'
        + ' data-q2-ref="' + esc(it.ref) + '">'
        + '<span class="q2-dg-card-ref">' + esc(it.ref) + '</span>'
        + '</div>';
    }).join('');
    if (items.length > shown.length) {
      html += '<div class="q2-dg-more">+' + (items.length - shown.length) + ' more</div>';
    }
    return html;
  }

  // Is this live worker the one running this ticket? Asked in both directions:
  // the diagram asks it per worker, the ticket detail asks it per ticket.
  function workerMatchesItem(w, it) {
    var s = String((it && it.claimed_session_id) || '').trim();
    var by = String((it && it.claimed_by) || '').trim();
    return !!(w && ((s && s === w.session_id) || (by && (by === w.session_id || by === w.worker_id))));
  }

  // What a LIVE worker is actually running: the same engine / model / effort
  // triple the tickets-column header shows for the queue, so the two can be
  // compared at a glance when a worker predates a config change. Rendered as
  // plain text rather than links: these are facts about a process that already
  // started, not fields you can still edit. A worker with no effort was spawned
  // without one, which is NOT the header's "unset here, inherited from the
  // defaults", so a missing field is left out rather than shown as a default.
  function workerSpecFields(w) {
    return [
      String((w && w.engine) || ''),
      String((w && w.model) || ''),
      String((w && w.effort) || ''),
    ];
  }

  // The worker cards are barely wider than one model name, so the vendor prefix
  // is dropped on screen only. The title always carries the exact values.
  function shortModel(model) {
    return String(model || '').split('/').pop().replace(/^claude-/, '');
  }

  function workerSpecTitle(w) {
    var f = workerSpecFields(w);
    return 'engine ' + (f[0] || 'default') + ' · model ' + (f[1] || 'default')
      + ' · effort ' + (f[2] || 'none set at spawn');
  }

  function workerSpecHtml(w, cls) {
    var f = workerSpecFields(w);
    var shown = [f[0], shortModel(f[1]), f[2]].filter(Boolean);
    if (!shown.length) return '';
    return '<div class="q2-spec ' + esc(cls) + '" title="' + esc(workerSpecTitle(w)) + '">'
      + shown.map(function (v) { return '<span class="q2-spec-v">' + esc(v) + '</span>'; })
          .join('<span class="q2-spec-sep">&middot;</span>')
      + '</div>';
  }

  // Re-rendering the diagram on every 5s poll would restart every CSS
  // animation mid-cycle, which reads as a stutter. Only rebuild when something
  // it actually draws has changed.
  function flowSignature(m) {
    return [
      projectKey(state.queue), m.auto ? 1 : 0, m.github ? 1 : 0, m.stuck ? 1 : 0,
      m.waiting.length, m.parked.length, m.blocked.length,
      m.working.map(function (it) { return it.ref; }).join(','),
      m.workers.map(function (w) {
        // The spec is part of what the card draws, so a worker that respawned
        // on a different engine/model/effort has to repaint. session_id has to
        // be in here too: the "open" link is baked from it at render time, so
        // a worker that resumes under the same worker_id with a new session
        // must repaint or that link keeps pointing at the stale session.
        return w.worker_id + ':' + Q2WorkerIdle.signatureBucket(w.idle_seconds)
          + ':' + workerSpecFields(w).join('/') + ':' + (w.session_id || '');
      }).join(','),
      m.doneRecent.map(function (it) { return it.ref; }).join(','),
    ].join('|');
  }

  // mm:ss, counting down to 0 and staying there (never negative, never
  // rolls over past an hour since both ceilings below cap at 60:00).
  function countdownClock(remainingMs) {
    var totalSeconds = Math.max(0, Math.round(remainingMs / 1000));
    var m = Math.floor(totalSeconds / 60);
    var s = totalSeconds % 60;
    return (m < 10 ? '0' : '') + m + ':' + (s < 10 ? '0' : '') + s;
  }

  // A ticking countdown span: data-q2-release-at is the absolute epoch-ms
  // deadline tickCountdowns() (bottom of file) rewrites every second from
  // Date.now(), independent of the poll/repaint cycle. `releaseAtMs` null
  // means idle_seconds wasn't a valid number -- render nothing rather than
  // a countdown to a made-up time.
  function countdownSpanHtml(releaseAtMs) {
    if (releaseAtMs === null) return '';
    return '<span class="q2-countdown" data-q2-release-at="' + releaseAtMs + '">'
      + esc(countdownClock(releaseAtMs - Date.now())) + '</span>';
  }

  // The per-worker card, shared between the per-queue diagram's Worker stage
  // and the ALL-queues live-workers view -- both need the same idle/"kept
  // warm while blocked"/release-button treatment, and having two copies is
  // exactly how the ALL view fell behind (it never got the idle-severity or
  // blocked-ticket handling added to the per-queue card over time).
  // `working`/`blocked` are the ticket pools to match this worker against
  // (one queue's, for the diagram; every queue's, for the ALL view).
  // `opts.showQueue` labels which queue a card belongs to -- meaningless in
  // the per-queue diagram (the whole column is already that queue) but the
  // only way to tell workers apart once they're mixed together in ALL view.
  function workerCardHtml(w, working, blocked, opts) {
    opts = opts || {};
    var on = working.filter(function (it) { return workerMatchesItem(w, it); })[0];
    // A worker whose only claimed ticket just got blocked (needs_input)
    // is not "idle" in the WatchTower-would-release sense: it is being
    // deliberately kept warm because the ticket needs a human answer,
    // not a fresh claim (see workers.py's IDLE_DECISION PRESERVE with
    // reason "blocked_ticket"). Q2WorkerIdle's plain idle-time buckets
    // ("release pending" / "should have released") don't know this and
    // read as an alarm for a worker that is behaving exactly as designed.
    var blockedOn = !on && blocked.filter(function (it) { return workerMatchesItem(w, it); })[0];
    var idle;
    if (blockedOn) {
      // Kept warm is bounded, not forever (workers.py's blocked_only_past_
      // ceiling, mirrored here as BLOCKED_RELEASE_CEILING_S): past it the
      // worker is released like any other idle one. `wt answer` still reaches
      // the same session after that -- it resumes fresh instead of steering
      // a live process -- so the countdown is to "this card goes away", not
      // to "your answer stops working".
      //
      // A live MM:SS clock (not a static "released in Xm" that only updates
      // on the next 5s poll, or worse the per-minute repaint bucket) needs a
      // fixed target: data-q2-release-at is an absolute epoch-ms deadline,
      // computed once here from the freshest idle_seconds. tickCountdowns()
      // (a separate 1s setInterval, see bottom of file) finds every such
      // element in the DOM each second and rewrites its text from
      // Date.now() vs. that deadline -- no re-render, no drift, because
      // idle_seconds and wall-clock time advance at the same rate.
      var idleKnown = typeof w.idle_seconds === 'number' && isFinite(w.idle_seconds) && w.idle_seconds >= 0;
      var releaseAtMs = idleKnown
        ? Date.now() + Math.max(0, Q2WorkerIdle.BLOCKED_RELEASE_CEILING_S - w.idle_seconds) * 1000
        : null;
      var countdownHtml = countdownSpanHtml(releaseAtMs);
      idle = {
        // esc()'d normally at the render site below; this one path needs the
        // <span> to survive, so it's carried separately as trusted HTML --
        // built entirely from a computed number, nothing ticket-authored.
        labelHtml: 'Kept warm' + (countdownHtml ? ' — released in ' + countdownHtml + ' unless answered' : ''),
        label: 'Kept warm',
        severity: 'blocked',
        title: 'Holding ' + blockedOn.ref + ', blocked on your answer'
          + (blockedOn.block_question ? ': ' + String(blockedOn.block_question).slice(0, 160) : '')
          + '. WatchTower keeps this worker alive so it can resume the moment you answer'
          + (releaseAtMs === null
              ? '.'
              : ', but releases it automatically once the countdown reaches 0. wt answer still '
                + 'reaches the same session after that (it resumes fresh instead of steering a '
                + 'live process) -- release just means the process itself stops, about '
                + Q2WorkerIdle.ageText(Q2WorkerIdle.BLOCKED_RELEASE_CEILING_S) + ' later.'),
      };
    } else {
      idle = Q2WorkerIdle.presentation(w.idle_seconds);
      if (idle.severity === 'warm') {
        // Same ticking-deadline treatment as the blocked-only countdown
        // above, counting down to the OTHER boundary: when this worker
        // stops being "warm" and becomes release-eligible.
        var warmAtMs = Date.now()
          + Math.max(0, Q2WorkerIdle.WARM_CEILING_S - w.idle_seconds) * 1000;
        idle = {
          labelHtml: 'Idle ' + esc(idle.age) + ' · warm for '
            + countdownSpanHtml(warmAtMs) + ' more',
          label: idle.label,
          severity: 'warm',
          title: idle.title + ' Eligible for release once the countdown reaches 0.',
        };
      }
    }
    // 'warm' (< 30m idle) used to fall through to '' here, so a worker
    // with nothing claimed still got the plain is-live look -- same
    // spinning green ring as one actively working a ticket. Every idle
    // tier now gets a class so the spin can read as "sleeping" instead.
    var idleClass = idle.severity === 'warm' ? ' is-idle-warm'
      : idle.severity === 'pending' ? ' is-idle-pending'
      : idle.severity === 'warning' ? ' is-idle-warning'
      : idle.severity === 'stale' ? ' is-idle-stale'
      : idle.severity === 'blocked' ? ' is-idle-blocked' : '';
    return '<div class="q2-dg-worker is-live' + (on ? '' : idleClass) + '"'
      + (on ? '' : ' data-idle-severity="' + esc(idle.severity) + '"') + '>'
      + '<div class="q2-dg-worker-head">'
      + '<span class="q2-dg-spin" aria-hidden="true"></span>'
      + '<span class="q2-dg-worker-id">' + esc(w.worker_id || 'worker') + '</span>'
      + (w.session_id ? sessionBtn(w.session_id, 'open ' + String(w.session_id).slice(0, 8)) : '')
      + '<button type="button" class="q2-dg-worker-release"'
      + ' data-q2-release-worker="' + esc(w.worker_id || '') + '"'
      + ' title="Release this worker and requeue its ticket"'
      + ' aria-label="Release ' + esc(w.worker_id || 'worker') + ' and requeue its ticket">Release</button>'
      + '</div>'
      + (opts.showQueue
          ? '<div class="q2-dg-worker-queue">' + esc(w.queue || 'unknown queue') + '</div>' : '')
      + workerSpecHtml(w, 'q2-dg-worker-spec')
      + (on
          ? '<div class="q2-dg-worker-on" data-q2-ref="' + esc(on.ref) + '" title="' + esc(titleOf(on).split('\n')[0]) + '">'
            + '<span class="q2-dg-card-ref">' + esc(on.ref) + '</span>'
            + '<span class="q2-dg-worker-title">' + esc(titleOf(on).split('\n')[0].slice(0, 60)) + '</span></div>'
          : '<div class="q2-dg-worker-idle" title="' + esc(idle.title) + '">'
            + (idle.labelHtml || esc(idle.label)) + '</div>')
      + '</div>';
  }

  // Mechanics-view fold: one global preference, not per queue -- if the
  // pipeline chrome is in the way, it's in the way on every queue.
  function diagramCollapsed() {
    try {
      var stored = localStorage.getItem('q2.diagram.collapsed');
      if (stored === '1') return true;
      if (stored === '0') return false;
    } catch (_) {}
    // Unset: phones start folded so the ticket list gets the viewport.
    try { return window.matchMedia('(max-width: 700px)').matches; } catch (_) { return false; }
  }
  function setDiagramCollapsed(on) {
    try { localStorage.setItem('q2.diagram.collapsed', on ? '1' : '0'); } catch (_) {}
    var host = $('q2Diagram');
    if (host) host.removeAttribute('data-sig');  // bust the render cache
    renderDiagram();
  }

  function miniRef(ref) {
    var m = String(ref || '').match(/(\d+)$/);
    return m ? '#' + m[1] : String(ref || '');
  }

  function renderDiagram() {
    var host = $('q2Diagram');
    if (!host) return;
    if (state.viewAll) {
      if (!host.querySelector('.q2-history-chart') || !host.querySelector('.q2-live-workers-wrap')) {
        host.innerHTML = '<div class="q2-history-chart" id="q2HistoryChart"></div>'
          + '<div class="q2-live-workers-wrap" id="q2LiveWorkersWrap"></div>';
      }
      renderQueueHistoryChart($('q2HistoryChart'));
      renderLiveWorkersStrip($('q2LiveWorkersWrap'));
      return;
    }
    if (!state.queue) { host.innerHTML = ''; return; }

    var m = flowModel();
    var collapsed = diagramCollapsed();
    var sig = (collapsed ? 'mini|' : 'full|') + flowSignature(m);
    if (host.getAttribute('data-sig') === sig) return;
    host.setAttribute('data-sig', sig);

    if (collapsed) {
      // The SUPER-short strip: live dot + which refs are being worked right
      // now. Click anywhere on it to unfold the full pipeline.
      var live = m.working.length > 0;
      var label = live
        ? 'In progress: ' + m.working.map(function (it) { return miniRef(it.ref); }).join(', ')
        : 'Idle' + (m.blocked.filter(blockedOnOwner).length ? ' · ' + m.blocked.filter(blockedOnOwner).length + ' need input' : '');
      host.innerHTML = '<div class="q2-diagram-mini" data-q2-dg-expand'
        + ' title="Expand queue mechanics" role="button" tabindex="0">'
        + '<span class="q2-mini-dot' + (live ? '' : ' is-idle') + '" aria-hidden="true"></span>'
        + '<span class="q2-mini-refs">' + esc(label) + '</span>'
        + '</div>';
      return;
    }

    // Flow is only animated where work can actually move. A manual queue draws
    // the same pipeline with the links dead, which is the honest picture.
    var feedLive = m.auto && (m.waiting.length > 0);   // parked tickets are not flow
    var workLive = m.working.length > 0 && m.workers.length > 0;

    var watchLabel = !m.auto ? 'idle'
      : m.github ? 'polling GitHub' : 'watching';
    var watchNote = !m.auto ? 'Auto-drain off'
      : m.stuck ? 'armed, nothing spawned'
      : m.waiting.length ? 'ready to dispatch'
      : m.parked.length ? 'nothing claimable (' + m.parked.length + ' parked)'
      : 'no claimable work';

    var workerBody;
    if (m.workers.length) {
      workerBody = m.workers.map(function (w) {
        return workerCardHtml(w, m.working, m.blocked);
      }).join('');
    } else {
      // The Worker stage is about the running INSTANCE. What the queue would
      // spawn is configuration, and lives in the column header instead.
      workerBody = '<div class="q2-dg-worker is-empty">'
        + '<div class="q2-dg-slot" aria-hidden="true"></div>'
        + '<div class="q2-dg-worker-idle">' + esc(m.auto ? 'None live' : 'None live \u00b7 stopped') + '</div>'
        + '</div>';
    }

    host.innerHTML = ''
      + '<div class="q2-dg' + (m.stuck ? ' is-stuck' : '') + '">'
      // 1. Backlog
      + '<div class="q2-dg-stage">'
      + '<div class="q2-dg-label" title="' + esc(m.types.length
          ? 'This queue drains ' + m.types.join(' + ') + ' only' : 'This queue drains every type') + '">'
      + esc(m.types.length === 1 ? (m.types[0] === 'bug' ? 'Bugs' : 'Features') : 'Backlog')
      + '<span class="q2-dg-n">' + m.waiting.length + '</span></div>'
      + '<div class="q2-dg-stack">' + stackHtml(m.waiting, 'is-open') + '</div>'
      + (m.parked.length
          ? '<div class="q2-dg-sub is-parked" title="Open, but excluded by this queue&#39;s claim types">'
            + m.parked.length + ' parked</div>'
            + '<div class="q2-dg-stack is-parked">' + stackHtml(m.parked.slice(0, 6), 'is-parked') + '</div>'
          : '')
      + (m.blocked.filter(blockedOnOwner).length
          ? '<div class="q2-dg-sub is-blocked">' + m.blocked.filter(blockedOnOwner).length + ' needs input</div>' : '')
      + '</div>'
      // link: backlog -> watcher
      + '<div class="q2-dg-link' + (feedLive ? ' is-flowing' : '') + '" aria-hidden="true">'
      + '<span class="q2-dg-dot"></span><span class="q2-dg-dot"></span><span class="q2-dg-dot"></span></div>'
      // 2. Watcher
      + '<div class="q2-dg-stage is-narrow">'
      + '<div class="q2-dg-label">Watcher</div>'
      + (m.github
          ? '<div class="q2-dg-gh" title="This queue is backed by GitHub issues, polled continuously into the local store.">'
            + '<span class="q2-dg-gh-pulse" aria-hidden="true"></span>' + GH_MARK + '</div>'
          : '')
      + '<div class="q2-dg-radar' + (m.auto ? ' is-on' : '') + (m.stuck ? ' is-stuck' : '') + '">'
      + '<span class="q2-dg-radar-sweep" aria-hidden="true"></span>'
      + '<span class="q2-dg-radar-core" aria-hidden="true"></span>'
      + '</div>'
      + '<div class="q2-dg-sub">' + esc(watchLabel) + '</div>'
      + '<div class="q2-dg-note">' + esc(watchNote) + '</div>'
      + '</div>'
      // link: watcher -> worker
      + '<div class="q2-dg-link' + (workLive ? ' is-flowing' : '') + '" aria-hidden="true">'
      + '<span class="q2-dg-dot"></span><span class="q2-dg-dot"></span><span class="q2-dg-dot"></span></div>'
      // 3. Worker
      + '<div class="q2-dg-stage is-worker">'
      + '<div class="q2-dg-label">Worker<span class="q2-dg-n">' + m.workers.length + '</span>'
      + '<button type="button" class="q2-dg-report" data-q2-report-diagnostics'
      + ' title="Review sanitized queue diagnostics before privately sending">Report diagnostics</button></div>'
      + workerBody
      + '</div>'
      // link: worker -> done
      + '<div class="q2-dg-link' + (m.doneRecent.length ? ' is-flowing is-slow' : '') + '" aria-hidden="true">'
      + '<span class="q2-dg-dot"></span><span class="q2-dg-dot"></span><span class="q2-dg-dot"></span></div>'
      // 4. Done
      + '<div class="q2-dg-stage">'
      + '<div class="q2-dg-label" title="Closed in the last ' + esc(DONE_WINDOW_LABEL) + '">'
      + 'Closed &middot; ' + esc(DONE_WINDOW_LABEL)
      + '<span class="q2-dg-n">' + m.doneRecent.length + '</span></div>'
      + '<div class="q2-dg-stack is-done">' + stackHtml(m.doneRecent, 'is-closed') + '</div>'
      // All-time total. It was only in the header this replaces, and it is the
      // one number the diagram could not otherwise show.
      + '<div class="q2-dg-sub" title="Closed in this queue, all time">'
      + (m.q.closed || 0) + ' total</div>'
      + '</div>'
      + '</div>'
      + '<button type="button" class="q2-dg-fold" data-q2-dg-fold'
      + ' title="Collapse queue mechanics to one line">&#9650;</button>';
  }

  // ── render: queue attendant ──────────────────────────────────────────────
  // Collapse state is per-queue (a queue mid-question wants it open; a quiet
  // one gets collapsed once and should stay that way), and persists the same
  // way the logbar height does: a plain localStorage key, read fresh on
  // every render rather than cached in `state`. Same keys as the old status
  // brief -- it's the same band, just repurposed, so an existing collapse
  // preference carries over.
  function briefCollapsedKey(queue) { return 'q2.brief.collapsed.' + projectKey(queue); }
  function briefCollapsed(queue) {
    try { return localStorage.getItem(briefCollapsedKey(queue)) === '1'; } catch (_) { return false; }
  }
  function setBriefCollapsed(queue, on) {
    try { localStorage.setItem(briefCollapsedKey(queue), on ? '1' : '0'); } catch (_) {}
  }

  // Deferred (skip-for-now) questions, surfaced wherever the attendant band
  // has body room so a skip never reads as silently answered. The list comes
  // from the state file; the next run's prompt re-escalates each entry.
  function attendSkippedHtml() {
    var list = state.attendSkipped || [];
    if (!list.length) return '';
    var refs = list.map(function (s) {
      return esc(String((s && s.ref) || '(no ref)'));
    }).join(', ');
    return '<div class="q2-attend-skipped">' + list.length + ' question'
      + (list.length === 1 ? '' : 's') + ' skipped for later (' + refs
      + ') &mdash; resurfaces on the next Tend queue</div>';
  }

  // The pending question's answer form. Escaped throughout -- question text,
  // header, and option labels are model-provided. One button per option
  // (the attendant prompt puts its recommended direction first) plus a
  // free-text field for anything else. `data-q2-attend-draft` marks the
  // input whose value setAttendRegions() preserves across a same-content
  // repaint (mirrors the detail pane's comment/answer draft preservation).
  function attendQuestionHtml(question) {
    if (!question || !question.question) return '';
    var opts = Array.isArray(question.options) ? question.options : [];
    var busy = !!state.attendAnswering;
    // The prompt contract puts the attendant's recommended direction first;
    // give that one the primary treatment so "approve their direction" is
    // the biggest target.
    var optsHtml = opts.map(function (opt, oi) {
      return '<button type="button" class="q2-btn q2-attend-opt' + (oi === 0 ? ' q2-btn-primary' : '') + '"'
        + ' data-q2-attend-answer-opt="' + oi + '"'
        + (busy ? ' disabled' : '')
        + '>' + esc(String(opt || '')) + '</button>';
    }).join('');
    return '<div class="q2-attend-question">'
      + '<div class="q2-attend-question-title">Attendant asks'
      + (question.ref ? ' <span class="q2-mono">(' + esc(question.ref) + ')</span>' : '') + ':</div>'
      + '<div class="q2-attend-question-text">' + esc(question.question) + '</div>'
      + (optsHtml ? '<div class="q2-attend-options">' + optsHtml + '</div>' : '')
      + '<div class="q2-attend-freeform">'
      + '<input type="text" class="q2-input q2-attend-freetext" data-q2-attend-draft="answer"'
      + ' placeholder="Or type your own answer&hellip;" aria-label="Type your own answer"'
      + (busy ? ' disabled' : '') + '>'
      + '<button type="button" class="q2-btn q2-btn-primary" data-q2-attend-answer-send'
      + (busy ? ' disabled' : '') + '>' + (busy ? 'Sending&hellip;' : 'Send') + '</button>'
      + '<button type="button" class="q2-btn q2-btn-ghost q2-attend-skip" data-q2-attend-skip'
      + (busy ? ' disabled' : '') + ' title="Let the attendant use its own judgment and move on">'
      + 'Skip' + '</button>'
      + '</div>'
      + (state.attendAnswerError ? '<div class="q2-attend-error">' + esc(state.attendAnswerError) + '</div>' : '')
      + '</div>';
  }

  // renderAttend runs on every main poll (renderAll) plus after every action
  // (tend, answer). The band is split into two independently-repainted
  // regions so the header's live elapsed timer can tick every second without
  // rebuilding the body -- an innerHTML reset on the body would throw away
  // scroll position, text selection, and any half-typed free-text answer.
  // `attendShape` tracks which skeleton is mounted; the head/body strings
  // gate their own region's repaint. Kept from the old status-brief band.
  var attendShape = null;
  var attendHeadHtml = null;
  var attendBodyHtml = null;

  function setAttendRegions(host, shape, headHtml, bodyHtml, bodyHidden) {
    host.hidden = (shape === 'hidden');
    if (shape !== attendShape) {
      attendShape = shape;
      attendHeadHtml = null;
      attendBodyHtml = null;
      if (shape === 'hidden') { host.innerHTML = ''; return; }
      host.innerHTML = '<div class="q2-brief-head"></div><div class="q2-brief-body"></div>';
    }
    if (shape === 'hidden') return;
    var head = host.querySelector('.q2-brief-head');
    var body = host.querySelector('.q2-brief-body');
    if (head && attendHeadHtml !== headHtml) { attendHeadHtml = headHtml; head.innerHTML = headHtml; }
    if (body && attendBodyHtml !== bodyHtml) {
      // Preserve a focused free-text draft across a body rebuild (e.g. the
      // answer-error line appearing after a failed send) -- same pattern
      // renderDetail() uses for its always-open comment/answer boxes.
      var drafts = {}, focused = null, selStart = 0, selEnd = 0;
      body.querySelectorAll('[data-q2-attend-draft]').forEach(function (el) {
        var k = el.getAttribute('data-q2-attend-draft');
        if (el.value) drafts[k] = el.value;
        if (document.activeElement === el) { focused = k; selStart = el.selectionStart; selEnd = el.selectionEnd; }
      });
      attendBodyHtml = bodyHtml;
      body.innerHTML = bodyHtml;
      body.querySelectorAll('[data-q2-attend-draft]').forEach(function (el) {
        var k = el.getAttribute('data-q2-attend-draft');
        if (drafts[k] != null) el.value = drafts[k];
        if (focused === k) {
          el.focus();
          try { el.setSelectionRange(selStart, selEnd); } catch (_) {}
        }
      });
    }
    if (body) body.hidden = !!bodyHidden;
  }

  function renderAttend() {
    var host = $('q2Brief');
    if (!host) return;

    // Hidden: all-queues view (the attendant is per-queue) or no queue
    // selected.
    if (state.viewAll || !state.queue) {
      setAttendRegions(host, 'hidden', '', '', false);
      setBriefHandleHidden(true);
      syncAttendTicker();
      return;
    }

    var collapsed = briefCollapsed(state.queue);
    var phase = state.attendPhase;
    var headHtml, bodyHtml, bodyHidden;

    if (phase === 'working') {
      // Pulsing dot + live elapsed (anchored to the server's running_for_s,
      // ticked client-side) + a link to the spawned session.
      headHtml = '<span class="q2-mini-dot" aria-hidden="true"></span>'
        + '<span class="q2-brief-title">Attendant working&hellip; <span class="q2-brief-elapsed"></span></span>'
        + '<span class="q2-spacer"></span>'
        + sessionBtn(state.attendSessionId, 'open session')
        + '<button type="button" class="q2-brief-toggle" data-q2-brief-toggle'
        + ' aria-expanded="' + (collapsed ? 'false' : 'true') + '"'
        + ' title="' + (collapsed ? 'Expand' : 'Collapse') + '">'
        + (collapsed ? '&#9660;' : '&#9650;') + '</button>';
      bodyHtml = '';
      bodyHidden = true;
    } else if (phase === 'waiting') {
      // The attendant escalated ONE decision and ended its turn. This is
      // the state the whole feature exists for -- the question card gets
      // the body, and collapse is ignored (a hidden question would look
      // like a hung attendant).
      headHtml = '<span class="q2-mini-dot" style="animation:none" aria-hidden="true"></span>'
        + '<span class="q2-brief-title">Attendant needs a decision</span>'
        + (state.attendQuestion && state.attendQuestion.at
          ? '<span class="q2-attend-updated">Updated ' + esc(relTime(state.attendQuestion.at)) + '</span>' : '')
        + (!state.attendSessionRunning
          ? '<span class="q2-attend-error" title="The attendant session that asked this ended -- Refresh will not get a new answer. Tend queue to start a fresh run.">session ended</span>'
          : '')
        + '<span class="q2-spacer"></span>'
        + '<button type="button" class="q2-btn q2-btn-ghost q2-attend-skip-now" data-q2-attend-skip-now'
        + (state.attendSkipping ? ' disabled' : '') + ' title="Defer this question -- the attendant moves on to the next ticket and this one comes back on a later run">'
        + (state.attendSkipping ? 'Skipping&hellip;' : 'Skip for now') + '</button>'
        + '<button type="button" class="q2-btn q2-btn-ghost q2-attend-refresh" data-q2-attend-refresh'
        + (state.attendRefreshing ? ' disabled' : '') + ' title="Check for a new question now">'
        + (state.attendRefreshing ? 'Refreshing&hellip;' : 'Refresh') + '</button>'
        + sessionBtn(state.attendSessionId, 'open session');
      bodyHtml = attendQuestionHtml(state.attendQuestion) + attendSkippedHtml();
      bodyHidden = false;
    } else {
      // Idle (never run, or ended) -- one manual trigger, disabled only
      // while the POST that starts it is in flight (once it lands, the
      // `running` branch above takes over and the button disappears).
      headHtml = '<span class="q2-brief-title">Queue attendant</span>'
        + '<span class="q2-spacer"></span>'
        + (state.attendError ? '<span class="q2-attend-error">' + esc(state.attendError) + '</span>' : '')
        + '<button type="button" class="q2-btn q2-btn-ghost q2-attend-tend" data-q2-attend-tend'
        + (state.attendStarting ? ' disabled' : '') + '>'
        + (state.attendStarting ? 'Tending&hellip;' : 'Tend queue') + '</button>'
        + '<button type="button" class="q2-brief-toggle" data-q2-brief-toggle'
        + ' aria-expanded="' + (collapsed ? 'false' : 'true') + '"'
        + ' title="' + (collapsed ? 'Expand' : 'Collapse') + '">'
        + (collapsed ? '&#9660;' : '&#9650;') + '</button>';

      if (state.attendLastReport && state.attendLastReport.summary) {
        bodyHtml = '<div class="q2-attend-report">Last tended '
          + esc(relTime(state.attendLastReport.at)) + ' &mdash; '
          + esc(state.attendLastReport.summary) + '</div>'
          + attendSkippedHtml();
        bodyHidden = collapsed;
      } else if (state.attendExists) {
        // Ran to completion but never posted its report (e.g. the process
        // died mid-cleanup) -- still one click away via the session link.
        bodyHtml = '<div class="q2-attend-report">Attendant finished &mdash; '
          + sessionBtn(state.attendSessionId, 'open session') + '</div>'
          + attendSkippedHtml();
        bodyHidden = collapsed;
      } else {
        bodyHtml = '';
        bodyHidden = true;
      }
    }

    setAttendRegions(host, 'full', headHtml, bodyHtml, bodyHidden);
    // Only stretch into space freed by the logbar handle when there's a body
    // to actually show more of -- collapsed/empty states stay content-sized
    // so shrinking the log doesn't just open a blank gap above it.
    host.classList.toggle('q2-brief-has-body', !bodyHidden);
    // The drag handle only earns its pixels when there is a body to resize.
    setBriefHandleHidden(collapsed || bodyHidden);
    syncAttendTicker();
  }

  function setBriefHandleHidden(hidden) {
    var handle = document.querySelector('[data-q2-resize-v="brief"]');
    if (handle) handle.hidden = hidden;
  }

  // ALL is a triage view, not a synthetic queue. Its summary therefore shows
  // only real, live workers and does not imply that an armed queue is working.
  // ALL-queues worker view. Used to be a flat one-line-per-worker strip with
  // no idle status, no "on ticket X", no release button -- everything the
  // per-queue diagram's Worker stage already had. Now it's the same
  // workerCardHtml() cards, just matched against every queue's tickets
  // instead of one, with a queue badge added since that context is no
  // longer implicit from a single selected column.
  // History graph for the all-queues view (CCC-903): open / needs input /
  // closed counts over the last 7 days. Backend snapshots at most once every
  // 15 minutes (see compute_queue_history in ccc_server/queue_events.py), so
  // polling here on a slower cadence than the rest of q2 is enough -- a
  // tighter poll would just re-fetch the same cached backend response.
  var HISTORY_POLL_MS = 5 * 60 * 1000;
  var HISTORY_CACHE_KEY = 'q2-history-7d-hourly-v2';
  var HISTORY_CACHE_MAX_AGE_MS = 24 * 60 * 60 * 1000;
  var historyFetchedAt = 0;
  var historyFetching = false;
  var historyRestored = false;
  var historySaved = false;
  var historyError = false;

  function restoreQueueHistory() {
    if (historyRestored) return;
    historyRestored = true;
    try {
      var saved = JSON.parse(localStorage.getItem(HISTORY_CACHE_KEY));
      var age = saved && Date.now() - saved.fetchedAt;
      if (!saved || !Number.isFinite(age) || age < 0 || age > HISTORY_CACHE_MAX_AGE_MS
          || !Array.isArray(saved.points) || saved.points.length > 2000
          || !saved.points.every(function (p) { return p && Number.isFinite(p.ts); })) return;
      state.queueHistory = saved.points;
      historySaved = true;
    } catch (_) { /* Storage is optional; fetching still works. */ }
  }

  function fetchQueueHistoryIfStale() {
    restoreQueueHistory();
    if (historyFetching || Date.now() - historyFetchedAt < HISTORY_POLL_MS) return;
    historyFetching = true;
    var controller = new AbortController();
    var deadline = setTimeout(function () { controller.abort(); }, 15000);
    fetch('/api/wt/queue/history?days=7&bucket_hours=1', { signal: controller.signal })
      .then(function (r) { if (!r.ok) throw new Error('History request failed'); return r.json(); })
      .then(function (data) {
        if (!data || !data.ok || !Array.isArray(data.points)) throw new Error('Invalid history');
        historyError = false;
        historySaved = !!data.refreshing;
        // A cold server may not have a queue snapshot yet. Keep the saved
        // graph while its shared refresh runs, rather than replacing it with
        // a synthetic empty result. Retry on the normal dashboard cadence.
        if (!data.refreshing || data.points.length) {
          state.queueHistory = Array.isArray(data.hourly_points) ? data.hourly_points
            : data.points.map(function (p) { return {ts: p.ts, open: p.open}; });
          if (!data.refreshing) {
            try {
              localStorage.setItem(HISTORY_CACHE_KEY, JSON.stringify({
                fetchedAt: Date.now(), points: state.queueHistory
              }));
            } catch (_) { /* Quota/private-mode failures must not hide the chart. */ }
          }
        }
        if (!data.refreshing) historyFetchedAt = Date.now();
      })
      .catch(function () { historyError = true; })
      .then(function () {
        clearTimeout(deadline);
        // Keep the in-flight guard during repaint: rendering calls this
        // function again and must not create an immediate retry loop.
        renderDiagram();
        historyFetching = false;
      });
  }

  function renderQueueHistoryChart(host) {
    if (!host) return;
    fetchQueueHistoryIfStale();
    var pts = state.queueHistory;
    if (pts == null) { host.innerHTML = '<div class="q2-dg-empty">'
      + (historyError ? 'Couldn’t load history. Retrying…' : 'Loading history…') + '</div>'; return; }
    if (!pts.length) { host.innerHTML = '<div class="q2-dg-empty">'
      + (historySaved ? 'Loading history…' : 'No history yet.') + '</div>'; return; }

    var w = 360, h = 90, padL = 32, padR = 8, padT = 8, padB = 20;
    var innerW = w - padL - padR, innerH = h - padT - padB;
    var tMin = pts[0].ts, tMax = pts[pts.length - 1].ts;
    var span = Math.max(3600, tMax - tMin);
    function x(ts) { return padL + (ts - tMin) / span * innerW; }
    function stamp(ts) { return new Date(ts * 1000).toLocaleString([], {
      month: 'short', day: 'numeric', hour: 'numeric', timeZoneName: 'short'
    }); }
    var series = [
      ['open', 'Open', 'All tickets that are not closed'],
      ['needs_input', 'Needs input', 'Tickets waiting for your input'],
      ['awaiting_worker', 'Awaiting worker', 'Ready, unclaimed tickets'],
      ['waiting_tickets', 'Waiting on other tickets', 'Tickets with unfinished dependencies'],
      ['other', 'Other status', 'Working, review, release, external waits and other active states']
    ];
    var charts = series.map(function (spec) {
      var field = spec[0], known = pts.filter(function (p) { return Number.isFinite(p[field]); });
      var last = known.length ? known[known.length - 1] : null;
      var max = Math.max(1, ...known.map(function (p) { return p[field]; }));
      function y(value) { return padT + innerH - value / max * innerH; }
      var path = '', pen = false, dots = '';
      pts.forEach(function (p) {
        if (!Number.isFinite(p[field])) { pen = false; return; }
        path += (pen ? ' L ' : ' M ') + x(p.ts).toFixed(1) + ' ' + y(p[field]).toFixed(1);
        pen = true;
        dots += '<circle cx="' + x(p.ts).toFixed(1) + '" cy="' + y(p[field]).toFixed(1)
          + '" r="2.5"><title>' + esc(stamp(p.ts) + ': ' + p[field]) + '</title></circle>';
      });
      var latest = pts[pts.length - 1];
      var number = Number.isFinite(latest[field]) ? latest[field] : '—';
      return '<section class="q2-history-series q2-history-series-' + field + '" aria-label="' + esc(spec[1]) + '">'
        + '<div class="q2-history-head"><span title="' + esc(spec[2]) + '">' + spec[1] + '</span>'
        + '<span class="q2-spacer"></span><b>' + number + '</b></div>'
        + '<svg class="q2-history-svg" viewBox="0 0 ' + w + ' ' + h + '" role="img" aria-label="'
        + esc(spec[1] + ', hourly over the last seven days. ' + (last ? 'Last observation: ' + last[field] + ' at ' + stamp(last.ts) : 'No recorded observations yet.')) + '">'
        + '<path class="q2-history-axis" d="M ' + padL + ' ' + padT + ' V ' + (padT + innerH) + ' H ' + (w - padR) + '"></path>'
        + '<text x="0" y="14">' + max + '</text><text x="0" y="' + (padT + innerH) + '">0</text>'
        + '<text x="' + padL + '" y="88">' + esc(new Date(tMin * 1000).toLocaleDateString([], {month:'short',day:'numeric'})) + '</text>'
        + '<text x="' + (w - padR) + '" y="88" text-anchor="end">Now</text>'
        + '<path class="q2-history-line" d="' + esc(path) + '"></path>' + dots + '</svg>'
        + (!known.length ? '<p class="q2-history-note">No recorded observations yet.</p>' : '') + '</section>';
    }).join('');
    host.innerHTML = '<div class="q2-history-head"><span>Last 7 days · hourly</span></div>'
      + (historyError ? '<p class="q2-history-note" role="status">Saved history · retrying…</p>'
        : historySaved ? '<p class="q2-history-note" role="status">Saved history · updating…</p>' : '')
      + '<p class="q2-history-note">Open is the total; the other graphs break it down. Gaps mean no recorded observation, not zero. Hover a point for its hour and count.</p>'
      + '<div class="q2-history-series-grid">' + charts + '</div>';
  }

  function renderLiveWorkersStrip(host) {
    if (state.loaded === false) { host.innerHTML = '<div class="q2-dg-empty">Loading workers…</div>'; return; }
    var workers = state.workers || [];
    var working = [], blocked = [];
    (state.items || []).forEach(function (it) {
      var st = statusOf(it);
      if (st === 'in_progress') working.push(it);
      else if (st === 'blocked') blocked.push(it);
    });
    var sig = 'all|' + workers.map(function (w) {
      // Same signature shape as flowSignature's per-worker entry: engine/
      // model/effort (respawn on a new spec must repaint), idle bucket, and
      // session_id (a resumed worker's "open" link must repaint too).
      return String(w.worker_id || '') + '|' + String(w.queue || '')
        + '|' + Q2WorkerIdle.signatureBucket(w.idle_seconds)
        + '|' + workerSpecFields(w).join('/') + '|' + (w.session_id || '');
    }).join(',')
      + '|' + working.map(function (it) { return it.ref; }).join(',')
      + '|' + blocked.map(function (it) { return it.ref; }).join(',');
    if (host.getAttribute('data-sig') === sig) return;
    host.setAttribute('data-sig', sig);
    host.innerHTML = '<div class="q2-live-workers">'
      + '<div class="q2-live-workers-head">Live workers <span>' + workers.length + '</span></div>'
      + (workers.length
          ? '<div class="q2-live-workers-grid">' + workers.map(function (w) {
              return workerCardHtml(w, working, blocked, { showQueue: true });
            }).join('') + '</div>'
          : '<div class="q2-dg-empty">No workers are live.</div>')
      + '</div>';
  }

  // Chronological, pinned to the newest line unless the user has scrolled up.
  function renderLogBar() {
    var host = $('q2LogBar');
    if (!host) return;
    if (state.viewAll) { host.innerHTML = ''; host.removeAttribute('data-log-queue'); return; }
    var open = logOpen();
    host.classList.toggle('is-collapsed', !open);

    var body = host.querySelector('.q2-logbar-body');
    // Preserve "was the user reading history" across a repaint of the SAME
    // queue. A different queue is a different log, so it always opens at the
    // newest line rather than inheriting the previous queue's scroll offset.
    var sameQueue = host.getAttribute('data-log-queue') === projectKey(state.queue);
    var pinned = true;
    if (body && sameQueue) {
      pinned = (body.scrollHeight - body.scrollTop - body.clientHeight) < 24;
    }
    host.setAttribute('data-log-queue', projectKey(state.queue));

    // Patchable items ({key, sig, html}) — patchList keeps unchanged row
    // nodes alive across poll refreshes so a text selection in the log
    // survives (CCC-1183).
    var items = [];
    if (!state.queue) {
      items.push({ key: 'empty', sig: 'pick', html: '<div class="q2-dim q2-log-empty">Pick a queue.</div>' });
    } else if (!state.log.length) {
      items.push({ key: 'empty', sig: 'none:' + state.queue, html: '<div class="q2-dim q2-log-empty">No reconciler activity recorded for '
        + esc(state.queue) + '.</div>' });
    } else {
      // Group consecutive lines about the same ticket. The log interleaves
      // several tickets' events, and without a break between clusters it reads
      // as one undifferentiated wall. Reconciler bursts (one idle evaluation =
      // a dozen IDLE_* lines; one GC sweep = N GC_RELEASED lines) collapse to
      // a single summary row first — see wt-log-bursts.js.
      var prevRef = null;
      WtLogBursts.collapse(state.log).forEach(function (it) {
        if (it.key) {
          // Burst rows carry no ref; like other reconciler lines they don't
          // reset the current ticket cluster.
          prevRef = null;
          items.push({
            key: it.key,
            sig: it.key + '|' + (state.logBurstOpen[it.key] ? 'open' : 'closed'),
            html: q2LogBurstHtml(it.key, it.members),
          });
          return;
        }
        if (it.raw !== undefined) {
          items.push({ key: 'raw:' + it.raw, sig: 'raw', html: q2LogRowHtml(it) });
          return;
        }
        var e = it.entry;
        var refM = String(e.detail || '').match(/^([A-Z0-9][A-Z0-9-]*-\d+)\b/);
        var thisRef = refM ? refM[1] : null;
        var newCluster = prevRef !== null && thisRef !== prevRef;
        prevRef = thisRef;
        items.push({ key: 'line:' + e.line, sig: newCluster ? 'row|c' : 'row', html: q2LogRowHtml(e, newCluster) });
      });
    }

    // Head is patched separately so the body — and any selection in it — is
    // untouched when only the count/caret changed.
    var headInner = '<button type="button" class="q2-ops-toggle" data-q2-log-toggle aria-expanded="' + (open ? 'true' : 'false') + '">'
      + '<span class="q2-ops-caret" aria-hidden="true">' + (open ? '&#9662;' : '&#9656;') + '</span>'
      + 'Activity log' + (state.queue ? ' &middot; ' + esc(state.queue) : '')
      + '</button>'
      + '<span class="q2-spacer"></span>'
      + '<span class="q2-dim q2-logbar-count">' + (state.log.length ? state.log.length + ' lines' : '') + '</span>';
    var head = host.querySelector('.q2-logbar-head');
    if (!head) {
      host.innerHTML = '<div class="q2-logbar-head">' + headInner + '</div><div class="q2-logbar-body"></div>';
      head = host.querySelector('.q2-logbar-head');
      head.__lbHtml = headInner;
    } else if (head.__lbHtml !== headInner) {
      head.innerHTML = headInner;
      head.__lbHtml = headInner;
    }
    WtLogBursts.patchList(host.querySelector('.q2-logbar-body'), items, 'q2-log-item');

    if (pinned) {
      var nb = host.querySelector('.q2-logbar-body');
      if (nb) nb.scrollTop = nb.scrollHeight;
    }
  }

  // ── render: column 2, tickets ────────────────────────────────────────────
  // Triage chips, same set and shorthand the main dashboard puts on a row
  // (static/app.js:35610). Type and priority share one chip because they are
  // read together ("BUG/p0"); value and confidence share one for the same
  // reason ("H/M"). The needs-input chip is deliberately omitted here — the
  // status dot on the same row already carries it.
  var TYPE_SHORT = { feature: 'FR', bug: 'BUG' };
  var READY_SHORT = { 'needs-shaping': 'shape', 'needs-spec': 'spec', 'needs-rationale': 'rationale' };
  // Two spellings of "this is fine" live in the store. Both stay silent.
  var READY_OK = { 'ready': 1, 'shovel-ready': 1 };
  // Last touch: the newest of updated / closed / created. Closed rows sort by
  // this and must DISPLAY it too, or the list looks mis-ordered — a ticket
  // reopened and re-closed an hour ago showed its original close time.
  function touchedAt(it) {
    return Math.max(Date.parse((it && it.updated_at) || 0) || 0,
                    Date.parse((it && it.closed_at) || 0) || 0,
                    Date.parse((it && it.created_at) || 0) || 0);
  }

  function ticketChips(it) {
    var c = [];
    if (it.needs_input && it.block_kind === 'rationale') {
      c.push('<span class="q2-tchip is-gated" title="Product-gate pitch awaiting decision">GATE</span>');
    } else {
      var att = attentionOf(it);
      if (att && !att.owner) {
        c.push('<span class="q2-tchip q2-att is-att-' + esc(att.tone) + '" data-attention="' + esc(att.key) + '"'
          + ' title="' + esc(att.title) + '">' + esc(att.label) + '</span>');
      }
    }
    if (it.type) {
      // Colour carries the TYPE only. Tinting the same chip by priority as
      // well meant a p0 bug and a p0 feature looked identical, which defeats
      // the point of the chip; the priority is right there in the text.
      var label = TYPE_SHORT[it.type] || it.type;
      c.push('<span class="q2-tchip is-type-' + esc(it.type) + '"'
        + ' title="' + esc(it.priority ? it.type + ' / ' + it.priority : it.type) + '">'
        + esc(it.priority ? label + '/' + it.priority : label) + '</span>');
    } else if (it.priority) {
      c.push('<span class="q2-tchip is-prio-' + esc(it.priority) + '" title="priority">'
        + esc(it.priority) + '</span>');
    }
    // Readiness only shows when it is a problem. The store carries BOTH
    // "ready" (192 tickets) and "shovel-ready" (12) for the same idea, so
    // filtering one still left the chip on most rows. Anything that is not a
    // problem is silent; absence means ready.
    if (it.readiness && !READY_OK[it.readiness]) {
      c.push('<span class="q2-tchip is-unready" title="readiness: ' + esc(it.readiness) + '">'
        + esc(READY_SHORT[it.readiness] || it.readiness) + '</span>');
    }
    if (it.value || it.confidence) {
      c.push('<span class="q2-tchip is-vc" title="value / confidence">'
        + esc(it.value || '-') + '/' + esc(it.confidence || '-') + '</span>');
    }
    return c.length ? '<span class="q2-tchips">' + c.join('') + '</span>' : '';
  }

  // GitHub-backed queues stamp the issue's labels on every item
  // (wt's github backend `github_labels`). The watchtower:* names are
  // queue plumbing (membership, in-progress, run flags), not user-facing
  // labels, so they stay off both surfaces. A queue can override its
  // membership label (`wt config --queue-label`); the backend reports the
  // effective one as `watchtower_label`, so hide that too.
  function ghLabels(it) {
    var member = typeof it.watchtower_label === 'string' ? it.watchtower_label : '';
    return (Array.isArray(it.github_labels) ? it.github_labels : [])
      .filter(function (l) {
        return typeof l === 'string' && l && l.indexOf('watchtower:') !== 0 && l !== member;
      });
  }

  function ghLabelChip(l) {
    return '<span class="q2-gh-label" title="GitHub label: ' + esc(l) + '">' + esc(l) + '</span>';
  }

  // ── WatchTower stage pipeline (CCC-1236) ─────────────────────────────────
  // The server attaches `stages` (ccc_server/ticket_stages.py) to any ticket
  // with gates or a plan: only the stages that ticket really has, which one
  // it is in, who runs it and since when, and loop counts read from
  // WatchTower's own events. Nothing is re-derived here; this only draws it.
  var STAGE_ORDER = ['plan', 'plan_review', 'build', 'checks', 'verify', 'review'];
  var STAGE_WORD = {
    plan: 'planning', plan_review: 'plan review', build: 'building',
    checks: 'checks', verify: 'verifying', review: 'review',
  };
  var STATE_WORD = { done: 'done', current: 'now', failed: 'failed', skipped: 'skipped', pending: 'not yet' };

  function stagesOf(it) {
    var sp = it && it.stages;
    return (sp && Array.isArray(sp.stages) && sp.stages.length) ? sp : null;
  }

  function stageStuckSeconds(it) {
    var k = projectKey(it && it.project);
    var row = (state.queues || []).filter(function (q) { return projectKey(q.queue) === k; })[0];
    return (row && row.stage_stuck_s) || 600;
  }

  // Minutes resolution: rows repaint every poll, and a seconds counter would
  // change the row html on every one of them.
  function fmtStageAge(ms) {
    var m = Math.floor(Math.max(0, ms) / 60000);
    if (m < 1) return '<1m';
    if (m < 60) return m + 'm';
    if (m < 1440) return Math.floor(m / 60) + 'h ' + (m % 60) + 'm';
    return Math.floor(m / 1440) + 'd';
  }

  function stageAgeMs(sp) {
    var t = Date.parse((sp && sp.since) || '');
    return t ? Math.max(0, Date.now() - t) : 0;
  }

  // Stuck at stage: in the same not-closed stage longer than the queue's
  // stuck threshold (the same no-progress window WatchTower health uses).
  function stageStuck(it, sp) {
    if (!sp || sp.queued || sp.current === 'closed' || statusOf(it) === 'closed') return false;
    return stageAgeMs(sp) > stageStuckSeconds(it) * 1000;
  }

  function stageRunner(s) {
    if (!s || !(s.engine || s.model)) return '';
    return [s.engine, shortModel(s.model)].filter(Boolean).join(' ');
  }

  function currentStage(sp) {
    return (sp.stages || []).filter(function (s) { return s.key === sp.current; })[0] || null;
  }

  // "Verify: codex gpt-6.1-sol · 12m". The age is dropped once closed.
  function stageNowText(it, sp, withRunner) {
    var cur = currentStage(sp);
    if (!cur) return '';
    if (sp.current === 'closed') return 'Closed';
    var runner = withRunner ? stageRunner(cur) : '';
    var age = sp.since ? fmtStageAge(stageAgeMs(sp)) : '';
    return cur.label + (runner ? ': ' + runner : '') + (age ? ' · ' + age : '');
  }

  function stageStripHtml(sp, full) {
    return '<span class="q2-stages' + (full ? ' is-full' : '') + '">'
      + (sp.stages || []).map(function (s) {
        var tip = s.label + ': ' + (STATE_WORD[s.state] || s.state)
          + (stageRunner(s) ? ' (' + (s.role ? s.role.replace('_', ' ') + ', ' : '') + stageRunner(s) + ')' : '')
          + (s.detail ? ' — ' + s.detail : '');
        return '<span class="q2-stage is-' + esc(s.state) + '" data-stage="' + esc(s.key) + '"'
          + ' title="' + esc(tip) + '">'
          + '<span class="q2-stage-pip" aria-hidden="true"></span>'
          + (full ? '<span class="q2-stage-label">' + esc(s.label) + '</span>' : '')
          + '</span>';
      }).join('')
      + '</span>';
  }

  // Detail pane: the full strip, what is running now, loops, floor routing,
  // why it is not moving, and the plan/verdict/check evidence.
  function stagePanelHtml(item) {
    var sp = stagesOf(item);
    if (!sp) return '';
    var sessions = sp.sessions || {};
    var cur = currentStage(sp);
    var stuck = stageStuck(item, sp);
    var lines = [];
    if (sp.queued) {
      lines.push('<div class="q2-stage-now"><b>Queued</b> <span class="q2-dim">waiting for a worker; next: '
        + esc(cur ? cur.label : '') + (stageRunner(cur) ? ' on ' + esc(stageRunner(cur)) : '') + '</span></div>');
    } else if (cur && sp.current !== 'closed') {
      lines.push('<div class="q2-stage-now' + (stuck ? ' is-stuck' : '') + '">'
        + '<b>' + esc(cur.label) + '</b>'
        + (stageRunner(cur) ? ' <span class="q2-dim">' + esc((cur.role || '').replace('_', ' ')) + '</span> '
          + '<span class="q2-mono">' + esc(stageRunner(cur)) + '</span>' : '')
        + (sp.since ? ' <span class="q2-dim" title="' + esc(sp.since) + '">for ' + esc(fmtStageAge(stageAgeMs(sp))) + '</span>' : '')
        + (stuck ? ' <span class="q2-stage-stuck">stuck at this stage</span>' : '')
        + (sessions[sp.current] ? ' ' + sessionBtn(sessions[sp.current], 'open ' + (cur.role || 'session').replace('_', ' ')) : '')
        + '</div>');
    }
    if (sp.floor_routed) {
      lines.push('<div class="q2-stage-note">Routed to <span class="q2-mono">' + esc(sp.floor_routed) + '</span> (floor)</div>');
    }
    (sp.loops || []).forEach(function (l) {
      lines.push('<div class="q2-stage-note is-loop">↻ ' + esc(l.text) + '</div>');
    });
    (sp.waiting || []).forEach(function (w) {
      lines.push('<div class="q2-stage-note is-waiting">' + esc(w.text) + '</div>');
    });
    // Per-stage sessions (planner / plan reviewer / builder / verifier).
    var links = (sp.stages || []).filter(function (s) {
      return sessions[s.key] && s.key !== sp.current;
    }).map(function (s) { return sessionBtn(sessions[s.key], s.label); });
    if (links.length) lines.push('<div class="q2-stage-links"><span class="q2-dim">transcripts</span> ' + links.join(' ') + '</div>');

    var plan = (item.plan && typeof item.plan === 'object') ? item.plan : null;
    var evidence = '';
    if (plan && plan.text) {
      evidence += '<details class="q2-stage-ev"' + (sp.current === 'plan_review' ? ' open' : '') + '>'
        + '<summary>Plan' + (plan.round > 1 ? ' (round ' + esc(plan.round) + ')' : '') + '</summary>'
        + (window.CCCTicketProse ? window.CCCTicketProse.render(plan.text) : '<pre class="q2-pre">' + esc(plan.text) + '</pre>')
        + '</details>';
    }
    (plan && Array.isArray(plan.reviews) ? plan.reviews : []).forEach(function (r) {
      evidence += '<div class="q2-stage-verdict ' + (r.accepted ? 'is-pass' : 'is-fail') + '">'
        + '<b>Plan review round ' + esc(r.round || 1) + ': ' + (r.accepted ? 'accepted' : 'rejected') + '</b>'
        + (r.reasons ? '<div class="q2-tl-note">' + esc(r.reasons) + '</div>' : '') + '</div>';
    });
    (Array.isArray(item.gate_results) ? item.gate_results : []).forEach(function (g) {
      if (!g || !g.gate) return;
      var isVerify = g.gate === 'verify';
      evidence += '<div class="q2-stage-verdict ' + (g.passed ? 'is-pass' : 'is-fail') + '">'
        + '<b>' + esc(isVerify ? 'Verify' : g.gate) + ': ' + (g.passed ? 'passed' : 'failed') + '</b>'
        + (g.model ? ' <span class="q2-mono">' + esc([g.engine, shortModel(g.model)].filter(Boolean).join(' ')) + '</span>' : '')
        + (g.exit_code != null && !isVerify ? ' <span class="q2-dim">exit ' + esc(g.exit_code) + (g.seconds != null ? ', ' + esc(g.seconds) + 's' : '') + '</span>' : '')
        + (g.output_tail ? '<pre class="q2-pre q2-stage-tail">' + esc(String(g.output_tail).slice(-1200)) + '</pre>' : '')
        + '</div>';
    });
    return '<section class="q2-sec q2-stage-panel"><div class="q2-sec-label">Stages</div>'
      + stageStripHtml(sp, true) + lines.join('') + evidence + '</section>';
  }

  function ticketRow(it) {
    var st = statusOf(it);
    var ref = it.ref || '';
    var attempt = closeAttempts.get(ref);
    var closing = attempt && attempt.pending;
    var title = titleOf(it).split('\n')[0];
    var att = st !== 'closed' ? attentionOf(it) : null;
    // A blocked worker has already left, and an answer in flight already
    // says whether a worker has it: who/what the ticket waits on is the
    // signal, not whether the claim that asked is still alive.
    var claimShown = (st === 'open' || st === 'in_progress')
      && !(att && (att.blocked || att.key === 'deferred' || att.tone === 'answer'));
    var stale = claimShown && isStaleClaim(it);
    var unverified = claimShown && isUnverifiedClaim(it);
    var unresolved = String(it.status) === 'closed' && unresolvedNotes(it).length > 0;
    // Same source the main dashboard uses: last touch, or close time once
    // closed. Rendered without the trailing " ago", as it is there.
    var ageSrc = st === 'closed'
      ? (new Date(touchedAt(it)).toISOString())
      : (it.updated_at || it.created_at);
    var age = relTime(ageSrc);
    // Only an idle, open ticket can be "run now": a closed one has nothing to
    // do and a live-claimed one is already being worked.
    var canRun = st !== 'closed' && !closing && !isLiveWip(it);
    // run_requested is its own state, distinct from plain "open": the ticket
    // is sitting idle until WatchTower's reconciler picks it up. Only surface
    // it where it can actually mean something (an idle, runnable row) --
    // and never over "needs input": a worker already read this ticket, hit
    // a question only a human can answer, and blocked on it. The stale run
    // request is still true but no longer the thing to tell someone; showing
    // "run requested" here reads as if nothing had happened yet.
    var queued = !closing && isRunQueued(it, att);
    // A block someone else must clear reads "waiting", never "needs input".
    var rowSt = (st === 'blocked' && att && !att.owner && att.key !== 'gate') ? 'waiting' : st;
    var dotTitle = closing ? 'Closing…' : unresolved ? 'closed, unresolved follow-up'
      : unverified ? 'claimed by ' + withMachine(it.claimed_by, it.claimed_machine) + ', liveness unverified'
      : (stale && st !== 'blocked') ? 'stale claim, no live worker is on this'
      : queued ? 'launching\u2026'
      : (st === 'blocked' && att) ? (att.owner ? statusLabel(st) : att.label)
      // A future defer is a scheduled check, not plain "open" work (CCC-244).
      : (att && att.key === 'deferred') ? att.label
      // An answer in flight (queued/sending) or received names that state, so
      // the status word never reads plain "in progress" over an amber chip.
      : (att && att.tone === 'answer') ? att.label
      : statusLabel(st);
    // Hover-only detail for the stale-claim dot: names the actual source
    // (workers.json + a liveness check) so "stale claim" isn't an opaque
    // label -- kept out of dotTitle since that string also renders as
    // visible row text via .q2-tstatus.
    var dotHoverTitle = (stale && st !== 'blocked' && !unresolved && !unverified)
      ? dotTitle + ' (source: claimed_by/claimed_session_id on this ticket matches no worker in '
        + 'workers.json whose process is still alive -- os.kill liveness check, per worker record)'
      : (att ? dotTitle + ' \u2014 ' + att.title : dotTitle);
    // GitHub labels ride on the row only when there is room: the container
    // shrinks below its content and clips instead of pushing the title or
    // the age/status signals off the row.
    var gh = ghLabels(it);
    var sp = stagesOf(it);
    // The stage text replaces the status word. Only the build stage belongs
    // to the claiming worker, so a stale/unverified claim still wins there;
    // in plan, verify or review the builder being gone is expected.
    var claimIssue = (stale && st !== 'blocked') || unverified;
    var stageText = (!closing && sp && !sp.queued && st !== 'closed' && !queued && !(claimIssue && sp.current === 'build')
        && !(att && att.tone === 'answer'))
      ? stageNowText(it, sp, true) : '';
    var stuckAtStage = sp ? stageStuck(it, sp) : false;
    return '<button type="button" class="q2-trow is-' + esc(rowSt)
      + (att ? ' is-att-' + esc(att.tone) : '')
      + (att && att.key === 'answer-working' ? ' is-att-working' : '')
      + (att && att.key === 'deferred' ? ' is-deferred' : '')
      + (stageText ? ' has-stage' : '')
      + (stuckAtStage ? ' is-stage-stuck' : '')
      + (ref === state.ref ? ' is-selected' : '')
      + (isNewTicket(ref) ? ' q2-new-ticket' : '')
      + (stale ? ' is-stale-claim' : '')
      + (unverified ? ' is-unverified-claim' : '')
      + (queued ? ' is-run-requested' : '')
      + (unresolved ? ' has-unresolved' : '') + '"'
      + ' data-q2-ref="' + esc(ref) + '">'
      + '<span class="q2-tref">' + esc(ref) + '</span>'
      + (state.viewAll ? '<span class="q2-tqueue" title="Queue">' + esc(it.project || 'unknown') + '</span>' : '')
      + ticketChips(it)
      + '<span class="q2-ttitle">' + esc(title) + '</span>'
      + (gh.length
          ? '<span class="q2-tgh" title="GitHub labels: ' + esc(gh.join(', ')) + '">'
            + gh.map(ghLabelChip).join('') + '</span>'
          : '')
      // Age then dot: the status marker sits to the RIGHT of the age, matching
      // the main dashboard's .fq-row-signals order.
      + '<span class="q2-tsignals">'
      + (sp ? stageStripHtml(sp, false) : '')
      + '<span class="q2-tage" title="' + esc(ageSrc || '') + '">' + esc(age) + '</span>'
      + (canRun
          ? '<span class="q2-tdot-wrap' + (queued ? ' is-queued' : '') + '"'
            + ' data-q2-run="' + esc(ref) + '" data-q2-queued="' + (queued ? '1' : '0') + '"'
            + ' role="button" tabindex="0"'
            + ' title="' + esc(queued ? 'Launching\u2026 - click to cancel' : dotHoverTitle + ' - click to run now') + '">'
            + '<span class="q2-tdot" aria-hidden="true"></span>'
            + (queued ? ICON_TINY_STOP : ICON_TINY_PLAY)
            + '</span>'
          : '<span class="q2-tdot" title="' + esc(dotHoverTitle) + '" aria-label="' + esc(dotHoverTitle) + '"></span>')
      + '<span class="q2-tstatus"' + (stageText ? ' title="' + esc(stageText + (stuckAtStage ? ' (stuck at this stage)' : '')) + '"' : '') + '>'
      + esc(stageText || dotTitle) + '</span>'
      + '</span>'
      + '</button>';
  }

  // Queue header (CCC-1236): per-stage counts plus the non-builder role
  // models (the builder is the engine/model spec right before it). Role
  // models come from /api/queue/roles (WatchTower's role_table, CCC-1235),
  // fetched once a minute per queue, and only show once the queue actually
  // runs staged tickets or has a role pinned.
  var ROLE_TTL_MS = 60000;
  var rolesByQueue = {};
  var ROLE_SHORT = { planner: 'plan', plan_reviewer: 'plan review', verifier: 'verify' };

  function queueRoles(queue) {
    var k = projectKey(queue);
    var ent = rolesByQueue[k];
    if (!ent || (Date.now() - ent.ts > ROLE_TTL_MS && !ent.loading)) {
      rolesByQueue[k] = ent = { ts: Date.now(), roles: ent ? ent.roles : null, loading: true };
      getJson('/api/queue/roles?queue=' + encodeURIComponent(queue)).then(function (d) {
        ent.roles = (d && d.available && Array.isArray(d.roles)) ? d.roles : [];
      }).catch(function () {
        ent.roles = ent.roles || [];
      }).then(function () {
        ent.loading = false;
        ent.ts = Date.now();
        if (projectKey(state.queue) === k) renderTickets({ force: true });
      });
    }
    return ent.roles || [];
  }

  function queueStageHeaderHtml(queue) {
    if (!queue) return '';
    var f = queueFacts()[projectKey(queue)] || {};
    var c = countParts(f, 0, []);
    var roles = queueRoles(queue).filter(function (r) { return ROLE_SHORT[r.role]; });
    var staged = !!(f.stages && Object.keys(f.stages).length);
    var pinned = roles.some(function (r) { return r.source === 'queue'; });
    var roleHtml = (staged || pinned) ? roles.map(function (r) {
      var runner = [r.engine, shortModel(r.model)].filter(Boolean).join(' ');
      return '<span class="q2-role" title="' + esc((r.label || r.role) + ': ' + (runner || 'unresolved')
          + ' (' + (r.source || 'default') + ') - change in Queue settings') + '">'
        + '<span class="q2-dim">' + esc(ROLE_SHORT[r.role]) + '</span> ' + esc(runner || '?') + '</span>';
    }).join('') : '';
    if (!c.stages && !roleHtml) return '';
    return '<div class="q2-stage-head">'
      + (c.stages ? '<span class="q2-stage-head-counts">' + c.stages + '</span>' : '')
      + (roleHtml ? '<span class="q2-stage-head-roles">' + roleHtml + '</span>' : '')
      + '</div>';
  }

  function renderTickets(opts) {
    var host = $('q2Tickets');
    if (!host) return;
    if (!host._q2TouchWired) {
      host._q2TouchWired = true;
      host.addEventListener('touchstart', noteTicketsListTouchActivity, { passive: true });
    }
    // Poll-driven calls (no opts.force) back off while a touch is in flight
    // on the list — see TICKETS_TOUCH_QUIET_MS above. User-initiated calls
    // (selecting a ticket, toggling closed, searching, ...) pass force:true
    // and always paint immediately.
    if (!(opts && opts.force) && isTicketsListTouchActive()) return;

    $('q2TicketsTitle').textContent = state.viewAll ? 'All queues' : (state.queue || 'Tickets');
    if (state.viewAll && state.loaded === false) {
      host.innerHTML = '<div class="q2-empty">Loading tickets…</div>';
      return;
    }
    var closedBtn = $('q2ClosedBtn');
    var newTicketBtn = $('q2NewTicketBtn');
    var settingsBtn = $('q2QueueSettingsBtn');
    var editPromptBtn = $('q2EditPromptBtn');
    if (newTicketBtn) newTicketBtn.hidden = state.viewAll;
    if (settingsBtn) settingsBtn.hidden = state.viewAll;
    var dupBtn = $('q2DuplicateQueueBtn');
    if (dupBtn) dupBtn.hidden = state.viewAll;
    if (editPromptBtn) editPromptBtn.hidden = state.viewAll;
    if (closedBtn) {
      closedBtn.hidden = state.viewAll;
      closedBtn.setAttribute('aria-pressed', state.showClosed ? 'true' : 'false');
      closedBtn.textContent = state.showClosed ? 'Hide closed' : 'Show closed';
    }

    if (!state.viewAll && !state.queue) {
      host.innerHTML = '<div class="q2-empty">Pick a queue on the left.</div>';
      $('q2TicketCount').textContent = '';
      return;
    }

    var mine = state.viewAll ? (state.items || []).slice() : itemsForQueue(state.queue);
    var needle = state.search.trim().toLowerCase();
    if (needle) {
      mine = mine.filter(function (it) {
        return (String(it.ref || '') + ' ' + String(it.project || '') + ' ' + titleOf(it)).toLowerCase().indexOf(needle) !== -1;
      });
    }

    var openish = mine.filter(function (it) { return statusOf(it) !== 'closed'; });
    var closed = mine.filter(function (it) { return statusOf(it) === 'closed'; });

    // Same comparator as the main dashboard (static/app.js:35581): operational
    // bucket first, then open rows by priority and oldest-first (engine order),
    // everything else newest-first.
    function bySameOrderAsMainCcc(a, b) {
      var deferred = window.QueueAttention ? window.QueueAttention.compareDeferred(a, b) : 0;
      if (deferred) return deferred;
      var bucket = operationalBucket(a) - operationalBucket(b);
      if (bucket) return bucket;
      if (statusOf(a) === 'open') {
        var p = prioRank(a) - prioRank(b);
        if (p) return p;
        return (a.number || 0) - (b.number || 0);
      }
      return (b.number || 0) - (a.number || 0);
    }
    if (state.viewAll) {
      openish.sort(function (a, b) {
        var deferred = window.QueueAttention ? window.QueueAttention.compareDeferred(a, b) : 0;
        return deferred || touchedAt(b) - touchedAt(a);
      });
    } else {
      openish.sort(bySameOrderAsMainCcc);
    }
    // Closed rows sort by last TOUCH, not by ref number. Ticket ids are
    // creation order, so a ticket reopened and re-closed an hour ago sank to
    // wherever it was filed (CCC-625 landed 37 rows down despite being the
    // most recently touched ticket in the queue). The row's age column shows
    // the same value, so the order it implies is the order you see.
    closed.sort(function (a, b) { return touchedAt(b) - touchedAt(a); });
    var recentClosedCutoff = Date.now() - RECENT_CLOSED_WINDOW_MS;
    function isRecentClosed(it) { return touchedAt(it) >= recentClosedCutoff; }
    // A closed-unresolved follow-up is a signal someone still needs to act on,
    // so it stays visible under "Hide closed" even once it ages out of the
    // 12h recent window - the 12h cutoff is about noise reduction, not about
    // hiding open follow-up work.
    var recentClosed = closed.filter(function (it) { return isRecentClosed(it) || unresolvedNotes(it).length > 0; });

    // Same counts renderer as the queue rows. Derived from the rows actually on
    // screen (so it honours the search filter) but split by the same statuses,
    // rather than lumping blocked and in-progress under "open".
    // The counts moved to the diagram below. This slot carries the queue's
    // worker configuration instead: engine, model and effort are always all
    // three shown, because "which of them is unset" is itself the answer when
    // a queue runs differently from how you remember configuring it.
    var qk = projectKey(state.queue);
    var cfg = (state.configs || {})[qk] || {};
    var own = (state.configsOwn || {})[qk] || {};
    // A value inherited from the wt defaults is shown dimmed, exactly like an
    // unset one — because it IS unset on this queue. Rendering the inherited
    // engine at full weight while the inherited model read "default model" was
    // the same fact told two different ways.
    function specPart(field, fallback) {
      var v = cfg[field];
      var isOwn = own[field] != null && own[field] !== '';
      return '<button type="button" class="q2-spec-v' + (isOwn ? '' : ' is-inherited') + '"'
        + ' data-q2-cfg-open="' + esc(field) + '"'
        + ' title="' + esc(field + ': ' + (v || 'unset')
            + (isOwn ? ' (set on this queue)' : ' (inherited default)') + ' - click to edit') + '">'
        + esc(v || fallback) + '</button>';
    }
    $('q2TicketCount').innerHTML = state.viewAll
      ? '<span class="q2-spec">' + openish.length + ' non-closed &middot; '
        + (state.workers || []).length + ' live workers</span>'
      : '<span class="q2-spec">'
      + specPart('engine', 'default engine')
      + '<span class="q2-spec-sep">&middot;</span>' + specPart('model', 'default model')
      + '<span class="q2-spec-sep">&middot;</span>' + specPart('effort', 'default effort')
      + '<button type="button" class="q2-spec-n" data-q2-cfg-open="desired_workers"'
      + ' title="Desired workers - click to edit">&times;'
      + esc(String(cfg.desired_workers != null ? cfg.desired_workers : 1)) + '</button>'
      + '</span>';

    if (!openish.length && !(state.showClosed ? closed.length : recentClosed.length)) {
      host.innerHTML = '<div class="q2-empty">'
        + '<div class="q2-empty-title">'
        + (needle ? 'No match' : (state.viewAll ? 'All queues are clear' : (closed.length ? 'All clear in ' + esc(state.queue) : 'No tickets in ' + esc(state.queue))) )
        + '</div>'
        + (closed.length && !needle && !state.viewAll ? 'Every ticket here is closed. Use Show closed to review them.' : '')
        + '</div>';
      return;
    }

    var shownClosed = state.viewAll ? [] : (state.showClosed
      ? closed.slice(0, state.closedCap)
      : pickShownClosed(closed, function (it) {
          return isRecentClosed(it) || unresolvedNotes(it).length > 0;
        }, state.closedCap));
    var html = (state.viewAll ? '' : queueStageHeaderHtml(state.queue))
      + openish.map(ticketRow).join('');
    if (shownClosed.length) {
      // Once the recent view has been expanded past its 12h window the label
      // stops being accurate — switch to the plain "Closed" count form.
      var expanded = state.showClosed || state.closedCap > CLOSED_CAP;
      var label = expanded
        ? 'Closed' + (closed.length > shownClosed.length
          ? ' (newest ' + shownClosed.length + ' of ' + closed.length + ')' : '')
        : 'Recent closed · last 12h';
      html += '<div class="q2-group-label">' + esc(label) + '</div>' + shownClosed.map(ticketRow).join('');
      if (closed.length > shownClosed.length) {
        html += '<button type="button" class="q2-more-btn" data-q2-more>Show '
          + Math.min(CLOSED_CAP, closed.length - shownClosed.length)
          + ' more closed &middot; ' + (closed.length - shownClosed.length) + ' left</button>';
      }
    }
    host.innerHTML = html;
  }

  // ── render: column 3, ticket detail ──────────────────────────────────────
  // Long ticket notes are prose, not one enormous heading. Keep the opening
  // sentence prominent and the rest at body weight. Splits only on a real
  // terminator followed by whitespace, so a note that wraps mid-clause is not
  // cut in half (same rule as splitFirstSentence in app.js:2041).
  function splitFirstSentence(text) {
    if (!text) return ['', ''];
    var s = String(text).trim();
    var m = s.match(/^([\s\S]*?[.!?])\s+([\s\S]+)$/);
    if (!m) return [s, ''];
    return [m[1].trim(), m[2].trim()];
  }

  function resList(v) {
    var arr = Array.isArray(v) ? v.filter(Boolean) : (v ? [v] : []);
    if (!arr.length) return '';
    if (arr.length === 1) return esc(String(arr[0]));
    return arr.map(function (x) { return '<div>' + esc(String(x)) + '</div>'; }).join('');
  }

  // A close event carries the worker's own account of what it did. Flattening
  // that to one blob loses the distinction that matters most: what was fixed
  // versus what was explicitly NOT.
  function resolutionHtml(resolution, ref) {
    var res = (resolution && typeof resolution === 'object') ? resolution : {};
    var rows = [
      ['Summary', res.summary, ''],
      ['Caveat', res.caveats || res.caveat, 'is-caveat', 'caveats'],
      ['Follow-up', res.follow_ups || res.follow_up, '', 'follow_ups'],
      ['Unresolved', res.unresolved, 'is-unresolved', 'unresolved'],
    ].filter(function (r) { return resList(r[1]); });
    if (!rows.length) return '';
    return '<div class="q2-res">' + rows.map(function (r) {
      var content = resList(r[1]);
      if (r[3] && Array.isArray(res[r[3]])) {
        content = res[r[3]].map(function (value, index) {
          if (!value) return '';
          var acked = resolutionAcked(res, r[3], index);
          var label = acked ? 'Undo acknowledgment' : 'Acknowledge';
          return '<div class="q2-res-entry' + (acked ? ' is-acked' : '') + '">'
            + '<span class="q2-res-text">' + esc(String(value)) + '</span>'
            + (ref ? '<button type="button" class="q2-linkbtn q2-res-ack"'
              + ' data-q2-ack="' + esc(ref) + '" data-q2-ack-field="' + r[3] + '"'
              + ' data-q2-ack-index="' + index + '" data-q2-ack-undo="' + (acked ? '1' : '0') + '"'
              + ' aria-label="' + label + ' ' + r[0].toLowerCase() + ' ' + (index + 1) + '"'
              + ' title="' + label + ' (keeps the original note)">'
              + (acked ? '↺ Acked' : '✓ Acknowledge') + '</button>' : '') + '</div>';
        }).join('');
      }
      return '<div class="q2-res-row ' + r[2] + '">'
        + '<span class="q2-res-k">' + esc(r[0]) + '</span>'
        + '<div class="q2-res-v">' + content + '</div></div>';
    }).join('') + '</div>';
  }

  // Worker/session label prefixed with the machine tag WatchTower stamps on
  // worker events (by.machine / item.claimed_machine) — "host-app-a1b2". The
  // tag rides as its own field so claim matching still sees the bare id; a
  // label that already carries it isn't double-prefixed.
  function withMachine(worker, machine) {
    var w = String(worker || '');
    var m = String(machine || '');
    return (m && w && w.indexOf(m + '-') !== 0) ? m + '-' + w : w;
  }

  function sessionBtn(sid, label) {
    if (!sid) return '';
    // Must match the ccc_popout=conversation&conv= link built elsewhere in
    // this file (renderConvPane) and in app.js -- a bare ?session= is not
    // read by any boot param (app.js only checks conv/conversation/
    // session_id), so the page ignored it and opened whatever conversation
    // was last selected instead of this one.
    // data-q2-open-parent: when Queues is hosted in the dashboard, a plain
    // click shows that session in the dashboard instead of a tab behind the
    // app frame. Modifier-clicks keep the new-tab popout (CCC-894).
    return '<a class="q2-linkbtn" target="_blank" rel="noopener"'
      + ' data-q2-open-parent="' + esc(sid) + '"'
      + ' href="/?ccc_popout=conversation&conv=' + encodeURIComponent(sid) + '"'
      + ' title="' + esc(sid) + '">' + esc(label) + ' &#8599;</a>';
  }

  function editFieldsHtml(fields) {
    var obj = (fields && typeof fields === 'object') ? fields : {};
    var keys = Object.keys(obj).sort();
    if (!keys.length) return '';
    return '<div class="q2-tl-fields">' + keys.map(function (k) {
      return '<div><span>' + esc(k) + '</span> ' + esc(String(obj[k])) + '</div>';
    }).join('') + '</div>';
  }

  function timelineHtml(item) {
    var tl = Array.isArray(item.timeline) ? item.timeline : [];
    if (!tl.length) return '<div class="q2-empty">No activity yet.</div>';
    var lastClose = -1;
    tl.forEach(function (ev, index) { if (ev.event === 'close') lastClose = index; });

    function head(label, ev) {
      var by = (ev && ev.by && typeof ev.by === 'object') ? ev.by : {};
      var actor = by.worker ? withMachine(by.worker, by.machine) : (by.kind || '');
      return '<span class="q2-tl-verb">' + esc(label) + '</span>'
        + (ev.at ? '<span class="q2-tl-time" title="' + esc(ev.at) + '">' + esc(relTime(ev.at)) + '</span>' : '')
        + (actor ? '<span class="q2-tl-who">' + esc(String(actor).slice(0, 26)) + '</span>' : '')
        + (by.session_id ? sessionBtn(by.session_id, 'open session') : '');
    }
    function evt(kind, headHtml, bodyHtml) {
      return '<div class="q2-tl-row is-' + esc(kind) + '">'
        + '<span class="q2-tl-dot" aria-hidden="true"></span>'
        + '<div class="q2-tl-main"><div class="q2-tl-head">' + headHtml + '</div>'
        + (bodyHtml || '') + '</div></div>';
    }
    function text(t, cls) {
      if (!t) return '';
      var body = window.CCCTicketProse ? window.CCCTicketProse.render(t) : esc(String(t));
      return '<div class="' + (cls || 'q2-tl-note') + '">' + body + '</div>';
    }

    var rows = tl.map(function (ev, index) {
      var type = String((ev && ev.event) || '');
      if (type === 'filed') {
        return evt('filed', head('Filed', ev)
          + (ev.source ? '<span class="q2-tl-meta">via ' + esc(ev.source) + '</span>' : ''),
          ev.project ? '<span class="q2-tl-tag">' + esc(ev.project) + '</span>' : '');
      }
      if (type === 'claim')    return evt('claim', head('Claimed', ev), '');
      if (type === 'progress') return evt('progress', head('Progress', ev), text(ev.text));
      // "Blocked" is the store's word; say what it means to a person.
      if (type === 'block')    return evt('block', head('Needs input', ev), text(ev.question, 'q2-tl-q'));
      if (type === 'answer')   return evt('answer', head('Answered', ev), text(ev.text, 'q2-tl-note is-answer'));
      if (type === 'comment')  return evt('comment', head('Comment', ev), text(ev.text));
      if (type === 'reopen')   return evt('reopen', head('Reopened', ev), text(ev.reason));
      if (type === 'close') {
        // Only the latest close uses live ack state. Previous close events
        // remain historical snapshots, including after a reopen/reclose.
        var live = item.status === 'closed' && index === lastClose && item.resolution;
        return evt('close', head('Closed', ev), resolutionHtml(
          live || ev.resolution, live ? item.ref : ''));
      }
      if (type === 'move') {
        var mv = [ev.from_ref, ev.to_ref].filter(Boolean).join(' → ');
        return evt('move', head('Moved', ev), text(mv));
      }
      if (type === 'edit')     return evt('edit', head('Edited', ev), editFieldsHtml(ev.fields));
      // WatchTower stage events (WT-5/6/11): plan, plan review, gates.
      if (type === 'plan_start')  return evt('stage', head('Planning started', ev), '');
      if (type === 'plan')        return evt('stage', head('Plan filed' + (ev.round > 1 ? ' (round ' + ev.round + ')' : ''), ev), text(ev.text));
      if (type === 'plan_review') return evt(ev.passed ? 'stage-pass' : 'stage-fail',
        head('Plan ' + (ev.passed ? 'accepted' : 'rejected') + (ev.round ? ' (round ' + ev.round + ')' : ''), ev), text(ev.text));
      if (type === 'plan_failed') return evt('stage-fail', head('Plan stage skipped', ev), text(ev.text));
      if (type === 'in_review')   return evt('stage', head(ev.reviewer === 'verify'
        ? 'Checks passed · verifying' : 'Awaiting review' + (ev.reviewer && ev.reviewer !== 'review' ? ' by ' + String(ev.reviewer).replace(/^review:/, '') : ''), ev), '');
      if (type === 'verify')      return evt(ev.passed ? 'stage-pass' : 'stage-fail', head('Verify ' + (ev.passed ? 'passed' : 'failed'), ev), text(ev.findings));
      if (type === 'accept')      return evt('stage-pass', head('Accepted', ev), '');
      if (type === 'gate_ack')    return evt('stage-pass', head('Acked', ev), text(ev.text));
      if (type === 'gate_nack')   return evt('stage-fail', head('Nacked', ev), text(ev.text));
      return evt('comment', head(type || 'Event', ev), text(ev.text));
    }).join('');

    // An open ticket has no terminal event, so the timeline would just stop
    // mid-story. Cap it with where the ticket actually stands.
    if (!item.closed_at) {
      var st = statusOf(item);
      // This row summarizes current status, not a new event — no one "opened"
      // it. Say so plainly for the unclaimed case, since "Open" alone reads
      // like an action someone just took.
      var verb = st === 'in_progress' ? 'In progress'
        : st === 'blocked' ? (function () {
            var a = attentionOf(item);
            return a && !a.owner && a.key !== 'gate' ? 'Blocked \u00b7 ' + a.label : 'Needs your input';
          })()
        : st === 'in_review' ? 'Closed by worker · awaits review by ' + reviewer(item)
        : 'Open · unclaimed';
      rows += evt('now', '<span class="q2-tl-verb" title="Current status, not a new event">' + esc(verb) + '</span>'
        + (item.claimed_by ? '<span class="q2-tl-who">' + esc(withMachine(item.claimed_by, item.claimed_machine).slice(0, 30)) + '</span>' : ''), '');
    }
    return '<div class="q2-tl">' + rows + '</div>';
  }

  // Editable chips replace the property dropdowns. The values are already
  // shown as chips at the top of the pane, so a second copy in a sidebar was
  // duplication; clicking the chip itself cycles it. Order matters: the empty
  // string is last so a chip can always be cleared.
  var CYCLES = {
    priority:   ['p0', 'p1', 'p2', 'p3', ''],
    type:       ['bug', 'feature', ''],
    value:      ['H', 'M', 'L', ''],
    confidence: ['H', 'M', 'L', ''],
    readiness:  ['shovel-ready', 'needs-spec', 'needs-shaping', ''],
  };
  function nextInCycle(field, current) {
    var list = CYCLES[field] || [''];
    var i = list.indexOf(String(current || ''));
    return list[(i + 1) % list.length];
  }
  function editChip(field, label, value, cls) {
    return '<button type="button" class="q2-chip q2-echip' + (cls ? ' ' + cls : '')
      + (value ? '' : ' is-unset') + '"'
      + ' data-q2-cycle="' + esc(field) + '" data-q2-val="' + esc(value || '') + '"'
      + ' title="' + esc(field + ': ' + (value || 'unset') + ' — click to change') + '">'
      + esc(label) + '</button>';
  }

  // Linked conversation (e.g. the client thread a digest ticket describes).
  // The server resolves it through the user's local queue-context providers;
  // fetched once per ref (renderDetail re-runs every 5s poll) and rendered
  // from this cache. state-free module locals on purpose: switching tickets
  // resets them.
  var convCtx = null; // { ref, status: 'loading'|'done'|'failed', data }
  function maybeLoadTicketContext(item) {
    if (!item || !item.ref || !window.CCCTicketProse) return;
    if (convCtx && convCtx.ref === item.ref) return;
    convCtx = { ref: item.ref, status: 'loading', data: null };
    fetch('/api/queue/context?ref=' + encodeURIComponent(item.ref), { cache: 'no-store' })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (!convCtx || convCtx.ref !== item.ref) return;
        convCtx = { ref: item.ref, status: 'done', data: d };
        renderDetail();
      })
      .catch(function () {
        if (convCtx && convCtx.ref === item.ref) convCtx.status = 'failed';
      });
  }
  function ticketContextHtml(item) {
    if (!window.CCCTicketProse || !convCtx || convCtx.ref !== item.ref) return '';
    if (convCtx.status !== 'done') return '';
    var d = convCtx.data;
    if (d && d.ok && d.transcript && Array.isArray(d.transcript.turns) && d.transcript.turns.length) {
      return '<section class="q2-sec"><div class="q2-sec-label">Linked conversation</div>'
        + window.CCCTicketProse.renderTranscript(d.transcript) + '</section>';
    }
    if (d && d.found && d.error) {
      return '<section class="q2-sec"><div class="q2-sec-label">Linked conversation</div>'
        + '<div class="tp-conv-status is-error">' + esc(d.error) + '</div></section>';
    }
    return '';
  }

  function renderDetail() {
    var host = $('q2Detail');
    if (!host) return;

    if (!state.ref) {
      var learnings = state.learnings;
      if (state.viewAll) {
        host.innerHTML = '<div class="q2-empty"><div class="q2-empty-title">All queues</div>'
          + 'Select a ticket to triage it across queues.</div>';
      } else if (!state.queue) {
        host.innerHTML = '<div class="q2-empty"><div class="q2-empty-title">No ticket selected</div>'
          + 'Pick a queue to see its learnings.</div>';
      } else if (!learnings && !state.learningsError) {
        host.innerHTML = '<div class="q2-empty">Loading queue learnings&hellip;</div>';
      } else if (state.learningsError) {
        host.innerHTML = '<div class="q2-empty"><div class="q2-empty-title">Queue learnings unavailable</div>'
          + esc(state.learningsError) + '</div>';
      } else {
        var path = learnings.path || '';
        host.innerHTML = '<div class="q2-detail-top q2-learnings">'
          + '<div class="q2-detail-head"><span class="q2-detail-ref">' + esc(state.queue) + '</span></div>'
          + '<h1 class="q2-detail-title">Queue learnings</h1>'
          + (learnings.exists
            ? '<pre class="q2-pre q2-learnings-body">' + esc(learnings.content || '') + '</pre>'
            : '<div class="q2-empty">No learnings file yet.<br><span class="q2-dim">'
              + esc(path) + '</span></div>')
          + '<button type="button" class="q2-btn q2-btn-primary q2-learnings-edit-btn" '
          + 'data-q2-learnings-open title="Open this learnings file in its default editor">Edit File</button>'
          + '</div>';
      }
      return;
    }

    var item = state.detail;
    if (!item || item.ref !== state.ref) {
      host.innerHTML = state.detailFailed
        ? '<div class="q2-empty"><div class="q2-empty-title">' + esc(state.ref) + ' unavailable</div>'
          + 'Not in the cached list and the live fetch failed &mdash; GitHub sync may be rate-limited. Try again in a minute.</div>'
        : '<div class="q2-empty">Loading ' + esc(state.ref) + '&hellip;</div>';
      return;
    }

    var st = statusOf(item);
    var closeAttempt = closeAttempts.get(item.ref);
    var parts = splitFirstSentence(titleOf(item));
    // _github_body is the full issue body; `text` can be a truncated copy.
    var prompt = String(item._github_body || item.text || '').trim();
    var showPrompt = !!prompt && prompt !== String(item.note || '').trim();
    maybeLoadTicketContext(item);
    var sid = sessionOf(item);
    var editCount = (Array.isArray(item.timeline) ? item.timeline : [])
      .filter(function (ev) { return ev && ev.event === 'edit'; }).length;
    var closed = st === 'closed';
    var runQueued = isRunQueued(item);
    var runRequested = !closed && !isLiveWip(item) && !!item.run_requested;
    // GitHub-backed queues sync tickets read-only: run/answer/comment/close/
    // reopen all 404 with "not found in the local queue store" (see
    // _uxq_not_found_error server-side), which read as an unexplained
    // failure. Gate the write UI up front instead of letting the user
    // click into a dead end (CCC-759).
    var githubBacked = String(item.source || '') === 'github' || !!item.github_repo;

    // Everything editable lives on one chip row, next to the read-only state.
    // GitHub labels are read-only (they live on the issue) but belong here
    // too: this row is the ticket's identity summary in the details view.
    var gh = ghLabels(item);
    var chips = ''
      + '<span class="q2-status is-' + esc(st === 'blocked' && !blockedOnOwner(item) ? 'waiting' : st) + (runQueued ? ' is-run-requested' : '') + '">'
      + esc(runQueued ? 'launching\u2026' : statusLabel(st === 'blocked' && !blockedOnOwner(item) ? 'waiting' : st)) + '</span>'
      + (function () {
          var a = attentionOf(item);
          return a && !a.owner && a.key !== 'gate'
            ? '<span class="q2-chip q2-att is-att-' + esc(a.tone) + '" data-attention="' + esc(a.key) + '" title="' + esc(a.title) + '">' + esc(a.label) + '</span>'
            : '';
        })()
      + (item.lane ? '<span class="q2-chip is-lane">' + esc(item.lane) + '</span>' : '')
      + gh.map(ghLabelChip).join('')
      + editChip('type', item.type ? (TYPE_SHORT[item.type] || item.type) : 'type?',
                 item.type, item.type ? 'is-type-' + item.type : '')
      + editChip('priority', item.priority || 'prio?', item.priority,
                 item.priority ? 'is-prio-' + item.priority : '')
      + editChip('readiness', item.readiness ? (READY_SHORT[item.readiness] || 'ready') : 'ready?',
                 item.readiness, (item.readiness && !READY_OK[item.readiness]) ? 'is-unready' : '')
      + editChip('value', 'V:' + (item.value || '-'), item.value)
      + editChip('confidence', 'C:' + (item.confidence || '-'), item.confidence);

    // One toolbar, not four buried sections. Each write action arms an inline
    // form rather than living permanently expanded at the bottom of the pane.
    function act(k, label, cls) {
      return '<button type="button" class="q2-btn' + (cls ? ' ' + cls : '')
        + (state.arm === k ? ' is-armed' : '') + '" data-q2-arm="' + esc(k) + '">'
        + esc(label) + '</button>';
    }
    // GitHub-backed queues used to be read-only here (CCC-759) because the
    // write endpoints 404'd against the local store. WatchTower's GitHub
    // backend now implements close/reopen/mark_runnable for real (it shells
    // to `gh issue close/reopen/edit`), so gate on nothing here — every
    // action below already round-trips through `_q`, which dispatches to the
    // right backend server-side. Only the info line changes for GitHub.
    var toolbar = '<div class="q2-actions">'
      + (closed ? act('reopen', 'Reopen') : '')
      + (githubBacked
          ? '<span class="q2-dim">Synced from GitHub.'
            + (item.url ? ' <a class="q2-linklike" href="' + esc(item.url) + '" target="_blank" rel="noopener">Open on GitHub &#8599;</a>' : '')
            + '</span>'
          : '')
      + '<span class="q2-spacer"></span>'
      + '<button type="button" class="q2-btn" data-q2-act="latest">Latest activity</button>'
      + '<button type="button" class="q2-btn" data-q2-act="copy">Copy prompt</button>'
      + '</div>';

    // Close and reopen stay armed: they are terminal and want a deliberate
    // press. Answer and comment do NOT — they are the two things you come to a
    // ticket to do, and hiding them behind a button made the ticket read-only
    // until you found the toolbar.
    var FORMS = {
      close_completed:    ['Resolution summary (optional)', 'Mark as completed', 'close_completed'],
      close_not_relevant: ['Reason (optional)', 'Mark as not relevant', 'close_not_relevant'],
      reopen:              ['Reason for reopening (optional)', 'Reopen ticket', 'reopen'],
      review_reject:       ['What must change before this can be accepted?', 'Reject', 'review_reject'],
    };
    function armedForm(key) {
      var spec = FORMS[key];
      if (state.arm !== key || !spec) return '';
      return '<section class="q2-sec q2-armed">'
        + '<textarea class="q2-input" data-q2-input="' + esc(spec[2]) + '" rows="2" autofocus'
        + ' placeholder="' + esc(spec[0]) + '" aria-label="' + esc(spec[1]) + '">'
        + (closeAttempt && closeAttempt.act === key ? esc(closeAttempt.draft) : '') + '</textarea>'
        + '<div class="q2-actrow">'
        + '<button type="button" class="q2-btn" data-q2-arm="">Cancel</button>'
        + '<button type="button" class="q2-btn q2-btn-primary" data-q2-act="' + esc(spec[2]) + '">'
        + esc(spec[1]) + '</button></div></section>';
    }
    var reopenFormHtml = armedForm('reopen');
    // Resolution actions live below the full prompt, not buried in the
    // toolbar: this is where you land after reading what the ticket asks
    // for, so "what do I do with this" and "here's the answer" are adjacent.
    // Close is split into two outcomes (completed vs not relevant) because a
    // single generic "Close" button couldn't tell the difference later when
    // triaging a queue's history. Run now stays a one-click action — it
    // doesn't need a comment, it needs to happen now.
    var inReview = st === 'in_review';
    var reviewActionsHtml = !inReview ? '' :
      '<section class="q2-sec q2-resolve-actions q2-review-actions">'
      + '<div class="q2-resolve-row">'
      + '<span class="q2-dim">Closed by its worker; waiting on review by ' + esc(reviewer(item))
      + (item.accept ? '. Accept when: ' + esc(item.accept) : '') + '</span>'
      + '</div>'
      + '<div class="q2-resolve-row">'
      + '<button type="button" class="q2-btn q2-btn-primary" data-q2-act="review_accept"'
      + ' title="Close it and unblock its dependents">Accept</button>'
      + '<button type="button" class="q2-btn' + (state.arm === 'review_reject' ? ' is-armed' : '') + '"'
      + ' data-q2-arm="review_reject" title="Back to open with your reason; its worker resumes">Reject</button>'
      + '</div>'
      + armedForm('review_reject')
      + '</section>';
    var resolveActionsHtml = closeAttempt && closeAttempt.pending
      ? '<section class="q2-sec" role="status">Closing in the background…</section>'
      : inReview ? reviewActionsHtml : closed ? '' :
      '<section class="q2-sec q2-resolve-actions">'
      + (closeAttempt ? '<div class="q2-dim" role="status">' + esc(closeAttempt.message) + '</div>' : '')
      + '<div class="q2-resolve-row">'
      + '<button type="button" class="q2-btn' + (state.arm === 'close_completed' ? ' is-armed' : '') + '"'
      + ' data-q2-arm="close_completed">Close as completed</button>'
      + '<button type="button" class="q2-btn' + (state.arm === 'close_not_relevant' ? ' is-armed' : '') + '"'
      + ' data-q2-arm="close_not_relevant">Close as not relevant</button>'
      + '<button type="button" class="q2-btn' + (runRequested ? ' is-armed' : '') + '"'
      + ' data-q2-act="run" title="' + (runRequested
          ? 'Run requested. Click to cancel.'
          : 'Ask WatchTower to run this ticket next.') + '">'
      + (runRequested ? (runQueued ? '&#9632; Queued' : '&#9632; Run requested') : '&#9654; Run now') + '</button>'
      + '</div>'
      + armedForm('close_completed')
      + armedForm('close_not_relevant')
      + '</section>';

    // What the ticket is running ON, resolved from the live worker roster we
    // already poll. Only a claimed ticket with a still-live worker can answer
    // this: a closed one is not "no engine", it is a record we never kept, so
    // the bit is labelled "running on" and simply absent otherwise.
    var runner = (state.workers || []).filter(function (w) {
      return workerMatchesItem(w, item);
    })[0];
    var runnerSpec = runner ? workerSpecFields(runner).filter(Boolean).join(' · ') : '';

    // Assignment and origin: one compact strip at the very bottom, replacing
    // the fixed sidebar. It is reference data, not something you act on.
    var metaBits = [
      item.claimed_by ? 'worker <span class="q2-mono">' + esc(String(item.claimed_by).slice(0, 26)) + '</span>' : '',
      runnerSpec ? (closed ? 'ran on ' : 'running on ')
        + '<span class="q2-mono" title="' + esc(workerSpecTitle(runner)) + '">'
        + esc(runnerSpec) + '</span>' : '',
      sid ? 'session ' + sessionBtn(sid, 'open in CCC') : '',
      item.claimed_at ? 'claimed ' + esc(relTime(item.claimed_at)) : '',
      item.closed_at ? 'closed ' + esc(relTime(item.closed_at)) : '',
      item.project ? 'queue ' + esc(item.project) : '',
      item.source ? 'source ' + esc(item.source) : '',
      item.repo_path ? '<span class="q2-mono" title="' + esc(item.repo_path) + '">' + esc(shortPath(item.repo_path)) + '</span>' : '',
      item.url ? '<a class="q2-linklike" href="' + esc(item.url) + '" target="_blank" rel="noopener">link &#8599;</a>' : '',
    ].filter(Boolean);

    var topHtml = ''
      + '<div class="q2-detail-head">'
      + '<span class="q2-detail-ref">' + esc(item.ref) + '</span>'
      + chips
      + '</div>'
      + (!githubBacked && state.editingTitle
          ? '<div class="q2-detail-title q2-title-edit">'
            + '<textarea class="q2-input" data-q2-input="title" rows="2"'
            + ' placeholder="Ticket title" aria-label="Edit ticket title">' + esc(titleOf(item)) + '</textarea>'
            + '<div class="q2-actrow">'
            + '<button type="button" class="q2-btn" data-q2-title-cancel>Cancel</button>'
            + '<button type="button" class="q2-btn q2-btn-primary" data-q2-title-save>Save</button>'
            + '</div></div>'
          : '<h1 class="q2-detail-title"' + (githubBacked ? '' : ' data-q2-title-open title="Click to edit"')
            + '>'
            + '<span class="q2-title-first">' + esc(parts[0]) + '</span>'
            + (parts[1] ? '<span class="q2-title-rest"> ' + esc(parts[1]) + '</span>' : '')
            + '</h1>')
      + toolbar
      + reopenFormHtml
      + stagePanelHtml(item)
      + (showPrompt
          ? '<section class="q2-sec"><div class="q2-sec-label">Full prompt</div>'
            + (window.CCCTicketProse
                ? window.CCCTicketProse.render(prompt)
                : '<pre class="q2-pre">' + esc(prompt) + '</pre>')
            + '</section>'
          : '')
      + ticketContextHtml(item)
      + resolveActionsHtml
      + '<section class="q2-sec"><div class="q2-sec-label">Activity'
      + (editCount
          ? '<label class="q2-show-edits"><input type="checkbox" data-q2-show-edits> show edits (' + editCount + ')</label>'
          : '')
      + '</div>' + timelineHtml(item)
      // The answer box belongs WITH the question, at the end of the thread —
      // the agent is waiting on it and it should need no hunting.
      + (st === 'blocked'
          ? (githubBacked
              // CCC-807: a GitHub-backed ticket can still land in "needs
              // input" (synced label), but answering here 404s (CCC-759) —
              // it was simply omitted, which read as a missing feature
              // ("I no longer see a place to enter the input"). Tell the
              // user explicitly where to actually respond instead of
              // silently dropping the box.
              ? '<div class="q2-inline q2-inline-answer">'
                + '<span class="q2-dim">' + esc(githubBlockedHint(item))
                + (item.url ? ' <a class="q2-linklike" href="' + esc(item.url) + '" target="_blank" rel="noopener">Open on GitHub &#8599;</a>' : '')
                + '</span></div>'
              // The question is NOT repeated here. The timeline's last "Needs input"
              // event already shows it, immediately above, and printing it twice
              // read as two separate questions.
              : (item.block_kind === 'rationale'
                  ? '<div class="q2-inline q2-inline-gate">'
                    + '<div class="q2-sec-label">Product Gate Decision</div>'
                    + '<div class="q2-actrow" style="display:flex;gap:8px;">'
                    + '<button type="button" class="q2-btn q2-btn-primary" data-q2-act="gate_ack">Ack</button>'
                    + '<button type="button" class="q2-btn" data-q2-act="gate_ack_plus">Ack+</button>'
                    + '<button type="button" class="q2-btn q2-btn-warn" data-q2-act="gate_nack">Nack</button>'
                    + '</div>'
                    + '<div class="q2-dim" style="margin-top:6px;font-size:12px;">Approve or decline this product-gate pitch.</div>'
                    + '</div>'
                  : '<div class="q2-inline q2-inline-answer">'
                    + '<textarea class="q2-input" data-q2-input="answer" rows="2"'
                    + ' placeholder="Answer the agent&hellip;" aria-label="Answer this ticket"></textarea>'
                    + '<div class="q2-actrow"><button type="button" class="q2-btn q2-btn-primary"'
                    + ' data-q2-act="answer">Send answer</button></div></div>'))
          : '')
      // Comment sits after the last activity item, always available: it is a
      // reply to the thread, so it reads as the next entry in it. Not offered
      // for GitHub-backed tickets, which are read-only here (CCC-759).
      + (githubBacked ? '' : (
        '<div class="q2-inline">'
        + '<textarea class="q2-input" data-q2-input="comment" rows="2"'
        + ' placeholder="Add a comment - an update, not a resolution" aria-label="Add a comment"></textarea>'
        + '<div class="q2-actrow"><button type="button" class="q2-btn" data-q2-act="comment">Comment</button></div>'
        + '</div>'
      ))
      + '</section>'
      + (metaBits.length ? '<div class="q2-meta-strip">' + metaBits.join('<span class="q2-n-sep">·</span>') + '</div>' : '')
      + '<div class="q2-detail-foot"><span class="q2-dim">Filed '
      + '<span title="' + esc(item.created_at || '') + '">' + esc(relTime(item.created_at)) + '</span>'
      + (item.updated_at && item.updated_at !== item.created_at
          ? ' &middot; updated <span title="' + esc(item.updated_at) + '">' + esc(relTime(item.updated_at)) + '</span>' : '')
      + '</span></div>';

    // Only the top half is rewritten on a poll. The conversation iframe is a
    // sibling managed separately — replacing it every 5s reloaded the whole
    // embedded dashboard, which scrolled and flickered under the user.
    var top = host.querySelector('.q2-detail-top');
    if (!top) {
      host.innerHTML = '<div class="q2-detail-top"></div>';
      top = host.querySelector('.q2-detail-top');
    }
    // renderDetail runs on every poll. Without this, anything half-typed into
    // the always-open answer/comment boxes is destroyed 5 seconds later.
    var drafts = {}, focused = null, selStart = 0, selEnd = 0;
    top.querySelectorAll('[data-q2-input]').forEach(function (el) {
      var k = el.getAttribute('data-q2-input');
      if (el.value) drafts[k] = el.value;
      if (document.activeElement === el) {
        focused = k; selStart = el.selectionStart; selEnd = el.selectionEnd;
      }
    });
    // .q2-pre blocks (prompt/learnings text) scroll internally; rewriting
    // innerHTML on every 5s poll reset that scroll to 0 mid-read (CCC-847).
    // Preserve by position since these blocks have no stable id.
    var preScroll = [];
    top.querySelectorAll('.q2-pre, .tp-body, .tp-conv').forEach(function (el) { preScroll.push(el.scrollTop); });
    top.innerHTML = topHtml;
    top.querySelectorAll('.q2-pre, .tp-body, .tp-conv').forEach(function (el, i) {
      if (preScroll[i]) el.scrollTop = preScroll[i];
      else if (preScroll[i] == null && el.classList.contains('tp-conv')) {
        // First paint of a transcript: land on the newest messages.
        el.scrollTop = el.scrollHeight;
      }
    });
    top.querySelectorAll('[data-q2-input]').forEach(function (el) {
      var k = el.getAttribute('data-q2-input');
      if (drafts[k] != null) el.value = drafts[k];
      if (focused === k) {
        el.focus();
        try { el.setSelectionRange(selStart, selEnd); } catch (_) {}
      }
    });
    syncConv(sid);
  }

  // Rebuilds the conversation block ONLY when the session or the open state
  // changes. Any other render leaves the existing iframe untouched, so it
  // keeps its scroll position, its input text, and its own polling.
  function syncConv(sid) {
    var host = $('q2Detail');
    if (!host) return;
    var existing = host.querySelector('.q2-conv');
    if (!sid) { if (existing) existing.remove(); return; }
    var open = convOpen();
    var want = sid + '|' + (open ? '1' : '0');
    if (existing && existing.getAttribute('data-conv') === want) return;
    if (existing) existing.remove();
    var el = document.createElement('div');
    el.className = 'q2-conv';
    el.setAttribute('data-conv', want);
    el.innerHTML = '<div class="q2-conv-head">'
      + '<button type="button" class="q2-conv-toggle" data-q2-conv-toggle aria-expanded="'
      + (open ? 'true' : 'false') + '" title="' + (open ? 'Collapse' : 'Expand') + ' the conversation">'
      + '<span class="q2-conv-caret" aria-hidden="true">' + (open ? '&#9660;' : '&#9650;') + '</span>'
      + 'Conversation</button>'
      + '<span class="q2-spacer"></span>'
      + '<span class="q2-dim q2-mono">' + esc(sid.slice(0, 8)) + '</span>'
      + '<a class="q2-linkbtn" href="/?ccc_popout=conversation&conv=' + encodeURIComponent(sid)
      + '" target="_blank" rel="noopener">pop out &#8599;</a>'
      + '</div>'
      + (open
          ? '<div class="q2-conv-body">'
            + '<iframe class="q2-conv-frame" title="Conversation ' + esc(sid) + '"'
            + ' src="/?ccc_popout=conversation&conv=' + encodeURIComponent(sid) + '"></iframe>'
            + '</div>'
          : '');
    host.appendChild(el);
    var frame = el.querySelector('.q2-conv-frame');
    if (frame) frame.addEventListener('load', function () { trimConvFrame(frame); });
  }

  // The popout is a full dashboard sized for a whole window, so inside a pane
  // it reads oversized and carries controls that make no sense here. It is
  // same-origin, so we can style it from outside instead of adding q2-specific
  // branches to app.js.
  // The blue tint has to be applied INSIDE the frame. Setting it on the
  // wrapper does nothing: the embedded document paints its own opaque
  // background over the whole box, which is why the pane still read black.
  function convTint() {
    var cs = getComputedStyle(document.documentElement);
    var blue = (cs.getPropertyValue('--wip-blue') || '#58a6ff').trim();
    var surface = (cs.getPropertyValue('--bg') || '#0d1117').trim();
    return 'color-mix(in srgb, ' + blue + ' 15%, ' + surface + ')';
  }

  var CONV_TRIM_CSS = [
    /* No zoom here: it shrinks the document inside a full-height viewport and
       leaves a dead band at the bottom. The iframe element is scaled instead
       (see .q2-conv-frame), which shrinks the viewport with it. */
    /* The row with the engine chip, headless/terminal pills, session id and
       Verbose/Replay/Annotate/Clear. It is .conv-pane-header, NOT #convToolbar
       (which the popout CSS already hides) — every control on it is a
       whole-session action that belongs in the main dashboard. */
    '#convToolbar { display: none !important; }',
    '.conv-pane-header, [data-role="pane-header"] { display: none !important; }',
    /* Floating Annotate button, only ever shown in popout contexts. */
    '#annotationFabBtn { display: none !important; }',
    /* Composer: two lines is plenty when the pane is half a column. */
    '#convInputBar textarea { max-height: 46px !important; min-height: 26px !important; }',
    '.conv-input-row-top { padding-top: 2px !important; padding-bottom: 2px !important; }',
    /* Workspace strip (clone/branch/ahead, context %, model) moves BELOW the
       composer. It is reference state, not something you act on before typing,
       and above the box it pushed the input down the pane. */
    '.conv-pane { display: flex !important; flex-direction: column !important; }',
    '.conv-input-context { order: 99 !important; margin-top: 2px !important; }',
    '#convInputBar { order: 98 !important; }',
    '.conv-input-bar { padding-top: 4px !important; padding-bottom: 4px !important; }',
    '.conv-pane, .conversations-view { padding-bottom: 0 !important; }',
    /* Tint every surface the embedded page paints, so the pane reads as a
       different material from the ticket detail above it. */
    'html, body, .conv-pane, .conversations-view, .conv-body, #convView,'
      + ' .conv-input-bar, .conv-pane-body { background: __TINT__ !important; }'
  ].join('\n');

  function trimConvFrame(frame) {
    try {
      var doc = frame.contentDocument;
      if (!doc || doc.getElementById('q2TrimStyle')) return;
      var st = doc.createElement('style');
      st.id = 'q2TrimStyle';
      frame.style.background = 'transparent';
      st.textContent = CONV_TRIM_CSS.replace(/__TINT__/g, convTint());
      (doc.head || doc.documentElement).appendChild(st);
    } catch (_) {
      // Cross-origin would land here. Same-origin today; if that ever changes
      // the frame simply renders untrimmed rather than breaking.
    }
  }

  // ── detail write actions ─────────────────────────────────────────────────
  function detailInput(name) {
    var el = document.querySelector('[data-q2-input="' + name + '"]');
    return el ? String(el.value || '').trim() : '';
  }

  async function postJson(url, payload, options) {
    var res = await fetch(url, Object.assign({
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }, options));
    var data = await res.json().catch(function () { return {}; });
    if (!res.ok || data.ok === false) throw new Error(data.error || ('HTTP ' + res.status));
    return data;
  }

  async function saveField(field, value) {
    if (!state.ref) return;
    var payload = { ref: state.ref };
    payload[field] = value;
    try {
      await postJson('/api/ux-fixes/edit', payload);
      await loadDetail(state.ref);
      await refresh();
    } catch (err) {
      note('Could not save ' + field + ': ' + err.message);
    }
  }

  async function acknowledgeResolution(btn) {
    if (btn.disabled) return;
    var ref = btn.getAttribute('data-q2-ack');
    var undo = btn.getAttribute('data-q2-ack-undo') === '1';
    var label = btn.textContent;
    btn.disabled = true;
    btn.textContent = undo ? 'Undoing…' : 'Acknowledging…';
    try {
      var data = await postJson('/api/ux-fixes/ack', {
        ref: ref,
        field: btn.getAttribute('data-q2-ack-field'),
        index: Number(btn.getAttribute('data-q2-ack-index')),
        undo: undo,
      });
      if (data.item) {
        state.items = state.items.map(function (it) { return it.ref === ref ? data.item : it; });
        if (state.ref === ref) state.detail = data.item;
        renderAll();
      }
      note(undo ? 'Acknowledgment undone' : 'Acknowledged — original note kept');
      await refresh();
    } catch (err) {
      note('Could not acknowledge note: ' + err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = label;
    }
  }

  async function closeTicket(ref, act) {
    var previous = closeAttempts.get(ref);
    if ((previous && previous.pending) || !state.detail
        || state.detail.status === 'closed' || state.detail.status === 'in_review') return;
    var input = document.querySelector('[data-q2-input="' + act + '"]');
    var draft = input ? input.value : '';
    var summary = act === 'close_completed' ? 'Completed' : 'Not relevant';
    var text = draft.trim();
    var payload = { ref: ref, note: summary + (text ? ': ' + text : '') };
    var attempt = { act: act, draft: draft, pending: true, message: '' };
    closeAttempts.set(ref, attempt);
    closeModal();
    note('Closing ' + ref + ' in the background…', 'pending');

    var item;
    try {
      var data = await postJson('/api/ux-fixes/close', payload, {
        keepalive: new TextEncoder().encode(JSON.stringify(payload)).length < 60000,
        cccRetryHandled: true,
      });
      if (!data.ok || !data.item || data.item.ref !== ref || !data.item.status) {
        throw new Error('No ticket status in the response.');
      }
      item = data.item;
    } catch (error) {
      attempt.message = 'Close unconfirmed. Check Activity before trying again. ' + error.message;
    }
    attempt.pending = false;
    if (item) {
      closeResults.set(ref, item);
      state.items = state.items.map(function (row) { return row.ref === ref ? item : row; });
      if (state.ref === ref) state.detail = item;
    }
    if (item && (item.status === 'closed' || item.status === 'in_review')) {
      closeAttempts.delete(ref);
      note(ref + (item.status === 'closed' ? ' closed' : ' sent for review'), 'success');
    } else {
      if (item) attempt.message = 'Ticket is still open. ' + (item.gate_feedback || 'Check Activity for details.');
      note(ref + ': ' + attempt.message);
    }
    renderTickets();
    if (state.ref === ref) renderDetail();
  }

  async function detailAction(act, btn) {
    var ref = state.ref;
    if (!ref) return;

    if (act === 'close_completed' || act === 'close_not_relevant') {
      await closeTicket(ref, act);
      return;
    }

    if (act === 'latest') {
      var host = $('q2Detail');
      if (!host) return;
      var events = Array.from(host.querySelectorAll('.q2-tl > .q2-tl-row:not(.is-now)'))
        .filter(function (el) { return el.getClientRects().length; });
      var target = events[events.length - 1] || host.querySelector('.q2-tl');
      if (!target) return;
      target.setAttribute('tabindex', '-1');
      target.focus({ preventScroll: true });
      target.scrollIntoView({ block: 'start', behavior: 'instant' });
      return;
    }

    if (act === 'copy') {
      var text = (state.detail && (state.detail._github_body || state.detail.text)) || titleOf(state.detail) || '';
      try { await navigator.clipboard.writeText(text); note('Prompt copied'); }
      catch (e) { note('Could not copy: ' + e.message); }
      return;
    }

    if (act === 'gate_ack') {
      btn.disabled = true;
      try {
        await postJson('/api/ux-fixes/gate-ack', { ref: ref, comment: '' });
        note('Product gate approved');
        await loadDetail(ref);
        await refresh();
      } catch (e) { note('Failed: ' + e.message); }
      finally { btn.disabled = false; }
      return;
    }

    if (act === 'gate_ack_plus') {
      var c = prompt('Ack with comment — steering note for the worker:');
      if (c === null) return;
      btn.disabled = true;
      try {
        await postJson('/api/ux-fixes/gate-ack', { ref: ref, comment: c });
        note('Product gate approved with comment');
        await loadDetail(ref);
        await refresh();
      } catch (e) { note('Failed: ' + e.message); }
      finally { btn.disabled = false; }
      return;
    }

    if (act === 'gate_nack') {
      var r = prompt('Nack — WHY is this not being built? (required)');
      if (!r) return;
      var close = confirm('OK = icebox (not now).\nCancel then re-Nack with --close in the CLI for "not ever".\n\nIcebox this ticket?');
      if (!close) return;
      btn.disabled = true;
      try {
        await postJson('/api/ux-fixes/gate-nack', { ref: ref, reason: r, close: false });
        note('Product gate declined (iceboxed)');
        await loadDetail(ref);
        await refresh();
      } catch (e) { note('Failed: ' + e.message); }
      finally { btn.disabled = false; }
      return;
    }

    // Run is a toggle: a second press on a still-queued ticket cancels it,
    // which is the contract /api/ux-fixes/run expects via `cancel`.
    if (act === 'run') {
      var queued = !!(state.detail && state.detail.run_requested);
      btn.disabled = true;
      btn.classList.add('is-pending');
      var prevLabel = btn.textContent;
      btn.textContent = queued ? 'Cancelling…' : 'Queuing…';
      try {
        await postJson('/api/ux-fixes/run', { ref: ref, cancel: queued });
        note(queued ? 'Run request cancelled' : 'Queued to run');
        await loadDetail(ref);
        await refresh();
      } catch (e) {
        note('Failed: ' + e.message);
        btn.textContent = prevLabel;
      } finally { btn.disabled = false; btn.classList.remove('is-pending'); }
      return;
    }

    var plan = {
      answer:  ['/api/ux-fixes/answer',  { ref: ref, text: detailInput('answer') },  true,  'Answer sent',    'Sending…'],
      comment: ['/api/ux-fixes/comment', { ref: ref, text: detailInput('comment') }, true,  'Comment added',  'Adding…'],
      reopen:  ['/api/ux-fixes/reopen',  { ref: ref, note: detailInput('reopen') },  false, 'Ticket reopened', 'Reopening…'],
      review_accept: ['/api/ux-fixes/accept', { ref: ref }, false, 'Accepted', 'Accepting…'],
      review_reject: ['/api/ux-fixes/reject', { ref: ref, reason: detailInput('review_reject') }, true, 'Rejected', 'Rejecting…'],
    }[act];
    if (!plan) return;
    // Answer and comment carry the user's words; sending an empty one would
    // write a blank event nobody can interpret.
    if (plan[2] && !Object.values(plan[1]).filter(function (v) { return v !== ref; })[0]) {
      note('Nothing to send - the box is empty.');
      return;
    }

    // CCC-810: give write actions (answer above all — it is the one an
    // agent is actively blocked waiting on) the same in-flight feedback the
    // Run button already had, instead of just a disabled-but-unlabeled
    // button that looked like nothing happened on click.
    btn.disabled = true;
    btn.classList.add('is-pending');
    var prevLabel = btn.textContent;
    btn.textContent = plan[4];
    // Delivery can wait on the worker transport. Clear an answer immediately
    // so the UI acknowledges the click without making success look slower than
    // the network path, while retaining it to restore after a failed request.
    var box = document.querySelector('[data-q2-input="' + act + '"]');
    var submittedText = box ? box.value : '';
    if (box) box.value = '';
    try {
      var sent = await postJson(plan[0], plan[1]);
      // GitHub-backed tickets: the server relays text only — pasted-image
      // path tokens are stripped rather than failing the reply (issue #101).
      note(sent && sent.images_stripped
        ? plan[3] + ' — images not supported for GitHub-backed tickets, text sent without them'
        : plan[3]);
      state.arm = '';
      // Re-fetch rather than patching local state, so what is on screen is
      // what the store actually holds. Deliberately NOT clearing state.detail
      // first: that would flash the "Loading" state and tear down the iframe.
      await loadDetail(ref);
      await refresh();
    } catch (e) {
      if (box && !box.value) box.value = submittedText;
      note('Failed: ' + e.message);
      btn.textContent = prevLabel;
    } finally {
      btn.disabled = false;
      btn.classList.remove('is-pending');
    }
  }

  // Edit events are bookkeeping noise by default; the toggle reveals them.
  document.addEventListener('change', function (e) {
    var box = e.target.closest && e.target.closest('[data-q2-show-edits]');
    if (!box) return;
    var tl = document.querySelector('.q2-tl');
    if (tl) tl.classList.toggle('show-edits', box.checked);
  });

  // Answer / comment / close / reopen boxes are plain textareas rebuilt on
  // every poll (see renderDetail), so a listener bound to one instance would
  // be gone by the next render. Delegate on document instead, and insert the
  // uploaded path at the cursor the same way the new-ticket note does — that
  // is what the worker on the other end can actually open.
  function insertPastedPath(el, path) {
    var start = el.selectionStart || 0, end = el.selectionEnd || 0;
    var val = el.value || '';
    var before = val.slice(0, start), after = val.slice(end);
    var sep = (before && !/\s$/.test(before)) ? ' ' : '';
    var insert = sep + path;
    el.value = before + insert + after;
    var pos = (before + insert).length;
    el.focus();
    try { el.setSelectionRange(pos, pos); } catch (_) {}
  }
  document.addEventListener('paste', function (e) {
    var el = e.target;
    if (!el || !el.matches || !el.matches('textarea.q2-input') || el.id === 'q2TicketNote') return;
    var files = (e.clipboardData && e.clipboardData.files) || [];
    var imgs = Array.prototype.filter.call(files, function (f) { return /^image\//.test(f.type || ''); });
    if (!imgs.length) return;
    e.preventDefault();
    // GitHub-backed ticket: the reply relays to the GitHub issue as text via
    // `gh issue comment`; a local pasted-image path would leak a private path
    // and never render there. Be honest at paste time instead of erroring at
    // send time (issue #101).
    var d = state.detail;
    if (d && (String(d.source || '') === 'github' || d.github_repo)) {
      note("Images aren't supported for GitHub-backed tickets — the reply sends text only");
      return;
    }
    imgs.forEach(function (f) {
      uploadImage(f).then(function (path) {
        insertPastedPath(el, path);
      }).catch(function (err) {
        note('Image upload failed: ' + err.message);
      });
    });
  });

  // ── modals: new ticket, queue configuration, ticket detail ───────────────
  function closeModal() {
    var host = $('q2Modal');
    if (!host) return;
    host.hidden = true;
    host.innerHTML = '';
    document.removeEventListener('keydown', modalKey, true);
    // Closing the detail popup (CCC-904) is how a ticket gets deselected now
    // — nothing else clears state.ref. Harmless no-op for the other modals
    // (new ticket / queue settings), which never set state.ref.
    if (state.ref) {
      state.ref = '';
      state.detail = null;
      rememberSelection();
      renderTickets({ force: true });
    }
  }
  function modalKey(e) {
    if (e && (e.isComposing || e.keyCode === 229)) return;
    if (e.key === 'Escape') { e.preventDefault(); closeModal(); }
  }
  function openModal(html, onMount) {
    var host = $('q2Modal');
    if (!host) return;
    host.innerHTML = '<div class="q2-modal-backdrop" data-q2-modal-close></div>'
      + '<div class="q2-modal" role="dialog" aria-modal="true">' + html + '</div>';
    host.hidden = false;
    document.addEventListener('keydown', modalKey, true);
    if (onMount) onMount(host.querySelector('.q2-modal'));
  }

  // Ticket detail (and the queue-learnings fallback renderDetail() shows when
  // state.ref is empty) now opens as a popup instead of a third-column pane
  // (CCC-904) -- renderDetail() itself is unchanged, only its host moved.
  function openDetailModal() {
    openModal(
      '<button type="button" class="q2-icon-btn q2-modal-detail-close" data-q2-modal-close aria-label="Close">&times;</button>'
      + '<div class="q2-detail" id="q2Detail"></div>',
      function (modalEl) {
        modalEl.classList.add('q2-modal-detail');
        renderDetail();
      }
    );
  }

  // ── new ticket ───────────────────────────────────────────────────────────
  // Images paste or drop straight in: they upload to the same pasted-images
  // directory the rest of CCC uses and their path is appended to the note, so
  // the worker receives a path it can actually open.
  async function uploadImage(file) {
    var res = await fetch('/api/upload-image', {
      method: 'POST',
      headers: { 'Content-Type': file.type || 'image/png' },
      body: file,
    });
    var data = await res.json().catch(function () { return {}; });
    if (!res.ok || !data.ok) throw new Error(data.error || ('HTTP ' + res.status));
    return data.path;
  }

  function openNewTicket() {
    if (!state.queue) { note('Pick a queue first.'); return; }
    var queue = state.queue;
    openModal(
      '<div class="q2-modal-head"><h2>New ticket in ' + esc(queue) + '</h2>'
      + '<button type="button" class="q2-icon-btn" data-q2-modal-close aria-label="Close">&times;</button></div>'
      + '<div class="q2-drop" data-q2-drop>'
      + '<div class="q2-drop-hint">Paste or drop an image</div>'
      + '<div class="q2-drop-thumbs" data-q2-thumbs></div>'
      + '</div>'
      + '<label class="q2-modal-label" for="q2TicketNote">Describe the fix</label>'
      + '<textarea class="q2-input q2-modal-text" id="q2TicketNote" rows="7"'
      + ' placeholder="What should the agent do?"></textarea>'
      + '<div class="q2-modal-foot">'
      + '<span class="q2-dim q2-modal-hint">&#8984;/Ctrl + Enter to file</span>'
      + '<button type="button" class="q2-btn" data-q2-modal-close>Cancel</button>'
      + '<button type="button" class="q2-btn q2-btn-primary" data-q2-file-ticket>Add ticket</button>'
      + '</div>',
      function (modal) {
        var ta = modal.querySelector('#q2TicketNote');
        var thumbs = modal.querySelector('[data-q2-thumbs]');
        var drop = modal.querySelector('[data-q2-drop]');

        async function take(files) {
          for (var i = 0; i < files.length; i++) {
            var f = files[i];
            if (!f || !/^image\//.test(f.type || '')) continue;
            var img = document.createElement('div');
            img.className = 'q2-thumb is-busy';
            img.innerHTML = '<span class="q2-spin" aria-hidden="true"></span>';
            thumbs.appendChild(img);
            try {
              var path = await uploadImage(f);
              img.className = 'q2-thumb';
              img.innerHTML = '<img alt="" src="/api/pasted-image?path=' + encodeURIComponent(path) + '">';
              img.title = path;
              // The path is what the worker acts on, so it goes in the note.
              ta.value = (ta.value ? ta.value.replace(/\s*$/, '') + '\n' : '') + path;
            } catch (e) {
              img.className = 'q2-thumb is-error';
              img.textContent = 'failed';
              note('Image upload failed: ' + e.message);
            }
          }
        }
        ta.addEventListener('paste', function (e) {
          var items = (e.clipboardData && e.clipboardData.files) || [];
          if (items.length) { e.preventDefault(); take(items); }
        });
        ['dragenter', 'dragover'].forEach(function (t) {
          drop.addEventListener(t, function (e) { e.preventDefault(); drop.classList.add('is-over'); });
        });
        ['dragleave', 'drop'].forEach(function (t) {
          drop.addEventListener(t, function (e) { e.preventDefault(); drop.classList.remove('is-over'); });
        });
        drop.addEventListener('drop', function (e) {
          if (e.dataTransfer && e.dataTransfer.files) take(e.dataTransfer.files);
        });
        ta.addEventListener('keydown', function (e) {
          if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
            e.preventDefault();
            modal.querySelector('[data-q2-file-ticket]').click();
          }
        });
        ta.focus();
      });
  }

  // The modal closes as soon as the request is SENT, not when it returns.
  // The server dispatches workers after saving; confirmation retries retain
  // the same submission key if a restart interrupts the response.
  // The draft is held so a genuine failure can hand it back instead of
  // discarding what the user typed.
  function fileTicket(btn) {
    var ta = document.getElementById('q2TicketNote');
    var noteText = ta ? String(ta.value || '').trim() : '';
    if (!noteText) { note('Describe the fix first.'); return; }
    var queue = state.queue;
    btn.disabled = true;
    closeModal();
    note('Filing ticket in ' + queue + '…', 'pending');

    return window.cccSubmitQueueTicket({ note: noteText, project: queue, source: 'ccc' },
      function (message) { note(message, 'pending'); })
      .then(async function (data) {
        var ref = data.item && data.item.ref;
        rememberFiledTicket(data.item);
        state.items = mergeFiledTickets(state.items || []);
        note(ref ? 'Filed ' + ref : 'Ticket filed', 'success');
        markNewTicket(ref);
        try {
          await refresh();
          if (ref) selectTicket(ref);
        } catch (_) { note('Filed ' + ref + '; queue refresh is unavailable.', 'success'); }
      })
      .catch(function (e) {
        // Confirmation can outlast the request. The helper retains the
        // submission for safe retries; only a real failure needs an alert.
        if (e.pending) return;
        note('Could not file ticket: ' + e.message, 'error');
        // Hand the text back rather than losing it.
        openNewTicket();
        var box = document.getElementById('q2TicketNote');
        if (box) box.value = noteText;
      });
  }

  // ── queue configuration ──────────────────────────────────────────────────
  // The same fields `wt config -q ...` takes, against the same endpoints the
  // main dashboard's manager uses. It cannot literally reuse that dialog:
  // openQueueManager lives inside app.js's closure and this page does not load
  // app.js — that is the cost of the fork, paid here deliberately.
  function opt(v, label, cur) {
    return '<option value="' + esc(v) + '"' + (String(cur || '') === v ? ' selected' : '') + '>'
      + esc(label) + '</option>';
  }
  function field(label, inner, hint) {
    return '<label class="q2-field"><span class="q2-field-k">' + esc(label) + '</span>'
      + inner + (hint ? '<span class="q2-field-hint">' + esc(hint) + '</span>' : '') + '</label>';
  }

  // opts.duplicateOf: open the dialog as a NEW queue pre-filled from that
  // queue's settings. The name starts blank (it must be changed), and the
  // membership label is not copied: a second queue with the same label would
  // claim the same issues as the original.
  async function openQueueConfig(queueName, focusField, opts) {
    var options;
    try {
      options = await postJson('/api/queue/config-options', {});
    } catch (e) {
      note('Could not load queue options: ' + e.message);
      return;
    }
    var dupOf = (opts && opts.duplicateOf) || '';
    var isNew = !queueName;
    var existing = (options.queues || []).filter(function (q) {
      return projectKey(q.queue) === projectKey(dupOf || queueName);
    })[0];
    var c = Object.assign({}, options.defaults || {}, (existing && existing.config) || {});
    // The server always starts a brand-new queue with auto-drain off, so show that.
    if (dupOf) { delete c.queue_label; c.auto_drain = false; }
    // Only the name is required to change; keep the rest of a duplicate visible.
    var collapsed = isNew && !dupOf;
    var models = options.models_by_engine || {};
    var efforts = options.efforts_by_engine || {};
    var engine = c.engine || 'claude';
    var types = Array.isArray(c.claim_types) ? c.claim_types : [];

    function modelOptions(eng, cur) {
      var list = models[eng] || [];
      return opt('', 'default', cur)
        + list.map(function (m) { return opt(m, m, cur); }).join('');
    }

    function effortsFor(eng) {
      var list = efforts[eng];
      return Array.isArray(list) ? list : (EFFORTS_FALLBACK[eng] || []);
    }

    function effortOptions(eng, cur) {
      var list = effortsFor(eng);
      // A saved value this engine no longer offers stays selectable rather than
      // silently collapsing to the first option: the main dashboard's dialog
      // can save a queue at an effort this list does not contain, and editing
      // an unrelated field here must not quietly downgrade it.
      var extra = cur && list.indexOf(cur) === -1
        ? opt(cur, (EFFORT_LABEL[cur] || cur) + ' (not offered by ' + eng + ')', cur) : '';
      return opt('', 'default', cur)
        + list.map(function (x) { return opt(x, EFFORT_LABEL[x] || x, cur); }).join('')
        + extra;
    }

    openModal(
      '<div class="q2-modal-head"><h2>' + (dupOf ? 'Duplicate of ' + esc(dupOf) : isNew ? 'New queue' : 'Queue ' + esc(queueName)) + '</h2>'
      + '<button type="button" class="q2-icon-btn" data-q2-modal-close aria-label="Close">&times;</button></div>'
      + '<div class="q2-fields">'
      + field('Name', '<input class="q2-input" data-q2-cfg="queue" value="' + esc(queueName || '')
          + '"' + (isNew ? '' : ' readonly') + ' placeholder="MYQUEUE">',
          dupOf ? 'Required: pick a new name. All other settings are copied from ' + esc(dupOf) + '.'
            : isNew ? '1-64 letters, numbers, _ or -' : 'Renaming is not supported here')
      + (collapsed ? '</div><details class="q2-fields-optional"><summary>Optional settings <span class="q2-dim">(defaults are fine)</span></summary><div class="q2-fields">' : '')
      + field('Repo path', '<input class="q2-input" data-q2-cfg="repo_path" list="q2RepoPaths" value="'
          + esc(c.repo_path || '') + '" placeholder="/Users/you/Apps/project">')
      + '<datalist id="q2RepoPaths">'
      + (options.repo_paths || []).map(function (p) { return '<option value="' + esc(p) + '">'; }).join('')
      + '</datalist>'
      + field('Backend', '<select class="q2-input" data-q2-cfg="backend">'
          + opt('file', 'file (local tickets)', c.backend) + opt('github', 'github issues', c.backend)
          + '</select>')
      + field('GitHub repo', '<input class="q2-input" data-q2-cfg="github_repo" list="q2GhRepos" value="'
          + esc(c.github_repo || '') + '" placeholder="owner/repo">')
      + '<datalist id="q2GhRepos">'
      + (options.github_repos || []).map(function (r) { return '<option value="' + esc(r) + '">'; }).join('')
      + '</datalist>'
      + field('GitHub assignee', '<input class="q2-input" data-q2-cfg="github_assignee" value="'
          + esc(c.github_assignee || '') + '">')
      + field('Queue label', '<input class="q2-input" data-q2-cfg="queue_label" value="'
          + esc(c.queue_label || '') + '" placeholder="watchtower:' + esc(queueName || '<QUEUE>') + '">',
          'GitHub label marking an issue as this queue\'s when 2+ queues share the repo. Exact case; * = catch-all for issues no other queue claims (one per repo); blank = default')
      // Not editable here, but the save is a full replace: carry them through so
      // saving (or duplicating) a queue does not silently reset them.
      + '<input type="hidden" data-q2-cfg="product_gate" value="' + (c.product_gate ? 'true' : 'false') + '">'
      + (c.grace_s != null ? '<input type="hidden" data-q2-cfg="grace_s" value="' + esc(String(c.grace_s)) + '">' : '')
      + field('Engine', '<select class="q2-input" data-q2-cfg="engine">'
          + Object.keys(models).map(function (e) { return opt(e, e, engine); }).join('')
          + '</select>')
      + field('Model', '<select class="q2-input" data-q2-cfg="model">' + modelOptions(engine, c.model) + '</select>')
      + field('Effort', '<select class="q2-input" data-q2-cfg="effort">'
          + effortOptions(engine, c.effort || '')
          + '</select>', 'Reasoning budget for workers this queue spawns')
      + field('Use configured fallback providers when quota is exhausted',
          '<select class="q2-input" data-q2-cfg="fallback_to_default_worker">'
          + opt('', 'Use machine default', c.fallback_to_default_worker == null ? '' : String(c.fallback_to_default_worker))
          + opt('false', 'Off', c.fallback_to_default_worker == null ? '' : String(c.fallback_to_default_worker))
          + opt('true', 'On', c.fallback_to_default_worker == null ? '' : String(c.fallback_to_default_worker))
          + '</select>',
          'On/Off overrides Settings → Engines fallback. Use machine default inherits it. Stored model pins stay unchanged; explicit queue effort wins.')
      + field('Desired workers', '<input class="q2-input" type="number" min="0" max="16"'
          + ' data-q2-cfg="desired_workers" value="' + esc(String(c.desired_workers != null ? c.desired_workers : 1)) + '">')
      + field('Auto-drain', '<select class="q2-input" data-q2-cfg="auto_drain">'
          + opt('false', 'off', String(!!c.auto_drain)) + opt('true', 'on', String(!!c.auto_drain))
          + '</select>')
      + field('Claim types', '<span class="q2-checkrow">'
          + '<label><input type="checkbox" data-q2-claim="bug"' + (types.indexOf('bug') !== -1 ? ' checked' : '') + '> bug</label>'
          + '<label><input type="checkbox" data-q2-claim="feature"' + (types.indexOf('feature') !== -1 ? ' checked' : '') + '> feature</label>'
          + '</span>', 'Neither ticked means every type')
      + '</div>' + (collapsed ? '</details>' : '')
      + '<div class="q2-modal-foot">'
      // These fields override the SYSTEM spawn defaults. When a queue leaves
      // one unset it falls through to those, so the form has to say where they
      // live — otherwise "default model" is a dead end.
      + '<a class="q2-linklike q2-modal-sys" href="/?ccc_settings=engines" target="_blank" rel="noopener"'
      + ' title="Open CCC settings: Sessions &amp; Spawning">System spawn defaults &#8599;</a>'
      + '<span class="q2-dim q2-modal-hint">Saving replaces the whole config, as `wt config` does</span>'
      + '<button type="button" class="q2-btn" data-q2-modal-close>Cancel</button>'
      + '<button type="button" class="q2-btn q2-btn-primary" data-q2-save-queue>Save</button>'
      + '</div>',
      function (modal) {
        if (dupOf) modal.setAttribute('data-q2-dup-of', dupOf);
        // Model list follows the engine, or it offers models the engine cannot run.
        var eng = modal.querySelector('[data-q2-cfg="engine"]');
        var mod = modal.querySelector('[data-q2-cfg="model"]');
        var eff = modal.querySelector('[data-q2-cfg="effort"]');
        eng.addEventListener('change', function () {
          mod.innerHTML = modelOptions(eng.value, '');
          // Effort ladders are per engine too (Claude has max, Codex does not),
          // so a value the new engine cannot run is dropped back to default.
          // Unlike the model it is kept when it survives the switch: the rung
          // is the same intent on either engine, the model name is not.
          var keep = effortsFor(eng.value).indexOf(eff.value) !== -1 ? eff.value : '';
          eff.innerHTML = effortOptions(eng.value, keep);
        });
        // Land on the field the user clicked, not the top of the form.
        var target = focusField && modal.querySelector('[data-q2-cfg="' + focusField + '"]');
        var first = target || modal.querySelector('[data-q2-cfg="' + (isNew ? 'queue' : 'repo_path') + '"]');
        if (first) {
          first.focus();
          if (target) {
            target.closest('.q2-field').classList.add('is-target');
            target.scrollIntoView({ block: 'center' });
          }
        }
      });
  }

  async function saveQueueConfig(btn) {
    var modal = document.querySelector('.q2-modal');
    if (!modal) return;
    var payload = {};
    modal.querySelectorAll('[data-q2-cfg]').forEach(function (el) {
      payload[el.getAttribute('data-q2-cfg')] = el.value;
    });
    payload.auto_drain = payload.auto_drain === 'true';
    payload.product_gate = payload.product_gate === 'true';
    payload.fallback_to_default_worker = payload.fallback_to_default_worker === '' ? null : payload.fallback_to_default_worker === 'true';
    payload.desired_workers = parseInt(payload.desired_workers, 10) || 0;
    payload.claim_types = [].slice.call(modal.querySelectorAll('[data-q2-claim]'))
      .filter(function (el) { return el.checked; })
      .map(function (el) { return el.getAttribute('data-q2-claim'); });
    if (!String(payload.queue || '').trim()) { note('Queue name is required.'); return; }
    // A duplicate must be a NEW queue: posting an existing name would overwrite
    // that queue's config (the save is a full replace).
    var dupSource = modal.getAttribute('data-q2-dup-of');
    if (dupSource) {
      var wanted = projectKey(payload.queue);
      var taken = (state.queues || []).some(function (q) { return projectKey(q.queue) === wanted; })
        || Object.keys(state.configs || {}).some(function (k) { return projectKey(k) === wanted; });
      if (taken) { note('A queue named ' + wanted + ' already exists - pick a new name.'); return; }
    }
    btn.disabled = true;
    try {
      var data = await postJson('/api/queue/config', payload);
      closeModal();
      note('Saved ' + (data.queue || payload.queue));
      // The config write invalidates the drain/claim overrides we were holding.
      var k = projectKey(data.queue || payload.queue);
      delete drainOverride[k]; delete typesOverride[k];
      await loadConfigs();
      await refresh();
      selectQueue(data.queue || payload.queue);
    } catch (e) {
      note('Could not save queue: ' + e.message);
      btn.disabled = false;
    }
  }

  // Run-now straight from the ticket list. Same endpoint as the detail pane's
  // button; a second press on a still-queued ticket cancels it.
  async function runTicket(ref, queued, dotEl) {
    if (dotEl) dotEl.classList.add('is-pending');
    try {
      await postJson('/api/ux-fixes/run', { ref: ref, cancel: !!queued });
      note(queued ? 'Run cancelled for ' + ref : 'Launching ' + ref + '\u2026');
      if (state.ref === ref) await loadDetail(ref);
      await refresh();
    } catch (e) {
      note('Could not run ' + ref + ': ' + e.message);
      if (dotEl) dotEl.classList.remove('is-pending');
    }
  }

  // CCC-808: an empty queue (never had a ticket) deletes with no prompt;
  // anything with ticket history - open or just closed - asks to confirm,
  // since deleting it also drops that history from the queue panel.
  async function deleteQueueRow(queue, total) {
    if (!queue) return;
    if (total > 0 && !window.confirm('Delete queue ' + queue + '? It has ' + total
        + ' ticket' + (total === 1 ? '' : 's') + ' (open and/or closed). This removes it from the queue panel.')) {
      return;
    }
    try {
      await postJson('/api/queue/delete', { queue: queue });
      note('Deleted queue ' + queue);
      if (projectKey(state.queue) === projectKey(queue)) selectAllQueues();
      await loadConfigs();
      await refresh();
    } catch (e) {
      note('Could not delete ' + queue + ': ' + e.message);
    }
  }

  async function releaseWorker(workerId) {
    if (!workerId) return;
    if (!window.confirm('Release this worker? Its claimed ticket will be requeued.')) return;
    try {
      var data = await postJson('/api/queue/release-worker', { worker_id: workerId });
      note('Released ' + workerId + '; requeued ' + ((data.item && data.item.ref) || 'ticket'));
      await refresh();
    } catch (e) {
      note('Could not release ' + workerId + ': ' + e.message);
    }
  }

  function renderAll(opts) {
    renderChrome();
    renderQueues();
    renderDiagram();
    renderAttend();
    renderLogBar();
    renderTickets(opts);
    // The detail pane owns its own fetch; only repaint from cache here so a
    // 5s poll can't flicker the pane the user is reading.
    renderDetail();
  }

  // ── events ───────────────────────────────────────────────────────────────
  // Selection survives a reload. Without this every refresh dropped the user
  // back on whichever queue happened to sort first, which on a 32-queue board
  // means losing your place on every code change.
  var LS_QUEUE = 'ccc-q2-queue';
  var LS_REF = 'ccc-q2-ref';
  var LS_VIEW_ALL = 'ccc-q2-view-all';
  function rememberSelection() {
    try {
      if (state.queue) localStorage.setItem(LS_QUEUE, state.queue);
      else localStorage.removeItem(LS_QUEUE);
      if (state.ref) localStorage.setItem(LS_REF, state.ref);
      else localStorage.removeItem(LS_REF);
      localStorage.setItem(LS_VIEW_ALL, state.viewAll ? '1' : '0');
    } catch (_) {}
  }

  // On a phone Q2 is a single-panel master/detail drill-down. Desktop retains
  // the simultaneous three-column view, so keyboard and mouse workflows there
  // never move the board unexpectedly.
  function showMobileColumn(column) {
    if (!window.matchMedia('(max-width: 700px)').matches) return;
    var shell = document.querySelector('.q2-shell');
    // 'detail' dropped (CCC-904): ticket detail is a popup on every viewport,
    // not a third mobile panel to route to.
    if (!shell || ['queues', 'tickets'].indexOf(column) === -1) return;
    shell.setAttribute('data-mobile-panel', column);
  }

  function selectQueue(name) {
    if (!state.viewAll && projectKey(name) === projectKey(state.queue)) return;
    state.viewAll = false;
    state.queue = name;
    state.ref = '';
    state.detail = null;
    state.search = '';
    state.closedCap = CLOSED_CAP;
    var search = $('q2Search');
    if (search) search.value = '';
    rememberSelection();
    state.log = [];
    renderAll({ force: true });
    showMobileColumn('tickets');
    loadQueueLearnings(name);
    stopAttendPoll();
    loadQueueAttend(name);
    loadLog(name).then(renderLogBar);
    // CCC-904: ticket detail is a popup now, so picking a queue must not pop
    // one open automatically (CCC-809's old "land on the topmost ticket"
    // behavior would mean a modal on every queue click). The RHS list is
    // already scoped to this queue; opening a ticket is an explicit click.
  }

  // The issue-flow wizard (static/issue-flow.js) ends by landing the user on
  // the queue it created. Before the first queue list arrives the saved
  // selection it wrote is restored by the boot path instead.
  window.cccQ2SelectQueue = function (name) {
    var pick = function () {
      var match = state.queues.filter(function (q) {
        return projectKey(q.queue) === projectKey(name);
      })[0];
      if (match) selectQueue(match.queue);
      return !!match;
    };
    if (pick()) return true;
    // Created seconds ago, so not in the last poll yet: pull a fresh list.
    refresh().then(pick);
    return false;
  };

  function showQueueLearningsInDetail() {
    // Opens the queue's learnings doc in the same popup renderDetail() uses
    // for a ticket (CCC-904) — deselect the ticket first so renderDetail()'s
    // no-ref branch renders learnings instead.
    if (!state.queue || state.viewAll) return;
    state.ref = '';
    state.detail = null;
    rememberSelection();
    renderTickets({ force: true });
    openDetailModal();
  }

  function selectAllQueues() {
    if (state.viewAll) return;
    state.viewAll = true;
    state.ref = '';
    state.detail = null;
    state.search = '';
    state.showClosed = false;
    var search = $('q2Search');
    if (search) search.value = '';
    state.log = [];
    // No per-queue attendant in the all-queues view; stop polling rather
    // than leaving an interval running for a band that's now hidden.
    stopAttendPoll();
    rememberSelection();
    renderAll({ force: true });
    showMobileColumn('tickets');
  }

  async function openQueueLearnings() {
    var learnings = state.learnings;
    if (!learnings || !learnings.path) return;
    try {
      await postJson('/api/reveal-file', { path: learnings.path });
    } catch (e) {
      note('Could not open queue learnings: ' + e.message);
    }
  }

  function selectTicket(ref) {
    // No same-ref early-return: the detail pane is a popup now (CCC-904), so
    // clicking a ticket whose ref is already state.ref (e.g. re-clicking
    // after closing the popup) must still reopen it.
    state.ref = ref;
    state.detail = null;
    state.arm = '';
    state.editingTitle = false;
    rememberSelection();
    renderQueues();
    renderTickets({ force: true });
    openDetailModal();
    loadDetail(ref);
  }

  document.addEventListener('click', function (e) {
    var openCcc = e.target.closest && e.target.closest('[data-q2-open-parent]');
    if (openCcc && !e.button && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey) {
      try {
        var parentWin = window.parent;
        if (parentWin && parentWin !== window && typeof parentWin.cccOpenSession === 'function') {
          var conv = openCcc.getAttribute('data-q2-open-parent') || '';
          if (conv) {
            e.preventDefault();
            parentWin.cccOpenSession(conv);
            return;
          }
        }
      } catch (_) {}
    }
    var ack = e.target.closest('[data-q2-ack]');
    if (ack) { e.stopPropagation(); acknowledgeResolution(ack); return; }
    var back = e.target.closest('[data-q2-mobile-back]');
    if (back) {
      showMobileColumn(back.getAttribute('data-q2-mobile-back'));
      return;
    }
    // The drain toggle sits INSIDE the queue row, so it has to be matched
    // first — otherwise the row's own handler swallows the click and the
    // toggle only ever selects the queue.
    var drain = e.target.closest('[data-q2-drain]');
    if (drain) {
      e.stopPropagation();
      setDrainMode(drain.getAttribute('data-q2-drain'), drain.getAttribute('data-q2-mode'));
      return;
    }
    var runDot = e.target.closest('[data-q2-run]');
    if (runDot) {
      e.stopPropagation();
      runTicket(runDot.getAttribute('data-q2-run'), runDot.getAttribute('data-q2-queued') === '1', runDot);
      return;
    }
    var releaseWorkerBtn = e.target.closest('[data-q2-release-worker]');
    if (releaseWorkerBtn) {
      e.stopPropagation();
      releaseWorker(releaseWorkerBtn.getAttribute('data-q2-release-worker'));
      return;
    }
    var reportDiagnosticsBtn = e.target.closest('[data-q2-report-diagnostics]');
    if (reportDiagnosticsBtn) {
      e.stopPropagation();
      window.location.assign('/?report_diagnostics=' + encodeURIComponent(state.queue));
      return;
    }
    var act = e.target.closest('[data-q2-act]');
    if (act) { e.stopPropagation(); detailAction(act.getAttribute('data-q2-act'), act); return; }
    if (e.target.closest('[data-q2-learnings-open]')) { openQueueLearnings(); return; }
    var delQBtn = e.target.closest('[data-q2-del-queue]');
    if (delQBtn) {
      e.stopPropagation();
      deleteQueueRow(delQBtn.getAttribute('data-q2-del-queue'), Number(delQBtn.getAttribute('data-q2-del-total')) || 0);
      return;
    }
    if (e.target.closest('[data-q2-all-queues]')) { selectAllQueues(); return; }
    var qBtn = e.target.closest('[data-q2-queue]');
    if (qBtn) { selectQueue(qBtn.getAttribute('data-q2-queue')); return; }
    var tBtn = e.target.closest('[data-q2-ref]');
    if (tBtn) { selectTicket(tBtn.getAttribute('data-q2-ref')); return; }
    var dgFold = e.target.closest('[data-q2-dg-fold]');
    if (dgFold) { e.stopPropagation(); setDiagramCollapsed(true); return; }
    var dgExpand = e.target.closest('[data-q2-dg-expand]');
    if (dgExpand) { e.stopPropagation(); setDiagramCollapsed(false); return; }
    var briefToggle = e.target.closest('[data-q2-brief-toggle]');
    if (briefToggle) {
      e.stopPropagation();
      setBriefCollapsed(state.queue, !briefCollapsed(state.queue));
      renderAttend();
      return;
    }
    var tendBtn = e.target.closest('[data-q2-attend-tend]');
    if (tendBtn) {
      e.stopPropagation();
      if (!tendBtn.disabled) tendQueue();
      return;
    }
    var attendRefreshBtn = e.target.closest('[data-q2-attend-refresh]');
    if (attendRefreshBtn) {
      e.stopPropagation();
      if (!attendRefreshBtn.disabled) refreshAttend();
      return;
    }
    var attendSkipNowBtn = e.target.closest('[data-q2-attend-skip-now]');
    if (attendSkipNowBtn) {
      e.stopPropagation();
      if (!attendSkipNowBtn.disabled) skipAttendQuestion();
      return;
    }
    var attendOptBtn = e.target.closest('[data-q2-attend-answer-opt]');
    if (attendOptBtn) {
      e.stopPropagation();
      if (!attendOptBtn.disabled) {
        var oi = parseInt(attendOptBtn.getAttribute('data-q2-attend-answer-opt'), 10) || 0;
        var q = state.attendQuestion || {};
        var optText = (q.options || [])[oi];
        if (optText) answerAttendQuestion(optText);
      }
      return;
    }
    var attendSendBtn = e.target.closest('[data-q2-attend-answer-send]');
    if (attendSendBtn) {
      e.stopPropagation();
      if (!attendSendBtn.disabled) {
        var attendInput = document.querySelector('[data-q2-attend-draft="answer"]');
        var attendText = attendInput ? String(attendInput.value || '').trim() : '';
        if (attendText) answerAttendQuestion(attendText);
      }
      return;
    }
    var attendSkipBtn = e.target.closest('[data-q2-attend-skip]');
    if (attendSkipBtn) {
      e.stopPropagation();
      if (!attendSkipBtn.disabled) {
        answerAttendQuestion('Skip -- use your own best judgment, proceed without waiting on me, and do not re-ask this.');
      }
      return;
    }
    var convT = e.target.closest('[data-q2-conv-toggle], .q2-conv-head');
    if (convT && !e.target.closest('a')) {
      setConvOpen(!convOpen());
      renderDetail();
      return;
    }
    var arm = e.target.closest('[data-q2-arm]');
    if (arm) {
      e.stopPropagation();
      var want = arm.getAttribute('data-q2-arm');
      state.arm = (state.arm === want) ? '' : want;
      renderDetail();
      var ta = document.querySelector('[data-q2-input]');
      if (ta) ta.focus();
      return;
    }
    var cyc = e.target.closest('[data-q2-cycle]');
    if (cyc) {
      e.stopPropagation();
      var field = cyc.getAttribute('data-q2-cycle');
      saveField(field, nextInCycle(field, cyc.getAttribute('data-q2-val')));
      return;
    }
    if (e.target.closest('[data-q2-title-open]')) {
      // A slim list row has clipped text; never seed an editable field from
      // it. Hydration replaces it within milliseconds (see loadDetail).
      if (state.detail && state.detail._slim) { note('Still loading this ticket.'); return; }
      state.editingTitle = true;
      renderDetail();
      var titleTa = document.querySelector('[data-q2-input="title"]');
      if (titleTa) { titleTa.focus(); titleTa.setSelectionRange(titleTa.value.length, titleTa.value.length); }
      return;
    }
    if (e.target.closest('[data-q2-title-cancel]')) {
      state.editingTitle = false;
      renderDetail();
      return;
    }
    if (e.target.closest('[data-q2-title-save]')) {
      var titleVal = document.querySelector('[data-q2-input="title"]');
      var newTitle = titleVal ? titleVal.value.trim() : '';
      if (!newTitle) { note('Title cannot be empty.'); return; }
      state.editingTitle = false;
      saveField('title', newTitle);
      return;
    }
    // The whole log header toggles, not just the caret.
    var logHead = e.target.closest('.q2-logbar-head');
    if (logHead && !e.target.closest('a')) {
      try { localStorage.setItem(LS_LOG_OPEN, logOpen() ? '0' : '1'); } catch (_) {}
      renderLogBar();
      return;
    }
    var logT = e.target.closest('[data-q2-log-toggle]');
    if (logT) {
      try { localStorage.setItem(LS_LOG_OPEN, logOpen() ? '0' : '1'); } catch (_) {}
      renderLogBar();
      return;
    }
    var logBurst = e.target.closest('[data-q2-log-burst]');
    if (logBurst) {
      e.stopPropagation();
      var burstKey = logBurst.getAttribute('data-q2-log-burst');
      state.logBurstOpen[burstKey] = !state.logBurstOpen[burstKey];
      renderLogBar();
      return;
    }
    if (e.target.closest('[data-q2-more]')) {
      state.closedCap += CLOSED_CAP;
      renderTickets({ force: true });
      return;
    }
    if (e.target.closest('#q2ClosedBtn')) { state.showClosed = !state.showClosed; renderTickets({ force: true }); return; }
    if (e.target.closest('#q2EditPromptBtn')) { showQueueLearningsInDetail(); return; }
    if (e.target.closest('[data-q2-modal-close]')) { closeModal(); return; }
    if (e.target.closest('#q2NewTicketBtn')) { openNewTicket(); return; }
    if (e.target.closest('#q2NewQueueBtn')) { openQueueConfig(''); return; }
    var cfgOpen = e.target.closest('[data-q2-cfg-open]');
    if (cfgOpen) {
      if (!state.queue) { note('Pick a queue first.'); return; }
      openQueueConfig(state.queue, cfgOpen.getAttribute('data-q2-cfg-open'));
      return;
    }
    if (e.target.closest('#q2DuplicateQueueBtn')) {
      if (!state.queue) { note('Pick a queue first.'); return; }
      openQueueConfig('', '', { duplicateOf: state.queue });
      return;
    }
    if (e.target.closest('#q2QueueSettingsBtn')) {
      if (!state.queue) { note('Pick a queue first.'); return; }
      openQueueConfig(state.queue);
      return;
    }
    var fileBtn = e.target.closest('[data-q2-file-ticket]');
    if (fileBtn) { fileTicket(fileBtn); return; }
    var saveQ = e.target.closest('[data-q2-save-queue]');
    if (saveQ) { saveQueueConfig(saveQ); return; }
  });

  // Queue rows are divs now (they contain a real button), so the Enter/Space
  // activation a <button> gave for free has to be restored by hand.
  document.addEventListener('keydown', function (e) {
    var titleTa = e.target.closest && e.target.closest('[data-q2-input="title"]');
    if (titleTa) {
      if (e && (e.isComposing || e.keyCode === 229)) return;
      if (e.key === 'Escape') { e.preventDefault(); state.editingTitle = false; renderDetail(); return; }
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        var newTitle = titleTa.value.trim();
        if (!newTitle) { note('Title cannot be empty.'); return; }
        state.editingTitle = false;
        saveField('title', newTitle);
      }
      return;
    }
    if (e.key !== 'Enter' && e.key !== ' ' && e.key !== 'Spacebar') return;
    var row = e.target.closest && e.target.closest('.q2-qrow[data-q2-queue]');
    var all = e.target.closest && e.target.closest('.q2-all-row[data-q2-all-queues]');
    if (all && e.target === all) { e.preventDefault(); selectAllQueues(); return; }
    if (!row || e.target !== row) return;
    e.preventDefault();
    selectQueue(row.getAttribute('data-q2-queue'));
  });

  var searchInput = $('q2Search');
  if (searchInput) {
    searchInput.addEventListener('input', function () {
      state.search = searchInput.value || '';
      renderTickets({ force: true });
    });
  }

  // ── column resizers ──────────────────────────────────────────────────────
  // Both handles drive a CSS custom property on :root, so the grid is the only
  // thing that reacts and no render pass is needed while dragging.
  var COLS = {
    queues:  { varName: '--q2-queues-w',  key: 'ccc-q2-w-queues',  def: 300, min: 170, max: 560 },
    tickets: { varName: '--q2-tickets-w', key: 'ccc-q2-w-tickets', def: 440, min: 260, max: 900 }
  };

  // `desired` is what the user actually asked for; the applied width is that
  // value clamped to the current viewport. Keeping the two separate is what
  // lets a width survive a narrow-then-widen round trip instead of ratcheting
  // permanently smaller.
  var desired = { queues: COLS.queues.def, tickets: COLS.tickets.def };

  function applyColWidths() {
    ['queues', 'tickets'].forEach(function (which) {
      var spec = COLS[which];
      var other = which === 'queues' ? 'tickets' : 'queues';
      // Reserve room for the other column (at its own minimum) and the detail
      // pane, so the two fixed tracks can never squeeze detail out of view.
      var roomCap = window.innerWidth - COLS[other].min - 240;
      var cap = Math.max(spec.min, Math.min(spec.max, roomCap));
      var w = Math.round(Math.min(cap, Math.max(spec.min, desired[which])));
      document.documentElement.style.setProperty(spec.varName, w + 'px');
    });
  }

  function setColWidth(which, px, persist) {
    if (!COLS[which]) return;
    desired[which] = px;
    applyColWidths();
    if (persist) {
      try { localStorage.setItem(COLS[which].key, String(Math.round(px))); } catch (_) {}
    }
  }

  function readColWidth(which) { return desired[which]; }

  (function initColWidths() {
    Object.keys(COLS).forEach(function (which) {
      var saved = null;
      try { saved = localStorage.getItem(COLS[which].key); } catch (_) {}
      var n = parseFloat(saved);
      if (!isNaN(n)) desired[which] = n;
    });
    applyColWidths();
  })();

  document.querySelectorAll('[data-q2-resize]').forEach(function (handle) {
    var which = handle.getAttribute('data-q2-resize');
    var spec = COLS[which];
    if (!spec) return;

    handle.addEventListener('pointerdown', function (e) {
      if (e.button !== 0) return;
      e.preventDefault();
      var startX = e.clientX;
      var startW = readColWidth(which);
      handle.setPointerCapture(e.pointerId);
      handle.classList.add('is-dragging');
      document.body.classList.add('q2-resizing');

      function onMove(ev) { setColWidth(which, startW + (ev.clientX - startX), false); }
      function onUp() {
        handle.removeEventListener('pointermove', onMove);
        handle.removeEventListener('pointerup', onUp);
        handle.removeEventListener('pointercancel', onUp);
        handle.classList.remove('is-dragging');
        document.body.classList.remove('q2-resizing');
        setColWidth(which, readColWidth(which), true);
      }
      handle.addEventListener('pointermove', onMove);
      handle.addEventListener('pointerup', onUp);
      handle.addEventListener('pointercancel', onUp);
    });

    handle.addEventListener('dblclick', function () { setColWidth(which, spec.def, true); });

    handle.addEventListener('keydown', function (e) {
      var step = e.shiftKey ? 40 : 12;
      if (e.key === 'ArrowLeft') { e.preventDefault(); setColWidth(which, readColWidth(which) - step, true); }
      else if (e.key === 'ArrowRight') { e.preventDefault(); setColWidth(which, readColWidth(which) + step, true); }
      else if (e.key === 'Home') { e.preventDefault(); setColWidth(which, spec.def, true); }
    });
  });

  // A narrowed window can leave saved widths wider than the viewport. Re-clamp
  // without persisting, so the user's chosen width returns when they widen back.
  window.addEventListener('resize', function () {
    setColWidth('queues', readColWidth('queues'), false);
    setColWidth('tickets', readColWidth('tickets'), false);
  });

  // ── activity-log resizer ─────────────────────────────────────────────────
  // Same drag pattern as the column resizers, but vertical: drags the log
  // band's height instead of a column's width. The CSS var falls back to the
  // original 28% when nothing has been dragged yet.
  var LOGBAR_KEY = 'ccc-q2-logbar-h';
  var LOGBAR_MIN = 96;

  function logbarMax() {
    var host = $('q2LogBar');
    var avail = (host && host.parentElement) ? host.parentElement.clientHeight : window.innerHeight;
    return Math.max(LOGBAR_MIN, Math.round(avail * 0.7));
  }

  function setLogbarHeight(px, persist, maxPx) {
    // maxPx lets a gesture cap at the band's starting height when fill mode
    // has already grown it past the 70% max — otherwise the first drag snaps
    // the band smaller and the top edge moves opposite the cursor (CCC-1168).
    var cap = (maxPx != null) ? maxPx : logbarMax();
    var h = Math.round(Math.max(LOGBAR_MIN, Math.min(cap, px)));
    document.documentElement.style.setProperty('--q2-logbar-h', h + 'px');
    // A dragged height is exact: stop the band's default fill-to-bottom
    // growth (CSS .is-sized) so the user gets the size they set.
    var host = $('q2LogBar');
    if (host) host.classList.add('is-sized');
    if (persist) {
      try { localStorage.setItem(LOGBAR_KEY, String(h)); } catch (_) {}
    }
    return h;
  }

  (function initLogbarHeight() {
    var saved = null;
    try { saved = localStorage.getItem(LOGBAR_KEY); } catch (_) {}
    var n = parseFloat(saved);
    if (!isNaN(n)) setLogbarHeight(n, false, Math.max(logbarMax(), n));
  })();

  var logbarHandle = document.querySelector('[data-q2-resize-v="logbar"]');
  if (logbarHandle) {
    logbarHandle.addEventListener('pointerdown', function (e) {
      if (e.button !== 0) return;
      e.preventDefault();
      var startY = e.clientY;
      var host = $('q2LogBar');
      var startH = host ? host.getBoundingClientRect().height : LOGBAR_MIN;
      // Above the 70% max the gesture may only shrink (or grow back to the
      // starting size) — never snap below startH mid-drag.
      var dragMax = Math.max(logbarMax(), startH);
      logbarHandle.setPointerCapture(e.pointerId);
      logbarHandle.classList.add('is-dragging');
      document.body.classList.add('q2-resizing-v');

      // Dragging the handle up (clientY decreases) grows the log band below it.
      function onMove(ev) { setLogbarHeight(startH + (startY - ev.clientY), false, dragMax); }
      function onUp() {
        logbarHandle.removeEventListener('pointermove', onMove);
        logbarHandle.removeEventListener('pointerup', onUp);
        logbarHandle.removeEventListener('pointercancel', onUp);
        logbarHandle.classList.remove('is-dragging');
        document.body.classList.remove('q2-resizing-v');
        var host2 = $('q2LogBar');
        if (host2) setLogbarHeight(host2.getBoundingClientRect().height, true, dragMax);
      }
      logbarHandle.addEventListener('pointermove', onMove);
      logbarHandle.addEventListener('pointerup', onUp);
      logbarHandle.addEventListener('pointercancel', onUp);
    });

    logbarHandle.addEventListener('dblclick', function () {
      document.documentElement.style.removeProperty('--q2-logbar-h');
      var resetHost = $('q2LogBar');
      if (resetHost) resetHost.classList.remove('is-sized');
      try { localStorage.removeItem(LOGBAR_KEY); } catch (_) {}
    });

    logbarHandle.addEventListener('keydown', function (e) {
      var step = e.shiftKey ? 60 : 20;
      var host = $('q2LogBar');
      var cur = host ? host.getBoundingClientRect().height : LOGBAR_MIN;
      var keyMax = Math.max(logbarMax(), cur);
      if (e.key === 'ArrowUp') { e.preventDefault(); setLogbarHeight(cur + step, true, keyMax); }
      else if (e.key === 'ArrowDown') { e.preventDefault(); setLogbarHeight(cur - step, true, keyMax); }
      else if (e.key === 'Home') {
        e.preventDefault();
        document.documentElement.style.removeProperty('--q2-logbar-h');
        var homeHost = $('q2LogBar');
        if (homeHost) homeHost.classList.remove('is-sized');
        try { localStorage.removeItem(LOGBAR_KEY); } catch (_) {}
      }
    });
  }

  // ── attendant band height handle ─────────────────────────────────────────
  // Same idiom as the logbar handle above, with the drag direction inverted:
  // this handle sits BELOW the band it resizes, so dragging DOWN grows it.
  // Variable/localStorage names still say "brief" -- it's the same band,
  // now showing the queue attendant instead of the status brief, and an
  // existing saved height/collapse preference should carry over unchanged.
  var BRIEF_HMIN = 90;
  var BRIEF_HKEY = 'q2.brief.height';

  function briefHeightMax() {
    var host = $('q2Brief');
    var avail = (host && host.parentElement) ? host.parentElement.clientHeight : window.innerHeight;
    return Math.max(BRIEF_HMIN, Math.round(avail * 0.75));
  }

  function setBriefHeight(px, persist) {
    var h = Math.round(Math.max(BRIEF_HMIN, Math.min(briefHeightMax(), px)));
    document.documentElement.style.setProperty('--q2-brief-h', h + 'px');
    if (persist) {
      try { localStorage.setItem(BRIEF_HKEY, String(h)); } catch (_) {}
    }
    return h;
  }

  function resetBriefHeight() {
    document.documentElement.style.removeProperty('--q2-brief-h');
    try { localStorage.removeItem(BRIEF_HKEY); } catch (_) {}
  }

  (function initBriefHeight() {
    var saved = null;
    try { saved = localStorage.getItem(BRIEF_HKEY); } catch (_) {}
    var n = parseFloat(saved);
    if (!isNaN(n)) setBriefHeight(n, false);
  })();

  var briefHandle = document.querySelector('[data-q2-resize-v="brief"]');
  if (briefHandle) {
    briefHandle.addEventListener('pointerdown', function (e) {
      if (e.button !== 0) return;
      e.preventDefault();
      var startY = e.clientY;
      var host = $('q2Brief');
      var startH = host ? host.getBoundingClientRect().height : BRIEF_HMIN;
      briefHandle.setPointerCapture(e.pointerId);
      briefHandle.classList.add('is-dragging');
      document.body.classList.add('q2-resizing-v');

      function onMove(ev) { setBriefHeight(startH + (ev.clientY - startY), false); }
      function onUp() {
        briefHandle.removeEventListener('pointermove', onMove);
        briefHandle.removeEventListener('pointerup', onUp);
        briefHandle.removeEventListener('pointercancel', onUp);
        briefHandle.classList.remove('is-dragging');
        document.body.classList.remove('q2-resizing-v');
        var host2 = $('q2Brief');
        if (host2) setBriefHeight(host2.getBoundingClientRect().height, true);
      }
      briefHandle.addEventListener('pointermove', onMove);
      briefHandle.addEventListener('pointerup', onUp);
      briefHandle.addEventListener('pointercancel', onUp);
    });

    briefHandle.addEventListener('dblclick', resetBriefHeight);

    briefHandle.addEventListener('keydown', function (e) {
      var step = e.shiftKey ? 60 : 20;
      var host = $('q2Brief');
      var cur = host ? host.getBoundingClientRect().height : BRIEF_HMIN;
      if (e.key === 'ArrowDown') { e.preventDefault(); setBriefHeight(cur + step, true); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); setBriefHeight(cur - step, true); }
      else if (e.key === 'Home') { e.preventDefault(); resetBriefHeight(); }
    });
  }

  // Glyph buttons in the markup are filled with drawn icons here, so the page
  // never depends on a font shipping a decent gear or plus.
  document.querySelectorAll('[data-q2-icon]').forEach(function (el) {
    var k = el.getAttribute('data-q2-icon');
    el.innerHTML = k === 'gear' ? ICON_GEAR : k === 'copy' ? ICON_COPY : ICON_PLUS;
  });

  loadConfigs().then(renderAll);

  // Every "kept warm" worker card's countdown span (data-q2-release-at, an
  // absolute epoch-ms deadline set once at render time -- see
  // workerCardHtml) ticks independently of the 5s poll / per-minute repaint
  // bucket, so the seconds visibly count down instead of jumping once a
  // minute.
  function tickCountdowns() {
    if (document.hidden) return;
    var now = Date.now();
    document.querySelectorAll('[data-q2-release-at]').forEach(function (el) {
      var at = parseInt(el.getAttribute('data-q2-release-at'), 10);
      if (!isFinite(at)) return;
      el.textContent = countdownClock(at - now);
    });
  }

  // ── boot ─────────────────────────────────────────────────────────────────
  renderQueues();  // "Loading queues…" until the first fetch lands
  // The global history view does not need the queue census to paint a saved
  // graph. Restore it before unrelated queue/status requests finish.
  try { state.viewAll = localStorage.getItem(LS_VIEW_ALL) === '1'; } catch (_) {}
  if (state.viewAll) renderDiagram();
  refresh();
  setInterval(function () {
    if (document.hidden) return;
    refresh();
  }, POLL_MS);
  setInterval(tickCountdowns, 1000);

  // Lets same-page callers (e.g. the annotate widget, which files a ticket
  // straight into this board's own queue) skip the up-to-5s poll wait and
  // show a just-filed ticket immediately.
  window.q2Refresh = refresh;
})();
