// CCC-228: a parent's lanes render as real indented rows under one fold
// toggle (Workers-cluster shape) instead of a "↳ N lanes" link list.
const assert = require('node:assert/strict');
const { test } = require('node:test');
const puppeteer = require('../require-puppeteer.js');
const { findChromePath } = require('../puppeteer-browser-config.js');

const app = require('./legacy-dashboard-source.cjs');
function fn(name) {
  const start = app.indexOf('  function ' + name + '(');
  return app.slice(start, app.indexOf('\n  }', start) + 4);
}

test('unclustered parents nest their lanes through the cluster renderer', () => {
  assert.match(app, /return _renderSubagentCluster\(\{\s*familyNest: true,/);
  assert.match(app, /const childRows = subagentClusterMeta \|\| opts\.familyNested/);
});

test('deduplication keeps the family toggle when folded history is still available', async () => {
  const browser = await puppeteer.launch({ executablePath: findChromePath(), args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    await page.setContent(`<div id="convList">
      <div class="conv-subagent-cluster is-family-nest is-expanded" id="expanded-nest">
        <div class="conv-item" data-id="p"><button data-role="subagent-cluster-toggle"></button></div>
        <div class="conv-subagent-cluster-body">
          <div class="conv-item" data-id="a"></div>
          <div class="conv-item" data-id="b"></div>
        </div>
      </div>
      <div class="conv-item" data-id="b"></div>
      <div class="conv-subagent-cluster is-family-nest" id="empty-nest">
        <div class="conv-item" data-id="empty"><button data-role="subagent-cluster-toggle"></button></div>
        <div class="conv-subagent-cluster-body" data-lanes-deferred="true" data-deferred-lane-ids='["b","archived"]'></div>
      </div>
      <div class="conv-subagent-cluster is-family-nest" id="history-nest">
        <div class="conv-item" data-id="history"><button data-role="subagent-cluster-toggle"></button><div class="conv-family-panel" hidden>Earlier topic</div></div>
        <div class="conv-subagent-cluster-body" data-lanes-deferred="true" data-deferred-lane-ids='["b","archived"]'></div>
      </div>
      <div class="session-lifecycle-content" hidden data-deferred-row-ids='["archived"]'></div>
    </div>`);
    const result = await page.evaluate(code => {
      (0, eval)(code);
      _dedupeFamilyNestRows(document.getElementById('convList'));
      return {
        nestedIds: [...document.querySelectorAll('#expanded-nest .conv-subagent-cluster-body > .conv-item')].map(el => el.dataset.id),
        withLanes: !!document.querySelector('#expanded-nest button'),
        withoutLanes: !!document.querySelector('#empty-nest button'),
        withHistory: !!document.querySelector('#history-nest button'),
      };
    }, fn('_dedupeFamilyNestRows'));
    assert.deepEqual(result, { nestedIds: ['a'], withLanes: true, withoutLanes: false, withHistory: true });
  } finally {
    await browser.close();
  }
});

test('lanes start collapsed regardless of family size or attention; saved expansion wins', () => {
  const start = app.indexOf('    const _renderSubagentCluster = (cluster, opts = {}) => {');
  const end = app.indexOf('\n    };', start) + 7;
  const expanded = new Set();
  const collapsed = new Set();
  let built = 0;
  const render = require('node:vm').runInNewContext(app.slice(start, end) + '\n_renderSubagentCluster;', {
    _subagentClusterPresentation: cluster => ({ rootItem: cluster.rows[0], ...cluster }),
    _subagentRowId: card => card.id,
    _ultraFreshCurrent: card => card,
    _subagentExpandedParents: expanded,
    _subagentCollapsedParents: collapsed,
    _renderRow: () => { built++; return '<div class="conv-item"></div>'; },
    _renderChildRowsWithRepeatGroups: items => items.map(() => { built++; return '<div class="conv-item"></div>'; }).join(''),
    escapeAttr: String,
  });
  const cluster = (total, attention) => ({ total, attention, active: total,
    rows: Array.from({ length: total + 1 }, (_, i) => ({ card: { id: i ? 'child-' + i : 'parent' }, depth: i ? 1 : 0 })),
  });
  for (const total of [1, 2, 4]) {
    for (const attention of [0, 1]) {
      built = 0;
      const html = render(cluster(total, attention));
      assert.doesNotMatch(html, /is-expanded/);
      assert.match(html, /data-lanes-deferred="true"/);
      assert.equal(built, 1, 'only the visible parent needs row HTML');
    }
  }
  expanded.add('parent');
  built = 0;
  const html = render(cluster(4, 0));
  assert.match(html, /is-expanded/);
  assert.doesNotMatch(html, /data-lanes-deferred/);
  assert.equal(built, 5, 'a saved expansion builds every lane');
  collapsed.add('parent');
  assert.doesNotMatch(render(cluster(1, 1)), /is-expanded/);
  built = 0;
  const nested = render({ ...cluster(2, 0), familyNest: true });
  assert.match(nested, /data-deferred-lane-ids="/);
  assert.equal(built, 1, 'ad-hoc nests retain identities for cross-list deduplication');
});
