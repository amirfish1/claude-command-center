const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');

const app = require('./legacy-dashboard-source.cjs');
const css = fs.readFileSync('static/app.css', 'utf8');

// CCC-1158: on narrow sidebars the archived-tools bar wrapped its pill
// clusters into ~4 rows. Grouping/density controls fold into a ⋮ overflow
// menu below the sidebar container breakpoint so the toolbar stays one row.

test('archived toolbar renders a ⋮ overflow menu with the display controls', () => {
  const start = app.indexOf('const _arcDisplayControls');
  assert.ok(start >= 0, 'overflow menu markup found');
  const block = app.slice(start, start + 1200);
  assert.match(block, /class="conv-archived-overflow"/, 'overflow details rendered');
  assert.match(block, /conv-archived-overflow-menu/, 'menu container rendered');
  assert.match(block, /_arcGroupingToggle/, 'grouping control included');
  assert.match(block, /_arcDenseToggle/, 'density control included');
});

test('CSS folds inline controls into the always-visible overflow below the breakpoint', () => {
  // View holds the engine filter on all layouts.
  assert.match(css, /#convList \.conv-archived-overflow\s*{[^}]*display:\s*inline-flex/, 'overflow always shown');
  const cq = css.match(/@container sidebar \(max-width: 600px\)\s*{([\s\S]*?)}\s*}/);
  assert.ok(cq, 'sidebar container query at 600px exists');
  assert.match(cq[1], /data-role="archived-grouping-toggle"/, 'grouping folded');
  assert.match(cq[1], /data-role="session-density-toggle"/, 'density folded');
});

test('View keeps the engine filter without a separate table', () => {
  const start = app.indexOf("const _arcTools = '<div class=\"conv-archived-tools\"");
  assert.ok(start >= 0, 'toolbar markup found');
  const row = app.slice(start, start + 600);
  assert.doesNotMatch(row, /_arcEngineToggle|_trackedTableToggleHtml/, 'not inline in the toolbar row');
  const menuStart = app.indexOf('const _arcDisplayControls');
  const menu = app.slice(menuStart, menuStart + 600);
  assert.match(menu, /_arcEngineMenuRow/, 'engine row in menu');
  assert.doesNotMatch(app, /trackedTablePane|data-tracked-table-toggle|ccc-tracked-table-open/);
  assert.match(app, /const _arcEngineMenuRow = '<span class="conv-archived-engine-filter is-menu-row" data-role/, 'engine row not phone-only');
});

test('menu copies are bound: toggles use querySelectorAll, not first-match', () => {
  for (const role of ['archived-grouping-toggle', 'session-density-toggle']) {
    assert.ok(
      app.includes(`querySelectorAll('[data-role="${role}"]')`),
      `${role} binds every rendered copy`,
    );
    assert.ok(
      !app.includes(`querySelector('[data-role="${role}"]')`),
      `${role} has no stale first-match binding`,
    );
  }
});
