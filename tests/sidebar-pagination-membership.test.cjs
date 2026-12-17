const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const app = require('./legacy-dashboard-source.cjs');
const modelCode = app.slice(app.indexOf('  const _NON_WORKER_SPAWNED_VIAS'), app.indexOf('  function _sidebarBudgetNaturalLane('));
const foldCode = app.slice(app.indexOf('  function _continuationFoldMaps('), app.indexOf('  let _f2ContinuationEdgesCache'));
const budgetCode = app.slice(app.indexOf('  function _sidebarBudgetIdeaLane('), app.indexOf('  // What an empty list says'));

function setup(rows, {engine = '', cutoff = 0, f2 = {}, workerIds = [], liveWorkers = [], ticketView = false, open = '', views = {}} = {}) {
  const classifications = [];
  const sectioned = [];
  const context = {
    Map, Set, currentConversation: open, _ownerViews: views,
    workerSelfTicketRef: row => row.selfTicket || '',
    _workerRoleFromPrompt: row => row.promptRole || '',
    workerRowFacts: row => ({isHelper: !!row.helperTicket, ticketRef: row.helperTicket}),
    f2LocalParents: () => ({}),
    f2EffectiveParentSessionId: (id, parent) => f2[id] || parent || '',
    continuationParentId: row => row.continued_from_session_id || '',
    ideaTicketsOn: () => true,
    ticketViewOn: () => ticketView,
    _ultraFreshCurrent: row => row.fresh || row,
    ticketSessionSection: row => { sectioned.push(row.session_id); return row.state === 'working' ? 'active' : 'needs-you'; },
    _uxqHealthCache: {worker_session_ids: workerIds}, _wtWorkersCache: {workers: liveWorkers},
    classifyKanbanColumn: row => {
      classifications.push(row.session_id);
      return row.archived ? 'archived' : row.source === 'backlog' ? 'backlog' : 'active';
    },
    isApprovalAskRow: row => !!row.approval,
    _archiveEngineFilter: () => engine,
    _archiveEngineAllowsRow: (row, filter = engine) => !filter || row.engine === filter,
    _archiveWindowCutoff: () => cutoff,
    _archiveWindowAllowsRow: row => !cutoff || row.modified >= cutoff,
    _archiveWindowRowTs: row => row.modified || 0,
  };
  vm.runInNewContext(foldCode + modelCode + budgetCode, context);
  const model = context._sidebarLaneModel(rows);
  const page = (tab, limit = 240, search = false) => context._boundSidebarRowsForRender(rows, limit, tab, {
    matches: row => model.matches(row, tab, search), parentIds: model.parentIds, search,
  });
  return {context, model, page, classifications, sectioned};
}
const row = (id, extra = {}) => ({session_id: id, modified: 100, engine: 'codex', ...extra});

test('counts and repeated membership checks classify eligibility once per model', () => {
  const ticket = row('ticket', {idea_ticket: {ref: 'TEST-1'}});
  const unrelated = row('unrelated', {spawned_lane: 'workers'});
  const {model, classifications} = setup([ticket, unrelated]);
  for (let i = 0; i < 3; i++) {
    assert.equal(model.matches(ticket, 'alltickets', false), true);
    assert.equal(model.matches(unrelated, 'alltickets', false), false);
  }
  assert.deepEqual(classifications, ['ticket', 'unrelated']);
});

test('a new render observes in-place eligibility and utility changes', () => {
  const changed = row('changed', {source: 'backlog'});
  assert.equal(setup([changed]).model.matches(changed, 'coding', false), false);
  changed.source = 'interactive';
  assert.equal(setup([changed]).model.matches(changed, 'coding', false), true);
  changed.first_message = 'TE_SIDECALL: inspect this change';
  assert.equal(setup([changed]).model.laneFor(changed), 'other');
  changed.first_message = 'Continue the work';
  assert.equal(setup([changed]).model.laneFor(changed), 'coding');
});

