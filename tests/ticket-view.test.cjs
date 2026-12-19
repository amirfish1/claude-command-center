// Ticket view folds All and its filters into Workers.
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
const QA = require('../static/queue-attention.js');
const app = require('./legacy-dashboard-source.cjs');
const navSource = fs.readFileSync(path.join(__dirname, '../static/sidebar-navigation.js'), 'utf8');
const slice = (start, end) => {
  const from = app.indexOf(start), to = app.indexOf(end, from);
  assert.ok(from >= 0 && to > from, 'missing ' + start);
  return app.slice(from, to);
};

function storage(initial = {}) {
  const values = new Map(Object.entries(initial));
  return { getItem: k => (values.has(k) ? values.get(k) : null), setItem: (k, v) => values.set(k, String(v)) };
}

// The switch, the tab mapping and the tab normaliser, wired as app.js wires them.
function preference({ flag = true, stored = null } = {}) {
  const listeners = {};
  const knob = { hidden: true, attrs: {}, listeners: {},
    setAttribute(k, v) { this.attrs[k] = v; },
    addEventListener(name, fn) { this.listeners[name] = fn; } };
  const window = { cccDecisionTabKey: () => 'decisions2',
    addEventListener: (name, fn) => { listeners[name] = fn; } };
  const local = storage(stored === null ? {} : { 'ccc-ticket-view': stored });
  const renders = [];
  const ctx = { window, ff: key => key === 'idea_tickets' ? flag : true, portableRailTabKeys: () => [], localStorage: local, sessionStorage: storage(),
    document: { getElementById: id => (id === 'ticketViewToggle' ? knob : null) },
    renderArchiveList: () => renders.push(1), _syncMobileBottomNav: () => {},
    flags: { idea_tickets: flag } };
  vm.createContext(ctx);
  vm.runInContext(navSource, ctx);
  vm.runInContext('function ideaTicketsOn() { return !!flags.idea_tickets; }\n'
    + slice('  function ticketViewOn()', '  function ff(name)'), ctx);
  return { ctx, knob, nav: window.CCCNavigation, local, listeners, renders };
}

test('the switch is off by default, persists, and retires All and its filters', () => {
  const { ctx, knob, nav, local, renders } = preference();
  assert.equal(ctx.ticketViewOn(), false);
  assert.equal(knob.hidden, false);
  assert.equal(knob.attrs['aria-checked'], 'false');
  assert.equal(nav.getTab(), 'alltickets');
  assert.equal(ctx.normalizeSidebarTabKey('ideas'), 'ideas');

  knob.listeners.click();
  assert.equal(ctx.ticketViewOn(), true);
  assert.equal(local.getItem('ccc-ticket-view'), '1');
  assert.equal(knob.attrs['aria-checked'], 'true');
  assert.equal(renders.length, 1, 'the list repaints at once');
  // Every reader sees the tab that is on screen, including raw getTab() callers.
  assert.equal(nav.getTab(), 'workers');
  for (const tab of ['alltickets', 'ideas', 'smallbugs', 'coding', 'inprogress', 'nonsense']) {
    assert.equal(ctx.normalizeSidebarTabKey(tab), 'workers', tab);
  }
  for (const tab of ['queues', 'jobs', 'archived', 'issues']) {
    assert.equal(ctx.normalizeSidebarTabKey(tab), tab);
  }
  assert.equal(ctx.normalizeSidebarTabKey('decisions'), 'decisions2');
  nav.setTab('smallbugs');
  assert.equal(nav.getTab(), 'workers', 'a spawn that lands on Small bugs still shows Workers');
  nav.setTab('jobs');
  assert.equal(nav.getTab(), 'jobs');

  nav.setTab('ideas');
  knob.listeners.click();
  assert.equal(ctx.ticketViewOn(), false);
  assert.equal(local.getItem('ccc-ticket-view'), '0');
  assert.equal(nav.getTab(), 'alltickets');
  assert.equal(nav.getTicketFilter(), 'ideas', 'turning it off retains the category');
});

