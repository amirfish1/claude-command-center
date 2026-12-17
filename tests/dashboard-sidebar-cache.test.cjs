const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const app = require('./legacy-dashboard-source.cjs');
const cache = app.slice(app.indexOf('  const ARCHIVE_SIDEBAR_CACHE_KEY'),
  app.indexOf('  // Dedupe concurrent /api/conversations/list'));
assert.ok(cache.length > 100);

function harness() {
  const storage = new Map();
  const idle = [];
  const paints = [];
  const context = vm.createContext({
    localStorage: {
      getItem: key => storage.get(key) || null,
      setItem: (key, value) => storage.set(key, value),
      removeItem: key => storage.delete(key),
    },
    window: { requestIdleCallback: fn => idle.push(fn) },
    _whenDashboardUncovered: async () => {}, // This fixture has no covering app.
    _archiveWindow: () => '7d',
    _archiveQuery: () => '',
    renderArchiveList: (query, options) => paints.push({ query, options }),
  });
  vm.runInContext(`let archiveLoaded = false, archiveData = [],
    _archiveFromLocalCache = false, archiveDataWindow = null;
    ${cache}
    this.read = _readArchiveSidebarCache;
    this.write = _writeArchiveSidebarCache;
    this.schedule = _scheduleArchiveSidebarCache;
    this.paint = _paintArchiveSidebarCache;
    this.state = () => ({ archiveLoaded, archiveData, _archiveFromLocalCache, archiveDataWindow });
    this.legacyKey = ARCHIVE_SIDEBAR_CACHE_KEY;
    this.key = _archiveSidebarCacheKey('7d');
    this.keyFor = _archiveSidebarCacheKey;`, context);
  return { context, storage, idle, paints };
}

test('bounded cache preserves identity and lifecycle without transcript or live state', () => {
  const { context: c, storage } = harness();
  c.write(Array.from({ length: 1543 }, (_, i) => ({
    session_id: `session-${i}`, engine: 'codex', folder_path: '/tmp/example',
    display_name: 'Example '.repeat(200), first_message: 'Prompt '.repeat(1000),
    archived: true, trashed: true, verified: true, pinned: true, pin_rank: 2,
    parent_session_id: 'parent', all_lane_override: 'workers',
    is_live: true, needs_approval: true, question_text: 'Old question',
    last_assistant_text: 'Transcript '.repeat(10000), session_state: { large: 'detail' },
  })), '7d');
  assert.ok(storage.get(c.key).length <= 256 * 1024);
  const rows = c.read('7d');
  assert.ok(rows.length > 234 && rows.length <= 500);
  assert.equal(rows[0].display_name.length, 400);
  assert.equal(rows[0].first_message.length, 400);
  for (const key of ['archived', 'trashed', 'verified', 'pinned']) assert.equal(rows[0][key], true);
  assert.equal(rows[0].parent_session_id, 'parent');
  assert.equal(rows[0].all_lane_override, 'workers');
  for (const key of ['last_assistant_text', 'session_state', 'is_live', 'needs_approval', 'question_text']) {
    assert.equal(key in rows[0], false);
  }
});

test('cache keeps typed spawn markers so ccc run rows stay in Other on reload', () => {
  const { context: c } = harness();
  c.write([{ session_id: 'headless-1', engine: 'claude', folder_path: '/tmp/example',
    display_name: 'example-1a', first_message: '', spawned_lane: 'other',
    spawned_kind: 'headless', spawned_via: 'ccc-run' }], '7d');
  const [row] = c.read('7d');
  assert.equal(row.spawned_lane, 'other');
  assert.equal(row.spawned_kind, 'headless');
  assert.equal(row.spawned_via, 'ccc-run');
});

test('bad, expired, future, oversized and wrong-window caches are ignored', () => {
  const { context: c, storage } = harness();
  const good = { version: 1, window: '7d', savedAt: Date.now(), rows: [{ id: 'one' }] };
  for (const value of ['{', 'x'.repeat(256 * 1024 + 1),
    JSON.stringify({ ...good, version: 2 }),
    JSON.stringify({ ...good, window: 'all' }),
    JSON.stringify({ ...good, savedAt: Date.now() - 25 * 3600 * 1000 }),
    JSON.stringify({ ...good, savedAt: Date.now() + 3600 * 1000 }),
    JSON.stringify({ ...good, rows: new Array(501).fill({ id: 'one' }) }),
  ]) {
    storage.set(c.key, value);
    assert.equal(c.read('7d'), null);
  }
  storage.set(c.key, JSON.stringify({ ...good, rows: [null, {}, [], { id: 'one' }] }));
  assert.equal(c.read('7d').length, 1);
  c.localStorage.getItem = () => { throw new Error('Storage disabled'); };
  assert.equal(c.read('7d'), null);
  c.localStorage.setItem = () => { throw new Error('Quota exceeded'); };
  assert.doesNotThrow(() => c.write([{ id: 'one' }], '7d'));
});