test('negative membership caching preserves cycle handling in search', () => {
  const first = row('first', {parent_session_id: 'second', spawned_lane: 'workers'});
  const second = row('second', {parent_session_id: 'first', spawned_lane: 'workers'});
  const {model} = setup([first, second]);
  for (const item of [first, second, first]) {
    assert.equal(model.matches(item, 'ideas', false), false);
    assert.equal(model.matches(item, 'ideas', true), false);
    assert.equal(model.matches(item, 'workers', false), true);
    assert.equal(model.matches(item, 'workers', true), true);
  }
});

test('search uses the selected tab and preserves membership on shaped matches', () => {
  const feature = row('feature', {modified: 1, idea_ticket: {ref: 'TEST-1'}});
  const oldHelper = row('old-helper', {parent_session_id: 'feature', modified: 1});
  const worker = row('worker', {spawned_lane: 'workers'});
  const issue = row('issue', {source: 'backlog'});
  const {model} = setup([feature, oldHelper, worker, issue], {cutoff: 50});
  assert.equal(model.matches({...oldHelper}, 'ideas', true), true);
  assert.equal(model.matches({...worker}, 'ideas', true), false);
  assert.equal(model.matches({...worker}, 'workers', true), true);
  assert.equal(model.matches({...worker}, 'jobs', true), false);
  assert.equal(model.matches({...issue}, 'issues', true), true);
  assert.equal(model.matches({...issue}, 'ideas', true), false);
});

test('worker identities include reaped and cross-repo sessions before their rows load', () => {
  const oldWorker = row('reaped');
  const ordinary = row('ordinary');
  const {model} = setup([oldWorker, ordinary], {
    workerIds: ['reaped'],
    liveWorkers: [{queue: 'EXAMPLE', session_id: 'other-repo'}, {queue: 'EXAMPLE'}],
  });
  assert.deepEqual([...model.workerSessionIds], ['reaped', 'other-repo']);
  assert.equal(model.laneFor(oldWorker), 'workers');
  assert.equal(model.laneFor(ordinary), 'coding');
});

test('pagination includes effective F2 family membership that the old lane guess missed', () => {
  const parent = row('parent', {idea_ticket: {ref: 'TEST-1'}});
  const child = row('child', {modified: 200});
  const workers = Array.from({length: 500}, (_, i) => row('worker-' + i, {spawned_lane: 'workers', modified: 1000 + i}));
  const rows = [parent, child, ...workers];
  const {context, model, page} = setup(rows, {f2: {child: 'parent'}});
  assert.equal(context._sidebarBudgetIdeaLane(child, 'alltickets', new Map(rows.map(r => [r.session_id, r]))), false);
  assert.equal(model.matches(child, 'alltickets', false), true);
  assert.equal(model.ticketFor(child).ref, 'TEST-1');
  const result = page('alltickets');
  assert.ok(result.rows.includes(parent));
  assert.ok(result.rows.includes(child));
  assert.equal(result.omitted, 0, 'unrelated workers cannot leave a dead footer');
  assert.ok(result.rows.length <= 240);
});

test('Other uses real ledger, Hermes profiles, typed lanes and the full-list ticketless threshold', () => {
  const rows = Array.from({length: 60}, (_, i) => row('terminal-' + i));
  const ledgerWorker = row('ledger-worker');
  const chat = row('chat', {source: 'hermes', hermes_profile: ''});
  const hermesWorker = row('profile-worker', {source: 'hermes', hermes_profile: 'queue'});
  const typedOther = row('other', {spawned_lane: 'other', spawned_via: 'external'});
  const ticket = row('ticket', {idea_ticket: {ref: 'TEST-1'}});
  rows.push(ledgerWorker, chat, hermesWorker, typedOther, ticket);
  const {model, page} = setup(rows, {workerIds: ['ledger-worker']});
  assert.equal(model.ticketlessInAll, false);
  assert.equal(model.matches(rows[0], 'archived', false), true);
  assert.equal(model.matches(rows[0], 'alltickets', false), false);
  assert.equal(model.matches(ledgerWorker, 'archived', false), false);
  assert.equal(model.matches(chat, 'archived', false), true);
  assert.equal(model.matches(hermesWorker, 'archived', false), false);
  assert.equal(model.laneFor(typedOther), 'other');
  assert.equal(model.matches(typedOther, 'archived', false), true);
  assert.equal(model.matches(typedOther, 'workers', false), false);
  assert.equal(model.matches(ticket, 'archived', false), false);
  assert.equal(page('archived', 20).omitted, 42);
  assert.equal(page('archived', 80).omitted, 0);
});

