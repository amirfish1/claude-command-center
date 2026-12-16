const respondConversationAsset = require('./conversation-assets.cjs');
const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const puppeteer = require('../require-puppeteer.js');
const path = require('node:path');
const os = require('node:os');
const { findChromePath } = require('../puppeteer-browser-config.js');
const app = fs.readFileSync(require.resolve('../static/app.js'), 'utf8');
const marker = '\n})();\n\n/* === Hero: Fleet Pulse === */';
if (!app.includes(marker)) throw new Error('app.js exposure marker moved');
const exposed = app.replace(marker, '\nwindow.noticeFoldTest={renderConversationEvents,activePaneId,getConvViewForPane,paneByPaneId};' + marker);

function chromeExecutable() {
  const configured = findChromePath();
  if (configured) return configured;
  const root = path.join(os.homedir(), '.cache', 'puppeteer', 'chrome');
  const versions = fs.readdirSync(root).sort((a, b) => b.localeCompare(a, undefined, { numeric: true }));
  for (const version of versions) {
    const candidate = path.join(root, version, 'chrome-linux64', 'chrome');
    try { fs.accessSync(candidate, fs.constants.X_OK); return candidate; } catch (_) {}
  }
  return undefined;
}

const notice = [
  '[watchtower] OPS-1805:provide-isolated-production closed — QA North got the three production wording deliveries, and the studio is locked again.',
  '',
  '- Waitlist spot-open SMS delivered and YES booked the synthetic opening.',
  '- One birthday SMS delivered.',
  '- One after-class email arrived.',
  '- Lockdown is on, the allowlist is empty, and the synthetic rows are restored.',
].join('\n');
const shortNotice = '[watchtower] CCC-1:tiny closed — Done.';
const twoRows = '[watchtower] CCC-2 closed — First row.\n- Second row only.';
const longLine = '[watchtower] SPEISER-117 needs input — ' + 'Can you confirm the PayPal disposition from the studio records? '.repeat(8);
const ordinary = 'Please keep this whole note visible.\n' + 'Line of the request.\n'.repeat(6);
const otherPeer = 'Hello from another session.\n' + 'This should stay expanded.\n'.repeat(5);
const report = 'STATUS: shipped\n\nSUMMARY: The reader still shows the full report when opened.\n\nDETAILS: ' + 'Evidence stays inside the disclosure. '.repeat(12);

function peer(name, text, line) {
  return {
    type: 'user_text', line, text,
    peer: { name, from: '', from_mode: '', msg_id: '00000000-0000-4000-8000-' + String(line).padStart(12, '0') },
    attribution: {
      author: { kind: 'service', name_at_send: name, id: name, engine: name === 'wt:notify' ? 'runtime' : '' },
      basis: 'claimed', reply_to: null,
      relay: name === 'wt:notify' ? [{ via: 'wt-deliver' }, { via: 'wt-uds' }] : [],
    },
    attribution_local: true,
  };
}

