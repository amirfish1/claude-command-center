const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const app = fs.readFileSync(require.resolve('../static/conversation-text.js'), 'utf8') + '\n' + require('./legacy-dashboard-source.cjs');
const source = app.slice(app.indexOf('  function _uxqWithMachine('), app.indexOf('  // Compact history rows', app.indexOf('  function _uxqWithMachine(')));
function fixture(items, extra = {}) {
  const ctx = { _uxqItemsCache: { items }, _uxqItemRef: item => item.ref,
    _uxqTicketAttention: () => null, _uxqHealthCache: {worker_session_map:{'local-worker':'local-session'}}, ...extra };
  vm.createContext(ctx); vm.runInContext(source, ctx);
  return ctx;
}
const item = (ref, extra = {}) => ({ref, project:'EXAMPLE', status:'closed', closed_at:'2026-01-01T10:00:00Z', ...extra});
const refs = ctx => Array.from(ctx._workersActivityRows(), row => row.item.ref);

test('synced foreign tickets never appear merely because they share a queue or need the owner', () => {
  const items = [
    item('EXAMPLE-1', {claimed_by:'local-worker'}),
    item('EXAMPLE-2', {claimed_by:'foreign-worker',claimed_machine:'another-host',needs_input:true,status:'in_progress',closed_at:null,claimed_at:'2026-01-02T10:00:00Z'}),
    item('EXAMPLE-3', {claimed_by:'EXAMPLE queue worker',needs_input:true}),
    item('EXAMPLE-4', {claimed_machine:'this-host'}),
  ];
  const ctx = fixture(items);
  assert.deepEqual(refs(ctx), ['EXAMPLE-1']);
  assert.equal(ctx._uxqRecentWorkItems(items, Infinity).length, 4, 'global queue history stays complete');
  assert.equal(ctx._uxqItemsCache.items.length, 4, 'owner decisions and queue data are not removed');
});

test('current and historical explicit local actors retain work across reassignment and queues', () => {
  const cases = [
    {claimed_by:'local-worker'}, {claimed_session_id:'local-session'},
    {closed_by:'local-worker'}, {closed_session_id:'local-session'},
    {history:[{event:'claim',by:{worker:'local-worker'}}]},
    {timeline:[{event:'close',session_id:'local-session'}]},
    {history:[{event:'block',by:'local-worker'}]},
    {history:[{event:'progress',worker:'local-worker'}]},
    {progress_notes:[{by:{session_id:'local-session'}}]},
  ];
  cases.forEach((extra, i) => {
    assert.deepEqual(refs(fixture([item('OTHER-' + (i + 1), {claimed_by:'replacement-worker',...extra})])), ['OTHER-' + (i + 1)]);
  });
  const excluded = [item('EXAMPLE-9', {history:[{event:'comment',by:{worker:'local-worker'}}]}),
    item('EXAMPLE-10', {history:[{event:'edit',by:{worker:'local-worker'}}]})];
  assert.deepEqual(refs(fixture(excluded)), [], 'comments and edits do not prove participation in work');
});

test('live records, pruned worker ledgers and known sessions all identify genuine local work', () => {
  for (const extra of [
    {_uxqHealthCache:{wt_workers:[{worker_id:'local-worker'}]}},
    {_uxqHealthCache:{past_workers:[{worker_id:'local-worker'}]}},
    {_uxqHealthCache:{worker_session_ids:['local-worker']}},
    {_uxqHealthCache:{worker_session_map:{'local-worker':'local-session'}}},
    {_uxqHealthCache:{}, conversationsData:[{id:'local-worker'}]},
  ]) assert.deepEqual(refs(fixture([item('EXAMPLE-1',{claimed_by:'local-worker'})], extra)), ['EXAMPLE-1']);
  assert.deepEqual(refs(fixture([item('EXAMPLE-1',{claimed_by:'local-worker'})], {_uxqHealthCache:{}})), [], 'do not show foreign history while local identities load');
});

test('local assigned session trees survive without claim metadata; manual queues stay excluded', () => {
  const ctx = fixture([item('EXAMPLE-1'),item('EXAMPLE-2'),item('IDEAS-1'),item('SMALL-BUGS-1')]);
  vm.runInContext("_workersAssignedTicketRefs = new Set(['EXAMPLE-1','IDEAS-1','SMALL-BUGS-1'])", ctx);
  assert.deepEqual(refs(ctx), ['EXAMPLE-1']);
});