test('live unticketed decisions reach All and Ticket view when routine terminal rows go to Other', () => {
  const actions = [{ label: 'Port the change', reply: '1' }, { label: 'Skip', reply: '2' }];
  const terminal = row('terminal', {engine: 'antigravity', state: 'idle'});
  terminal.fresh = {...terminal, session_state: {next_actions: actions}};
  const working = row('working', {state: 'working', session_state: terminal.fresh.session_state});
  const explicitOther = {...terminal, session_id: 'explicit', all_lane_override: 'other'};
  const ordinary = Array.from({length: 51}, (_, i) => row('ordinary-' + i));
  // An install that already files idea tickets (parked in Other here).
  const filed = row('filed', {all_lane_override: 'other', idea_ticket: {ref: 'TEST-9'}});
  const {model, page} = setup([...ordinary, terminal, working, explicitOther, filed], {ticketView: true});
  assert.deepEqual(Array.from(page('alltickets', 1).rows), [terminal]);
  assert.deepEqual(Array.from(page('workers', 1).rows), [terminal]);
  assert.equal(model.matches(terminal, 'archived', false), false);
  assert.equal(model.matches(working, 'archived', false), true);
  assert.equal(model.matches(explicitOther, 'archived', false), true);
});

test('a new install with no idea tickets sees every ticketless session in All', () => {
  const ordinary = Array.from({length: 120}, (_, i) => row('ordinary-' + i));
  const {model} = setup(ordinary);
  assert.equal(model.ticketlessInAll, true);
  assert.equal(model.matches(ordinary[100], 'alltickets', false), true);
  assert.equal(model.matches(ordinary[100], 'archived', false), false);
});

test('the ticketless threshold counts only the selected time window', () => {
  const old = Array.from({length: 200}, (_, i) => row('old-' + i, {modified: 10}));
  const recent = Array.from({length: 30}, (_, i) => row('recent-' + i, {modified: 500}));
  const filed = row('filed', {idea_ticket: {ref: 'TEST-1'}, modified: 500});
  const windowed = setup([...old, ...recent, filed], {cutoff: 400});
  assert.equal(windowed.model.ticketlessInAll, true, '30 in the window, 200 older');
  assert.equal(windowed.model.matches(recent[0], 'alltickets', false), true);
  assert.equal(windowed.model.matches(old[0], 'alltickets', false), false, 'outside the window');
  const busy = Array.from({length: 51}, (_, i) => row('busy-' + i, {modified: 500}));
  assert.equal(setup([...busy, filed], {cutoff: 400}).model.ticketlessInAll, false);
});

test('a chosen Other lane wins over attention and ticket routing and can be cleared', () => {
  const ticket = {ref: 'TEST-1', queue: 'IDEAS'};
  const moved = row('moved', {all_lane_override: 'other', idea_ticket: ticket});
  const scheduled = row('scheduled', {spawned_via: 'cli', spawned_lane: 'other', idea_ticket: ticket});
  for (const item of [moved, scheduled]) {
    const {model} = setup([item], {open: item.session_id, ticketView: true});
    for (const tab of ['inprogress', 'alltickets', 'ideas', 'workers']) {
      assert.equal(model.matches(item, tab, false), false, tab);
    }
    assert.equal(model.matches(item, 'archived', false), true);
    assert.equal(item.idea_ticket, ticket);
  }
  moved.all_lane_override = '';
  assert.equal(setup([moved]).model.matches(moved, 'ideas', false), true);
});