test('without idea tickets the switch is hidden and a stored preference does nothing', () => {
  const { ctx, knob, nav, listeners } = preference({ flag: false, stored: '1' });
  assert.equal(ctx.ticketViewOn(), false);
  assert.equal(knob.hidden, true);
  assert.equal(nav.getTab(), 'alltickets');
  assert.equal(ctx.normalizeSidebarTabKey('alltickets'), 'coding');
  // The flag list arrives after boot.
  ctx.flags.idea_tickets = true;
  listeners['ccc:flags']();
  assert.equal(knob.hidden, false);
  assert.equal(knob.attrs['aria-checked'], 'true');
  assert.equal(nav.getTab(), 'workers');
});

test('another window flipping the switch is followed', () => {
  const { ctx, local, listeners, knob } = preference();
  assert.equal(ctx.ticketViewOn(), false);
  local.setItem('ccc-ticket-view', '1');
  listeners.storage({ key: 'ccc-other' });
  assert.equal(ctx.ticketViewOn(), false, 'unrelated keys do not re-read the preference');
  listeners.storage({ key: 'ccc-ticket-view' });
  assert.equal(ctx.ticketViewOn(), true);
  assert.equal(knob.attrs['aria-checked'], 'true');
});

// Lane membership and the render budget.
const modelCode = slice('  const _NON_WORKER_SPAWNED_VIAS', '  function _sidebarBudgetNaturalLane(');
const foldCode = slice('  function _continuationFoldMaps(', '  let _f2ContinuationEdgesCache');
const budgetCode = slice('  function _sidebarBudgetIdeaLane(', '  // What an empty list says');
function lanes(rows, { ticketView = true, f2 = {} } = {}) {
  const context = { Map, Set, currentConversation: '',
    _workerRoleFromPrompt: () => '',
    workerSelfTicketRef: () => '', workerRowFacts: () => ({ isHelper: false, ticketRef: '' }),
    f2LocalParents: () => ({}),
    f2EffectiveParentSessionId: (id, parent) => f2[id] || parent || '',
    _ultraFreshCurrent: row => row,
    continuationParentId: row => row.continued_from_session_id || '',
    ideaTicketsOn: () => true, ticketViewOn: () => ticketView,
    // These fixture rows have no live overlay; the current row is the input.
    _ultraFreshCurrent: row => row,
    _uxqHealthCache: { worker_session_ids: [] }, _wtWorkersCache: {}, _wtWorkerConvsCache: {},
    classifyKanbanColumn: row => (row.archived ? 'archived' : 'active'),
    isApprovalAskRow: () => false, _archiveEngineFilter: () => '', _archiveEngineAllowsRow: () => true,
    _archiveWindowCutoff: () => 0, _archiveWindowAllowsRow: () => true,
    _archiveWindowRowTs: row => row.modified || 0 };
  vm.runInNewContext(foldCode + modelCode + budgetCode, context);
  const model = context._sidebarLaneModel(rows);
  const page = (tab, limit = 240) => context._boundSidebarRowsForRender(rows, limit, tab, {
    matches: row => model.matches(row, tab, false), priority: row => model.priority(row, tab),
    parentIds: model.parentIds, search: false });
  return { model, page };
}
const row = (id, extra = {}) => ({ session_id: id, modified: 100, engine: 'codex', ...extra });

test('Workers holds what All showed, and nothing changes while the switch is off', () => {
  const feature = row('feature', { idea_ticket: { ref: 'IDEAS-1', queue: 'IDEAS' } });
  const bug = row('bug', { idea_ticket: { ref: 'SMALL-BUGS-2', queue: 'SMALL-BUGS' } });
  const helper = row('helper', { parent_session_id: 'feature' });
  const terminal = row('terminal');
  const worker = row('worker', { spawned_lane: 'workers' });
  const chat = row('chat', { spawned_lane: 'other' });
  const rows = [feature, bug, helper, terminal, worker, chat];

  const on = lanes(rows).model;
  assert.equal(on.ticketView, true);
  for (const r of [feature, bug, helper, terminal, worker]) assert.equal(on.matches(r, 'workers', false), true, r.session_id);
  assert.equal(on.matches(chat, 'workers', false), false);
  assert.equal(on.matches(chat, 'archived', false), true);
  assert.equal(on.ticketFor(helper).ref, 'IDEAS-1', 'a helper is listed under its family ticket');
  assert.equal(on.priority(feature, 'workers'), true);
  assert.equal(on.priority(worker, 'workers'), false);
  assert.equal(on.priority(feature, 'archived'), false);

  const off = lanes(rows, { ticketView: false }).model;
  assert.equal(off.ticketView, false);
  for (const r of [feature, bug, helper, terminal, chat]) assert.equal(off.matches(r, 'workers', false), false, r.session_id);
  assert.equal(off.matches(worker, 'workers', false), true);
  assert.equal(off.priority(feature, 'workers'), false);
});

