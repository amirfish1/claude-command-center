// Purple wt chips that name one ticket open it in CCC's ticket view, without
// folding or unfolding the run they sit in. Chips without a ticket stay plain.
const respondConversationAsset = require('./conversation-assets.cjs');
const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const puppeteer = require('../require-puppeteer.js');
const { findChromePath } = require('../puppeteer-browser-config.js');
const app = fs.readFileSync(require.resolve('../static/app.js'), 'utf8');
const css = fs.readFileSync(require.resolve('../static/app.css'), 'utf8');
const marker = '\n})();\n\n/* === Hero: Fleet Pulse === */';
assert.ok(app.includes(marker));
const exposed = app.replace(marker, '\nwindow.chipTest={renderConversationEvents,activePaneId,getConvViewForPane};' + marker);

for (const mode of ['compact']) test('wt chips open their ticket and leave the run fold alone (' + mode + ')', async () => {
  const browser = await puppeteer.launch({ executablePath: findChromePath(), args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    await page.evaluateOnNewDocument(m => { try { localStorage.setItem('ccc-conv-view', m); } catch (_) {} }, mode);
    await page.setRequestInterception(true);
    page.on('request', request => {
      const url = new URL(request.url());
      if (request.isNavigationRequest()) return request.respond({ status: 200, contentType: 'text/html',
        body: fs.readFileSync(require.resolve('../static/index.html'), 'utf8') });
      if (respondConversationAsset(request)) return;
      if (url.pathname === '/static/app.js') return request.respond({ status: 200, contentType: 'application/javascript', body: exposed });
      if (url.pathname === '/static/app.css') return request.respond({ status: 200, contentType: 'text/css', body: css });
      const staticFile = /^\/static\/[\w.-]+\.js$/.test(url.pathname) && path.join(__dirname, '..', url.pathname);
      if (staticFile && fs.existsSync(staticFile)) return request.respond({ status: 200, contentType: 'application/javascript', body: fs.readFileSync(staticFile, 'utf8') });
      return request.respond({ status: 200, contentType: 'application/json', body: '[]' });
    });
    await page.goto('http://ccc-chip.test/', { waitUntil: 'load' });
    await page.waitForFunction(m => !!window.chipTest && document.body.classList.contains('conv-compact') === (m === 'compact'), {}, mode);
    await page.setViewport({ width: 1280, height: 850 });
    await page.evaluate(m => {
      window.__opened = [];
      window.cccOpenTicket = ref => { window.__opened.push(ref); return true; };
      const h = window.chipTest, paneId = h.activePaneId(), view = h.getConvViewForPane(paneId);
      view.replaceChildren();
      // Normal view shows the chips only in merged (Codex/Kimi) tool-group
      // headers, whose own click collapses the group.
      view.closest('.conv-pane').classList.toggle('is-webui-session', m !== 'compact');
      view.closest('.conv-pane').classList.toggle('is-codex-session', m !== 'compact');
      h.renderConversationEvents([
        { type: 'user_text', line: 1, text: 'File it.' },
        { type: 'assistant', line: 2, blocks: [{ kind: 'text', text: 'Filing the request now.' }] },
        { type: 'assistant', line: 3, blocks: [{ kind: 'tool_use', name: 'file_request', id: 'c1', detail: 'Set up the domains', cc_orch: ['wt add · SITE-T-2'] }] },
        { type: 'tool_result', line: 4, tool_use_id: 'c1', text: '{"filed": true}' },
        { type: 'assistant', line: 5, blocks: [{ kind: 'tool_use', name: 'list_my_requests', id: 'c2', detail: '', cc_orch: ['wt list'] }] },
        { type: 'tool_result', line: 6, tool_use_id: 'c2', text: '[]' },
        { type: 'assistant', line: 7, blocks: [{ kind: 'tool_use', name: 'Bash', id: 'c3', detail: 'Find the ticket', command: 'wt find APP-12' }] },
        { type: 'tool_result', line: 8, tool_use_id: 'c3', text: 'APP-12' },
        { type: 'assistant', line: 81, blocks: [{ kind: 'tool_use', name: 'Bash', id: 'c4', detail: 'Close the other', command: 'wt close APP-13 --no-code' }] },
        { type: 'tool_result', line: 82, tool_use_id: 'c4', text: 'CLOSED: APP-13' },
        { type: 'assistant', line: 9, blocks: [{ kind: 'text', text: 'Filed.' }] },
      ], paneId, { initialLoad: true });
    }, mode);
    await page.waitForFunction(() => Array.from(document.querySelectorAll('.cc-orch-chip, .kimi-tg-orch-chip')).filter(c => c.checkVisibility()).length >= 1, { timeout: 10000 });
    await new Promise(r => setTimeout(r, 500));
    const result = await page.evaluate(() => {
      const view = window.chipTest.getConvViewForPane(window.chipTest.activePaneId());
      const chips = Array.from(view.querySelectorAll('.cc-orch-chip, .kimi-tg-orch-chip')).filter(c => c.checkVisibility());
      const inGroupHeader = chips.filter(c => c.closest('.tool-call-group-header')).length;
      const byLabel = label => chips.find(c => c.dataset.ccOrch === label);
      const foldState = () => Array.from(view.querySelectorAll('.activity-run, .cc-run-open, .cc-run-chip, .tool-call-group'))
        .map(el => el.className).join('|');
      const linked = byLabel('wt add · SITE-T-2');
      const plain = byLabel('wt list');
      const claude = byLabel('wt find · APP-12');
      const before = foldState();
      chips.forEach(c => c.click());
      return {
        labels: chips.map(c => c.dataset.ccOrch),
        linkedRef: linked && linked.dataset.watchtowerTicket,
        plainLinked: !!(plain && plain.dataset.watchtowerTicket),
        opened: window.__opened,
        foldUnchanged: before === foldState(),
        cursor: linked && getComputedStyle(linked).cursor,
        inGroupHeader,
      };
    });
    assert.ok(result.opened.includes('APP-12') && result.opened.includes('APP-13'), 'Claude chips open their ticket');
    if (mode === 'compact') {
      assert.equal(result.linkedRef, 'SITE-T-2');
      assert.ok(result.opened.includes('SITE-T-2'), 'eve chips open their ticket');
      assert.equal(result.plainLinked, false, 'a chip without a ticket stays plain');
    } else {
      assert.ok(result.inGroupHeader > 0, 'normal view puts chips in the tool-group header');
    }
    assert.equal(result.foldUnchanged, true, 'opening a ticket does not fold or unfold the run');
    assert.equal(result.cursor, 'pointer');
  } finally { await browser.close(); }
});
