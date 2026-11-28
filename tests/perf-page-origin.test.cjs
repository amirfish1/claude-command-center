const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

// CCC-735: a tab left open runs the scripts it booted with, so perf beacons
// carry the page's load time (detail.page_t0) and acceptance gates count
// only pages loaded after the fix (scripts/perf_gate.py page_loaded_at).

const core = fs.readFileSync(path.join(__dirname, '..', 'static', 'conversation-core.js'), 'utf8');

function loadPerfEvent(timeOrigin) {
  const start = core.indexOf('  function _perfEvent(kind, ms, extra) {');
  assert.ok(start >= 0, '_perfEvent found');
  const end = core.indexOf('\n  function ', start + 10);
  assert.ok(end > start, 'end of _perfEvent found');
  const posted = [];
  const fetch = (url, init) => {
    posted.push({ url, body: JSON.parse(init.body) });
    return Promise.resolve({ ok: false });
  };
  const window = { performance: { timeOrigin } };
  const sharedState = { _cccBootId: 'boot1' };
  const fn = new Function('window', 'performance', 'fetch', 'navigator', 'sharedState', 'console', '_clientLog',
    core.slice(start, end) + '\n return _perfEvent;')(
    window, window.performance, fetch, { webdriver: false }, sharedState, { info() {} }, () => {});
  return { send: fn, posted };
}

test('beacons with a detail carry the page load time', () => {
  const p = loadPerfEvent(1764300000123.4);
  p.send('list_read', 420, { detail: { status: 200, start_nav_ms: 900 } });
  assert.equal(p.posted.length, 1);
  assert.equal(p.posted[0].url, '/api/perf-event');
  assert.deepEqual(p.posted[0].body.detail, { status: 200, start_nav_ms: 900, page_t0: 1764300000123 });
  assert.equal(p.posted[0].body.boot_id, 'boot1');
});

test('the caller detail object is not mutated and an explicit page_t0 wins', () => {
  const p = loadPerfEvent(1764300000000);
  const detail = { status: 200 };
  p.send('list_read', 1, { detail });
  assert.deepEqual(detail, { status: 200 });
  p.send('list_read', 1, { detail: { page_t0: 5 } });
  assert.equal(p.posted[1].body.detail.page_t0, 5);
});

test('beacons without a detail, or without a time origin, are unchanged', () => {
  const p = loadPerfEvent(1764300000000);
  p.send('conv_open', 1, { conv_id: 'c' });
  assert.equal(p.posted[0].body.detail, undefined);
  const q = loadPerfEvent(undefined);
  q.send('list_read', 1, { detail: { status: 200 } });
  assert.deepEqual(q.posted[0].body.detail, { status: 200 });
});