test('with a ticket habit, sessions with no ticket stay in Other', () => {
  const rows = Array.from({ length: 60 }, (_, i) => row('terminal-' + i));
  rows.push(row('feature', { idea_ticket: { ref: 'IDEAS-1', queue: 'IDEAS' } }));
  const { model } = lanes(rows);
  assert.equal(model.ticketlessInAll, false);
  assert.equal(model.matches(rows[0], 'workers', false), false);
  assert.equal(model.matches(rows[0], 'archived', false), true);
  assert.equal(model.matches(rows[60], 'workers', false), true);
});

test('owner tickets and the worker fleet share the page; neither pushes the other off', () => {
  const tickets = Array.from({ length: 30 }, (_, i) => row('ticket-' + i, {
    modified: i, idea_ticket: { ref: 'IDEAS-' + i, queue: 'IDEAS' } }));
  const workers = Array.from({ length: 600 }, (_, i) => row('worker-' + i, { spawned_lane: 'workers', modified: 1000 + i }));
  const rows = [...workers, ...tickets, ...Array.from({ length: 60 }, (_, i) => row('terminal-' + i))];
  const { page } = lanes(rows);
  const first = page('workers');
  assert.ok(tickets.every(t => first.rows.includes(t)), 'every owner ticket is on the first page');
  assert.equal(first.omittedFirst, 0, 'so Workers offers no extra page for them');
  assert.ok(first.omitted > 0 && first.rows.length <= 240);
  assert.equal(first.rows.filter(r => workers.includes(r)).length, 210, 'workers take what the tickets leave');

  // More owner tickets than one page holds: the footer appears and converges.
  const many = Array.from({ length: 300 }, (_, i) => row('many-' + i, {
    modified: i, idea_ticket: { ref: 'IDEAS-' + (100 + i), queue: 'IDEAS' } }));
  const big = lanes([...workers, ...many, ...Array.from({ length: 60 }, (_, i) => row('t-' + i))]);
  const crowded = big.page('workers');
  assert.equal(crowded.omittedFirst, 180);
  assert.equal(crowded.rows.filter(r => workers.includes(r)).length, 120, 'a long ticket history leaves workers half');
  assert.ok(workers.slice(-120).every(w => crowded.rows.includes(w)), 'and those are the newest workers');
  assert.equal(big.page('workers', 480).omittedFirst, 60);
  assert.equal(big.page('workers', 720).omittedFirst, 0);
});

// The Workers ticket list.
function workersList(extra = {}) {
  const ctx = { window: { QueueAttention: QA }, _workersTicketSessions: new Map(),
    _workersIdeaTicketActivity: new Map(),
    _uxqItemRef: item => item.ref, _uxqTicketAttention: item => QA.project(item, { explain: true }),
    _applyLiveOverlayToRow: c => c, _ultraFreshCurrent: c => c,
    workerStateBucket: c => c.bucket, rowOutcomeView: c => c.outcome || {},
    ticketSessionSection: c => c.section, ...extra };
  vm.createContext(ctx);
  vm.runInContext(slice('  function _uxqWithMachine(', '  let _workersTabWasActive')
    + slice('  function _workersMeaningfulUpdate(', '  // Compact history rows'), ctx);
  return ctx;
}

