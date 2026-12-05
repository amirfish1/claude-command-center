const {test} = require('node:test');
const assert = require('node:assert/strict');
const puppeteer = require('../require-puppeteer.js');
const {findChromePath} = require('../puppeteer-browser-config.js');
const source = require('./legacy-dashboard-source.cjs');
const extract = (start, end) => source.slice(source.indexOf(start), source.indexOf(end, source.indexOf(start)));
const code = extract('  function trackSpawnView(', '  function spawnStatsEnabled(')
  + extract('  function spawnStatsMark(', '  // Ordered for reading');

test('startup marks require visible assistant text in the selected connected pane', async () => {
  const browser = await puppeteer.launch({executablePath:findChromePath(), args:['--no-sandbox']});
  try {
    const page = await browser.newPage();
    await page.setContent('<div id="view" style="height:300px;overflow:auto"></div>');
    await page.addScriptTag({path: require.resolve('../static/conversation-chrome.js')});
    await page.evaluate(code => {
      const view = document.getElementById('view');
      const spawnStatsT0 = new Map([['task', Date.now() - 1000]]);
      const spawnStatsSent = new Map(), spawnStatsLocalMarks = new Map();
      const codexSpawnPreviews = new Map(), pendingSpawns = new Map();
      const pane = {conversationId:'task'};
      let active = 'p1';
      const paneByPaneId = () => pane, activePaneId = () => active;
      const getConvViewForPane = () => view;
      const spawnStatsEnabled = () => true, fmtStatMs = ms => ms + 'ms';
      const {renderSpawnStatsPanel} = CCCConversationChrome.createController({state: {
        spawnStatsEnabled, spawnStatsT0, spawnStatsLocalMarks, fmtStatMs,
        convScopeSignal: () => undefined,
        SPAWN_STAT_ROWS: [['client_first_visible_output', 'First assistant text painted']],
        escapeHtml: text => text,
      }, helpers: {}});
      const pendingSpawnIsSelected = () => pane.conversationId === 'task';
      window.__posted = [];
      window.fetch = async (_, init) => { __posted.push(JSON.parse(init.body)); return {}; };
      eval(code + '\nwindow.__mark = markSpawnAssistantPaint; window.__track = trackSpawnView; window.__stats = spawnStatsMark;');
      window.__select = id => { pane.conversationId = id; };
      window.__setSource = source => { pane.currentSession = {source}; };
      window.__activate = id => { active = id; };
      window.__card = {id:'task', expected_session_id:'task', source: 'codex',
        spawn_requested_at: spawnStatsT0.get('task')};
      window.__pendingStats = () => renderSpawnStatsPanel(null, view, {pending: __card});
      codexSpawnPreviews.set('task', __card);
    }, code);
    const paint = async () => page.evaluate(() => new Promise(resolve => {
      __mark('task', document.getElementById('view'), 'p1');
      requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    }));
    await page.evaluate(async () => {
      view.innerHTML = '<div class="user-msg">Prompt only</div><div class="assistant-text"></div>';
      await window.__pendingStats();
    });
    await paint();
    await page.evaluate(() => { view.querySelector('.assistant-text').textContent = 'Answer'; __select('other-session'); });
    await paint();
    await page.evaluate(() => { __select('task'); __activate('p2'); });
    await paint();
    await page.evaluate(() => { __activate('p1'); view.style.display = 'none'; });
    await paint();
    await page.evaluate(() => { view.style.display = ''; Object.defineProperty(document, 'hidden', {configurable:true,get:()=>true}); });
    await paint();
    assert.deepEqual(await page.evaluate(() => __posted), [], 'no false first-output mark');
    await page.evaluate(() => { Object.defineProperty(document, 'hidden', {configurable:true,get:()=>false}); });
    await paint();
    const marks = await page.evaluate(() => __posted);
    assert.equal(marks.length, 1);
    assert.equal(await page.$eval('.spawn-stats', el => el.dataset.phase), 'ready');
    assert.match(await page.$eval('.spawn-stats-summary', el => el.textContent), /First visible output/);
    assert.ok(marks[0].marks.first_visible_output >= 1000);
    await paint();
    assert.equal(await page.evaluate(() => __posted.length), 1, 'first paint is recorded once');
    await page.evaluate(() => {
      __track(__card);
      clearTimeout(__card._spawnViewTiming.timer);
      const timing = __card._spawnViewTiming;
      timing.hidden = true; timing.at = Date.now() - 300;
      timing.sample(); clearTimeout(timing.timer);
      timing.hidden = false; timing.selected = false; timing.at = Date.now() - 400;
      timing.sample(); clearTimeout(timing.timer);
      __stats('task', 'first_paint');
      clearTimeout(timing.timer);
    });
    const timing = await page.evaluate(() => __posted.at(-1).marks);
    assert.ok(timing.first_paint_hidden_ms >= 300);
    assert.ok(timing.first_paint_unselected_ms >= 400);
    await page.evaluate(() => {
      __setSource('antigravity');
      view.innerHTML = '<div class="activity-run"><button class="activity-run-toggle">Working</button></div>';
    });
    await paint();
    const activity = await page.evaluate(() => __posted.at(-1).marks);
    assert.ok(activity.first_visible_activity >= 1000);
    assert.equal(activity.first_visible_output, undefined);
  } finally { await browser.close(); }
});

