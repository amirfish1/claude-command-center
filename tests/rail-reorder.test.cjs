/* Rail app reordering (drag an app up or down the left rail).
 *
 * railOrderMerge() is sliced out of static/app-rail.js and run in a vm
 * context: the rail only shows enabled apps, so a new visible order must be
 * merged into the saved full order without moving switched-off apps.
 */
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const rail = fs.readFileSync('static/app-rail.js', 'utf8');

function merge() {
  const source = rail.slice(
    rail.indexOf('  function railOrderMerge('),
    rail.indexOf('  var REORDER_PX'));
  const ctx = {};
  vm.createContext(ctx);
  vm.runInContext(source, ctx);
  return (full, visible) => Array.from(ctx.railOrderMerge(full, visible));
}

test('visible apps take the new order; hidden apps stay after the app they followed', () => {
  const m = merge();
  // "off" is switched off and follows sessions.
  assert.deepEqual(
    m(['apps', 'sessions', 'off', 'queues', 'notes'], ['apps', 'queues', 'sessions', 'notes']),
    ['apps', 'queues', 'sessions', 'off', 'notes']);
  // Moving the last app to the top.
  assert.deepEqual(
    m(['a', 'b', 'x', 'c'], ['c', 'a', 'b']),
    ['c', 'a', 'b', 'x']);
  // Hidden apps ahead of every visible app stay at the top.
  assert.deepEqual(m(['h1', 'a', 'b', 'h2', 'h3'], ['b', 'a']), ['h1', 'b', 'h2', 'h3', 'a']);
});

test('unchanged order round-trips exactly', () => {
  const m = merge();
  const full = ['apps', 'sessions', 'off1', 'queues', 'off2', 'notes'];
  assert.deepEqual(m(full, ['apps', 'sessions', 'queues', 'notes']), full);
});

test('visible apps missing from the full list are appended, never lost', () => {
  const m = merge();
  assert.deepEqual(m(['a', 'b'], ['b', 'a', 'new']), ['b', 'a', 'new']);
  // Full list unavailable: the visible order is saved as is.
  assert.deepEqual(m(['b', 'a'], ['b', 'a']), ['b', 'a']);
});

test('drag is wired: suppresses the drop click, saves through arrange, defers mid-drag renders', () => {
  assert.match(rail, /nav\.addEventListener\("pointerdown"/);
  assert.match(rail, /\/api\/apps\/arrange/);
  assert.match(rail, /if \(reorder && reorder\.on\) \{ pendingRender = apps; return; \}/);
  assert.match(rail, /if \(!swallowClick\) return;/);
  // Focus mode has a single app: no reorder there.
  assert.match(rail, /if \(nav\.classList\.contains\("focused"\)\) return;/);
});