test('an idea ticket is dated by its sessions and labelled Feature or Small bug', () => {
  const ctx = workersList();
  const items = [
    { ref: 'IDEAS-1', status: 'open', title: 'A feature' },
    { ref: 'SMALL-BUGS-2', status: 'open', claimed_at: '2026-01-05T00:00:00Z', claimed_by: 'worker-9' },
    { ref: 'IDEAS-3', status: 'open', title: 'No session in the list' },
    { ref: 'CCC-4', status: 'open' },
    { ref: 'session:abc', _sessionOnly: true },
  ];
  assert.equal(ctx._workersIdeaTicketRows(items).length, 0, 'nothing until a session is listed');
  ctx._workersIdeaTicketActivity.set('IDEAS-1', Date.parse('2026-01-02T00:00:00Z'));
  ctx._workersIdeaTicketActivity.set('SMALL-BUGS-2', Date.parse('2026-01-01T00:00:00Z'));
  const rows = ctx._workersIdeaTicketRows(items);
  assert.deepEqual(Array.from(rows, r => r.item.ref), ['IDEAS-1', 'SMALL-BUGS-2']);
  assert.equal(rows[0].at, '2026-01-02T00:00:00.000Z');
  assert.equal(rows[0].worker, 'Feature');
  assert.equal(rows[1].at, '2026-01-05T00:00:00.000Z', 'a later recorded claim still counts');
  assert.equal(rows[1].worker, 'worker-9');
  assert.equal(ctx._workersIdeaTicket({ ref: 'CCC-4' }), false);
  assert.equal(ctx._workersIdeaTicket({ ref: 'IDEAS-12' }), true);
});

test('an idea ticket takes its state from its sessions, in the sections the old tabs used', () => {
  const ctx = workersList();
  const state = (cards, decision = {}) => {
    ctx._workersTicketSessions.set('IDEAS-1', { cards });
    return ctx._workersTicketState({ ref: 'IDEAS-1', status: 'open', ...decision });
  };
  assert.deepEqual({ ...state([{ section: 'active', outcome: { kind: 'working' } }]) }, { label: 'Working', rank: 0, css: 'is-working' });
  const sessions = [{ section: 'finished' }, { section: 'needs-you' }];
  const current = { _workerSessionQuestion: 'Choose the layout.' };
  assert.equal(state(sessions, current).label, 'Needs you');
  assert.equal(state(sessions).label, 'Finished', 'a stale session section cannot revive a question');
  assert.equal(state([{ section: 'active' }]).label, 'Open');
  assert.equal(state([{ section: 'finished' }]).label, 'Finished');
  assert.equal(state([{ section: 'archived' }]).label, 'Archived');
  assert.ok(state([{ section: 'archived' }]).rank > state([{ section: 'active' }]).rank, 'archived work sinks');
  ctx._workersTicketSessions.set('IDEAS-1', { cards: [{ section: 'finished' }] });
  assert.equal(ctx._workersTicketState({ ref: 'IDEAS-1', status: 'closed' }).label, 'Resolved');
  // The owner's next step is the context line; worker tickets keep their own rule.
  const asking = { outcome: { kind: 'next', text: 'Choose the layout.' } };
  assert.equal(ctx._workersTicketContext({ ref: 'IDEAS-1', status: 'open', ...current }, asking).text, 'Choose the layout.');
  assert.equal(ctx._workersTicketContext({ ref: 'CCC-4', status: 'in_progress' }, asking), null);
  // "Workers cannot claim this yet" is about worker tickets, not the owner's own.
  const unready = { status: 'open', readiness: 'needs-spec' };
  assert.equal(ctx._workersTicketContext({ ...unready, ref: 'IDEAS-1', ...current }, asking).text, 'Choose the layout.');
  assert.equal(ctx._workersTicketContext({ ...unready, ref: 'IDEAS-1' }, { outcome: {} }), null);
  assert.match(ctx._workersTicketContext({ ...unready, ref: 'CCC-4' }, null).text, /cannot claim/);
  const question = { ref: 'IDEAS-1', status: 'open', needs_input: true, block_question: 'Choose: narrow or wide.' };
  assert.match(ctx._workersTicketContext({ ...question, _workerOwnerWait: true }, asking).text, /narrow or wide/, 'a recorded question still leads');
});

