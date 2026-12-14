const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const app = (process.env.CCC_APP_SOURCE ? fs.readFileSync(process.env.CCC_APP_SOURCE, 'utf8') : require('./legacy-dashboard-source.cjs'));
function fn(name, indent = 2) {
  const start = app.indexOf('function ' + name + '(');
  assert.ok(start >= 0);
  return (app.slice(start - 6, start) === 'async ' ? 'async ' : '') + app.slice(start, app.indexOf('\n' + ' '.repeat(indent) + '}', start) + indent + 2);
}
function harness(split, options = {}) {
  const inputListeners = [];
  const input = { addEventListener(type, listener) { if (type === 'input') inputListeners.push(listener); }, value: 'Submitted message', style: {}, closest() { return {}; }, focus() {}, dispatchEvent() {} };
  const button = { disabled: false };
  const notices = [], removed = [], warnings = [], requests = [], restoredTapbacks = [];
  let resolve;
  const response = new Promise(r => { resolve = r; });
  const noop = () => {};
  const ctx = {
    console: { warn: (...args) => warnings.push(args) }, Event: class {},
    document: { querySelector: () => null },
    currentConversation: 'conversation', currentSession: { id: 'session', source: 'codex' },
    conversationsData: [], liveStatus: {}, _ttsActive: false,
    $convInput: input, $convSendBtn: button, $convSteerBtn: null,
    $cpInput: input, $cpSendBtn: button,
    activePaneId: () => 'p1', setActivePaneById: noop, liveStatusMatchesOpenConv: () => false,
    guardComposerSend: () => true, announcedFromForPane: () => '',
    hideSlashCommandMenu: noop, rememberComposerCommand: noop,
    appendPendingSendEcho: () => ({ id: 'echo' }), announcedInjectionPreview: text => text,
    updateInputBar: noop, _autosizeTextareaLike: noop, clearInputDraftForConversation: noop,
    looksDormantNoProcess: () => false, durableActionId: () => 'test-action', tapbackTakePending: () => options.tapback || '',
    tapbackRestorePending: (...args) => restoredTapbacks.push(args),
    _showTerminalSuspectedDialog: async () => options.terminalChoice,
    fetch: (url, init) => {
      requests.push({ url, init });
      if (requests.length === 1 || !options.retryResponse) return response;
      return Promise.resolve(options.retryResponse);
    }, getConvViewForPane: () => null, getConvView: () => null,
    renderConvWakeOutcome: () => { if (options.uiError) throw Error('Status rendering failed'); },
    markPendingSendQueued: () => { if (split && options.uiError) throw Error('Status rendering failed'); },
    showOpToast: (...args) => notices.push(args), setTimeout: (fn, ms) => { if (options.retryResponse && ms <= 2000) fn(); }, refreshConversationList: noop,
    removePendingSendEcho: pending => removed.push(pending),
    renderInlineWakeError: noop, formatInjectFailure: () => 'Rejected',
    isCursorUsageLimitFailure: () => false, repoNotAllowedToastAction: noop,
    moveInputCaretToEnd: noop, isTouchPrimary: () => false,
    bound: [], bindPendingSendDeliveryId: (pending, id) => ctx.bound.push([pending, id]),
  };
  // Browser scripts publish helpers on `window` while their controllers start.
  ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync('static/conversation-core.js', 'utf8'), ctx);
  ctx.fetchInjectWithRetry = ctx.CCCConversationCore.createController({ state: ctx, helpers: ctx }).fetchInjectWithRetry;
  vm.runInContext(fs.readFileSync('static/conversation-input.js', 'utf8'), ctx);
  const inputController = ctx.CCCConversationInput.createController({ state: ctx, helpers: ctx });
  for (const name of ['composerUserEditRevision', 'clearAcceptedComposerInput', 'restoreInputAfterSendFailure']) ctx[name] = inputController[name];
  if (split) vm.runInContext(fn('sendToSplitTerminal', 4), ctx);
  else {
    vm.runInContext(fs.readFileSync('static/conversation-composer.js', 'utf8'), ctx);
    ctx.sendToTerminal = ctx.CCCConversationComposer.createComposer({ state: ctx, helpers: ctx }).sendToTerminal;
  }
  const send = split ? ctx.sendToSplitTerminal : ctx.sendToTerminal;
  return { input, requests, restoredTapbacks, bound: ctx.bound, edit(value) { input.value = value; inputListeners.forEach(listener => listener({ isTrusted: true })); }, switchConversation() { ctx.currentConversation = 'other'; }, button, notices, removed, warnings, send, respond(data, ok = true, status = ok ? 200 : 500) { resolve({ ok, status, json: async () => data }); } };
}
for (const split of [false, true]) {
  const label = split ? 'split composer' : 'pane composer';
  test(label + ': queued acceptance clears the submitted message', async () => {
    const h = harness(split);
    const sending = h.send();
    assert.equal(h.input.value, '');
    h.respond({ ok: true, queued: true, via: 'codex-app-queued', delivery_id: 'inject:one' });
    await sending;
    assert.equal(h.input.value, '');
    assert.equal(h.removed.length, 0);
    assert.equal(h.warnings.length, 0);
    assert.equal(h.button.disabled, false);
    // The server's id for this send lands on the echo it already painted.
    assert.deepEqual(h.bound, [[{ id: 'echo' }, 'inject:one']]);
  });
  test(label + ': accepted message stays cleared even if status rendering fails', async () => {
    const h = harness(split, { uiError: true });
    const sending = h.send();
    assert.equal(h.input.value, '');
    h.respond({ ok: true, queued: true, via: 'codex-app-queued' });
    await sending;
    assert.equal(h.input.value, '');
    assert.equal(h.removed.length, 0);
    assert.equal(h.warnings.length, 1);
    assert.match(h.notices[0][0], /Message accepted/);
    assert.equal(h.button.disabled, false);
  });
  test(label + ': delayed accepted response preserves the next draft', async () => {
    const h = harness(split, { uiError: true });
    const sending = h.send();
    h.input.value = 'Next message';
    h.respond({ ok: true, queued: true, via: 'codex-app-queued' });
    await sending;
    assert.equal(h.input.value, 'Next message');
    assert.equal(h.removed.length, 0);
  });
  test(label + ': acceptance retires a restored copy of the submitted draft', async () => {
    const h = harness(split);
    const sending = h.send();
    h.input.value = 'Submitted message';
    h.respond({ ok: true, via: 'acp-prompt' });
    await sending;
    assert.equal(h.input.value, '');
  });
  test(label + ': acceptance preserves an identical message typed again', async () => {
    const h = harness(split);
    const sending = h.send();
    h.edit('Submitted message');
    h.respond({ ok: true, via: 'acp-prompt' });
    await sending;
    assert.equal(h.input.value, 'Submitted message');
  });
  test(label + ': acceptance preserves a different conversation composer', async () => {
    const h = harness(split);
    const sending = h.send();
    h.switchConversation();
    h.input.value = 'Submitted message';
    h.respond({ ok: true, via: 'acp-prompt' });
    await sending;
    assert.equal(h.input.value, 'Submitted message');
  });
  test(label + ': rejected message is restored for retry', async () => {
    const h = harness(split);
    const sending = h.send();
    h.respond({ ok: false, error: 'Rejected' }, false);
    await sending;
    assert.equal(h.input.value, 'Submitted message');
    assert.equal(h.removed.length, 1);
  });
  test(label + ': a 502 automatically recovers without restoring or duplicating the message', async () => {
    const h = harness(split, { retryResponse: { ok: true, status: 200, json: async () => ({ ok: true, via: 'acp-prompt' }) } });
    const sending = h.send();
    h.respond({}, false, 502);
    await sending;
    assert.equal(h.requests.length, 2);
    assert.equal(h.requests[0].init.body, h.requests[1].init.body);
    assert.ok(JSON.parse(h.requests[0].init.body).idempotency_key);
    assert.equal(h.input.value, '');
    assert.equal(h.removed.length, 0);
    assert.equal(h.button.disabled, false);
  });
  test(label + ': persistent 502 stops retrying and restores the message', async () => {
    const h = harness(split, { retryResponse: { ok: false, status: 502, json: async () => ({}) } });
    const sending = h.send();
    h.respond({}, false, 502);
    await sending;
    assert.equal(h.requests.length, 3);
    assert.equal(h.input.value, 'Submitted message');
    assert.equal(h.removed.length, 1);
    assert.equal(h.button.disabled, false);
  });
  test(label + ': rejection does not overwrite the next draft', async () => {
    const h = harness(split);
    const sending = h.send();
    h.input.value = 'Next message';
    h.respond({ ok: false, error: 'Rejected' }, false);
    await sending;
    assert.equal(h.input.value, 'Next message');
  });
}

