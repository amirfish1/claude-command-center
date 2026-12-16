const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const app = require('./legacy-dashboard-source.cjs');
const { functions } = require('./conversation-source.cjs');
// Slice each function by its own closing brace: neighbouring comments are
// renamed and moved too often to anchor on (CCC-716).
const declaration = name => {
  const start = app.search(new RegExp('^  (?:async )?function ' + name + '\\(', 'm'));
  assert.ok(start >= 0, 'missing ' + name);
  return app.slice(start, app.indexOf('\n  }\n', start) + 4);
};
const code = ['_setOpenSessionLifecycle', '_showArchivedUndoToast'].map(declaration).join('\n');

test('a confirming local render cannot consume archive protection before a delayed poll', () => {
  const begin = app.indexOf('  const _optimisticOverrides = new Map()');
  const fn = app.indexOf('  function applyOptimisticOverrides(', begin);
  const end = app.indexOf('\n  }\n', fn) + 4;
  let now = 1000;
  const context = { Date: { now: () => now } };
  vm.createContext(context);
  vm.runInContext(app.slice(begin, end), context);
  const intent = { archived: true, explicitly_archived: true };
  context.setOptimisticOverride('session-test', intent);
  context.applyOptimisticOverrides([{ session_id: 'session-test', ...intent }]);
  const stale = { session_id: 'session-test', archived: false, explicitly_archived: false };
  context.applyOptimisticOverrides([stale]);
  assert.equal(stale.archived, true);
  assert.equal(stale.explicitly_archived, true);
  context.setOptimisticOverride('session-test', { archived: false, explicitly_archived: false });
  let olderArchive = { session_id: 'session-test', ...intent };
  context.applyOptimisticOverrides([olderArchive]);
  assert.equal(olderArchive.archived, false, 'a new Restore supersedes the old Archive');
  now += 31000;
  context.applyOptimisticOverrides([olderArchive = { session_id: 'session-test', ...intent }]);
  assert.equal(olderArchive.archived, true, 'expired protection yields to the server');
});

function fixture(response) {
  const row = { id: 'conversation-test', session_id: 'session-test', display_name: 'Fix <b>voice</b>' };
  const calls = [];
  const posts = [];
  const toasts = [];
  const context = {
    currentConversation: row.id,
    _openConversationRow: () => row,
    rowRepoPath: () => '',
    archivePayloadForRow: (_, session_id, archived) => ({ session_id, archived }),
    ccPostJson: async (url, body) => { posts.push(body); return response; },
    conversationsData: [row], archiveData: [], currentRepoBacklogData: [], _simpleHistoryRows: [],
    isSimpleMode: () => false,
    setOptimisticOverride: () => {},
    returnToConversationList: () => calls.push('list'),
    archiveGroupSessionIdsForRow: (_, sid) => new Set([sid]),
    _archiveNextConversationId: () => null,
    _leaveArchivedConversation: next => {
      context.currentConversation = next;
      calls.push(next ? 'open ' + next : 'list');
    },
    selectConversation: id => { context.currentConversation = id; calls.push('open ' + id); },
    updateInputBar: () => {}, renderSidebar: () => {}, filterConversations: () => [],
    $convSearch: { value: '' },
    showOpToast: (text, kind, action) => { calls.push(text); toasts.push({ text, action }); },
    escapeHtml: text => String(text).replace(/</g, '&lt;'),
  };
  vm.createContext(context);
  vm.runInContext(code, context);
  return { context, calls, posts, toasts, row, run: kind => context._setOpenSessionLifecycle(kind) };
}

test('archive leaves the open session at once, without waiting for the server', async () => {
  let resolve;
  const f = fixture(new Promise(r => { resolve = r; }));
  const done = f.run('archive');
  // CCC-911: the POST can queue for seconds; the reader does not wait for it.
  assert.deepEqual(f.calls, ['list', 'Archiving…']);
  resolve({ ok: true, archived: true });
  await done;
  assert.equal(f.row.archived, true);
  assert.equal(f.calls.filter(c => c === 'list').length, 1);
});

test('archive on desktop opens the next session', async () => {
  const f = fixture({ ok: true, archived: true });
  f.context._archiveNextConversationId = () => 'next-conversation';
  await f.run('archive');
  assert.equal(f.context.currentConversation, 'next-conversation');
  assert.equal(f.calls[0], 'open next-conversation');
});

test('archive offers an 8 second Undo that restores the whole group', async () => {
  const f = fixture({ ok: true, archived: true, session_ids: ['session-test', 'helper'] });
  const helper = { id: 'helper', archived: false };
  f.context.conversationsData.push(helper);
  await f.run('archive');
  assert.equal(helper.archived, true);
  const toast = f.toasts.at(-1);
  assert.equal(toast.text, 'Archived Fix &lt;b>voice&lt;/b>');
  assert.equal(toast.action.label, 'Undo');
  assert.equal(toast.action.ttlMs, 8000);
  f.context.ccPostJson = async (url, body) => {
    f.posts.push(body);
    return { ok: true, archived: false, session_ids: ['session-test', 'helper'] };
  };
  f.context._openConversationRow = () => null; // the reader has moved on
  await toast.action.onClick();
  assert.deepEqual(f.posts.at(-1), { session_id: 'session-test', archived: false });
  assert.equal(f.row.archived, false);
  assert.equal(helper.archived, false);
  assert.equal(f.calls.at(-1), 'Restored to Active');
});

