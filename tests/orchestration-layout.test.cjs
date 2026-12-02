const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const puppeteer = require('../require-puppeteer.js');
const { findChromePath } = require('../puppeteer-browser-config.js');
const app = fs.readFileSync(require.resolve('../static/conversation-chrome.js'), 'utf8');
const source = (name, file = app) => {
  const start = file.indexOf('  function ' + name + '(');
  assert.ok(start >= 0);
  return file.slice(start, file.indexOf('\n  }\n', start) + 4);
};

test('an empty orchestration map clears stale content without measuring layout', async () => {
  const browser = await puppeteer.launch({executablePath:findChromePath(),args:['--no-sandbox']});
  try {
    const page = await browser.newPage();
    await page.setContent(`<div id="statusRailMetadataPane">
      <details id="orchMapWrap" open>
      <div id="orchMap"><svg id="orchMapEdges"><path d="M0,0 L1,1"/></svg>
      <div id="orchMapRoot"><button class="orch-node-root">Old session</button></div>
      <div id="orchMapLanes"><button class="orch-node" data-lane-id="old">Old lane</button></div>
      <div id="orchMapDone"></div>
      <details id="orchMapOlder" hidden><summary>Older than 1 hour</summary><div id="orchMapOlderDone"></div></details>
      </div></details></div>`);
    await page.addScriptTag({content:`
      const sharedState = {_orchLastKeys:new Set(),_orchFamilyTreeSid:'',_orchSim:null};
      const orchContext = () => ({convId:'',sid:'',rootSid:''});
      const orchPaintFamilyRows = () => {}, orchRefreshRegistry = () => {};
      const orchReplayClock = () => null, orchCollectLanes = () => [];
      window.geometryReads = 0;
      for (const element of document.querySelectorAll('#orchMap, #orchMap *')) {
        element.getBoundingClientRect = () => { geometryReads++; throw new Error('empty map measured'); };
        for (const key of ['clientWidth','scrollHeight']) {
          Object.defineProperty(element,key,{get(){geometryReads++;throw new Error('empty map sized');}});
        }
      }
      ${source('orchDrawEdges')}
      ${source('updateOrchestrationPane')}
      updateOrchestrationPane();
    `});
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    assert.deepEqual(await page.evaluate(() => ({
      reads:geometryReads, hidden:document.getElementById('orchMapWrap').hidden, root:document.getElementById('orchMapRoot').textContent,
      lanes:document.getElementById('orchMapLanes').textContent,
      edges:document.getElementById('orchMapEdges').innerHTML,
    })), {reads:0,hidden:true,root:'',lanes:'',edges:''});
    await page.setContent(`<div id="orchMap"><svg id="orchMapEdges"></svg>
      <button class="orch-node-root"></button><div id="orchMapLanes"><button class="orch-node-lane is-working"></button></div></div>`);
    const paths = await page.evaluate(() => {
      const map = document.getElementById('orchMap');
      Object.defineProperty(map,'clientWidth',{get:()=>460});
      Object.defineProperty(map,'scrollHeight',{get:()=>200});
      map.getBoundingClientRect=()=>({left:0,top:0});
      map.querySelector('.orch-node-root').getBoundingClientRect=()=>({left:10,top:10,width:200,height:40,bottom:50});
      map.querySelector('.orch-node-lane').getBoundingClientRect=()=>({left:40,top:100,width:200,height:40});
      orchDrawEdges();
      return {paths:[...map.querySelectorAll('path')].map(p=>[p.getAttribute('class'),p.getAttribute('d')]),
        viewBox:document.getElementById('orchMapEdges').getAttribute('viewBox')};
    });
    assert.deepEqual(paths, {paths:[
      ['orch-edge orch-edge-working','M110.0,50.0 C110.0,75.0 140.0,75.0 140.0,100.0'],
      ['orch-edge orch-edge-flow','M110.0,50.0 C110.0,75.0 140.0,75.0 140.0,100.0'],
    ],viewBox:'0 0 460 200'});
  } finally {await browser.close();}
});

