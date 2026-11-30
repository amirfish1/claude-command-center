// CCC-753: the note / Original-ask reader trapped the owner in the iOS PWA.
// Its header (and x) sat under the status bar, and with no browser chrome
// there was no back button. These tests pin both halves of the fix: the
// history helper that lets the back gesture close modals, and the phone
// layout that keeps the header inside the safe area.
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const puppeteer = require('../require-puppeteer.js');
const { findChromePath } = require('../puppeteer-browser-config.js');

const detailsSrc = fs.readFileSync(path.join(__dirname, '../static/conversation-details.js'), 'utf8');
const css = fs.readFileSync(path.join(__dirname, '../static/app.css'), 'utf8');

function fakeWindow() {
  const entries = [{ state: null }];
  let index = 0;
  const listeners = [];
  const pending = [];
  const win = {
    addEventListener(type, fn, capture) { if (type === 'popstate') listeners.push({ fn, capture: !!capture }); },
    history: {
      get state() { return entries[index].state; },
      get length() { return entries.length; },
      pushState(state) { entries.splice(index + 1); entries.push({ state }); index += 1; },
      back() { if (index > 0) pending.push(() => { index -= 1; }); },
    },
  };
  // Deliver queued navigations like a browser: async, then popstate.
  win.flush = () => {
    while (pending.length) {
      pending.shift()();
      const ev = { state: entries[index].state, stopped: false, stopImmediatePropagation() { this.stopped = true; } };
      const ordered = listeners.filter(l => l.capture).concat(listeners.filter(l => !l.capture));
      for (const l of ordered) { l.fn(ev); if (ev.stopped) break; }
      win.lastEventReachedApp = !ev.stopped;
    }
  };
  win.userBack = () => { win.history.back(); win.flush(); };
  win.appPops = 0;
  win.addEventListener('popstate', () => { win.appPops += 1; });
  win.depth = () => index;
  return win;
}

function loadHelper() {
  const win = fakeWindow();
  vm.runInNewContext(detailsSrc, { window: win, globalThis: win, Object, Date });
  // The script's IIFE receives `window`; the app's own popstate listener was
  // registered first above, but the helper uses capture so it still runs first.
  assert.ok(win.cccModalHistory, 'conversation-details.js installs window.cccModalHistory');
  return win;
}

test('back gesture closes the top modal without reaching the app router', () => {
  const win = loadHelper();
  let closed = 0;
  win.cccModalHistory.open('note', () => { closed += 1; });
  assert.equal(win.depth(), 1);
  win.userBack();
  assert.equal(closed, 1, 'back closed the modal');
  assert.equal(win.appPops, 0, 'the app popstate router never saw the modal pop');
  assert.equal(win.depth(), 0);
});

test('closing by x/backdrop/Escape pops the entry it pushed, silently', () => {
  const win = loadHelper();
  let closed = 0;
  const handle = win.cccModalHistory.open('note', () => { closed += 1; });
  handle.release();
  win.flush();
  assert.equal(win.depth(), 0, 'history entry removed');
  assert.equal(closed, 0, 'release does not call onBack');
  assert.equal(win.appPops, 0, 'the swallowed popstate did not reach the app');
  handle.release();
  win.flush();
  assert.equal(win.depth(), 0, 'release is idempotent');
});

test('reopening the same modal reuses its entry; nested modals close one per back', () => {
  const win = loadHelper();
  const calls = [];
  win.cccModalHistory.open('ticket', () => calls.push('ticket'));
  win.cccModalHistory.open('note', () => calls.push('note-old'));
  win.cccModalHistory.open('note', () => calls.push('note'));
  assert.equal(win.depth(), 2, 'reopen did not stack a second note entry');
  win.userBack();
  assert.deepEqual(calls, ['note'], 'back closes only the top (latest) note');
  win.userBack();
  assert.deepEqual(calls, ['note', 'ticket']);
  assert.equal(win.appPops, 0);
});

test('phone layout keeps the reader header and a 44px x inside the safe area', async () => {
  const browser = await puppeteer.launch({ executablePath: findChromePath(), args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    const cdp = await page.createCDPSession();
    let safeAreaEmulated = true;
    await cdp.send('Emulation.setSafeAreaInsetsOverride', { insets: { top: 44, bottom: 34, left: 0, right: 0 } })
      .catch(() => { safeAreaEmulated = false; });
    await page.setViewport({ width: 375, height: 812, isMobile: true, hasTouch: true });
    const long = Array.from({ length: 30 }, () => '<p>Fetch the homepage and report any group-text signup.</p>').join('');
    await page.setContent(`<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
      <style>:root{--surface:#161b22;--surface-2:#21262d;--text:#e6edf3;--text-muted:#9da7b3;--bg:#0d1117;--border:#484f58;--accent:#80bfff}${css}</style>
      ${['uxq-note-overlay is-original-ask', 'activity-log-overlay'].map((cls, i) => `
      <div class="settings-modal-overlay ${cls} open" id="ov${i}" style="${i ? 'display:none' : ''}">
        <div class="settings-modal-backdrop"></div>
        ${i === 0
          ? `<div class="uxq-note-modal"><div class="uxq-note-modal-header"><div class="uxq-note-modal-title">Original ask</div><button class="uxq-note-modal-close">&times;</button></div><div class="uxq-note-modal-body">${long}</div></div>`
          : `<div class="activity-log-modal"><div class="activity-log-modal-header"><div class="activity-log-modal-title">Activity log</div><button class="activity-log-modal-close">&times;</button></div><div class="activity-log-modal-body">${long}</div></div>`}
      </div>`).join('')}`);
    const safeTop = safeAreaEmulated ? 44 : 0;
    for (const [id, close] of [['ov0', '.uxq-note-modal-close'], ['ov1', '.activity-log-modal-close']]) {
      const m = await page.evaluate((id, close) => {
        document.querySelectorAll('.settings-modal-overlay').forEach(o => { o.style.display = o.id === id ? '' : 'none'; });
        const ov = document.getElementById(id);
        const card = ov.querySelector('.settings-modal-backdrop').nextElementSibling.getBoundingClientRect();
        const x = ov.querySelector(close);
        const r = x.getBoundingClientRect();
        const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
        const above = document.elementFromPoint(187, Math.max(1, card.top - 4));
        return { cardTop: card.top, cardBottom: card.bottom, xTop: r.top, w: r.width, h: r.height,
          xHit: x.contains(hit), backdropAbove: !!(above && above.classList.contains('settings-modal-backdrop')) };
      }, id, close);
      assert.ok(m.cardTop >= safeTop, `${id}: card top ${m.cardTop} clears the ${safeTop}px status bar`);
      assert.ok(m.cardBottom <= 812 - (safeAreaEmulated ? 34 : 0), `${id}: card bottom ${m.cardBottom} stays above the home indicator`);
      assert.ok(m.xTop >= safeTop && m.xHit, `${id}: x is visible and hit-testable`);
      assert.ok(m.w >= 44 && m.h >= 44, `${id}: x is a 44px touch target`);
      assert.ok(m.backdropAbove, `${id}: a backdrop strip remains tappable above the card`);
    }
  } finally {
    await browser.close();
  }
});