test('WatchTower notices start at two rows and open from the plus', async () => {
  const browser = await puppeteer.launch({ executablePath: chromeExecutable(), args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1280, height: 850, hasTouch: true });
    await page.setRequestInterception(true);
    page.on('request', request => {
      const url = new URL(request.url());
      if (request.isNavigationRequest()) return request.respond({
        status: 200, contentType: 'text/html',
        body: fs.readFileSync(require.resolve('../static/index.html'), 'utf8'),
      });
      if (respondConversationAsset(request)) return;
      if (url.pathname === '/static/app.js') return request.respond({
        status: 200, contentType: 'application/javascript', body: exposed,
      });
      if (url.pathname === '/static/app.css') return request.respond({
        status: 200, contentType: 'text/css',
        body: fs.readFileSync(require.resolve('../static/app.css'), 'utf8'),
      });
      return request.respond({ status: 200, contentType: 'application/json', body: '[]' });
    });
    await page.goto('http://ccc-notice.test/', { waitUntil: 'load' });
    await page.waitForFunction(() => !!window.noticeFoldTest);
    for (const width of [1280, 390]) {
      await page.setViewport({ width, height: 850, hasTouch: true });
      await page.evaluate(() => window.cccMobileNav.show());
      await page.waitForFunction(() => !document.querySelector('.main').getAnimations().some(a => a.playState === 'running'));
      const folded = await page.evaluate((payload) => {
        const h = noticeFoldTest;
        const paneId = h.activePaneId();
        const view = h.getConvViewForPane(paneId);
        const pane = view.closest('.conv-pane');
        pane.classList.remove('is-webui-session', 'is-codex-session');
        h.paneByPaneId(paneId).firstUserMsgRendered = true;
        view.style.cssText = 'display:block;position:fixed;inset:60px 16px 100px;overflow:auto;z-index:9999;background:var(--bg)';
        view.replaceChildren();
        h.renderConversationEvents([
          payload.events[0],
          payload.events[1],
          payload.events[2],
          payload.events[3],
          { type: 'user_text', line: 5, text: payload.ordinary },
          payload.events[4],
          payload.events[5],
        ], paneId, { initialLoad: true });
        const card = view.querySelector('.wt-notice-event .wt-notice');
        const text = card.querySelector('.wt-notice-text');
        const btn = card.querySelector('.wt-notice-toggle');
        card.scrollIntoView({ block: 'center' });
        const line = parseFloat(getComputedStyle(text).lineHeight);
        const node = [...text.childNodes].find(item => item.nodeType === Node.TEXT_NODE && item.textContent.includes('Lockdown'));
        const idx = node.textContent.indexOf('Lockdown');
        const range = document.createRange();
        range.setStart(node, idx);
        range.setEnd(node, idx + 'Lockdown'.length);
        const clip = text.getBoundingClientRect();
        const hidden = range.getBoundingClientRect();
        const box = btn.getBoundingClientRect();
        const hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
        const msg = (lineNo) => view.querySelector('[data-jsonl-line="' + lineNo + '"] .user-msg');
        return {
          cards: view.querySelectorAll('.wt-notice').length,
          collapsed: card.getAttribute('data-collapsed'),
          lines: text.clientHeight / line,
          clipped: text.scrollHeight > text.clientHeight + 2,
          lockdownBelow: hidden.height === 0 || hidden.top >= clip.bottom - 1,
          rawKeepsTail: card.closest('.user-msg').dataset.rawText.includes('Lockdown is on'),
          button: btn.textContent,
          expanded: btn.getAttribute('aria-expanded'),
          visible: btn.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true }),
          hit: hit === btn,
          shortOpen: !msg(2).querySelector('.wt-notice') && msg(2).textContent.includes('Done.'),
          twoRowOpen: !msg(3).querySelector('.wt-notice') && msg(3).textContent.includes('Second row only.'),
          longLineFolded: !!msg(4).querySelector('.wt-notice[data-collapsed="1"]'),
          ordinaryOpen: !msg(5).querySelector('.wt-notice') && msg(5).textContent.includes('Line of the request.'),
          otherPeerOpen: !msg(6).querySelector('.wt-notice') && msg(6).textContent.includes('stay expanded'),
          reportClosed: !!msg(7).querySelector('details.peer-report:not([open])') && !msg(7).querySelector('.wt-notice'),
        };
      }, {
        ordinary,
        events: [
          peer('wt:notify', notice, 1),
          peer('wt:notify', shortNotice, 2),
          peer('wt:notify', twoRows, 3),
          peer('wt:notify', longLine, 4),
          peer('Reviewer', otherPeer, 6),
          peer('Reviewer', report, 7),
        ],
      });
      assert.equal(folded.cards, 2, JSON.stringify({ width, folded }));
      assert.equal(folded.collapsed, '1');
      assert.ok(folded.lines > 1.7 && folded.lines < 2.4, JSON.stringify({ width, folded }));
      assert.equal(folded.clipped, true);
      assert.equal(folded.lockdownBelow, true);
      assert.equal(folded.rawKeepsTail, true);
      assert.equal(folded.button, '+');
      assert.equal(folded.expanded, 'false');
      assert.equal(folded.visible, true);
      assert.equal(folded.hit, true);
      assert.equal(folded.shortOpen, true);
      assert.equal(folded.twoRowOpen, true);
      assert.equal(folded.longLineFolded, true);
      assert.equal(folded.ordinaryOpen, true);
      assert.equal(folded.otherPeerOpen, true);
      assert.equal(folded.reportClosed, true);

      await page.click('.wt-notice-event .wt-notice-toggle');
      const opened = await page.evaluate(() => {
        const card = document.querySelector('.wt-notice-event .wt-notice');
        const text = card.querySelector('.wt-notice-text');
        const node = [...text.childNodes].find(item => item.nodeType === Node.TEXT_NODE && item.textContent.includes('Lockdown'));
        const idx = node.textContent.indexOf('Lockdown');
        const range = document.createRange();
        range.setStart(node, idx);
        range.setEnd(node, idx + 'Lockdown'.length);
        const clip = text.getBoundingClientRect();
        const shown = range.getBoundingClientRect();
        return {
          collapsed: card.getAttribute('data-collapsed'),
          button: card.querySelector('.wt-notice-toggle').textContent,
          label: card.querySelector('.wt-notice-toggle').getAttribute('aria-label'),
          lockdownVisible: shown.top < clip.bottom - 1 && shown.bottom > clip.top + 1,
          fullHeight: text.clientHeight > text.scrollHeight - 4,
        };
      });
      assert.deepEqual(opened, {
        collapsed: '0', button: '−', label: 'Collapse this notice',
        lockdownVisible: true, fullHeight: true,
      });
      await page.keyboard.press('Enter');
      assert.equal(await page.$eval('.wt-notice-event .wt-notice', el => el.getAttribute('data-collapsed')), '1');
      await page.keyboard.press(' ');
      assert.equal(await page.$eval('.wt-notice-event .wt-notice', el => el.getAttribute('data-collapsed')), '0');
      await page.click('.wt-notice-event .wt-notice-toggle');
      assert.equal(await page.$eval('.wt-notice-event .wt-notice', el => el.getAttribute('data-collapsed')), '1');
    }
  } finally {
    await browser.close();
  }
});