test('CCC-714: a ticketless session waiting on the owner without chips, or open, is in All', () => {
  // f1acbe56 shape: no ticket, an owner step and no next_actions, on a board
  // with more than 50 ticketless coding sessions.
  const waiting = row('waiting', {state: 'idle', session_state: {
    next_step_user: 'Say what "one system" should let you do; Q1400 waits on that.', next_actions: null}});
  const done = row('done', {state: 'idle', session_state: {next_step_user: 'None.'}});
  const approval = row('approval', {state: 'idle', needs_approval: true});
  const archived = row('archived-wait', {archived: true, session_state: waiting.session_state});
  const ordinary = Array.from({length: 51}, (_, i) => row('ordinary-' + i));
  const filed = row('filed', {idea_ticket: {ref: 'TEST-9'}});
  const rows = [...ordinary, waiting, done, approval, archived, filed];
  const {model, sectioned} = setup(rows, {open: 'ordinary-3'});
  assert.equal(model.ticketlessInAll, false);
  assert.equal(model.matches(waiting, 'alltickets', false), true);
  assert.equal(model.matches(waiting, 'archived', false), false);
  assert.equal(model.matches(approval, 'alltickets', false), true);
  assert.equal(model.matches(done, 'alltickets', false), false, 'no owner step stays in Other');
  assert.equal(model.matches(done, 'archived', false), true);
  assert.equal(model.matches(archived, 'alltickets', false), false);
  assert.equal(model.matches(ordinary[3], 'alltickets', false), true, 'the open conversation stays in All');
  assert.equal(model.matches(ordinary[4], 'alltickets', false), false);
  for (const r of rows) model.matches(r, 'archived', false);
  assert.deepEqual([...new Set(sectioned)].sort(), ['approval', 'waiting'],
    'only owner-step candidates pay for the section check');
});

test('CCC-739: automation-started sessions stay out of All; owner-started ones stay in', () => {
  const ask = {state: 'idle', session_state: {next_step_user: 'Send the three notes now, or not?'}};
  // A CCC app routine run that ends on an owner question.
  const routine = row('routine', {...ask, engine: 'claude',
    first_message: 'You are "Daily review", a scheduled routine of the CCC app "Demo", which lives in this folder.'});
  // A WatchTower worker's long-run continuation that filed
  // its own ticket before the server checked lineage; the server stamps that
  // ticket on the worker leg too.
  const worker = row('worker', {first_message: 'Drain the DEMO WatchTower queue and keep it empty.',
    idea_ticket: {ref: 'IDEAS-1'}});
  const handoff = row('handoff', {continued_from_session_id: 'worker', parent_session_id: 'worker',
    idea_ticket: {ref: 'IDEAS-1'}});
  const handoff2 = row('handoff2', {continued_from_session_id: 'handoff', idea_ticket: {ref: 'IDEAS-1'}});
  // Delegated work of an owner session stays in the owner's ticket family.
  const helper = row('helper', {spawned_lane: 'workers', parent_session_id: 'mine',
    idea_ticket: {ref: 'SMALL-BUGS-2', queue: 'SMALL-BUGS'}});
  // Owner-started controls: a ticketless owner question, a continuation of
  // the owner's ticketed session, and a ticketed child of an owner session.
  const owner = row('owner', {...ask, first_message: 'Plan the intake flow with me'});
  const mine = row('mine', {idea_ticket: {ref: 'SMALL-BUGS-2'}, first_message: 'Why did this payment fail?'});
  const mineNext = row('mine-next', {continued_from_session_id: 'mine', parent_session_id: 'mine',
    idea_ticket: {ref: 'SMALL-BUGS-2'}});
  // The owner's own session, renamed by its ticket hand-off.
  const renamed = row('renamed', {display_name: 'SMALL-BUGS#3: Located the missing session',
    first_message: 'Where is the session I just started?', idea_ticket: {ref: 'SMALL-BUGS-3'}});
  const ordinary = Array.from({length: 51}, (_, i) => row('ordinary-' + i));
  const rows = [...ordinary, routine, worker, handoff, handoff2, owner, mine, mineNext, helper, renamed];
  // Folded topics map earlier legs to the newest leg (f2EffectiveParentSessionId).
  const {model} = setup(rows, {f2: {worker: 'handoff2', handoff: 'handoff2'}});
  for (const r of [routine, worker, handoff, handoff2]) {
    assert.equal(model.laneFor(r), 'workers', r.session_id);
    assert.equal(model.matches(r, 'alltickets', false), false, r.session_id + ' left All');
    assert.equal(model.matches(r, 'workers', false), true, r.session_id + ' reachable in Workers');
  }
  for (const r of [owner, mine, mineNext, helper, renamed]) {
    assert.equal(model.matches(r, 'alltickets', false), true, r.session_id + ' stays in All');
  }
  assert.equal(model.laneFor(helper), 'smallbugs');
  // A later ticketless hand-off that ends on an owner question stays automation.
  const asking = row('asking', {...ask, continued_from_session_id: 'handoff2'});
  assert.equal(setup([...rows, asking]).model.matches(asking, 'alltickets', false), false);
  routine.all_lane_override = 'coding';
  handoff.all_lane_override = 'coding';
  const moved = setup(rows).model;
  assert.equal(moved.laneFor(routine), 'coding', 'a manual move still wins');
  assert.equal(moved.laneFor(handoff), 'coding', 'a manual move still wins over the topic');
});