test('nearly full previews retain clipped titles and later small rows', () => {
  const { context: c } = harness();
  c.write([
    { id: 'filler', folder_path: 'f'.repeat(260800) },
    { id: 'too-large', folder_path: 'x'.repeat(2000) },
    { id: 'clipped', first_message: 'p'.repeat(20000), display_name: 't'.repeat(20000) },
    { id: 'tiny', display_name: '"\\\n☃' },
  ], '7d');
  const rows = c.read('7d');
  assert.deepEqual(Array.from(rows, row => row.id), ['filler', 'clipped', 'tiny']);
  assert.equal(rows[1].first_message.length, 400);
  assert.equal(rows[1].display_name.length, 400);
  assert.equal(rows[2].display_name, '"\\\n☃');
});

test('writes coalesce after paint and cached rows never claim a complete window', () => {
  const { context: c, idle, paints, storage } = harness();
  c.schedule([{ id: 'old' }], '7d');
  c.schedule([{ id: 'new' }], '7d');
  assert.equal(storage.size, 0);
  assert.equal(idle.length, 1);
  idle.shift()();
  c.paint();
  assert.equal(paints.length, 1);
  assert.equal(paints[0].options.skipRestore, true);
  assert.equal(c.state().archiveData[0].id, 'new');
  assert.equal(c.state()._archiveFromLocalCache, true);
  assert.equal(c.state().archiveDataWindow, null);
  c.paint();
  assert.equal(paints.length, 1, 'cache must not overwrite loaded network data');
});

test('boot paints cache before waiting on the list request and always revalidates', async () => {
  const { context: c, paints } = harness();
  c.write([{ session_id: 'cached', display_name: 'Cached task' }], '7d');
  const start = app.indexOf('  async function setArchiveMode()');
  const end = app.indexOf('  (function wireArchiveMode()', start);
  let refreshes = 0;
  Object.assign(c, {
    document: { getElementById: () => null },
    kanbanView: false, isFlowView: () => false,
    _ARCHIVE_MODE_KEY: 'ccc-archive-mode',
    _renderQueuePanel: () => {},
    refreshArchiveData: () => { refreshes++; return new Promise(() => {}); },
  });
  vm.runInContext(app.slice(start, end) + '\nsetArchiveMode();', c);
  assert.equal(refreshes, 1);
  assert.equal(paints.length, 1);
  assert.equal(c.state().archiveData[0].session_id, 'cached');
});

test('boot restores a saved transcript before the full list and leaves group chats alone', async () => {
  for (const groupChat of [false, true]) {
    const {context: c, storage} = harness();
    const calls = [];
    storage.set('ccc-last-view', JSON.stringify({type: groupChat ? 'gc' : 'conversation'}));
    Object.assign(c, {
      document: {getElementById: () => null},
      kanbanView: false, isFlowView: () => false,
      _ARCHIVE_MODE_KEY: 'ccc-archive-mode', _renderQueuePanel() {},
      refreshArchiveData: async () => calls.push('refresh'),
      splitState: {activeIndex: 0, panes: [{id: 'p1', conversationId: 'saved'}]},
      conversationRowsContainId: (rows, id) => rows.some(row => row.session_id === id),
      renderArchiveList: (query, opts) => calls.push(opts?.skipRestore ? 'shape-saved' : 'full-list'),
      selectConversation: async (id, pane) => {
        assert.equal(id, 'saved');
        assert.equal(pane, 'p1');
        assert.equal(c._qfBootRestoreDepth, 1);
        calls.push('transcript');
      },
      setTimeout: callback => {calls.push('yield'); callback();},
      _qfBootRestoreDepth: 0,
      _archiveRecoveryRenderCovers: () => false,
    });
    vm.runInContext('archiveData = [{session_id: "saved"}];', c);
    const start = app.indexOf('  async function setArchiveMode()');
    const end = app.indexOf('  (function wireArchiveMode()', start);
    vm.runInContext(app.slice(start, end), c);
    await c.setArchiveMode();
    assert.deepEqual(calls, groupChat ? ['refresh', 'full-list']
      : ['refresh', 'shape-saved', 'transcript', 'yield', 'full-list']);
    assert.equal(c._qfBootRestoreDepth, 0);
  }
});

