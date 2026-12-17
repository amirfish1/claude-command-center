// Launch-default chips, "Apply to all queues" and per-queue model/effort in
// Settings. Runs the real functions from static/app.js with stubbed neighbours.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = require('./legacy-dashboard-source.cjs');
function between(start, end) {
  const from = source.indexOf(start), to = source.indexOf(end, from);
  assert.ok(from >= 0 && to > from, 'missing source block: ' + start);
  return source.slice(from, to);
}
const queueChips = between('  function aoQueueChipsHtml(q) {', '  async function aoApplyQueueChip(chip) {');
const chips = between('  function aoChipsHtml(which) {', '  // Changes only this queue\'s engine pin');

function sandbox(overrides = {}) {
  const calls = { saved: [], posts: [], toasts: [], refreshed: 0 };
  const context = {
    calls,
    spawnDefaultsState: { engine: 'claude', models: { claude: 'claude-sonnet-5-5' }, reasoning_effort: 'medium', worker_inherit_session: false, worker_engine: 'claude', worker_model: 'claude-sonnet-5-5', worker_reasoning_effort: 'medium' },
    getTopSpawnPicks: () => [
      { engine: 'claude', model: 'claude-sonnet-5-5', effort: 'medium' },
      { engine: 'codex', model: 'gpt-test', effort: 'high' },
      { engine: 'cursor', model: 'composer-test', effort: '' },
    ],
    ENGINE_HUB_WORKER_ENGINES: ['claude', 'codex'],
    MODEL_PICKER_ENGINE_GLYPHS: { claude: 'C', codex: 'X', cursor: 'U' },
    _normalizeModelId: value => String(value || '').replace(/^claude-/, ''),
    escapeAttr: value => String(value).replaceAll('"', '&quot;'),
    escapeHtml: value => String(value),
    getModelPillLabel: (engine, model, effort) => model + (effort ? ' (' + effort + ')' : ''),
    aoSaveDefaults: (body, message) => calls.saved.push({ body, message }),
    showOpToast: (message, kind) => calls.toasts.push({ message, kind }),
    refreshAgentsOverview: () => { calls.refreshed += 1; },
    _agentsOverviewQueues: { queues: [] },
    _agentsOverviewSig: 'x',
    aoPost: async (url, body) => {
      calls.posts.push(body);
      if (overrides.fail === body.queue) throw new Error('refused');
      if (body.policy_action === 'read') return { policy_revision: 'rev-' + body.queue };
      if (body.policy_action === 'preview') return { preview_token: 'tok-' + body.queue, changes: overrides.noChange ? [] : [{ field: 'engine' }] };
      return { ok: true };
    },
    ...overrides.context,
  };
  vm.createContext(context);
  vm.runInContext(queueChips + chips + '\nthis.api = { aoQueueChipsHtml, aoChipsHtml, aoApplyChip, aoApplyWorkerToAllQueues, aoApplyQueuePolicy };', context);
  return context;
}

test('new-session chips light the saved setup and omit the inherit chip', () => {
  const html = sandbox().api.aoChipsHtml('session');
  assert.equal((html.match(/data-ao-chip="session"/g) || []).length, 3);
  assert.equal((html.match(/is-selected/g) || []).length, 1);
  assert.match(html, /is-selected" role="radio" aria-checked="true" data-ao-chip="session" data-engine="claude"/);
  assert.doesNotMatch(html, /data-ao-inherit/);
});

test('queue-worker chips lead with "Same as new sessions" and list worker engines only', () => {
  const context = sandbox();
  let html = context.api.aoChipsHtml('worker');
  assert.match(html, /data-ao-inherit="on">Same as new sessions/);
  assert.doesNotMatch(html, /data-engine="cursor"/);
  context.spawnDefaultsState.worker_inherit_session = true;
  html = context.api.aoChipsHtml('worker');
  assert.match(html, /orch-tier-chip is-selected" role="radio" aria-checked="true" data-ao-inherit/);
  assert.equal((html.match(/is-selected/g) || []).length, 1);
});

test('a saved setup outside the favorites still appears as the lit chip', () => {
  const context = sandbox();
  context.spawnDefaultsState.engine = 'codex';
  context.spawnDefaultsState.models = { codex: 'gpt-other' };
  const html = context.api.aoChipsHtml('session');
  assert.match(html, /is-selected"[^>]*data-engine="codex" data-model="gpt-other"/);
});

test('clicking a chip saves engine, model and effort for the right role', () => {
  const context = sandbox();
  context.api.aoApplyChip('session', 'codex', 'gpt-test', 'high');
  context.api.aoApplyChip('worker', 'codex', 'gpt-test', '');
  assert.deepEqual(JSON.parse(JSON.stringify(context.calls.saved.map(row => row.body))), [
    { engine: 'codex', models: { codex: 'gpt-test' }, reasoning_effort: 'high' },
    { worker_engine: 'codex', worker_model: 'gpt-test', worker_inherit_session: false },
  ]);
});

test('apply to all queues is one server-side save of the reviewed revision', async () => {
  const context = sandbox({ context: {
    fetch: async () => ({ ok: true, json: async () => ({ revision: 'r1', defaults_revision: 'd1' }) }),
  } });
  context.aoPost = async (url, body) => { context.calls.posts.push({ url, body }); return { ok: true, changed: ['ALPHA', 'GAMMA'] }; };
  const button = { disabled: false };
  await context.api.aoApplyWorkerToAllQueues(button);
  assert.deepEqual(JSON.parse(JSON.stringify(context.calls.posts)), [{ url: '/api/settings/queue-engines/apply', body: { scope: 'all', revision: 'r1', defaults_revision: 'd1' } }]);
  assert.equal(button.disabled, false);
  assert.deepEqual(JSON.parse(JSON.stringify(context.calls.toasts)), [{ message: '2 queues now use this setup.', kind: 'ok' }]);
});

test('apply to all queues reports a refused save', async () => {
  const context = sandbox({ context: { fetch: async () => ({ ok: false, status: 409, json: async () => ({ error: 'refused' }) }) } });
  await context.api.aoApplyWorkerToAllQueues({ disabled: false });
  assert.equal(context.calls.posts.length, 0);
  assert.deepEqual(JSON.parse(JSON.stringify(context.calls.toasts)), [{ message: 'Could not change queues: refused', kind: 'err' }]);
});

test('a queue policy preview with no changes is not applied', async () => {
  const context = sandbox({ noChange: true });
  await context.api.aoApplyQueuePolicy('ALPHA', { effort: 'low' });
  assert.deepEqual(context.calls.posts.map(post => post.policy_action), ['read', 'preview']);
});

test('a queue row offers worker favorites and lights the one it runs on', () => {
  const html = sandbox().api.aoQueueChipsHtml({ queue: 'ALPHA', engine: 'codex', model: 'gpt-test', effort: 'high' });
  assert.equal((html.match(/data-ao-queue-chip="ALPHA"/g) || []).length, 2);
  assert.equal((html.match(/is-selected/g) || []).length, 1);
  assert.match(html, /aria-checked="true"[^>]*data-engine="codex" data-model="gpt-test" data-effort="high"/);
});
