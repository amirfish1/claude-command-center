const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const puppeteer = require('../require-puppeteer.js');
const {findChromePath} = require('../puppeteer-browser-config.js');
const html = fs.readFileSync(require.resolve('../static/index.html'), 'utf8');
const source = html.match(/<script id="cccArchiveTitlePreview">([\s\S]*?)<\/script>/)[1];
const overlay = html.match(/<section id="cccRecentSessions"[\s\S]*?<\/section>/)[0];
const css = fs.readFileSync(require.resolve('../static/app.css'), 'utf8');
const bootstrap = fs.readFileSync(require.resolve('../static/archive-boot.js'), 'utf8');

test('recent title search works before the workspace and keeps the shared response usable', async () => {
  const browser = await puppeteer.launch({executablePath:findChromePath(), args:['--no-sandbox']});
  try {
    const page = await browser.newPage();
    await page.setRequestInterception(true);
    page.on('request', request => request.respond({status:200, contentType:'text/html',
      body:'<style>'+css+'</style><div id="cccLoadingOverlay" class="ccc-loading-overlay">'+overlay+'</div>'}));
    const start = async (options = {}) => {
      await page.goto('http://localhost/'+(options.search || ''));
      await page.evaluate(options => {
        localStorage.clear();
        const rows = Array.from({length:20}, (_, i) => ({id:'session-'+i, session_id:'session-'+i,
          source:'codex', session_cwd:'/example/project', display_name:'<img src=x onerror=alert(1)> Saved title '+i}));
        if (options.cache !== false) localStorage.setItem('ccc-sidebar-snapshot-v1:7d', JSON.stringify({
          version:1, window:options.window || '7d', savedAt:Date.now()-(options.age || 0), rows}));
        if (options.disabled) localStorage.setItem('ccc-conv-cache', '0');
        if (options.engine) localStorage.setItem('ccc-archive-engine-filter', options.engine);
        if (options.view) localStorage.setItem('ccc-session-view', options.view);
        document.documentElement.toggleAttribute('data-ccc-startup-titles', !!options.titles);
        Object.defineProperty(window, 'indexedDB', {value:null, configurable:true});
        window.fetch = url => new Promise(resolve => {
          if (url.includes('startup_titles=1')) window.resolveTitles = resolve;
          else window.resolveBoot = resolve;
        });
      }, options);
      await page.addScriptTag({content:bootstrap});
      await page.addScriptTag({content:source});
    };
    const links = '#cccRecentSessionResults a';
    const field = '#cccRecentSessionSearch';
    const stage = '#cccRecentSessions:not([hidden])';
    await start();
    assert.equal(await page.$$eval(links, nodes => nodes.length), 20);
    assert.equal(await page.$(stage+' img'), null, 'untrusted titles are text');
    const url = new URL(await page.$eval(links, node => node.href));
    assert.equal(url.origin, 'http://localhost');
    assert.equal(url.searchParams.get('conv'), 'session-0');
    assert.equal(url.searchParams.get('repo_path'), '/example/project');

    for (const width of [1440, 375]) {
      await page.setViewport({width, height:800});
      assert.equal(await page.$eval(links, link => link.checkVisibility() && link.getBoundingClientRect().height > 0), true);
    }
    await page.type(field, 'title 1 -19');
    const matches = await page.$$eval(links, nodes => nodes.map(node => node.dataset.id));
    assert.ok(matches.includes('session-10'));
    assert.ok(!matches.includes('session-19'));

    await page.evaluate(() => {
      window.response = new Response(JSON.stringify({conversations:[
        {id:'current', display_name:'Current title 10'},
        {id:'deleted', display_name:'Deleted title 10', trashed:true},
        {id:'archived', display_name:'Archived title 10', archived:true},
      ]}));
      resolveBoot(response);
    });
    await page.waitForSelector(links+'[data-id="current"]');
    assert.equal(await page.$$eval(links, nodes => nodes.length), 1);
    assert.equal(await page.$eval(field, node => document.activeElement === node && node.value === 'title 1 -19'), true);
    assert.equal(await page.evaluate(() => response.bodyUsed && !!response._cccArchiveParsedBody), true);
    assert.equal(await page.evaluate(() => window.__cccArchiveProgress), undefined);
    assert.match(await page.$eval('#cccRecentSessionStatus', node => node.textContent), /Loading full archive/);

    await start({cache:false});
    await page.evaluate(() => {
      document.getElementById('cccLoadingOverlay').classList.add('fade-out');
      const response = new Response(JSON.stringify({conversations:[{id:'late'}]}));
      window.bootParse = response.json();
      response._cccArchiveParsedBody = window.bootParse;
      resolveBoot(response);
    });
    await page.evaluate(() => window.bootParse);
    assert.equal(await page.$(stage), null, 'a late reply cannot reopen the stage');

    for (const options of [{age:86400001}, {window:'1d'}, {disabled:true}, {engine:'codex'},
      {view:'board'}, {view:'flow'}, {search:'?session=a'},
      {search:'?ccc_popout=conversation'}, {search:'?ccc_app=queues'}]) {
      await start(options);
      assert.equal(await page.$(stage), null, JSON.stringify(options));
    }
    await start({cache:false, search:'?ccc_app=sessions'});
    await page.evaluate(() => resolveBoot(new Response(JSON.stringify({conversations:[{id:'only'}]}))));
    await page.waitForSelector(links+'[data-id="only"]');

    await start({cache:false, titles:true, search:'?ccc_app=sessions'});
    assert.equal(await page.evaluate(() => typeof resolveBoot), 'undefined');
    await page.evaluate(() => resolveTitles(new Response(JSON.stringify({
      conversations:[{id:'title-first', display_name:'Title before workspace'}],
    }))));
    await page.waitForSelector(links+'[data-id="title-first"]');
    await page.evaluate(() => {
      window.__cccArchiveBootstrap.demandRecent();
      resolveBoot(new Response(JSON.stringify({conversations:[{id:'rich-row'}]})));
    });
    await page.waitForSelector(links+'[data-id="rich-row"]');
  } finally { await browser.close(); }
});
