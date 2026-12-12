'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const puppeteer = require('../require-puppeteer.js');
const { findChromePath } = require('../puppeteer-browser-config.js');

const root = path.join(__dirname, '..');
const api = require('../static/sidebar-narrow.js');
const css = fs.readFileSync(path.join(root, 'static/sidebar-narrow.css'), 'utf8');
const html = fs.readFileSync(path.join(root, 'static/index.html'), 'utf8');

test('only a desktop sidebar below the threshold is narrow', () => {
  assert.equal(api.NARROW_PX, 320);
  assert.equal(api.isNarrow(240, true), true);
  assert.equal(api.isNarrow(319, true), true);
  assert.equal(api.isNarrow(320, true), false);
  assert.equal(api.isNarrow(380, true), false);
  // Phones and small windows keep their own layout, whatever the column width.
  assert.equal(api.isNarrow(240, false), false);
  // A hidden (collapsed) sidebar measures 0 and must not flip the class.
  assert.equal(api.isNarrow(0, true), false);
});

test('page loads the stylesheet and the watcher once each', () => {
  assert.equal(html.split('href="/static/sidebar-narrow.css"').length - 1, 1);
  assert.equal(html.split('src="/static/sidebar-narrow.js"').length - 1, 1);
});

test('every rule is scoped to the narrow class', () => {
  const body = css.replace(/\/\*[\s\S]*?\*\//g, '');
  const selectors = body.split('}').map((rule) => rule.split('{')[0].trim()).filter(Boolean);
  assert.ok(selectors.length > 20);
  for (const group of selectors) {
    for (const selector of group.split(',')) {
      assert.match(selector.trim(), /^\.sidebar\.is-narrow\b/, selector.trim());
    }
  }
});

test('the usage strip keeps the shared one-line status when narrow', () => {
  assert.doesNotMatch(css, /headroom-bars|hb-/);
});

test('narrow rows omit metadata and overlay their row menu', () => {
  for (const cls of ['conv-idea-avatar', 'conv-auto-switch', 'conv-meta-col', 'conv-pct-badge',
    'conv-quick-action-slot', 'conv-attn-chip', 'conv-signal']) {
    assert.match(css, new RegExp('\\.' + cls + '\\b'), cls);
  }
  assert.match(css, /\.conv-main-row > \.conv-row-end \{\s*position: absolute;/);
});

test('compact desktop rows give the inline report and history space back to the title', async () => {
  const browser = await puppeteer.launch({ executablePath: findChromePath(), args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1280, height: 800 });
    const appCss = fs.readFileSync(path.join(root, 'static/app.css'), 'utf8');
    await page.setContent(`<style>${appCss}\n${css}</style>
      <aside class="sidebar"><div id="convList" class="session-workspace">
        <div class="conv-item"><div class="conv-title-row">
          <div class="conv-main-row has-inline-step">
            <div class="conv-title">Review recent changes to the session list</div>
            <div class="conv-outcome is-inline"><span class="conv-outcome-step">Ready for review</span></div>
            <span class="conv-pct-badge">56%</span>
            <div class="conv-row-end">
              <button class="conv-family-toggle" aria-label="Session history"></button>
              <button class="conv-decision-report-btn" aria-label="Report row decision"></button>
              <span class="conv-rel">8m</span>
            </div>
          </div>
        </div></div>
      </div></aside>`);
    await page.addScriptTag({ path: path.join(root, 'static/sidebar-narrow.js') });

    async function measure(width) {
      await page.$eval('.sidebar', (el, value) => { el.style.width = `${value}px`; }, width);
      await page.waitForFunction(narrow => document.querySelector('.sidebar').classList.contains('is-narrow') === narrow, {}, width < 320);
      await page.hover('.conv-item');
      return page.$eval('.conv-main-row', row => ({
        titleWidth: row.querySelector('.conv-title').getBoundingClientRect().width,
        report: row.querySelector('.conv-decision-report-btn').checkVisibility(),
        history: row.querySelector('.conv-family-toggle').checkVisibility(),
      }));
    }

    const wide = await measure(380);
    assert.equal(wide.report, true);
    assert.equal(wide.history, true);
    const compact = await measure(355);
    assert.equal(compact.report, false);
    assert.equal(compact.history, false);
    assert.ok(compact.titleWidth > wide.titleWidth);
    const narrow = await measure(319);
    assert.equal(narrow.report, false);
    assert.equal(narrow.history, false);
    assert.deepEqual(await measure(380), wide, 'widening restores the inline controls');
  } finally {
    await browser.close();
  }
});
