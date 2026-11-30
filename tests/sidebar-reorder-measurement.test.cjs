const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync(require.resolve('../static/app.js'), 'utf8');
const start = source.indexOf('    if (_flipBefore.size > 0 && !document.hidden) {');
const end = source.indexOf("    $convList.querySelectorAll('[data-role=\"repeat-row-group-toggle\"]')", start);
assert.ok(start > 0 && end > start);

function render(positions, before = [['a', 100], ['b', 200]]) {
  const reads = [], frames = [], logs = [];
  const rows = positions.map(([id, top, section]) => ({
    id, style: {}, getAttribute: () => id,
    closest: () => section ? { dataset: { sessionSection: section } } : null,
    getBoundingClientRect() { reads.push(id); return {top}; },
    addEventListener() {},
  }));
  const context = {
    _flipBefore: new Map(before.map(([id, top, section], order) => [id, { top, section, order }])),
    document: {hidden: false},
    $convList: {querySelectorAll: () => rows, offsetHeight: 400},
    _logReshuffle: (moves, suppressed) => logs.push({moves, suppressed}),
    requestAnimationFrame: callback => frames.push(callback),
  };
  vm.runInNewContext(source.slice(start, end), context);
  return {rows, reads, frames, logs};
}

test('insertions and duplicate rows preserve order without measuring new positions', () => {
  const result = render([['a', 110], ['new', 160], ['b', 220], ['a', 300]]);
  assert.deepEqual(result.reads, []);
  assert.deepEqual(result.frames, []);
  assert.ok(result.rows.every(row => !row.style.transform));
});

test('moving between Active and Finished does not animate the moving row or its neighbors', () => {
  const idle = [['a', 100, 'active'], ['b', 200, 'active'], ['c', 350, 'finished']];
  const working = [['c', 100, 'active'], ['a', 200, 'active'], ['b', 300, 'active']];
  for (const [before, after] of [[idle, working], [working, idle]]) {
    const result = render(after, before);
    assert.deepEqual(result.reads, []);
    assert.deepEqual(result.frames, []);
    assert.ok(result.rows.every(row => !row.style.transform));
  }
});

test('real reorders still measure and animate the first instance of each row', () => {
  const result = render([['b', 100, 'active'], ['a', 200, 'active'], ['b', 300]],
    [['a', 100, 'active'], ['b', 200, 'active']]);
  assert.deepEqual(result.reads, ['b', 'a']);
  assert.equal(result.rows[0].style.transform, 'translateY(100px)');
  assert.equal(result.rows[1].style.transform, 'translateY(-100px)');
  assert.equal(result.rows[2].style.transform, undefined);
  assert.equal(result.logs[0].suppressed, false);
  assert.equal(result.frames.length, 1);
  result.frames[0]();
  assert.equal(result.rows[0].style.transform, '');
  assert.match(result.rows[0].style.transition, /280ms/);
});