test('a ticket name opens its only listed session or its known claimer', () => {
  const ctx = workersList({
    conversationsData: [{ id: 'devincli-claimer', session_id: 'devincli-claimer' }, { id: 'closer', session_id: 'closer' }],
  });
  const open = (item, sessions) => ctx._workersTicketOpenSession(item, sessions);
  assert.equal(open({ ref: 'CCC-1' }, { count: 1, lanes: 1, cards: [{ id: 'owner' }, { id: 'lane' }] }), 'owner');
  const topics = { count: 2, lanes: 3,
    cards: [{ id: 'old', modified: 1 }, { id: 'old-lane', modified: 99, bucket: 'working' }, { id: 'new', modified: 5 }],
    roots: [{ id: 'old', modified: 1 }, { id: 'new', modified: 5 }] };
  assert.equal(open({ ref: 'CCC-2' }, topics), '', 'multiple topics are disclosed without choosing a session');
  topics.roots[0].bucket = 'needs-you';
  assert.equal(open({ ref: 'CCC-2', claimed_session_id: 'claimer' }, topics), '',
    'a pending decision and a known claimer still leave multiple topics to disclose');
  assert.equal(open({ ref: 'CCC-3', claimed_session_id: 'claimer' }, undefined), 'devincli-claimer');
  assert.equal(open({ ref: 'CCC-4', timeline: [{ event: 'claim', by: { session_id: 'gone' } }, { event: 'close', by: { session_id: 'closer' } }] }, undefined), '',
    'a known session in ticket history does not become the click target');
  assert.equal(open({ ref: 'CCC-5', claimed_session_id: 'unknown' }, undefined), '', 'no dead link for a session the list never loaded');
  const parked = { ref: 'OPS-6', status: 'awaiting_answer', history: [
    { event: 'filed', by: { kind: 'system' } },
    { event: 'claim', by: { session_id: 'worker-a' } },
    { event: 'park', session: 'worker-a' }] };
  assert.equal(open(parked, undefined), 'worker-a', 'a parked ticket opens the one session its history names');
  assert.equal(open({ ...parked, history: [...parked.history, { event: 'claim', by: { session_id: 'worker-b' } }] }, undefined), '',
    'two sessions in history are never guessed between');
});

test('the ticket filter follows its destination, including merged Workers', () => {
  const render = slice('  function _ticketViewRetiredTab(', '  function setTicketView(')
    + slice('    const _tabDefs = _ticketView', '    const _tabEmpty =')
    + '\n[_tabBarHtml, _ticketFilterHtml]';
  for (const merged of [false, true]) for (const key of ['alltickets', 'ideas', 'smallbugs', 'workers', 'archived']) {
    const [bar, filter] = vm.runInNewContext(render, {
      _sidebarTab: key, _ticketView: merged, _ideaTicketsOn: true, _otherTabDef: ['archived', 'Other', 0],
      _sidebarLanes: { counts: { alltickets: 2 } }, _otherTabCount: 0,
      _jobsTabCount: () => 0, _uxqHealthCache: null, portableRailTabKeys: () => [],
      ff: () => false, window: {}, escapeHtml: String, simpleLabel: String,
    });
    if (key === 'archived') {
      assert.match(bar, /summary class="conv-tab is-current">Other sessions/);
      assert.equal(filter, '');
      continue;
    }
    assert.equal(bar.includes('My work'), !merged);
    assert.match(bar, /sidebar-destinations[\s\S]*More[\s\S]*Task queues/);
    assert.doesNotMatch(bar.split('sidebar-destinations')[0], /data-conv-tab="queues"/);
    assert.doesNotMatch(bar, /data-conv-tab="(ideas|smallbugs)"/);
    if (key === 'workers' && !merged) assert.equal(filter, '');
    else {
      const tab = merged ? 'workers' : 'alltickets';
      assert.ok(bar.includes('conv-tab is-active" data-conv-tab="' + tab + '"'));
      const category = key === 'workers' ? 'alltickets' : key;
      assert.ok(filter.includes('value="' + category + '" selected'));
    }
  }
});