test('a failed archive offers no Undo', async () => {
  const f = fixture({ ok: false, error: 'Network failed' });
  await f.run('archive');
  assert.equal(f.toasts.some(t => t.action), false);
});

test('the sidebar Archive button offers the same Undo, except on issue cards', () => {
  const at = app.indexOf("if (!data.archived) showOpToast('Restored to Active');");
  const branch = app.slice(at, app.indexOf('} catch (err)', at));
  assert.match(branch, /_showArchivedUndoToast\(c\)/);
  assert.match(branch, /backlog-issue-/);
});

test('a failed archive reopens the conversation', async () => {
  for (const next of [null, 'next-conversation']) {
    const f = fixture({ ok: false, error: 'Network failed' });
    f.context._archiveNextConversationId = () => next;
    await f.run('archive');
    assert.equal(f.context.currentConversation, 'conversation-test');
    assert.equal(f.row.archived, false, 'the optimistic archive is rolled back');
    assert.match(f.calls.at(-1), /Archive failed/);
  }
});

test('a late failure does not pull the reader off another conversation', async () => {
  let resolve;
  const f = fixture(new Promise(r => { resolve = r; }));
  const done = f.run('archive');
  f.context.currentConversation = 'another-conversation';
  resolve({ ok: false, error: 'Network failed' });
  await done;
  assert.equal(f.context.currentConversation, 'another-conversation');
});

test('archiving a session you are not reading leaves the reader alone', async () => {
  const f = fixture({ ok: true, archived: true });
  f.context.currentConversation = 'another-conversation';
  await f.run('archive');
  assert.equal(f.context.currentConversation, 'another-conversation');
  assert.equal(f.calls.includes('list'), false);
});

test('restoring a conversation keeps its reader open', async () => {
  const f = fixture({ ok: true, archived: false });
  await f.run('unarchive');
  assert.equal(f.calls.includes('list'), false);
  assert.equal(f.row.archived, false);
});


test('archive and restore patch every returned group member but leave other ideas alone', async () => {
  for (const archived of [true, false]) {
    const f = fixture({ ok: true, archived, session_ids: ['session-test', 'child', 'continued'] });
    const child = { id: 'child', archived: !archived };
    const continued = { id: 'continued', archived: !archived };
    const other = { id: 'unrelated', archived: !archived };
    f.context.conversationsData.push(child, other);
    f.context.archiveData.push(continued);
    await f.run(archived ? 'archive' : 'unarchive');
    assert.equal(f.row.archived, archived);
    assert.equal(child.archived, archived);
    assert.equal(continued.archived, archived);
    assert.equal(other.archived, !archived);
  }
});

const closeCode = functions(['sessionReadyToClose', 'closeReadyConversation']);

function closeFixture() {
  const row = { id: 'ready-session', state: 'idle', session_state: {
    next_step_user: 'None.', completion: { version: 1, valid: true, ready_to_close: true },
  } };
  const card = {};
  const pane = { dataset: { paneId: 'p2' }, querySelectorAll: () => [card] };
  const calls = [];
  const button = { disabled: false, dataset: { ssbAct: 'close' },
    closest: selector => selector === '.conv-pane' ? pane : card };
  const context = { _openConversationRow: () => row, _applyLiveOverlayToRow: r => r,
    sessionIsOptimisticallySending: () => false, setActivePaneById: id => calls.push(id),
    _setOpenSessionLifecycle: async kind => calls.push(kind) };
  context.sharedState = context;
  vm.createContext(context);
  vm.runInContext(closeCode, context);
  return { row, pane, card, button, calls, context, close: () => context.closeReadyConversation(button) };
}

test('transcript Close targets its own pane and archives only on a deliberate click', async () => {
  const f = closeFixture();
  assert.deepEqual(f.calls, []);
  await f.close();
  assert.deepEqual(f.calls, ['p2', 'archive']);
  assert.equal(f.button.disabled, false);
});

test('a rendered Close cannot archive after new work, send, or a newer card', async () => {
  for (const invalidate of [
    f => { f.row.state = 'working'; },
    f => { f.row.last_event_type = 'user'; },
    f => { f.row.archived = true; },
    f => { f.row.session_state.completion.ready_to_close = false; },
    f => { f.context.sessionIsOptimisticallySending = () => true; },
    f => { f.pane.querySelectorAll = () => [f.card, {}]; },
  ]) {
    const f = closeFixture();
    invalidate(f);
    await f.close();
    assert.equal(f.calls.includes('archive'), false);
  }
});