test('a ready complete response skips only the matching unsearched preview', () => {
  const fullUrl = '/api/conversations/list?window=7d&stale_ok=1';
  for (const [snapshot, query, skip] of [
    [{url:fullUrl, skippedRecent:true}, '', true],
    [{url:fullUrl, skippedRecent:true}, '   ', true],
    [{url:fullUrl, skippedRecent:true}, 'older task', false],
    [{url:fullUrl.replace('7d', 'all'), skippedRecent:true}, '', false],
    [{url:fullUrl, skippedRecent:false}, '', false],
    [{url:fullUrl}, '', false],
    [null, '', false],
  ]) {
    const {context:c, paints} = harness();
    c.write([{id:'cached'}], '7d');
    c.window.__cccArchiveSnapshot = snapshot;
    c._archiveQuery = () => query;
    c.paint();
    assert.equal(paints.length, skip ? 0 : 1);
    assert.equal(c.state().archiveLoaded, !skip);
    assert.equal(c.state().archiveDataWindow, null, 'only the full loader can complete a window');
    assert.equal(c.window.__cccArchiveProgress, undefined, 'skipping a preview does not claim readiness');
  }
});

test('skipping a ready preview still starts the authoritative full loader', () => {
  const {context:c, paints} = harness();
  c.write([{id:'cached'}], '7d');
  c.window.__cccArchiveSnapshot = {
    url:'/api/conversations/list?window=7d&stale_ok=1', skippedRecent:true,
  };
  let refreshes = 0;
  Object.assign(c, {
    document:{getElementById:() => null}, kanbanView:false, isFlowView:() => false,
    _ARCHIVE_MODE_KEY:'ccc-archive-mode', _renderQueuePanel() {},
    refreshArchiveData:() => { refreshes++; return new Promise(() => {}); },
  });
  const start = app.indexOf('  async function setArchiveMode()');
  const end = app.indexOf('  (function wireArchiveMode()', start);
  vm.runInContext(app.slice(start, end) + '\nsetArchiveMode();', c);
  assert.equal(refreshes, 1);
  assert.equal(paints.length, 0);
  assert.equal(c.state().archiveLoaded, false);
});

test('a failed early resync restores the preview but a successful empty response stays empty', async () => {
  for (const response of [null, [], [{id:'fresh'}]]) {
    const {context:c, paints} = harness();
    c.write([{id:'cached'}], '7d');
    c.window.__cccArchiveSnapshot = {
      url:'/api/conversations/list?window=7d&stale_ok=1', skippedRecent:true,
    };
    vm.runInContext('this.acceptNetwork = rows => { archiveData = rows; archiveLoaded = true; };', c);
    Object.assign(c, {
      document:{getElementById:() => null}, kanbanView:false, isFlowView:() => false,
      _ARCHIVE_MODE_KEY:'ccc-archive-mode', _renderQueuePanel() {},
      splitState:{panes:[], activeIndex:0}, conversationRowsContainId:() => false,
      _archiveRecoveryRenderCovers:() => true,
      refreshArchiveData:async () => { if (response) c.acceptNetwork(response); },
    });
    const start = app.indexOf('  async function setArchiveMode()');
    const end = app.indexOf('  (function wireArchiveMode()', start);
    vm.runInContext(app.slice(start, end) + '\nthis.boot = setArchiveMode;', c);
    await c.boot();
    assert.equal(paints.length, response ? 0 : 1);
    assert.equal(c.state().archiveData[0]?.id, response ? response[0]?.id : 'cached');
    assert.equal(c.state()._archiveFromLocalCache, !response);
    assert.equal(c.window.__cccArchiveProgress, undefined);
  }
});

