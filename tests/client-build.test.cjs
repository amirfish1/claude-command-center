// CCC-738: a long-open dashboard tab reloads itself onto new client code,
// but only when nobody is using it.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '..', 'static', 'client-build.js'), 'utf8');

function load({ own = 'aaaaaaaaaaaaaaaa', top = true } = {}) {
  let now = 1_000_000;
  const timers = [];
  const listeners = {};
  const docListeners = {};
  const storage = new Map();
  const logs = [];
  const state = { build: own, reloads: 0, dialogs: [], media: [], hidden: false, active: null,
    scripts: [], assets: null, fetched: [] };
  const on = (map) => (type, fn) => { (map[type] = map[type] || []).push(fn); };
  const document = {
    get visibilityState() { return state.hidden ? 'hidden' : 'visible'; },
    get activeElement() { return state.active; },
    body: {},
    addEventListener: on(docListeners),
    querySelectorAll(sel) {
      if (/script/.test(sel)) return state.scripts.map((src) => ({ src }));
      return /audio/.test(sel) ? state.media : state.dialogs;
    },
  };
  const window = {
    __CCC_BUILD__: own,
    addEventListener: on(listeners),
  };
  window.top = top ? window : {};
  const context = {
    window, document,
    Date: { now: () => now },
    JSON, Set, Promise, URL,
    sessionStorage: {
      getItem: (k) => (storage.has(k) ? storage.get(k) : null),
      setItem: (k, v) => storage.set(k, String(v)),
    },
    location: { href: 'http://ccc.test/', origin: 'http://ccc.test', reload: () => { state.reloads++; } },
    setTimeout: (fn, ms) => { timers.push({ fn, at: now + ms }); return timers.length; },
    setInterval: (fn, ms) => { timers.push({ fn, at: now + ms, every: ms }); return timers.length; },
    fetch: (url, opts) => {
      if (url === '/api/client-log') { logs.push(JSON.parse(opts.body).msg); return Promise.resolve({}); }
      if (url.startsWith('/static/')) {
        state.fetched.push({ url, priority: opts && opts.priority });
        return Promise.resolve({ ok: true, arrayBuffer: () => Promise.resolve(new ArrayBuffer(8)) });
      }
      if (url === '/api/client-build?assets=1' && state.assets) {
        return Promise.resolve({ ok: true, json: () => Promise.resolve({ build: state.build, assets: state.assets }) });
      }
      return Promise.resolve({ ok: true, json: () => Promise.resolve({ build: state.build }) });
    },
  };
  vm.runInNewContext(SOURCE, context);
  const flush = () => new Promise((r) => setImmediate(r));
  async function advance(ms) {
    const end = now + ms;
    for (;;) {
      timers.sort((a, b) => a.at - b.at);
      const next = timers.find((t) => t.at <= end);
      if (!next) break;
      now = next.at;
      if (next.every) next.at += next.every; else timers.splice(timers.indexOf(next), 1);
      next.fn();
      await flush(); await flush(); await flush();
    }
    now = end;
  }
  const fire = (map, type, event) => (map[type] || []).forEach((fn) => fn(event || {}));
  return { window, state, storage, logs, advance, fire: (t, e) => fire(listeners, t, e),
    fireDoc: (t, e) => fire(docListeners, t, e), api: window.__cccClientBuild };
}

const MIN = 60 * 1000;

test('inert without a build stamp or inside a frame', () => {
  assert.equal(load({ own: '' }).api, undefined);
  assert.equal(load({ top: false }).api, undefined);
});

test('same build never reloads', async () => {
  const t = load();
  t.state.hidden = true;
  await t.advance(60 * MIN);
  assert.equal(t.state.reloads, 0);
});

test('hidden tab reloads once a new build is confirmed, then never loops', async () => {
  const t = load();
  t.state.build = 'bbbbbbbbbbbbbbbb';
  t.state.hidden = true;
  await t.advance(10 * MIN);           // first sighting: wait for confirmation
  assert.equal(t.state.reloads, 0);
  await t.advance(2 * MIN);            // confirmed and the tab is unused
  assert.equal(t.state.reloads, 1);
  assert.match(t.logs[0], /^\[BUILD-RELOAD\] aaaaaaaaaaaaaaaa -> bbbbbbbbbbbbbbbb \(hidden\)$/);
  // The loop guard survives the reload (same sessionStorage): a page that
  // still serves the old stamp is not reloaded again for the same build.
  await t.advance(60 * MIN);
  assert.equal(t.state.reloads, 1);
});