test('client sessions become a primary tab directly after Workers only when present', () => {
  const render = slice('  function _ticketViewRetiredTab(', '  function setTicketView(')
    + slice('    const _tabDefs = _ticketView', '    const _tabEmpty =') + '\n_tabBarHtml';
  for (const hasClients of [true, false]) {
    const bar = vm.runInNewContext(render, {
      _sidebarTab: 'archived', _ticketView: false, _ideaTicketsOn: true, _otherTabDef: ['archived', 'Other', 1],
      _sidebarLanes: {hasClients, counts: {}}, _otherTabCount: 1, _arcEngineFilter: 'eve',
      _jobsTabCount: () => 0, _uxqHealthCache: null, portableRailTabKeys: () => [],
      ff: () => false, window: {}, escapeHtml: String, simpleLabel: String,
    });
    assert.equal(bar.includes('data-conv-tab="clients"'), hasClients);
    if (hasClients) {
      const workersAt = bar.indexOf('data-conv-tab="workers"');
      const clientsAt = bar.indexOf('data-conv-tab="clients"');
      const moreAt = bar.indexOf('class="sidebar-destinations"');
      assert.ok(workersAt >= 0 && clientsAt > workersAt, 'Clients follows Workers');
      assert.ok(moreAt === -1 || clientsAt < moreAt, 'Clients is not inside More');
      assert.match(bar, /data-conv-tab="clients"[^>]*aria-current="page"/);
      assert.match(bar, /data-conv-tab="clients"[\s\S]*?>Clients/);
    }
    assert.match(bar, /data-conv-tab="archived"/);
  }
});

test('Other has one-click client navigation above its filters', () => {
  const render = slice('    const _clientRow =', '    const _engineChip =') + '\n_clientRow';
  const row = (options = {}) => vm.runInNewContext(render, {
    _sidebarTab: 'archived', _ipSearchActive: false, _sidebarLanes: {hasClients: true},
    clientDestination: false, ...options,
  });
  assert.match(row(), /data-archive-engine="eve".*Client sessions/);
  assert.match(row({clientDestination: true}), /Back to Other sessions/);
  assert.equal(row({_sidebarTab: 'workers'}), '');
  assert.equal(row({_sidebarLanes: {hasClients: false}}), '');
  assert.equal(row({_ipSearchActive: true}), '');
  // Check the assembled sidebar so wrapping the row cannot hide or reorder it.
  const assemble = slice('    const _clientTools =', '    const _objectsSplitActive =');
  const sidebar = (clientDestination, search = false) => vm.runInNewContext(assemble + '\n_convListHtml', {
    clientDestination, _clientRow: row({clientDestination, _ipSearchActive: search}),
    _tabBarHtml: 'tabs', _ticketFilterHtml: 'filters', _engineChip: '', _windowChip: '',
    _machineChip: '', _ipSearchActive: search, _searchPrompt: 'search', _tabBody: 'body',
    _toolSearch: false, _showMoreRowsHtml: '',
    archiveSearchStatus: '', archivePageHtml: '',
  });
  assert.equal(sidebar(false), 'tabs' + row() + 'filtersbody');
  assert.match(sidebar(true), /^tabs<div class="client-panel-tools"><button[^>]*data-archive-engine="eve">.*Other<\/button><button[^>]*data-client-panel>Pipeline &amp; outbox<\/button><\/div>filtersbody$/);
  assert.equal(sidebar(true, true), 'tabsfilterssearch');
});

test('client rows keep client names and useful previews while preserving the destination', () => {
  const source = slice('  function clientSidebarInfo(', '  // Compact chat-list time,');
  const info = vm.runInNewContext(source + '\nclientSidebarInfo');
  for (const route of ['Group', 'Old group', 'DM', '']) {
    const full = [route, 'Assistant', 'Example Studio'].filter(Boolean).join(' · ');
    const row = {display_name: full, folder_label: 'Assistant chats'};
    const view = info({...row, last_assistant_preview: 'The class starts at noon.'});
    assert.equal(view.name, 'Example Studio');
    assert.equal(view.full, full);
    assert.equal(view.route, route);
    assert.equal(view.preview, 'The class starts at noon.');
    for (const text of ['No reply', '_(stayed silent: NO_REPLY)_', 'Linked chat · No EVE messages yet',
      'Completion assessment pending.', 'Internal guidance']) {
      assert.equal(info({...row, last_assistant_preview: text}).preview, '');
    }
  }
  assert.equal(info({display_name: 'East · West'}).name, 'East · West');
});