test('network failure keeps the preview; successful empty history removes it', async () => {
  for (const response of [null, [], [{ id: 'fresh' }]]) {
    const { context: c } = harness();
    c.write([{ id: 'cached' }], '7d');
    c.paint();
    Object.assign(c, {
      document: { getElementById: () => ({classList:{add() {}, contains: () => false}}),
        addEventListener() {}, removeEventListener() {} },
      AbortController, performance,
      requestAnimationFrame: callback => callback(),
      _clientLog() {}, _startArchiveProgressPoll() {}, _stopArchiveProgressPoll() {},
      _markArchiveFirstLoaded() {}, _releaseStartupApiReads() {},
      _mergeIntoMasterRows() {}, _resetArchiveUnknownPatchIds() {},
      _scheduleArchiveStaleRetry() {},
      loadArchiveAll: async () => response,
      _mergeArchivePrSnapshot: fresh => fresh,
      _applyPendingDashboardConversationPatches: rows => rows,
      refreshLiveSessionsActivity: async () => {},
      _queueDashboardArchiveRender() {},
      _hydrateArchiveSideData() {},
      setTimeout:callback => callback(),
    });
    vm.runInContext(require('./conversation-source.cjs').functionSource('_setArchiveCompleteness'), c);
    vm.runInContext(require('./conversation-source.cjs').functionSource('_afterNextPaint'), c);
    const start = app.indexOf('  let _archiveRefreshPromise = null;');
    const end = app.indexOf('  async function refreshGhIssuesSection()', start);
    vm.runInContext(app.slice(start, end) + '\nthis.refresh = refreshArchiveData;', c);
    await c.refresh();
    assert.equal(c.window.__cccArchiveProgress.complete, Array.isArray(response));
    if (response === null) {
      assert.equal(c.state().archiveData[0].id, 'cached');
      assert.equal(c.state()._archiveFromLocalCache, true);
    } else {
      assert.equal(c.state().archiveData.length, response.length);
      assert.equal(c.state().archiveData[0]?.id, response[0]?.id);
      assert.equal(c.state()._archiveFromLocalCache, false);
    }
  }
});

test('each window keeps its own snapshot so tabs on different windows do not evict each other', () => {
  const { context: c, storage } = harness();
  storage.set(c.legacyKey, 'stale');
  c.write([{ id: 'week' }], '7d');
  c.write([{ id: 'all' }], 'all');
  assert.equal(storage.has(c.legacyKey), false);
  assert.equal(c.read('7d')[0].id, 'week');
  assert.equal(c.read('all')[0].id, 'all');
  assert.equal(c.read('8h'), null);
});

test('cached ticket rows retain tab identity and lifecycle without handoff actions', () => {
  const { context: c } = harness();
  c.write([{ id: 'feature', explicitly_archived: true, idea_ticket: {
    ref: 'FEATURES-1', queue: 'IDEAS', closed: true, pending: false,
    explicitly_archived: true, moved_at: 123,
    handoff: { question: 'Stale question', state: 'waiting' },
  } }, { id: 'bug', idea_ticket: { ref: 'BUGS-1', queue: 'SMALL-BUGS', closed: false } },
  { id: 'pending', idea_ticket: { ref: '', queue: 'IDEAS', pending: true } }], '7d');
  c.paint();
  const rows = c.state().archiveData;
  assert.equal(rows[0].idea_ticket.ref, 'FEATURES-1');
  assert.equal(rows[0].idea_ticket.queue, 'IDEAS');
  assert.equal(rows[0].idea_ticket.closed, true);
  assert.equal(rows[0].explicitly_archived, true);
  assert.equal(rows[0].idea_ticket.moved_at, 123);
  assert.equal('handoff' in rows[0].idea_ticket, false);
  assert.equal(rows[1].idea_ticket.queue, 'SMALL-BUGS');
  assert.equal(rows[2].idea_ticket.pending, true);
  // Network rows remain authoritative when tickets move or disappear.
});

test('worker volume cannot evict all ticket rows from the bounded preview', () => {
  const { context: c } = harness();
  const workers = Array.from({ length: 600 }, (_, i) => ({ id: `worker-${i}` }));
  c.write(workers.concat([{ id: 'feature', idea_ticket: { ref: 'FEATURES-1', queue: 'IDEAS' } },
    { id: 'bug', idea_ticket: { ref: 'BUGS-1', queue: 'SMALL-BUGS' } }]), '7d');
  const rows = c.read('7d');
  assert.equal(rows.length, 500);
  assert.equal(rows[0].id, 'feature');
  assert.equal(rows[1].id, 'bug');
});
