// Repeated one-line sub-sessions fold into one expandable row under the parent.
const assert = require('node:assert/strict');
const { test } = require('node:test');
const vm = require('node:vm');
const app = require('./legacy-dashboard-source.cjs');

function helper() {
  const start = app.indexOf('    const _renderChildRowsWithRepeatGroups =');
  const end = app.indexOf('    const _subagentRowId =', start);
  assert(start >= 0 && end > start, 'child repeat helper exists');
  const groups = [];
  const ctx = vm.createContext({
    _repeatGroupKey: c => c.title,
    _renderRow: (c, opts) => '[' + c.id + '@' + opts.currentChildDepth + ']',
    _renderRepeatGroup: (cards, opts) => {
      groups.push({ ids: cards.map(c => c.id), noActions: opts.repeatGroupNoActions });
      return '{' + cards.map(c => c.id).join(',') + '}';
    },
  });
  vm.runInContext(app.slice(start, end) + '\nthis.fold = _renderChildRowsWithRepeatGroups;', ctx);
  return { fold: ctx.fold, groups };
}

const item = (id, title, depth = 1) => ({ card: { id, title }, depth });

test('same-title sibling lanes fold even when interleaved; distinct lanes stay rows', () => {
  const { fold, groups } = helper();
  const html = fold([item('a', 'gmail'), item('d', 'other'), item('b', 'gmail'), item('c', 'gmail')]);
  assert.equal(html, '<div class="conv-child-repeat-group" style="--current-child-depth:1">{a,b,c}</div>[d@1]');
  assert.equal(groups[0].noActions, true, 'nested folds carry no bulk archive/trash');
});

test('a lane with its own children never folds, so grandchildren stay visible', () => {
  const { fold } = helper();
  const html = fold([item('a', 'gmail'), item('b', 'gmail'), item('g', 'x', 2), item('c', 'gmail')]);
  // b has a child, so it stays a full row; its sibling leaves a and c fold.
  assert.equal(html, '<div class="conv-child-repeat-group" style="--current-child-depth:1">{a,c}</div>[b@1][g@2]');
});