test('foreign work cannot crowd out the recent ten genuine local tickets', () => {
  const items = Array.from({length:14}, (_,i) => item('LOCAL-'+i,{claimed_by:'local-worker',closed_at:new Date(1700000000000+i*1000).toISOString()}))
    .concat(Array.from({length:20}, (_,i) => item('FOREIGN-'+i,{claimed_by:'foreign-worker',closed_at:'2026-01-03T10:00:00Z'})));
  const ctx = fixture(items);
  vm.runInContext("_workersAssignedTicketRefs = new Set(['LOCAL-0'])", ctx);
  assert.deepEqual(refs(ctx), [...Array.from({length:10},(_,i)=>'LOCAL-'+(13-i)), 'LOCAL-0']);
});

test('all current owner waits and legitimate session questions merge by ticket', () => {
  const day = '2026-01-04T00:00:00Z';
  const active = (ref, extras) => item(ref, {status:'open', closed_at:null, ...extras});
  const items = [
    active('LOCAL-1', {claimed_session_id:'new'}),
    active('LOCAL-2', {history:[{event:'answer', at:day}]}),
    active('LOCAL-3', {needs_input:true, wait:{on:'worker'}}),
    active('LOCAL-4'),
    item('LOCAL-5'),
    active('LOCAL-6'),
    active('LOCAL-7'),
  ];
  const owners = Array.from({length:14}, (_, i) => active('FLEET-'+i, {
    needs_input:true, status:'awaiting_answer',
    ...(i % 2 ? {_ownerNode:'another-node'} : {}),
    ...(i % 3 ? {blocked_at:'2021-01-01T00:00:00Z'} : {}),
  }));
  const cards = [
    ['LOCAL-1', 'old'], ['LOCAL-2', 'answered'], ['LOCAL-3', 'reassigned'],
    ['LOCAL-4', 'valid'], ['LOCAL-5', 'closed'],
    ['LOCAL-6', 'tag-answered', {outcome:{kind:'next', text:'[Q100:question] Pick an option.'}}],
    ['LOCAL-7', 'replied', {last_event_type:'user'}], ['FLEET-0', 'duplicate'], ['', 'standalone'],
  ].map(([ticketRef, id, data]) => ({ticketRef, card:{
    id, modified:'2026-01-03T00:00:00Z', archived:true,
    outcome:{kind:'next', text:'Choose an option.'}, ...data,
  }}));
  const ctx = fixture(items, {
    owners, cards, _ultraFreshTime:value => Date.parse(value || '') || 0,
    _ultraFreshCurrent:card => card, _applyLiveOverlayToRow:card => card,
    sessionIsOptimisticallySending:() => false, sidebarSessionWorking:() => false,
    rowOutcomeView:card => card.outcome, workerRowFacts:card => ({title:card.id}),
    window:{cccQuestionTags:{isAnswered: n => n === '100'}},
  });
  vm.runInContext('_workersOwnerTickets = owners; _workersSessionSources = cards', ctx);
  const needsYou = () => Array.from(ctx._workersActivityRows().filter(row => row.workerState.rank === 1), row => row.item.ref);
  assert.deepEqual(needsYou().sort(), [...owners.map(ticket => ticket.ref), 'LOCAL-4', 'session:standalone'].sort());
  owners.splice(0, owners.length);
  items.push(active('FLEET-0', {needs_input:true, wait:{on:'worker'}}));
  cards[3].card.last_event_type = 'user';
  assert.deepEqual(needsYou(), ['session:standalone'], 'withdrawn and newly answered questions disappear');
});