test('older landed lanes can be revealed without hiding recent lanes or their edges', async () => {
  const browser = await puppeteer.launch({executablePath: findChromePath(), args: ['--no-sandbox']});
  try {
    const page = await browser.newPage();
    const index = fs.readFileSync(require.resolve('../static/index.html'), 'utf8');
    await page.evaluate(html => {
      const doc = new DOMParser().parseFromString(html, 'text/html');
      const pane = document.createElement('div');
      pane.id = 'statusRailMetadataPane';
      pane.appendChild(doc.getElementById('orchMapWrap'));
      document.body.appendChild(pane);
    }, index);
    await page.addStyleTag({path: require.resolve('../static/app.css')});
    const views = fs.readFileSync(require.resolve('../static/conversation-views.js'), 'utf8');
    await page.addScriptTag({content: `
      const sharedState = {_orchLastKeys: new Set(), ORCH_ENGINE_GLYPH: {},
        escapeAttr: String, escapeHtml: String, orchDrawEdges, updateOrchestrationPane};
      let sid = 'root', clock = null, now = 10000000;
      Date.now = () => now;
      const orchContext = () => ({convId: sid, sid, rootSid: sid});
      const orchPaintFamilyRows = () => {}, orchRefreshRegistry = () => {};
      const orchReplayClock = () => clock, orchLanesAt = lanes => lanes;
      const orchWatchList = () => {}, orchStartPolling = () => {};
      const onDashboardDocumentReady = callback => callback();
      const orchCollectLanes = () => [
        {id: 'older', status: 'done', landedAt: 6399},
        {id: 'boundary', status: 'done', landedAt: 6400},
        {id: 'recent', status: 'done', landedAt: 9900},
        {id: 'unknown', status: 'done', landedAt: 0},
        {id: 'active', status: 'working', landedAt: 2000},
      ].map(lane => ({...lane, name: lane.id, convId: lane.id, engine: 'claude'}));
      ${source('orchDrawEdges')}
      ${source('orchNodeHtml')}
      ${source('orchContinuationHtml')}
      ${source('updateOrchestrationPane')}
      ${source('installConversationView17', views)}
      installConversationView17();
      updateOrchestrationPane();
    `});
    const state = () => page.evaluate(() => ({
      open: document.querySelector('#orchMapOlder').open,
      hidden: document.querySelector('#orchMapOlder').hidden,
      recent: Array.from(document.querySelector('#orchMapDone').children, lane => lane.dataset.laneId),
      older: Array.from(document.querySelector('#orchMapOlderDone').children, lane => lane.dataset.laneId),
      edges: document.querySelectorAll('.orch-edge-done').length,
    }));
    await page.waitForFunction(() => document.querySelectorAll('.orch-edge-done').length === 3);
    assert.deepEqual(await state(), {
      open: false, hidden: false, recent: ['boundary', 'recent', 'unknown'], older: ['older'], edges: 3,
    });
    await page.focus('#orchMapOlder summary');
    await page.keyboard.press('Enter');
    await page.waitForFunction(() => document.querySelectorAll('.orch-edge-done').length === 4);
    assert.equal((await state()).open, true);

    await page.evaluate(() => { now += 1000; updateOrchestrationPane(); });
    assert.equal((await state()).open, true);
    assert.deepEqual((await state()).older, ['older', 'boundary']);
    await page.evaluate(() => { sid = 'another-root'; updateOrchestrationPane(); });
    await page.waitForFunction(() => document.querySelectorAll('.orch-edge-done').length === 2);
    assert.equal((await state()).open, false);

    await page.evaluate(() => { clock = 10000; updateOrchestrationPane(); });
    await page.waitForFunction(() => document.querySelectorAll('.orch-edge-done').length === 4);
    assert.deepEqual(await state(), {
      open: false, hidden: true, recent: ['older', 'boundary', 'recent', 'unknown'], older: [], edges: 4,
    });
  } finally {
    await browser.close();
  }
});
