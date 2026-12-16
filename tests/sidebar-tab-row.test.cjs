'use strict';
// CCC-901: My work, Workers and More stay on one row. A width:100% summary
// inside a wrapping flex item used to drop More onto its own line.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const puppeteer = require('../require-puppeteer.js');
const { findChromePath } = require('../puppeteer-browser-config.js');

const cssPath = path.join(__dirname, '..', 'static', 'app.css');

function barHtml() {
  return `<aside class="sidebar" id="side"><div id="convList">
    <div class="conv-tab-bar" data-role="conv-tab-bar" role="navigation">
      <button type="button" class="conv-tab is-active" data-conv-tab="alltickets">My work<span class="conv-tab-count">3</span></button>
      <button type="button" class="conv-tab" data-conv-tab="workers">Workers<span class="conv-tab-count">54</span></button>
      <details class="sidebar-destinations">
        <summary class="conv-tab">More <span aria-hidden="true">▾</span></summary>
        <div class="sidebar-destination-list">
          <button type="button" class="conv-tab" data-conv-tab="jobs">Scheduled jobs<span class="conv-tab-count">2</span><small>Check schedules</small></button>
          <button type="button" class="conv-tab" data-conv-tab="queues">Task queues</button>
        </div>
      </details>
    </div>
  </div></aside>`;
}

test('workspace tabs stay on one row and the More menu still opens', async () => {
  const css = fs.readFileSync(cssPath, 'utf8');
  const barRule = css.match(/\.sidebar #convList > \.conv-tab-bar:has\(\.sidebar-destinations\) \{[^}]*\}/);
  assert.ok(barRule, 'tab bar rule missing');
  assert.match(barRule[0], /flex-wrap:\s*nowrap/);

  const browser = await puppeteer.launch({ executablePath: findChromePath(), args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    await page.setContent(`<!doctype html><style>body{margin:0}</style>${barHtml()}`);
    await page.addStyleTag({ path: cssPath });

    for (const width of [280, 340, 460]) {
      await page.$eval('#side', (el, value) => { el.style.width = value + 'px'; }, width);
      const row = await page.evaluate(() => {
        const bar = document.querySelector('.conv-tab-bar');
        const tabs = [...bar.children];
        const tops = tabs.map((el) => el.getBoundingClientRect().top);
        const rights = tabs.map((el) => el.getBoundingClientRect().right);
        const barBox = bar.getBoundingClientRect();
        return {
          tops,
          height: barBox.height,
          moreWidth: tabs[2].getBoundingClientRect().width,
          overflow: Math.max(...rights) - barBox.right,
        };
      });
      assert.ok(row.tops.every((top) => Math.abs(top - row.tops[0]) < 1), `width ${width} tops ${row.tops}`);
      assert.ok(row.height < 56, `width ${width} bar height ${row.height}`);
      assert.ok(row.moreWidth > 48, `width ${width} More width ${row.moreWidth}`);
      assert.ok(row.overflow < 1, `width ${width} overflow ${row.overflow}`);
    }

    await page.evaluate(() => {
      const bar = document.querySelector('.conv-tab-bar');
      const more = bar.querySelector('.sidebar-destinations');
      const coding = document.createElement('button');
      coding.className = 'conv-tab';
      coding.dataset.convTab = 'coding';
      coding.textContent = 'Coding';
      const active = document.createElement('button');
      active.className = 'conv-tab';
      active.dataset.convTab = 'inprogress';
      active.textContent = 'Active';
      bar.insertBefore(coding, more);
      bar.insertBefore(active, coding);
    });
    for (const width of [320, 420]) {
      await page.$eval('#side', (el, value) => { el.style.width = value + 'px'; }, width);
      const row = await page.evaluate(() => {
        const bar = document.querySelector('.conv-tab-bar');
        const tabs = [...bar.children];
        const tops = tabs.map((el) => el.getBoundingClientRect().top);
        const barBox = bar.getBoundingClientRect();
        return {
          count: tabs.length,
          tops,
          height: barBox.height,
          overflow: Math.max(...tabs.map((el) => el.getBoundingClientRect().right)) - barBox.right,
        };
      });
      assert.equal(row.count, 5);
      assert.ok(row.tops.every((top) => Math.abs(top - row.tops[0]) < 1), `extra tabs width ${width} tops ${row.tops}`);
      assert.ok(row.height < 56, `extra tabs width ${width} height ${row.height}`);
      assert.ok(row.overflow < 1, `extra tabs width ${width} overflow ${row.overflow}`);
    }

    await page.$eval('.sidebar-destinations', (el) => { el.open = true; });
    const menu = await page.$eval('.sidebar-destination-list', (el) => {
      const box = el.getBoundingClientRect();
      return { height: box.height, top: box.top, text: el.textContent };
    });
    const summaryBottom = await page.$eval('.sidebar-destinations > summary', (el) => el.getBoundingClientRect().bottom);
    assert.ok(menu.height > 40, `menu height ${menu.height}`);
    assert.ok(menu.top >= summaryBottom - 1, `menu top ${menu.top} summary ${summaryBottom}`);
    assert.match(menu.text, /Task queues/);
  } finally {
    await browser.close();
  }
});
