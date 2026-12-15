// CCC-894: "open in CCC" must show the session, not leave it under an open app.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const puppeteer = require('../require-puppeteer');
const {findChromePath} = require('../puppeteer-browser-config');

const root = path.resolve(__dirname, '..');

function slice(file, startNeedle, endNeedle) {
  const text = fs.readFileSync(path.join(root, file), 'utf8');
  const start = text.indexOf(startNeedle);
  const end = text.indexOf(endNeedle, start + startNeedle.length);
  assert.ok(start >= 0 && end > start, 'slice ' + startNeedle);
  return text.slice(start, end);
}

const openSessionSource = slice(
  'static/app.js',
  'window.cccOpenSession = function (sid) {',
  'window.cccFleetSessionInfo',
);
const ticketClickSource = slice(
  'static/conversation-details.js',
  "modal.querySelectorAll('[data-sid]')",
  '// Learning file link',
);

test('open in CCC leaves a covering app and shows the session', async () => {
  const server = http.createServer((request, response) => {
    const url = new URL(request.url, 'http://127.0.0.1');
    if (url.pathname === '/') {
      response.setHeader('Content-Type', 'text/html');
      response.end(`<!doctype html><body class="ccc-mobile-app-open">
        <iframe id="queues" src="/queues.html"></iframe>
        <script>
          window.__opened = [];
          window.__selected = [];
          window.cccOpenApp = function (id) {
            window.__opened.push(id);
            document.body.classList.remove('ccc-mobile-app-open', 'ccc-core-app-open');
          };
        </script></body>`);
      return;
    }
    if (url.pathname === '/queues.html') {
      response.setHeader('Content-Type', 'text/html');
      response.end(`<!doctype html><body>
        <a class="q2-linkbtn" data-q2-open-parent="from-queues" target="_blank"
           href="/?ccc_popout=conversation&conv=from-queues">open in CCC</a>
        <a class="q2-linkbtn" id="popout" target="_blank"
           href="/?ccc_popout=conversation&conv=from-queues">pop out</a>
        <script src="/static/q2.js"></script></body>`);
      return;
    }
    if (url.pathname === '/static/q2.js') {
      response.setHeader('Content-Type', 'application/javascript');
      response.end(fs.readFileSync(path.join(root, 'static/q2.js')));
      return;
    }
    response.setHeader('Content-Type', 'application/json');
    response.end('{}');
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const browser = await puppeteer.launch({executablePath: findChromePath(), args: ['--no-sandbox']});
  try {
    const page = await browser.newPage();
    const base = 'http://127.0.0.1:' + server.address().port;
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(base + '/', {waitUntil: 'domcontentloaded'});
    await page.evaluate(source => {
      function selectConversation(id) { window.__selected.push(id); }
      eval(source);
    }, openSessionSource);

    await page.evaluate(() => window.cccOpenSession('under-app'));
    assert.deepEqual(await page.evaluate(() => window.__opened), ['sessions']);
    assert.deepEqual(await page.evaluate(() => window.__selected), ['under-app']);
    assert.equal(await page.evaluate(() => document.body.classList.contains('ccc-mobile-app-open')), false);

    await page.evaluate(() => {
      document.body.classList.add('ccc-core-app-open');
      window.__opened = [];
      window.__selected = [];
      window.cccOpenSession('under-queues');
    });
    assert.deepEqual(await page.evaluate(() => window.__opened), ['sessions']);
    assert.deepEqual(await page.evaluate(() => window.__selected), ['under-queues']);
    assert.equal(await page.evaluate(() => document.body.classList.contains('ccc-core-app-open')), false);

    await page.evaluate(() => {
      window.__opened = [];
      window.__selected = [];
      window.cccOpenSession('already-visible');
    });
    assert.deepEqual(await page.evaluate(() => window.__opened), []);
    assert.deepEqual(await page.evaluate(() => window.__selected), ['already-visible']);

    await page.evaluate(source => {
      document.body.classList.add('ccc-mobile-app-open');
      window.__opened = [];
      window.__selected = [];
      const modal = document.createElement('div');
      modal.innerHTML = '<button type="button" data-sid="from-ticket">open in CCC</button>';
      document.body.append(modal);
      const close = () => modal.remove();
      const sharedState = {selectConversation(id) { window.__selected.push('direct:' + id); }};
      eval(source);
      modal.querySelector('button').click();
    }, ticketClickSource);
    assert.equal(await page.evaluate(() => document.body.classList.contains('ccc-mobile-app-open')), false);
    assert.deepEqual(await page.evaluate(() => window.__opened), ['sessions']);
    assert.deepEqual(await page.evaluate(() => window.__selected), ['from-ticket']);
    assert.equal(await page.$('button[data-sid="from-ticket"]'), null, 'ticket dialog closes');

    const queues = page.frames().find(frame => frame.url().endsWith('/queues.html'));
    assert.ok(queues, 'queues frame loaded');
    await page.evaluate(() => document.body.classList.add('ccc-mobile-app-open'));
    await queues.waitForSelector('[data-q2-open-parent]');
    const plain = await queues.evaluate(() => {
      const link = document.querySelector('[data-q2-open-parent]');
      const event = new MouseEvent('click', {bubbles: true, cancelable: true});
      link.dispatchEvent(event);
      return event.defaultPrevented;
    });
    assert.equal(plain, true, 'framed open-in-CCC does not navigate away');
    assert.deepEqual(await page.evaluate(() => window.__selected.slice(-1)), ['from-queues']);
    assert.equal(await page.evaluate(() => document.body.classList.contains('ccc-mobile-app-open')), false);

    await page.evaluate(() => document.body.classList.add('ccc-mobile-app-open'));
    const modified = await queues.evaluate(() => {
      const link = document.querySelector('[data-q2-open-parent]');
      const event = new MouseEvent('click', {bubbles: true, cancelable: true, metaKey: true});
      link.dispatchEvent(event);
      return event.defaultPrevented;
    });
    assert.equal(modified, false, 'modifier-click still opens the popout tab');
    const popout = await queues.evaluate(() => {
      const link = document.getElementById('popout');
      const event = new MouseEvent('click', {bubbles: true, cancelable: true});
      link.dispatchEvent(event);
      return event.defaultPrevented;
    });
    assert.equal(popout, false, 'pop out stays a new tab');
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
    await new Promise(resolve => server.close(resolve));
  }
});