test('a visible tab in use waits until it has been idle', async () => {
  const t = load();
  t.state.build = 'cccccccccccccccc';
  for (let i = 0; i < 4; i++) { await t.advance(5 * MIN); t.fire('pointerdown'); }
  assert.equal(t.state.reloads, 0);
  await t.advance(31 * MIN);
  assert.equal(t.state.reloads, 1);
  assert.match(t.logs[0], /\(idle\)$/);
});

test('unsent typed text, an open dialog or playing audio holds the reload', async () => {
  const t = load();
  t.state.build = 'dddddddddddddddd';
  t.state.hidden = true;
  const composer = { isConnected: true, value: 'half a draft', tagName: 'TEXTAREA',
    getAttribute: () => null, id: 'convInput', className: '' };
  t.fireDoc('input', { isTrusted: true, target: composer });
  await t.advance(40 * MIN);
  assert.equal(t.state.reloads, 0);
  assert.equal(t.api.state().unsent, true);

  composer.value = '';                  // sent: the composer is empty again
  const dialog = { checkVisibility: () => true };
  t.state.dialogs = [dialog];
  await t.advance(5 * MIN);
  assert.equal(t.state.reloads, 0);
  assert.equal(t.api.state().busy, 'dialog');

  t.state.dialogs = [];
  t.state.media = [{ paused: false, ended: false }];
  await t.advance(5 * MIN);
  assert.equal(t.state.reloads, 0);

  t.state.media = [];
  await t.advance(2 * MIN);
  assert.equal(t.state.reloads, 1);
});

test('a leftover search filter does not pin old code', async () => {
  const t = load();
  t.state.build = 'eeeeeeeeeeeeeeee';
  t.state.hidden = true;
  const search = { isConnected: true, value: 'deploy', tagName: 'INPUT', type: 'search',
    getAttribute: () => null, id: 'convSearch', className: '' };
  t.fireDoc('input', { isTrusted: true, target: search });
  await t.advance(14 * MIN);
  assert.equal(t.state.reloads, 1);
});

test('a build that changes again before confirmation is not acted on', async () => {
  const t = load();
  t.state.hidden = true;
  t.state.build = '1111111111111111';
  await t.advance(10 * MIN);
  t.state.build = '2222222222222222';  // deploy still landing
  await t.advance(2 * MIN);
  assert.equal(t.state.reloads, 0);
  await t.advance(2 * MIN);
  assert.equal(t.state.reloads, 1);
  assert.match(t.logs[0], /-> 2222222222222222/);
});

test('a confirmed build pre-caches only its changed assets before reloading', async () => {
  const t = load();
  t.state.scripts = ['http://ccc.test/static/app.js?v=1', 'http://ccc.test/static/a.js?v=1',
    'https://cdn.example/x.js'];
  t.state.assets = ['/static/app.js?v=2', '/static/a.js?v=1', '/static/b.css?v=2', '/api/evil', '/static/c.js'];
  t.state.build = 'ffffffffffffffff';
  t.state.hidden = true;
  await t.advance(10 * MIN);
  assert.equal(t.state.fetched.length, 0);  // not confirmed yet
  await t.advance(2 * MIN);
  assert.deepEqual(t.state.fetched.map((f) => f.url).sort(), ['/static/app.js?v=2', '/static/b.css?v=2']);
  assert.ok(t.state.fetched.every((f) => f.priority === 'low'));
  assert.equal(t.state.reloads, 1);
  assert.match(t.logs[0], /^\[BUILD-WARM\] aaaaaaaaaaaaaaaa -> ffffffffffffffff cached 2\/2 in \d+ms$/);
  assert.match(t.logs[1], /^\[BUILD-RELOAD\]/);
  await t.advance(60 * MIN);
  assert.equal(t.state.fetched.length, 2);  // once per build
});

test('a resumed (visible again) tab checks for a new build', async () => {
  const t = load();
  t.state.build = '9999999999999999';
  await t.advance(3 * MIN);
  t.fireDoc('visibilitychange');
  for (let i = 0; i < 4; i++) await new Promise((r) => setImmediate(r));
  await t.advance(2 * MIN);
  assert.equal(t.api.state().target, '9999999999999999');
});