test('CCC-877: an opened worker session joins My work and stays in Workers', () => {
  const ticket = row('ticket', {idea_ticket: {ref: 'TEST-1'}});
  const opened = row('opened', {spawned_lane: 'workers'});
  const unopened = row('unopened', {spawned_lane: 'workers'});
  const {model} = setup([ticket, opened, unopened], {views: {opened: 1}});
  assert.equal(model.matches(opened, 'alltickets', false), true);
  assert.equal(model.matches(unopened, 'alltickets', false), false);
  assert.equal(model.matches(opened, 'workers', false), true);
  assert.equal(model.counts.alltickets, 2);
  assert.equal(model.counts.workers, 2);
});

test('engine and time filters exclude hidden rows from the remaining count; search spans both', () => {
  const rows = Array.from({length: 600}, (_, i) => row('ticket-' + i, {
    modified: i, engine: i % 2 ? 'claude' : 'codex', idea_ticket: {ref: 'TEST-' + i},
  }));
  rows.push(row('scratch', {folder_label: 'scratch', modified: 1000}));
  const {page} = setup(rows, {engine: 'claude', cutoff: 580});
  assert.equal(page('alltickets').omitted, 0);
  assert.equal(page('alltickets').matched, 10);
  const search = page('alltickets', 240, true);
  assert.equal(search.omitted, 360);
  assert.equal(search.matched, 240);
  assert.equal(page('alltickets', 720, true).omitted, 0);
});

test('every eligible family remains reachable when pagination is exhausted', () => {
  const rows = [];
  const f2 = {};
  for (let i = 0; i < 320; i++) {
    rows.push(row('parent-' + i, {modified: i, archived: i % 3 === 0,
      idea_ticket: {ref: 'TEST-' + i, queue: i % 2 ? 'SMALL-BUGS' : 'IDEAS'}}));
    rows.push(row('child-' + i, {modified: 1000 + i}));
    f2['child-' + i] = 'parent-' + i;
  }
  rows.push(...Array.from({length: 500}, (_, i) => row('worker-' + i, {spawned_lane: 'workers'})));
  const {page, model} = setup(rows, {f2});
  for (const tab of ['alltickets', 'ideas', 'smallbugs']) {
    const expected = rows.filter(r => model.matches(r, tab, false));
    let limit = 240;
    let result = page(tab, limit);
    assert.ok(result.rows.length <= limit);
    while (result.omitted) {
      const previous = result.matched;
      limit += 240;
      result = page(tab, limit);
      assert.ok(result.matched > previous, 'offered click makes matching content available');
      assert.ok(result.rows.length <= limit);
      assert.ok(limit <= 1200, 'must converge');
    }
    assert.ok(expected.every(r => result.rows.includes(r)), tab + ' loses a matching family');
    assert.equal(result.matched, expected.length);
  }
});


test('Other preserves access to trashed sessions from every lane', () => {
  const rows = Array.from({length: 300}, (_, i) => row('worker-' + i, {spawned_lane: 'workers'}));
  const trashed = row('trashed-worker', {spawned_lane: 'workers', archived: true, trashed: true});
  rows.push(trashed);
  const {model, page} = setup(rows);
  assert.equal(model.matches(trashed, 'archived', false), true);
  assert.ok(page('archived').rows.includes(trashed));
  assert.equal(page('archived').omitted, 0);
});