for (const choice of ['terminal', 'headless']) {
  test('pane composer: a chosen ' + choice + ' retry preserves payload and delivery identity', async () => {
    const h = harness(false, { terminalChoice: choice, tapback: 'Quoted context',
      retryResponse: { ok: true, json: async () => ({ ok: true, via: 'acp-prompt', delivery_id: 'inject:retry' }) } });
    const sending = h.send();
    h.respond({ ok: true, soft_block: true, code: 'terminal_suspected' });
    await sending;
    assert.equal(h.requests.length, 2);
    const original = JSON.parse(h.requests[0].init.body), retry = JSON.parse(h.requests[1].init.body);
    assert.equal(retry['force_' + choice], true);
    delete retry['force_' + choice];
    assert.deepEqual(retry, original);
    assert.equal(retry.text, 'Quoted context\nSubmitted message');
    assert.deepEqual(h.bound, [[{ id: 'echo' }, 'inject:retry']]);
    assert.equal(h.input.value, '');
    assert.equal(h.button.disabled, false);
  });
}

test('pane composer: failed delivery restores the consumed tapback context', async () => {
  const h = harness(false, { tapback: 'Quoted context' });
  const sending = h.send();
  h.respond({ ok: false, error: 'Rejected' }, false);
  await sending;
  assert.deepEqual(h.restoredTapbacks, [['session', 'Quoted context']]);
});
