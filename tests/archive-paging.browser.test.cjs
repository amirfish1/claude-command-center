const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {test} = require('node:test');
const puppeteer = require('../require-puppeteer');
const {findChromePath} = require('../puppeteer-browser-config');
const respondConversationAsset = require('./conversation-assets.cjs');

test('All paints its preview and searches past the loaded pages', async () => {
  const browser = await puppeteer.launch({executablePath: findChromePath(), args: ['--no-sandbox']});
  try {
    const page = await browser.newPage();
    const now = Math.floor(Date.now() / 1000);
    const rows = Array.from({length: 803}, (_, i) => ({
      id: 'session-' + i,
      session_id: 'session-' + i,
      display_name: i === 802 ? 'Distant unique title' : 'Archive topic ' + i,
      first_message: 'Example transcript',
      engine: 'claude',
      source: 'interactive',
      session_cwd: '/example',
      modified: now - i * 3600,
      pinned: i === 801,
      archived: true,
      all_lane_override: 'other',
    }));
    const previews = rows.slice(0, 500).concat(rows[801]);
    const listReads = [], pageReads = [], errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.setViewport({width: 1440, height: 800});
    await page.evaluateOnNewDocument(() => {
      localStorage.setItem('ccc-tour-done', '1');
      localStorage.setItem('ccc-conv-list-collapsed', '0');
      localStorage.setItem('ccc-archive-window', 'all');
    });
    await page.setRequestInterception(true);
    page.on('request', request => {
      const url = new URL(request.url());
      if (!/^https?:$/.test(url.protocol)) return request.continue();
      const reply = (contentType, body) => request.respond({status: 200, contentType, body}).catch(() => {});
      const json = body => reply('application/json', JSON.stringify(body));
      if (request.isNavigationRequest()) {
        return reply('text/html', fs.readFileSync(require.resolve('../static/index.html')));
      }
      if (respondConversationAsset(request)) return;
      if (url.pathname.startsWith('/static/') && /\.(css|js)$/.test(url.pathname)) {
        const file = path.join(__dirname, '..', url.pathname);
        if (fs.existsSync(file)) return reply(file.endsWith('.css') ? 'text/css' : 'application/javascript', fs.readFileSync(file));
      }
      if (url.pathname === '/api/conversations/list' && !url.searchParams.has('archive_page')) {
        const initial = url.searchParams.has('initial');
        const titles = url.searchParams.has('startup_titles');
        listReads.push({initial, titles});
        return json({conversations: initial || titles ? previews : rows, selected_count: rows.length,
          total_count: rows.length, window: 'all', complete: !initial, initial});
      }
      if (url.pathname === '/api/conversations/list' && url.searchParams.has('archive_page')) {
        const query = url.searchParams.get('q') || '';
        const offset = Number(url.searchParams.get('cursor') || 0);
        pageReads.push({query, offset});
        const matches = rows.filter(row => row.display_name.toLowerCase().includes(query));
        const end = offset + 250;
        return json({conversations: matches.slice(offset, end), total_count: rows.length,
          match_count: matches.length, cursor: end < matches.length ? String(end) : null});
      }
      return json([]);
    });
    await page.goto('http://ccc-paging.test/', {waitUntil: 'domcontentloaded'});
    await page.waitForFunction(() => window.__cccArchiveProgress?.paged && window.__cccArchiveSettled, {timeout: 20000});
    const snapshot = await page.evaluate(() => ({
      total: window.__cccArchiveProgress.total,
      loaded: window.__cccArchiveProgress.count,
      pinned: window.CCCPagedArchive.pageState('').preview.some(row => row.pinned),
    }));
    assert.deepEqual(snapshot, {total: 803, loaded: 501, pinned: true});
    assert.equal(listReads.some(read => !read.initial && !read.titles), false);
    assert.equal(pageReads.length, 0);

    await page.evaluate(() => {
      window.CCCNavigation.setTab('archived');
      document.getElementById('convSearch').value = 'distant unique title';
      document.getElementById('convSearch').dispatchEvent(new Event('input', {bubbles: true}));
    });
    try {
      await page.waitForSelector('#convList [data-id="session-802"]', {timeout: 5000});
    } catch (error) {
      const state = await page.evaluate(() => ({
        tab: window.CCCNavigation.getTab(), active: window.CCCPagedArchive.active,
        list: document.getElementById('convList').innerText.slice(0, 600),
        queried: !!window.CCCPagedArchive.pageState('distant unique title')?.rows.size,
      }));
      throw new Error(JSON.stringify({state, pageReads, errors}), {cause: error});
    }
    assert.equal(await page.evaluate(() => window.CCCPagedArchive.pageState('distant unique title').total), 1);
    assert.equal(pageReads.filter(read => read.query === 'distant unique title').length, 1);
    await page.evaluate(() => {
      const input = document.getElementById('convSearch');
      input.value = '';
      input.dispatchEvent(new Event('input', {bubbles: true}));
    });
    await page.waitForFunction(() => !document.querySelector('#convList [data-id="session-802"]'));
    for (let step = 0; step < 10 && !pageReads.some(read => !read.query); step++) {
      await page.evaluate(async () => {
        const list = document.getElementById('convList');
        list.scrollTop = 0;
        await new Promise(requestAnimationFrame);
        list.scrollTop = list.scrollHeight;
        await new Promise(requestAnimationFrame);
      });
    }
    const scrollState = await page.$eval('#convList', list => ({
      top: list.scrollTop, height: list.clientHeight, content: list.scrollHeight,
      footer: list.querySelector('.sidebar-pagination')?.innerText,
    }));
    assert.ok(pageReads.some(read => !read.query), JSON.stringify({scrollState, pageReads, errors}));
    await page.waitForFunction(() => window.__cccArchiveProgress?.count > 501, {timeout: 5000});
    assert.deepEqual(pageReads.filter(read => !read.query).map(read => read.offset), [0, 250, 500]);
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
});
