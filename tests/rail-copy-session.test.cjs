const assert = require('node:assert/strict');
const fs = require('node:fs');
const test = require('node:test');
const puppeteer = require('../require-puppeteer.js');
const { findChromePath } = require('../puppeteer-browser-config.js');
const respondConversationAsset = require('./conversation-assets.cjs');

test('Metadata leads with a keyboard-accessible copy action for the active session', async () => {
  const html = fs.readFileSync(require.resolve('../static/index.html'), 'utf8');
  const app = fs.readFileSync(require.resolve('../static/app.js'), 'utf8');
  const css = fs.readFileSync(require.resolve('../static/app.css'), 'utf8');
  const marker = '\n})();\n\n/* === Hero: Fleet Pulse === */';
  const exposed = app.replace(marker, '\nwindow.setTestSessionId = setCopyableSessionId;' + marker);
  const browser = await puppeteer.launch({ executablePath: findChromePath(), args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1280, height: 900 });
    await page.setRequestInterception(true);
    page.on('request', request => {
      if (request.isNavigationRequest()) return request.respond({ contentType: 'text/html', body: html });
      if (respondConversationAsset(request)) return;
      const asset = new URL(request.url()).pathname;
      if (asset === '/static/app.js') return request.respond({ contentType: 'application/javascript', body: exposed });
      if (asset === '/static/app.css') return request.respond({ contentType: 'text/css', body: css });
      return request.respond({ contentType: 'application/json', body: '[]' });
    });
    await page.goto('http://ccc-rail.test/', { waitUntil: 'load' });
    await page.waitForFunction(() => window.setTestSessionId && window._cccApplyToolbarRailLayout);
    const sid = '01234567-89ab-cdef-0123-456789abcdef';
    const transcript = '/example/session.jsonl';
    await page.evaluate(({ sid, transcript }) => {
      document.body.classList.add('status-pos-right');
      window._cccApplyToolbarRailLayout();
      const rail = document.getElementById('statusRail');
      document.body.append(rail);
      rail.style.cssText = 'position:fixed;inset:0 0 0 auto;width:294px;display:flex;flex-direction:column;overflow:hidden;z-index:9999';
      Object.defineProperty(navigator, 'clipboard', {
        value: { writeText: async value => { window.testClipboard = value; } },
      });
      window.setTestSessionId(document.getElementById('convSessionId'), sid, transcript);
    }, { sid, transcript });

    const action = await page.$eval('#convSessionId', button => ({
      tag: button.tagName,
      visible: button.checkVisibility(),
      label: button.querySelector('.sid-label').innerText,
      top: button.getBoundingClientRect().top,
      titleTop: document.getElementById('statusRailTitle').getBoundingClientRect().top,
      inMetadata: !!button.closest('#statusRailMetadataPane'),
      buttonRight: button.getBoundingClientRect().right,
      railRight: document.getElementById('statusRail').getBoundingClientRect().right,
    }));
    if (process.env.CCC_RAIL_SCREENSHOT) {
      await (await page.$('#statusRailMetadataPane')).screenshot({ path: process.env.CCC_RAIL_SCREENSHOT });
    }
    assert.equal(action.inMetadata, true);
    assert.ok(action.top < action.titleTop, 'copy should appear before the session title');
    assert.equal(action.tag, 'BUTTON');
    assert.equal(action.visible, true);
    assert.equal(action.label, 'Copy session ID');
    assert.ok(action.buttonRight <= action.railRight, JSON.stringify(action));
    await page.focus('#convSessionId');
    await page.keyboard.press('Enter');
    await page.waitForFunction(() => window.testClipboard);
    assert.equal(await page.evaluate(() => window.testClipboard), sid + ' (' + transcript + ')');

    await page.evaluate(() => {
      document.body.classList.remove('status-pos-right');
      window._cccApplyToolbarRailLayout();
    });
    assert.ok(await page.$('#convToolbar #convSessionId'), 'top layout gets the same button back');
    assert.equal(await page.$eval('#convSessionId', button => {
      window.setTestSessionId(button, '');
      return button.checkVisibility();
    }), false, 'no copy action is visible without a selected session');
  } finally {
    await browser.close();
  }
});
