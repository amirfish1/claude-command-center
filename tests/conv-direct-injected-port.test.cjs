// CCC-944: conversation opens use the reader port the dashboard page already
// carries, instead of waiting on a probe that rides the congested page
// connection after a boot.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const core = fs.readFileSync(path.join(__dirname, '..', 'static', 'conversation-core.js'), 'utf8');

function fn(name) {
  const start = core.indexOf('function ' + name + '(');
  assert.ok(start >= 0, name);
  const end = core.indexOf('\n  }', start) + 4;
  return core.slice(start, end);
}

function harness({ port, origin = 'https://host.example.ts.net', stored = {}, base = null } = {}) {
  const loc = new URL(origin);
  const probes = [];
  const ctx = {
    Date,
    sharedState: { _convDirect: { base, downUntil: 0, probing: false, checkedAt: 0 } },
    localStorage: { getItem: k => (k in stored ? stored[k] : null) },
    window: { __CCC_LIST_READER_PORT__: port, location: {
      protocol: loc.protocol, hostname: loc.hostname, origin: loc.origin } },
  };
  vm.createContext(ctx);
  vm.runInContext(fn('_convDirectInjectedBase') + '\n' + fn('_convDirectUrl')
    + '\nfunction _convDirectProbe() { __probes.push(1); }', ctx);
  ctx.__probes = probes;
  return { ctx, probes };
}

test('first open goes direct through the injected reader port, no probe', () => {
  const { ctx, probes } = harness({ port: 18091 });
  assert.equal(ctx._convDirectUrl('/api/conversations/abc?tail=120'),
    'https://host.example.ts.net:18091/api/conversations/abc?tail=120');
  assert.equal(ctx.sharedState._convDirect.base, 'https://host.example.ts.net:18091');
  assert.equal(probes.length, 0);
});

test('list-style paths never go direct', () => {
  const { ctx } = harness({ port: 18091 });
  assert.equal(ctx._convDirectUrl('/api/conversations/list?window=8h'), null);
  assert.equal(ctx._convDirectUrl('/api/conversations/all'), null);
});

test('no injected port falls back to the probe as before', () => {
  const { ctx, probes } = harness({ port: null });
  assert.equal(ctx._convDirectUrl('/api/conversations/abc'), null);
  assert.equal(probes.length, 1);
});

test('the ccc-conv-direct opt-out still keeps opens on the dashboard', () => {
  const { ctx } = harness({ port: 18091, stored: { 'ccc-conv-direct': '0' } });
  assert.equal(ctx._convDirectUrl('/api/conversations/abc'), null);
  assert.equal(ctx.sharedState._convDirect.base, null);
});

test('a port equal to the page origin is not treated as a second origin', () => {
  const { ctx } = harness({ port: 8091, origin: 'http://127.0.0.1:8091' });
  assert.equal(ctx._convDirectUrl('/api/conversations/abc'), null);
});

test('a failed direct fetch still parks the direct route', () => {
  const { ctx } = harness({ port: 18091 });
  ctx.sharedState._convDirect.downUntil = Date.now() + 60000;
  assert.equal(ctx._convDirectUrl('/api/conversations/abc'), null);
});
