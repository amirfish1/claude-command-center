const respondConversationAsset = require('./conversation-assets.cjs');
const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const puppeteer = require('../require-puppeteer.js');
const { findChromePath } = require('../puppeteer-browser-config.js');
const app = fs.readFileSync(require.resolve('../static/app.js'), 'utf8');
const marker = '\n})();\n\n/* === Hero: Fleet Pulse === */';
assert.ok(app.includes(marker));
const exposed = app.replace(marker, `
 window.sendTest={seed(){
 window.CCCNavigation.setTab('sessions');
 currentConversation='send-test';
 currentSession={id:'send-test',source:'claude',cwd:'/workspace/example',cwdExists:true};
 conversationsData=[{id:'send-test',session_id:'send-test',source:'claude',is_live:true}];
 updateInputBar();
 }};
` + marker);

// After a reply is sent from a phone, the keyboard stays down so the
// conversation can be read; desktop keeps typing focus (CCC-948).
async function sendFrom(viewport) {
  const browser = await puppeteer.launch({ executablePath: findChromePath(), args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    await page.setViewport(viewport);
    await page.evaluateOnNewDocument(() => {
      localStorage.setItem('ccc-ui-mode', 'advanced');
      localStorage.setItem('ccc-tour-done', '1');
      localStorage.setItem('ccc-engines-first-run-done', '1');
    });
    const sent = [];
    await page.setRequestInterception(true);
    page.on('request', r => {
      const url = new URL(r.url());
      if (r.isNavigationRequest()) return r.respond({ status: 200, contentType: 'text/html', body: fs.readFileSync(require.resolve('../static/index.html'), 'utf8') });
      if (respondConversationAsset(r)) return;
      if (url.pathname === '/static/app.js') return r.respond({ status: 200, contentType: 'application/javascript', body: exposed });
      if (url.pathname.startsWith('/static/')) {
        const file = path.join(__dirname, '..', url.pathname);
        if (fs.existsSync(file)) return r.respond({ status: 200, contentType: url.pathname.endsWith('.css') ? 'text/css' : 'application/javascript', body: fs.readFileSync(file, 'utf8') });
      }
      if (r.method() === 'POST') {
        sent.push(url.pathname);
        return r.respond({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, delivered: true }) });
      }
      return r.respond({ status: 200, contentType: 'application/json', body: '[]' });
    });
    await page.goto('http://ccc-send.test/', { waitUntil: 'load' });
    await page.waitForFunction(() => !!window.sendTest);
    await page.waitForNetworkIdle({ idleTime: 200 });
    await page.evaluate(() => sendTest.seed());
    await page.evaluate(() => {
      const input = document.getElementById('convInput');
      input.focus();
      input.value = 'Looks good, go ahead';
      input.dispatchEvent(new Event('input', { bubbles: true }));
    });
    const before = sent.length;
    await page.evaluate(() => document.getElementById('convSendBtn').click());
    await page.waitForFunction(() => !document.getElementById('convInput').value);
    await page.waitForNetworkIdle({ idleTime: 300 });
    return {
      posted: sent.length > before,
      focused: await page.$eval('#convInput', el => document.activeElement === el),
    };
  } finally { await browser.close(); }
}

test('sending from a phone dismisses the keyboard; desktop keeps focus', async () => {
  assert.deepEqual(await sendFrom({ width: 390, height: 844, isMobile: true, hasTouch: true }),
    { posted: true, focused: false }, 'phone');
  assert.deepEqual(await sendFrom({ width: 1280, height: 850 }),
    { posted: true, focused: true }, 'desktop');
});
