// A batch run with one numbered scratch folder per copy folds into one group (CCC-922).
const assert = require('node:assert/strict');
const { test } = require('node:test');
const vm = require('node:vm');
const app = require('./legacy-dashboard-source.cjs');

function keyFn() {
  const start = app.indexOf('    const _repeatGroupRawTitle =');
  const end = app.indexOf('    const _repeatGroupStorageKey =', start);
  assert(start >= 0 && end > start, 'repeat key helpers exist');
  const ctx = vm.createContext({
    rowRawTitle: c => ({ rawTitle: c.display_name || c.first_message }),
    sidebarRowDisplayTitle: t => t,
  });
  vm.runInContext(app.slice(start, end) + '\nthis.key = _repeatGroupKey;', ctx);
  return ctx.key;
}

const prompt = 'You are an experienced UX researcher watching one person use a booking app, '
  + 'software for small studios where staff manage the calendar, clients and payments.';
const row = (folder, extra = {}) => Object.assign(
  { engine: 'claude', model: 'm', folder_path: folder, first_message: prompt }, extra);

test('numbered sibling folders with one prompt share a key, even after an auto-title', () => {
  const key = keyFn();
  const first = key(row('/tmp/ux-watcher/r01'));
  assert(first);
  assert.equal(key(row('/tmp/ux-watcher/r10')), first);
  assert.equal(key(row('/tmp/ux-watcher/r06', { display_name: 'Analyze a testing session' })), first);
});

test('other parents, other prompts, renamed rows and named repos stay apart', () => {
  const key = keyFn();
  const first = key(row('/tmp/ux-watcher/r01'));
  assert.notEqual(key(row('/tmp/other-run/r01')), first);
  assert.notEqual(key(row('/tmp/ux-watcher/r02', { first_message: 'Audit ' + prompt })), first);
  assert.notEqual(key(row('/tmp/ux-watcher/r02', { name_overridden: true, display_name: 'Mine' })), first);
  assert.notEqual(key(row('/tmp/apps/alpha')), key(row('/tmp/apps/beta')));
});