test('session start shows measured progress and keeps the timeline on demand', async () => {
  const browser = await puppeteer.launch({executablePath:findChromePath(), args:['--no-sandbox']});
  try {
    const page = await browser.newPage();
    await page.setViewport({width: 340, height: 600});
    await page.setContent('<main></main>');
    await page.addScriptTag({path: require.resolve('../static/conversation-chrome.js')});
    await page.addStyleTag({path: require.resolve('../static/app.css')});
    await page.evaluate(() => {
      const view = document.querySelector('main');
      const startedAt = Date.now() - 1000;
      const spawnStatsT0 = new Map([['task', startedAt]]);
      const local = new Map();
      const fmtStatMs = ms => ms == null ? 'N/A' : ms >= 1000 ? (ms / 1000).toFixed(1) + 's' : `${ms}ms`;
      const scope = new AbortController();
      const {renderSpawnStatsPanel} = CCCConversationChrome.createController({state: {
        spawnStatsEnabled: () => true, spawnStatsT0, spawnStatsLocalMarks: local,
        convScopeSignal: () => scope.signal, fmtStatMs, escapeHtml: text => text,
        CLAUDE_SPAWN_STAT_ROWS: [['process_started', 'Claude process started'],
          ['client_first_visible_output', 'First assistant text painted']],
        showOpToast() {},
      }, helpers: {}});
      window.timeline = {engine: 'claude', marks: {process_started: 0, spawn_response_sent: 240}};
      window.render = options => renderSpawnStatsPanel('task', view, options);
      window.start = () => renderSpawnStatsPanel(null, view, {pending: {spawn_requested_at: startedAt, source: 'claude'}});
      window.markOutput = () => local.set('task', {client_first_visible_output: 1430});
      window.fetch = async () => ({json: async () => ({ok: true, timeline: window.timeline})});
      window.finishAbortedTimeline = async () => {
        let requestSignal, finishReading;
        window.fetch = (_, {signal}) => {
          requestSignal = signal;
          return {json: () => new Promise(resolve => { finishReading = resolve; })};
        };
        const render = window.render();
        await Promise.resolve();
        scope.abort();
        finishReading({ok: true, timeline: {
          engine: 'antigravity', marks: {client_first_visible_activity: 500},
        }});
        await render;
        return requestSignal === scope.signal && requestSignal.aborted;
      };
      Object.defineProperty(navigator, 'clipboard', {value: {writeText: async text => { window.copiedTimeline = text; }}});
    });
    await page.evaluate(() => window.start());
    const panel = '.spawn-stats';
    const time = '.spawn-stats-time strong';
    assert.equal(await page.$eval(panel, el => el.dataset.phase), 'starting');
    assert.equal(await page.$eval(panel, el => el.open), false);
    const initial = await page.$eval(time, el => el.textContent);
    await page.waitForFunction((selector, before) => document.querySelector(selector).textContent !== before, {}, time, initial);
    await page.evaluate(() => window.render({live: true}));
    assert.equal(await page.$eval(panel, el => el.dataset.phase), 'accepted');
    assert.match(await page.$eval('.spawn-stats-summary', el => el.textContent), /240ms/);
    await page.click('.spawn-stats-summary');
    assert.equal(await page.$eval(panel, el => el.open), true);
    await page.evaluate(async () => { window.markOutput(); await window.render({localPaint: true}); });
    assert.equal(await page.$eval(panel, el => el.dataset.phase), 'ready');
    assert.equal(await page.$eval(panel, el => el.open), true);
    assert.equal(await page.$eval(time, el => el.textContent), '1.4s');
    assert.match(await page.$eval('.spawn-stats-summary', el => el.textContent), /First visible output/i);
    assert.equal(await page.$eval(panel, el => el.scrollWidth <= el.clientWidth), true);
    await page.click('.spawn-stats-copy');
    await page.waitForFunction(() => !!window.copiedTimeline);
    assert.match(await page.evaluate(() => window.copiedTimeline), /Claude process started: 0ms.*First assistant text painted: 1\.4s/s);
    await page.evaluate(async () => {
      document.querySelector('main').replaceChildren();
      window.timeline = {engine: 'antigravity', marks: {client_first_visible_activity: 400, client_first_visible_output: 900}};
      await window.render();
    });
    assert.equal(await page.$eval(panel, el => el.open), false);
    assert.equal(await page.$eval(time, el => el.textContent), '400ms');
    assert.match(await page.$eval('.spawn-stats-summary', el => el.textContent), /First visible activity/i);
    await page.evaluate(async () => {
      document.querySelector('main').replaceChildren();
      window.timeline = {engine: 'antigravity', marks: {spawn_response_sent: 400}};
      await window.render({live: false});
    });
    assert.equal(await page.$eval(panel, el => el.dataset.phase), 'incomplete');
    assert.equal(await page.evaluate(() => window.finishAbortedTimeline()), true);
    assert.equal(await page.$eval(panel, el => el.dataset.phase), 'incomplete');
  } finally { await browser.close(); }
});