test('In progress does not offer more pages for unrelated archived sessions', () => {
  const active = row('active');
  const archived = Array.from({length: 500}, (_, i) => row('archived-' + i, {archived: true}));
  const {page} = setup([active, ...archived]);
  const result = page('inprogress');
  assert.equal(result.matched, 1);
  assert.equal(result.omitted, 0);
  assert.ok(result.rows.includes(active));
});


test('a worker lane of a continued ticket stays reachable through its current topic', () => {
  const origin = row('origin', {all_lane_override: 'workers', modified: 10});
  const head = row('head', {continued_from_session_id: 'origin', modified: 20,
    idea_ticket: {ref: 'TEST-1'}});
  const lane = row('lane', {parent_session_id: 'origin', all_lane_override: 'workers', modified: 30, engine: 'claude'});
  const filler = Array.from({length: 500}, (_, i) => row('unrelated-' + i, {spawned_lane: 'workers', modified: 1000 + i}));
  const {model, page} = setup([origin, head, lane, ...filler], {engine: 'codex'});
  assert.equal(model.laneFor(lane), 'workers');
  assert.equal(model.matches(lane, 'alltickets', false), true, 'nested family membership is distinct from the lane override');
  const result = page('alltickets');
  assert.ok([origin, head, lane].every(r => result.rows.includes(r)));
  assert.equal(result.omitted, 0);
  assert.ok(result.rows.length <= 240);
});

test('a ticketed lane keeps the worker anchor and its sibling lanes pageable', () => {
  const parent = row('worker-parent', {spawned_lane: 'workers', modified: 10});
  const ticketed = row('ticketed-lane', {parent_session_id: 'worker-parent', modified: 20,
    idea_ticket: {ref: 'TEST-1', queue: 'SMALL-BUGS'}});
  const sibling = row('sibling', {parent_session_id: 'worker-parent', modified: 30, engine: 'claude'});
  const fillers = Array.from({length: 500}, (_, i) => row('unrelated-' + i,
    {spawned_lane: 'workers', modified: 1000 + i}));
  const {model, page} = setup([parent, ticketed, sibling, ...fillers], {engine: 'codex'});
  for (const tab of ['alltickets', 'smallbugs']) {
    assert.equal(model.matches(sibling, tab, false), true);
    assert.ok([parent, ticketed, sibling].every(r => page(tab).rows.includes(r)));
    assert.equal(page(tab).omitted, 0);
  }
});

test('automatic checks stay in Other despite inherited tickets and family membership', () => {
  const parent = row('parent', {idea_ticket: {ref: 'TEST-1'}});
  const checks = [
    row('directory-check', {session_cwd: '/tmp/te-side-check', all_lane_override: 'other'}),
    row('qa-check', {folder_path: '/tmp/wt-model-check'}),
    row('prompt-check', {first_message: 'You monitor an AI coding agent that is partway through ONE task.'}),
    row('marker-check', {first_message: 'TE_SIDECALL: judge this run'}),
  ].map(c => ({...c, parent_session_id: 'parent', idea_ticket: {ref: 'TEST-1'}}));
  const reviewer = row('reviewer', {parent_session_id: 'parent', model: 'claude-haiku-test', lifetime_tokens: 2000000});
  const {model, page, context} = setup([parent, ...checks, reviewer]);
  for (const check of checks) {
    assert.equal(model.laneFor(check), 'other');
    assert.equal(model.parentId(check), '');
    assert.equal(model.ticketFor(check), null);
    for (const tab of ['alltickets', 'ideas', 'workers']) {
      assert.equal(model.matches(check, tab, false), false, check.session_id + ' leaks into ' + tab);
      assert.ok(!page(tab).rows.filter(r => model.matches(r, tab, false)).includes(check));
    }
    assert.equal(model.matches(check, 'archived', false), true);
    assert.equal(model.matches(check, 'alltickets', true), false);
    assert.equal(model.matches(check, 'archived', true), true, 'search finds checks in Other');
  }
  assert.deepEqual(Array.from(page('archived').rows.filter(r => model.matches(r, 'archived', false)), r => r.session_id).sort(), checks.map(r => r.session_id).sort());
  assert.ok(page('alltickets').rows.includes(reviewer), 'real reviewer remains an individual lane');
  assert.equal(context._isOtherUtilityRow(row('running-helper', {session_cwd: '/tmp/ccc-run-codex-ab_12'})), true,
    'a ccc run helper is Other before its spawn marker lands (CCC-913)');
  assert.equal(context._isOtherUtilityRow(row('ordinary', {model: 'claude-haiku-test'})), false);
  assert.equal(context._isOtherUtilityRow(row('titled', {display_name: 'te-side-check'})), false);
  assert.equal(context._isOtherUtilityRow(row('moved', {session_cwd: '/tmp/te-side-check', all_lane_override: 'coding'})), false);
});


