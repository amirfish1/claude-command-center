'use strict';
// Investigate used to paint "Filed REF" on the live button, then the queue
// panel's next redraw replaced the strip and the label snapped back to
// Investigate. This drives the real strip functions through that redraw.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const net = require('node:net');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const puppeteer = require('../require-puppeteer.js');
const { findChromePath } = require('../puppeteer-browser-config.js');

const root = path.resolve(__dirname, '..');
const app = fs.readFileSync(path.join(root, 'static', 'app.js'), 'utf8');
const start = app.indexOf("  const _WT_ALERT_FILED_KEY = 'ccc-wt-alert-filed';");
const end = app.indexOf('  // Render the health strip at the top of the Queue tab.');
assert(start > 0 && end > start, 'alert strip functions moved');
const slice = app.slice(start, end);

function freePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const port = server.address().port;
      server.close(() => resolve(port));
    });
  });
}

const fixture = `<!doctype html><html><head><meta charset="utf-8">
<style>
  .fq-alert-investigate:disabled { opacity: 0.6; }
  .fq-alert-investigate.is-filed:disabled { opacity: 1; color: #3fb950; }
</style></head><body>
<div id="queueAlertStrip" hidden></div>
<script>
function escapeHtml(s){return String(s).replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));}
function escapeAttr(s){return escapeHtml(s).replace(/"/g, '&quot;');}
function _uxqFmtAge(){ return '1h'; }
const _wtAlertsLocalAcked = new Set();
let _wtAlertsCache = { ts: 0, alerts: [], total: 0 };
window.__toasts = [];
function showOpToast(msg){ window.__toasts.push(String(msg)); }
function _openWtLogPanel(){ window.__openedLog = true; }
window.fetch = (url, opts) => new Promise(resolve => {
  window.__posts.push({ url: String(url), body: opts && opts.body });
  window.__releaseFetch = () => resolve({ ok: true, json: async () => window.__fetchBody });
});
${slice}
window.__posts = [];
window.__fetchBody = { ok: true, ref: 'WATCHTOWER-9', queue: 'WATCHTOWER' };
function paint(extra) {
  const alert = {
    id: 'launch:OPS:grok', severity: 'error', queue: 'OPS',
    title: 'engine binary broken', detail: 'ops-a6235864 [grok:grok-4.7]',
    age_seconds: 3600, count: 1,
  };
  if (extra) Object.assign(alert, extra);
  _wtAlertsCache = { ts: Date.now(), alerts: [alert], total: 1 };
  _renderQueueAlertStrip(_wtAlertsCache);
}
window.__paint = paint;
const params = new URLSearchParams(location.search);
paint(params.get('seed') === 'server' ? { investigation_ref: 'WATCHTOWER-9', investigation_queue: 'WATCHTOWER' } : null);
</script></body></html>`;

let browser;
let base;
let server;

test.before(async () => {
  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'wt-alert-investigate-'));
  fs.writeFileSync(path.join(scratch, 'fixture.html'), fixture);
  const port = await freePort();
  server = spawn('python3', ['-m', 'http.server', String(port), '--bind', '127.0.0.1'], {
    cwd: scratch, stdio: 'ignore',
  });
  base = 'http://127.0.0.1:' + port + '/fixture.html';
  browser = await puppeteer.launch({
    executablePath: findChromePath(),
    args: ['--no-sandbox', '--disable-dev-shm-usage'],
  });
});

test.after(async () => {
  if (browser) await browser.close();
  if (server) {
    server.kill();
    await once(server, 'exit');
  }
});

async function open(search) {
  const ctx = await browser.createBrowserContext();
  const page = await ctx.newPage();
  page.setDefaultTimeout(8000);
  const errors = [];
  page.on('pageerror', err => errors.push(String(err)));
  await page.goto(base + (search || ''), { waitUntil: 'load' });
  await page.waitForSelector('.fq-alert-investigate');
  page._ctx = ctx;
  return { page, errors };
}

function label(page) {
  return page.$eval('.fq-alert-investigate', el => ({
    text: el.textContent,
    disabled: el.disabled,
    filed: el.classList.contains('is-filed'),
    opacity: getComputedStyle(el).opacity,
  }));
}

test('a redraw while Investigate is in flight does not restore the button', async () => {
  const { page, errors } = await open('');
  assert.equal((await label(page)).text, 'Investigate');
  await page.click('.fq-alert-investigate');
  await page.waitForFunction(() => document.querySelector('.fq-alert-investigate').textContent === 'Filing…');
  await page.evaluate(() => _renderQueueAlertStrip(_wtAlertsCache));
  assert.equal((await label(page)).text, 'Filing…');
  await page.evaluate(() => window.__releaseFetch());
  await page.waitForFunction(() => document.querySelector('.fq-alert-investigate').textContent === 'Filed WATCHTOWER-9');
  await page.evaluate(() => _renderQueueAlertStrip(_wtAlertsCache));
  const after = await label(page);
  assert.equal(after.text, 'Filed WATCHTOWER-9');
  assert.equal(after.disabled, true);
  assert.equal(after.filed, true);
  assert.equal(after.opacity, '1');
  assert.equal(await page.evaluate(() => window.__openedLog || false), false);
  assert.deepEqual(await page.evaluate(() => window.__posts.map(p => p.url)), ['/api/watchtower/alerts/investigate']);
  assert.deepEqual(errors, []);
  await page._ctx.close();
});

test('a reload keeps the filed ticket without another click', async () => {
  const { page, errors } = await open('');
  await page.click('.fq-alert-investigate');
  await page.evaluate(() => window.__releaseFetch());
  await page.waitForFunction(() => document.querySelector('.fq-alert-investigate').textContent === 'Filed WATCHTOWER-9');
  await page.reload({ waitUntil: 'load' });
  await page.waitForSelector('.fq-alert-investigate');
  const after = await label(page);
  assert.equal(after.text, 'Filed WATCHTOWER-9');
  assert.equal(after.filed, true);
  assert.deepEqual(errors, []);
  await page._ctx.close();
});

test('the server record paints Filed on a fresh page', async () => {
  const { page, errors } = await open('?seed=server');
  const after = await label(page);
  assert.equal(after.text, 'Filed WATCHTOWER-9');
  assert.equal(after.filed, true);
  await page.evaluate(() => _renderQueueAlertStrip(_wtAlertsCache));
  assert.equal((await label(page)).text, 'Filed WATCHTOWER-9');
  assert.deepEqual(errors, []);
  await page._ctx.close();
});

test('a failed Investigate returns the button and says why', async () => {
  const { page, errors } = await open('');
  await page.evaluate(() => { window.__fetchBody = { ok: false, error: 'wt add failed' }; });
  await page.click('.fq-alert-investigate');
  await page.evaluate(() => window.__releaseFetch());
  await page.waitForFunction(() => document.querySelector('.fq-alert-investigate').textContent === 'Investigate');
  assert.match(await page.evaluate(() => window.__toasts.join('\n')), /wt add failed/);
  assert.equal((await label(page)).filed, false);
  assert.deepEqual(errors, []);
  await page._ctx.close();
});