test('desktop and phone render only locally attributed work and retain ticket/session links', async () => {
  const puppeteer = require('../require-puppeteer.js');
  const { findChromePath } = require('../puppeteer-browser-config.js');
  const browser = await puppeteer.launch({executablePath:findChromePath(),args:['--no-sandbox']});
  const slice = (from,to) => app.slice(app.indexOf(from),app.indexOf(to,app.indexOf(from)));
  try {
    const page = await browser.newPage();
    await page.setContent('<meta name="viewport" content="width=device-width,initial-scale=1"><div id="convList" class="workers-view"><div class="conv-workers-activity"><div class="fq-recent-work" data-role="workers-recent-work"><div data-role="workers-awaiting" hidden></div><div class="fq-recent-rows"></div></div></div></div>');
    await page.addStyleTag({content:fs.readFileSync('static/app.css','utf8')+'\nbody{display:block!important;margin:16px}#convList{width:100%;max-width:850px}'});
    await page.addScriptTag({content:`
      const _uxqItemsCache = {items:[
        {ref:'EXAMPLE-1',title:'Local fix',status:'closed',claimed_by:'local-worker',claimed_session_id:'local-session',closed_at:'2026-01-01T10:00:00Z'},
        {ref:'OTHER-2',title:'Local work in another queue',status:'closed',history:[{event:'close',at:'2026-01-01T11:00:00Z',by:{worker:'local-worker'}}]},
        {ref:'FOREIGN-3',title:'Remote owner decision',status:'in_progress',needs_input:true,claimed_at:'2026-01-02T10:00:00Z',claimed_by:'foreign-worker'}
      ]};
      const _uxqHealthCache = {worker_session_map:{'local-worker':'local-session'},
        wt_workers:[{worker_id:'starting-worker',queue:'BUILD',alive:true,session_id:'starting-session',idle_seconds:2}]};
      const conversationsData = [{id:'local-session'}];
      const _uxqItemRef = item => item.ref;
      const sessionIconEngine = row => row.engine || 'claude', getEngineSvg = () => '<svg class="conv-session-svg" viewBox="0 0 24 24"></svg>', SESSION_ENGINE_LABELS = {};
      const _uxqItemForRef = ref => _uxqItemsCache.items.find(item=>item.ref===ref);
      const _uxqTicketAttention = () => null;
      const _scheduleSidebarRender = () => {};
      const wipAgeChipHtml = () => '';
      const _uxqRelTime = () => '1m';
      const WORKERS_RECENT_DETAILED = 0;
      window.picked = []; window.opened = [];
      const selectConversation = id => picked.push(id);
      const _uxqOpenItemDetail = ref => opened.push(ref);
      const _uxqPickerPickTicket = ref => opened.push(ref);
    `+slice('  function workerSectionHeaderHtml(', '  // WORKER_ROW_FACTS_END')+slice('  function escapeHtml(s)','  function unescapeHtml(s)')+source
      +slice('  function _uxqRecentWorkHosts()','  function _uxqBindWorkingStrip(')+'\n_uxqRenderRecentWork();'});
    for (const width of [1100,390]) {
      await page.setViewport({width,height:760});
      const shown = await page.$$eval('[data-workers-ticket]',nodes=>nodes.map(n=>n.dataset.workersTicket));
      assert.deepEqual(shown,['OTHER-2','EXAMPLE-1']);
      assert.equal(await page.$eval('.fq-recent-rows',el=>el.firstElementChild.className),'workers-pending-list',
        'live workers without listed tickets appear before historical tickets');
      assert.ok(await page.$eval('[data-workers-pending-id=starting-worker]',el=>el.checkVisibility()));
      assert.ok(await page.$eval('[data-workers-ticket="EXAMPLE-1"]',el=>el.checkVisibility()));
      await page.click('[data-workers-ticket="EXAMPLE-1"] .workers-ticket-title');
      await page.click('[data-workers-ticket="OTHER-2"] .workers-ticket-link');
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
      if (process.env.WORKERS_LOCAL_SCREENSHOT) await page.screenshot({path:process.env.WORKERS_LOCAL_SCREENSHOT+'-'+width+'.png'});
    }
    assert.deepEqual(await page.evaluate(()=>picked),['local-session','local-session']);
    assert.deepEqual(await page.evaluate(()=>opened),['OTHER-2','OTHER-2']);
    await page.evaluate(() => {
      _uxqHealthCache.wt_workers.push(
        {worker_id:'local-worker',session_id:'local-session',queue:'EXAMPLE',alive:true,idle_seconds:2},
        {worker_id:'third-worker',session_id:'third-session',queue:'BUILD',alive:true,idle_seconds:2});
      Object.assign(_uxqItemsCache.items[0], {status:'in_progress',closed_at:null,claimed_at:'2026-01-01T10:00:00Z'});
      conversationsData.length = 0;
      _uxqRenderRecentWork();
    });
    for (const width of [1100,390]) {
      await page.setViewport({width,height:760});
      assert.deepEqual(await page.$$eval('[data-workers-pending-id]',nodes=>nodes.map(n=>n.dataset.workersPendingId)),
        ['starting-worker','third-worker'], 'the active ticket row represents its claimant');
      assert.doesNotMatch(await page.$eval('.workers-pending-list',el=>el.innerText), /EXAMPLE-1|Local fix/);
      assert.deepEqual(await page.$$eval('[data-workers-ticket="EXAMPLE-1"] .workers-ticket-title',nodes=>nodes.map(el=>el.textContent)), ['Local fix']);
      assert.equal(await page.$eval('[data-workers-ticket="EXAMPLE-1"]', el => el.closest('[data-workers-cat]').dataset.workersCat), 'working');
      assert.equal(await page.$('[data-workers-ticket="EXAMPLE-1"] .fq-recent-state'), null);
      assert.match(await page.$eval('[data-workers-ticket-row="EXAMPLE-1"]',el=>el.title), /local-worker/);
      for (const size of await page.$$eval('[data-workers-pending-id]',nodes=>nodes.map(el=>({
        height:el.getBoundingClientRect().height,
        right:el.querySelector('.workers-pending-state').getBoundingClientRect().right,
        heading:el.querySelector('.workers-pending-heading').getBoundingClientRect().height,
        meta:el.querySelector('.workers-pending-meta').getBoundingClientRect().height
      })))) {
        assert.ok(size.right <= width, 'activity state stays visible: '+JSON.stringify(size));
        assert.ok(size.height <= 48, 'a live worker fits the same two-line budget at desktop and phone widths: '+JSON.stringify(size));
        assert.ok(size.heading <= 19 && size.meta <= 17, 'both lines stay single-line');
      }
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
      if (process.env.WORKERS_LOCAL_SCREENSHOT) await page.screenshot({path:process.env.WORKERS_LOCAL_SCREENSHOT+'-roster-'+width+'.png'});
    }
    await page.click('[data-workers-ticket="EXAMPLE-1"] .workers-ticket-title');
    assert.equal(await page.evaluate(()=>picked.at(-1)), 'local-session', 'the ticket opens a live worker session before its card loads');
    await page.evaluate(() => {
      _workersOwnerTickets = Array.from({length:13}, (_, i) => ({
        ref:'DECIDE-' + i, title:'Outstanding decision ' + i, status:'awaiting_answer',
        needs_input:true, block_question:'Keep or replace?', _ownerNode:i ? '' : 'peer',
        _ownerWebUrl:i ? '' : 'https://example.test/', _ownerMachine:i ? '' : 'Remote peer',
      }));
      _uxqRenderRecentWork();
    });
    for (const width of [1100, 390]) {
      await page.setViewport({width,height:760});
      const decisionRows = await page.$$eval('section[data-workers-cat="needs-you"] [data-workers-ticket]', nodes => nodes.map(n => n.dataset.workersTicket));
      assert.equal(decisionRows.length, 13);
      assert.equal(new Set(decisionRows).size, 13);
      assert.equal(await page.$eval('[data-workers-ticket="DECIDE-0"] a', el => el.href), 'https://example.test/?ticket=DECIDE-0');
      assert.ok(await page.$('section[data-workers-cat="working"] [data-workers-ticket="EXAMPLE-1"]'));
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    }

    await page.evaluate(() => {
      _uxqHealthCache.wt_workers.find(w => w.worker_id === 'local-worker').claimed_tickets = [
        {ref:'EXAMPLE-1',title:'Local fix'},
        {ref:'OTHER-2',title:'Already closed work'},
        {ref:'EXAMPLE-4',title:'Newly claimed work'},
      ];
      _uxqRenderRecentWork();
    });
    const roster = await page.$eval('[data-workers-pending-id=local-worker]',el=>el.innerText);
    assert.match(roster, /EXAMPLE-4/);
    assert.match(roster, /Newly claimed work/);
    assert.doesNotMatch(roster, /EXAMPLE-1|Local fix|OTHER-2|Already closed work/);
    await page.click('[data-workers-pending-session="local-session"]');
    assert.equal(await page.evaluate(()=>picked.at(-1)), 'local-session');

  } finally {await browser.close();}
});

test('every actively working ticket survives the recent-history cap', () => {
  const items = Array.from({length:14}, (_, i) => item('ACTIVE-'+i, {
    status:'in_progress', closed_at:null, claimed_by:'local-worker',
    claimed_at:new Date(1700000000000+i*1000).toISOString(),
  }));
  const ctx = fixture(items, {_uxqHealthCache:{wt_workers:[
    {worker_id:'local-worker',queue:'EXAMPLE',alive:true,idle_seconds:2},
  ]}});
  assert.equal(refs(ctx).length, 14, 'active claims are never history-limited');
});