test('helper parent classification skips full facts for ordinary rows and preserves helper roles', () => {
  const owner = row('owner', {selfTicket: 'TEST-1', spawned_lane: 'workers'});
  const ordinary = row('ordinary');
  const explicitWorker = row('worker', {worker_origin: {role: 'worker'}});
  const explicitHelper = row('explicit-helper', {worker_origin: {role: 'verifier'}, helperTicket: 'TEST-1'});
  const promptHelper = row('prompt-helper', {promptRole: 'planner', helperTicket: 'TEST-1'});
  const fallbackHelper = row('fallback-helper', {worker_origin: {role: 'worker'}, promptRole: 'critic', helperTicket: 'TEST-1'});
  const {model, context} = setup([owner, ordinary, explicitWorker, explicitHelper, promptHelper, fallbackHelper]);
  const facts = context.workerRowFacts;
  const lookedUp = [];
  context.workerRowFacts = c => { lookedUp.push(c.session_id); return facts(c); };
  assert.equal(model.parentId(ordinary), '');
  assert.equal(model.parentId(explicitWorker), '');
  assert.deepEqual(lookedUp, [], 'ordinary sessions need no ticket-history or title lookup');
  for (const helper of [explicitHelper, promptHelper, fallbackHelper]) {
    assert.equal(model.parentId(helper), 'owner');
    assert.equal(model.laneFor(helper), 'workers');
  }
  assert.ok(lookedUp.includes('explicit-helper'));
  assert.ok(lookedUp.includes('prompt-helper'));
  assert.ok(lookedUp.includes('fallback-helper'));
  // New origin metadata is read on the next classification, without a stale cache.
  ordinary.worker_origin = {role: 'assessor'};
  ordinary.helperTicket = 'TEST-1';
  assert.equal(context._sidebarLaneModel([owner, ordinary]).parentId(ordinary), 'owner');
});


test('each lane model snapshots preferences and the next model adopts changes', () => {
  const rows = [row('codex', {idea_ticket: {ref: 'TEST-1'}}),
    row('claude', {engine: 'claude', modified: 200, idea_ticket: {ref: 'TEST-2'}})];
  const {context} = setup(rows);
  let engine = 'codex', cutoff = 0, engineReads = 0, cutoffReads = 0;
  context._archiveEngineFilter = () => { engineReads++; return engine; };
  context._archiveWindowCutoff = () => { cutoffReads++; return cutoff; };
  context._archiveWindowAllowsRow = (row, value) => !value || row.modified >= value;
  const first = context._sidebarLaneModel(rows);
  assert.equal(first.matches(rows[0], 'alltickets', false), true);
  engine = 'claude'; cutoff = 150;
  assert.equal(first.matches(rows[1], 'ideas', false), false);
  assert.equal(first.matches(rows[0], 'ideas', false), true);
  assert.equal(engineReads, 1);
  assert.equal(cutoffReads, 1);
  const next = context._sidebarLaneModel(rows);
  assert.equal(next.matches(rows[0], 'alltickets', false), false);
  assert.equal(next.matches(rows[1], 'alltickets', false), true);
  assert.equal(engineReads, 2);
  assert.equal(cutoffReads, 2);
});

test('client sessions filter keeps only EVE conversations in Other', () => {
  const client = row('client', {source: 'eve', engine: 'eve'});
  const message = row('message', {source: 'hermes', engine: 'hermes'});
  const {model} = setup([message, client], {engine: 'eve'});
  assert.equal(model.matches(client, 'archived', false), true);
  assert.equal(model.matches(message, 'archived', false), false);
  assert.equal(model.otherCount, 1);
});
