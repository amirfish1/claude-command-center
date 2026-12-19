// A scrolled phone list must not jump to the top while it is rebuilt
// (CCC-949). Some lanes, such as the Workers rows, are emitted empty and
// filled after the innerHTML swap. A layout read in that gap saw a short
// list and clamped scrollTop to 0; the scroll restore brought it back a
// microtask later, but iOS painted the jump. This test reproduces the gap
// with a hook that hides the rows and reads layout right after the swap.
const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const puppeteer = require('../require-puppeteer.js');
const { findChromePath } = require('../puppeteer-browser-config.js');
const respondConversationAsset = require('./conversation-assets.cjs');

const app = fs.readFileSync(process.env.CCC_HOLD_APP || require.resolve('../static/app.js'), 'utf8');
const marker = '\n})();\n\n/* === Hero: Fleet Pulse === */';
const swap = '    if (clientDestination && _clientRow) {';
assert.ok(app.includes(marker) && app.includes(swap));
const exposed = app
  .replace(swap, '    window.holdTestAfterSwap?.($convList);\n' + swap)
  .replace(marker, `
  const holdTestRender = renderArchiveList;
  window.holdTest = {
    seed() {
      renderArchiveList = () => {};
      window.CCCNavigation.setTab('all');
      mobileShowMain(false);
      mobileShowConv(false);
      localStorage.setItem('ccc-archive-window', 'all');
      localStorage.setItem('ccc-archived-grouping', 'time');
      const now = Date.now() / 1000;
      archiveData = Array.from({length:80}, (_,i) => ({id:'row-'+i, session_id:'row-'+i,
        source:'interactive', engine:'claude', display_name:'Topic '+i,
        modified:now-i*60, folder_path:'/workspace/example', folder_label:'Example',
        first_message:'A longer summary '.repeat(i % 8 + 2), is_live:true, state:'working'}));
      archiveLoaded = true; archiveDataWindow = 'all';
      _convListRenderSig = null;
      holdTestRender('', {force:true, skipRestore:true});
    },
    rebuild() {
      archiveData = archiveData.map((r,i) => i===0 ? {...r, display_name:r.display_name+' changed'} : r);
      holdTestRender('', {force:true, skipRestore:true});
    },
  };
` + marker);

test('a scrolled phone list keeps its position while lanes fill after the rebuild', async () => {
  const browser = await puppeteer.launch({executablePath:findChromePath(), args:['--no-sandbox']});
  try {
    const page = await browser.newPage();
    await page.setViewport({width:390, height:844, isMobile:true, hasTouch:true});
    await page.evaluateOnNewDocument(() => {
      localStorage.setItem('ccc-conv-list-collapsed', '0');
      localStorage.setItem('ccc-tour-done', '1');
    });
    await page.setRequestInterception(true);
    page.on('request', r => {
      const url = new URL(r.url());
      if (!/^https?:$/.test(url.protocol)) return r.continue();
      if (r.isNavigationRequest()) return r.respond({status:200, contentType:'text/html', body:fs.readFileSync(require.resolve('../static/index.html'),'utf8')});
      if (respondConversationAsset(r)) return;
      if (url.pathname === '/static/app.js') return r.respond({status:200, contentType:'application/javascript', body:exposed});
      if (url.pathname.startsWith('/static/') && /\.(css|js)$/.test(url.pathname)) {
        const file = path.join(__dirname, '..', url.pathname);
        if (fs.existsSync(file)) return r.respond({status:200, contentType:url.pathname.endsWith('.css')?'text/css':'application/javascript', body:fs.readFileSync(file,'utf8')});
      }
      return r.respond({status:200, contentType:'application/json', body:'[]'});
    });
    await page.goto('http://ccc-hold.test/', {waitUntil:'load'});
    await page.waitForFunction(() => !!window.holdTest);
    await page.waitForNetworkIdle({idleTime:200});
    await page.evaluate(() => holdTest.seed());
    await page.waitForFunction(() => document.body.classList.contains('mobile-home-scrollaway'));
    const result = await page.evaluate(async () => {
      const list = document.getElementById('convList');
      const frame = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
      list.scrollTop = 600;
      await frame();
      const before = list.scrollTop;
      const childrenBefore = list.childElementCount;
      const seen = [];
      // Like a lane renderer: rows are missing at first, layout is read,
      // then the rows arrive.
      window.holdTestAfterSwap = $list => {
        const lane = $list.querySelector('.conv-archived-section');
        lane.style.display = 'none';
        seen.push($list.scrollTop);
        lane.style.display = '';
      };
      const mo = new MutationObserver(() => seen.push(list.scrollTop));
      mo.observe(list, {childList:true});
      for (let i = 0; i < 3; i++) { holdTest.rebuild(); await frame(); }
      mo.disconnect();
      window.holdTestAfterSwap = null;
      return {before, seen, after:list.scrollTop, childrenBefore, childrenAfter:list.childElementCount,
        rows:list.querySelectorAll('.conv-item').length, spacer:!!list.querySelector(':scope > div[aria-hidden="true"][style*="pointer-events"]')};
    });
    assert.ok(result.before >= 590, 'fixture must scroll the phone list: ' + JSON.stringify(result));
    assert.ok(result.rows > 20, 'fixture rendered rows');
    assert.ok(result.seen.length >= 6, 'the hook and the observer both ran');
    for (const top of result.seen) {
      assert.ok(Math.abs(top - result.before) < 2, 'scroll never drops during a rebuild: ' + JSON.stringify(result.seen));
    }
    assert.ok(Math.abs(result.after - result.before) < 2, 'scroll ends where it started');
    assert.equal(result.spacer, false, 'the scroll hold is released after the rebuild');
    assert.equal(result.childrenAfter, result.childrenBefore, 'no leftover nodes');
  } finally { await browser.close(); }
});
