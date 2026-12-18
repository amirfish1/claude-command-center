const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {functions} = require('./conversation-source.cjs');
const archiveLoader = functions(['_decodeArchiveRowLayouts', '_perfListDirect', '_sendDashBoot', 'loadArchiveAll']);
const boot = fs.readFileSync(require.resolve('../static/archive-boot.js'), 'utf8');
const defaults = fs.readFileSync(require.resolve('../static/conversation-defaults.js'), 'utf8');

test('archive paint times exclude app coverage without double-counting hidden time', () => {
  const timePaint = ({ hidden = [], covered = [], covering = null, leave } = {}) => {
    const context = vm.createContext({
      sharedState: { _perfHiddenSegs: hidden, _perfHiddenSince: null },
      _perfCoveredSegs: covered, _perfCoveredSince: covering, window: { __cccLeaveAppAt: leave },
    });
    vm.runInContext(functions(['_perfActiveElapsed', '_archivePaintTiming']), context);
    const { ms, detail } = context._archivePaintTiming(100, 20100);
    return { ms, ...detail };
  };
  assert.deepEqual(timePaint(), { ms: 20000, wall_ms: 20000, hidden_ms: 0, covered_ms: 0 });
  assert.deepEqual(timePaint({ hidden: [[4000, 7000]], covered: [[600, 18600]] }),
    { ms: 2000, wall_ms: 20000, hidden_ms: 3000, covered_ms: 15000 });
  assert.deepEqual(timePaint({ covering: 600, leave: 18600 }),
    { ms: 2000, wall_ms: 20000, hidden_ms: 0, covered_ms: 18000 });
});

function start({search='', framed=false, fail=false, saved=null, titles=false, clock}={}) {
  const reads=[], timers=[], cleared=[];
  const window={}; window.self=window; window.top=framed?{}:window;
  if (titles) window.document = {documentElement:{hasAttribute:name=>name==='data-ccc-startup-titles'}};
  const response={ok:true,json:async()=>({conversations:[{id:'one',display_name:'Title'}]})};
  window.fetch=(url, init)=>{reads.push({url,init});if(window.__fetchImpl)return window.__fetchImpl(url,init);return fail?Promise.reject(Error('offline')):Promise.resolve(response);};
  let now=10;
  vm.runInNewContext(boot, {window, location:{search}, URLSearchParams, AbortController, AbortSignal, DOMException, Response, Date,
    localStorage:{getItem:()=>saved}, performance:{now:()=>now+=10},
    setTimeout:fn=>(timers.push(fn),timers.length), clearTimeout:id=>cleared.push(id), ...clock});
  return {window, reads, timers, cleared, response};
}

test('dashboard read starts before body/application initialization and is reusable', async()=>{
  for(const search of ['', '?ccc_app=sessions', '?ccc_app=queues']) {
    const run=start({search});
    assert.equal(run.reads.length,1);
    assert.match(run.reads[0].url,/initial=1$/);
    assert.equal(await run.window.__cccArchiveBootstrap.promise,run.response);
    assert.equal(run.response._cccArchiveTiming.start,20);
    assert.equal(run.response._cccArchiveTiming.headers,30);
    assert.deepEqual(run.cleared,[1]);
  }
});
test('loading screen requests titles before the canonical preview is demanded', async()=>{
  const run = start({search:'?ccc_app=sessions',titles:true});
  const bootstrap = run.window.__cccArchiveBootstrap;
  assert.equal(run.reads.length,1);
  assert.match(run.reads[0].url,/initial=1&startup_titles=1$/);
  assert.equal((await bootstrap.titles).conversations[0].display_name,'Title');
  bootstrap.demandRecent();
  bootstrap.demandRecent();
  assert.equal(run.reads.length,2);
  assert.match(run.reads[1].url,/initial=1$/);
  assert.equal(await bootstrap.promise,run.response);
  const queues = start({search:'?ccc_app=queues',titles:true});
  assert.match(queues.reads[0].url,/initial=1$/);
});

test('early read uses the same saved archive window as the normal loader',()=>{
  for(const saved of ['8h','1d','7d','all','bad']) {
    const run=start({saved});
    assert.equal(new URL(run.reads[0].url,'http://localhost').searchParams.get('window'),saved==='bad'?'7d':saved);
  }
});
test('app pages, conversation popouts and embedded pages leave the read to their existing gate',()=>{
  for(const opts of [{search:'?ccc_app=demo'},{search:'?ccc_popout=conversation'},
    {search:'?popout=conversation'},{framed:true}]) {
    const run=start(opts); assert.equal(run.reads.length,0);
    assert.equal(run.window.__cccArchiveBootstrap,undefined);
  }
});
test('failed early read resolves safely and timeout aborts its own request',async()=>{
  const run=start({fail:true}); run.timers[0]();
  assert.equal(run.reads[0].init.signal.aborted,true);
  assert.equal(await run.window.__cccArchiveBootstrap.promise,null);
  assert.deepEqual(run.cleared,[1]);
});
test('normal loader adopts the early response once without issuing another request',async()=>{
  const run=start(); let reads=0;
  const window=run.window;
  vm.runInNewContext(defaults,{window});
  const state={_whenDashboardUncovered:async()=>{},_archiveBootstrapUrl:window.__cccArchiveBootstrap.url,
    backgroundApiFetch:async()=>{reads++;return run.response;}};
  const initializers=window.CCCConversationDefaults.createInitializers({state});
  assert.equal(await initializers._archiveBootstrapFetchPromise(),run.response);
  assert.equal(reads,0);
  assert.equal(window.__cccArchiveBootstrap,undefined);
});
test('list telemetry includes early request time before the loader initialized',async()=>{
  const source = archiveLoader;
  const events=[];
  const leg={ms:900,headers_ms:200,bytes:10,pings:1,ping_fails:0,hedge_ms:null,end:'ok',winner:'direct'};
  const response={ok:true,status:200,_cccArchiveTiming:{start:100,headers:200},_cccDirectLeg:leg,
    headers:{get:()=>null},json:async()=>({conversations:[{id:'one'}]})};
  const state={_archiveAllInflight:new Map(),_archiveAllEtag:new Map(),_archiveAllData:new Map(),
    _archiveAllDelta:new Map(),_archiveBootstrapConsumed:false,
    _archiveBootstrapUrl:'/api/conversations/list?window=7d&stale_ok=1&initial=1',
    _archiveBootstrapFetchPromise:Promise.resolve(response),ARCHIVE_ALL_FETCH_TIMEOUT_MS:45000};
  let now=1000;
  const context={sharedState:state,window:{__cccPerfRow(){}},performance:{now:()=>now+=100},
    URLSearchParams,AbortController,setTimeout:()=>0,clearTimeout(){},
    _archiveWindow:()=> '7d',_clientLog(){},
    _perfActiveElapsed:(a,b)=>b-a,_perfLongTaskMs:()=>0,_convResourceTiming:()=>null,
    _perfEvent:(kind,ms,extra)=>events.push({kind,ms,...extra}),
    backgroundApiFetch:()=>{throw Error('duplicate request');}};
  vm.createContext(context); vm.runInContext(source,context);
  assert.equal((await context.loadArchiveAll({initial:true})).length,1);
  const event=events.find(e=>e.kind==='list_read');
  assert.equal(event.detail.start_nav_ms,100);
  assert.equal(event.detail.ttfb_ms,100);
  assert(event.ms>=1000,'time before application initialization stays in the metric');
  assert.deepEqual(event.detail.direct_leg,leg,'the reader read timeline ships with the beacon (CCC-694)');
});

test('a boot list ready before the app started reports that wait as dash_boot, not list time (CCC-696)',async()=>{
  const source = archiveLoader;
  const events=[];
  // Fetch started at 100, body parsed at 300 (40 ms of it parsing); the app
  // asks for the list only at ~1100.
  const response={ok:true,status:200,_cccArchiveTiming:{start:100,headers:200,parsed:300,parse_ms:40},
    headers:{get:()=>null},json:async()=>({conversations:[{id:'one'}]})};
  const state={_archiveAllInflight:new Map(),_archiveAllEtag:new Map(),_archiveAllData:new Map(),
    _archiveAllDelta:new Map(),_archiveBootstrapConsumed:false,
    _archiveBootstrapUrl:'/api/conversations/list?window=7d&stale_ok=1&initial=1',
    _archiveBootstrapFetchPromise:Promise.resolve(response),ARCHIVE_ALL_FETCH_TIMEOUT_MS:45000};
  let now=1000;
  const win={__cccPerfRow(){}};
  win.top=win;
  const context={sharedState:state,window:win,performance:{now:()=>now+=100},
    URLSearchParams,AbortController,setTimeout:()=>0,clearTimeout(){},
    _archiveWindow:()=> '7d',_clientLog(){},
    _perfActiveElapsed:(a,b)=>b-a,_perfLongTaskMs:()=>0,_convResourceTiming:()=>null,
    _perfEvent:(kind,ms,extra)=>events.push({kind,ms,...extra}),
    backgroundApiFetch:()=>{throw Error('duplicate request');}};
  vm.createContext(context); vm.runInContext(source,context);
  assert.equal((await context.loadArchiveAll({initial:true})).length,1);
  const boot=events.filter(e=>e.kind==='dash_boot');
  assert.equal(boot.length,1,'one startup sample per page');
  assert.equal(boot[0].ms,1100);
  const event=events.find(e=>e.kind==='list_read');
  const wait=event.detail.boot.app_wait_ms;
  assert.equal(wait,1100-300,'the wait starts once the list was parsed');
  assert.equal(event.ms,event.detail.wall_ms-wait,'the startup wait is set aside, the rest stays');
  assert(event.detail.start_nav_ms===100,'the early fetch start is kept');
  await context.loadArchiveAll({});
  assert.equal(events.filter(e=>e.kind==='dash_boot').length,1);
});

test('dash_boot names the slow phase and the client (CCC-718)',async()=>{
  const source = archiveLoader;
  const events=[];
  const response={ok:true,status:200,_cccArchiveTiming:{start:100,headers:200,parsed:300,parse_ms:40},
    headers:{get:()=>null},json:async()=>({conversations:[{id:'one'}]})};
  const state={_archiveAllInflight:new Map(),_archiveAllEtag:new Map(),_archiveAllData:new Map(),
    _archiveAllDelta:new Map(),_archiveBootstrapConsumed:false,
    _archiveBootstrapUrl:'/api/conversations/list?window=7d&stale_ok=1&initial=1',
    _archiveBootstrapFetchPromise:Promise.resolve(response),ARCHIVE_ALL_FETCH_TIMEOUT_MS:45000};
  const nav={responseStart:0,responseEnd:3800,domContentLoadedEventEnd:0,transferSize:300,
    responseStatus:304,workerStart:20,fetchStart:420,requestStart:550,connectStart:30,connectEnd:530,
    serverTiming:[{name:'app',duration:4.4},{name:'cache',description:'html-304'}]};
  const scripts=[
    {initiatorType:'script',startTime:3900,transferSize:0,responseEnd:3950},
    {initiatorType:'script',startTime:3900,transferSize:310,responseEnd:4100},
    {initiatorType:'script',startTime:3900,transferSize:204800,responseEnd:4600},
    {initiatorType:'script',startTime:9e9,transferSize:204800,responseEnd:9e9},
    {initiatorType:'fetch',startTime:10,transferSize:500,responseEnd:20},
    {initiatorType:'link',name:'/static/dashboard-startup.js',startTime:10,transferSize:210000,responseEnd:4700},
    {initiatorType:'link',name:'/static/base.css',startTime:10,transferSize:10000,responseEnd:4800}];
  let now=4900;
  const win={__cccPerfRow(){},matchMedia:()=>({matches:true}),
    document:{querySelectorAll:()=>[{href:'/static/dashboard-startup.js'}]}};
  win.top=win;
  const context={sharedState:state,window:win,
    navigator:{userAgent:'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)',maxTouchPoints:5,
      serviceWorker:{controller:null}},
    performance:{now:()=>now+=100,getEntriesByType:t=>t==='navigation'?[nav]:scripts,
      getEntriesByName:name=>name==='ccc-document-parser-start'?[{startTime:3804}]:[]},
    URLSearchParams,AbortController,setTimeout:()=>0,clearTimeout(){},
    _archiveWindow:()=> '7d',_clientLog(){},
    _perfActiveElapsed:(a,b)=>b-a,_perfLongTaskMs:()=>0,_convResourceTiming:()=>null,
    _perfEvent:(kind,ms,extra)=>events.push({kind,ms,...extra}),
    backgroundApiFetch:()=>{throw Error('duplicate request');}};
  vm.createContext(context); vm.runInContext(source,context);
  await context.loadArchiveAll({initial:true});
  const d=events.find(e=>e.kind==='dash_boot').detail;
  assert.equal(d.html_ms,3800); assert.equal(d.ttfb_ms,0);
  assert.equal(d.html_fetch_ms,420); assert.equal(d.html_request_ms,550);
  assert.equal(d.html_parser_ms,3804);
  assert.equal(d.html_server_ms,4); assert.equal(d.html_server_cache,'html-304');
  assert.equal(d.html_kb,0); assert.equal(d.html_status,304);
  assert.equal(d.sw_ms,400); assert.equal(d.conn_ms,500);
  assert.equal(d.scripts,4,'include script preloads and disregard requests after the list call');
  assert.deepEqual([d.scripts_cached,d.scripts_revalidated,d.scripts_fetched],[1,1,2]);
  assert.equal(d.scripts_end_ms,4700);
  assert.equal(d.client,'ios'); assert.equal(d.standalone,true);
  assert.equal(d.sw_controlled,false); assert.equal(d.framed,undefined);
});

test('dash_boot measures top-level dashboard and Flow startup, excluding readers and frames',async()=>{
  const cases=[
    {flags:{CONV_POPOUT_MODE:true}},
    {flags:{READER_ONLY_POPOUT:true}},
    {flags:{GROUPCHAT_POPOUT_MODE:true}},
    {search:'?ccc_popout=conversation&embed=app&conv=x'},
    {search:'?popout=groupchat'},
    {search:'?ccc_popout=flow',boot:true,popout:'flow'},
    {search:'?session=x',framed:true,initial:true},
    {search:'?ccc_popout=flow',framed:true,initial:true},
    {initial:true,boot:true},
  ];
  for(const {flags={},search='',framed=false,initial=false,boot=false,popout} of cases){
    const events=[];
    const response={ok:true,status:200,_cccArchiveTiming:{start:100,headers:200,parsed:300,parse_ms:40},
      headers:{get:()=>null},json:async()=>({conversations:[{id:'one'}]})};
    const state=Object.assign({_archiveAllInflight:new Map(),_archiveAllEtag:new Map(),_archiveAllData:new Map(),
      _archiveAllDelta:new Map(),_archiveBootstrapConsumed:true,ARCHIVE_ALL_FETCH_TIMEOUT_MS:45000},flags);
    let now=130000;
    const win={__cccPerfRow(){},location:{search}};
    win.top=framed?{}:win;
    const context={sharedState:state,window:win,
      performance:{now:()=>now+=100,getEntriesByType:()=>[]},
      URLSearchParams,AbortController,setTimeout:()=>0,clearTimeout(){},
      _archiveWindow:()=> '8h',_clientLog(){},
      _perfActiveElapsed:(a,b)=>b-a,_perfLongTaskMs:()=>0,_convResourceTiming:()=>null,
      _perfEvent:(kind,ms,extra)=>events.push({kind,ms,...extra}),
      backgroundApiFetch:async()=>response};
    vm.createContext(context); vm.runInContext(archiveLoader,context);
    await context.loadArchiveAll({initial});
    await context.loadArchiveAll({});
    const boots=events.filter(e=>e.kind==='dash_boot');
    assert.equal(boots.length,boot?1:0,JSON.stringify({flags,search,framed,initial}));
    if(boot) assert.equal(boots[0].detail.popout,popout);
    assert.equal(state._dashBootSent,true,'decided once per page');
  }
});

test('overlapped history fetches immediately but parses only after initial paint', async () => {
  const source = archiveLoader;
  let releasePaint, reads = 0, parses = 0;
  const afterPaint = new Promise(resolve => { releasePaint = resolve; });
  const response = {ok: true, status: 200, headers: {get: () => null},
    json: async () => { parses++; return {conversations: [{id: 'one'}]}; }};
  const state = {_archiveAllInflight: new Map(), _archiveAllEtag: new Map(),
    _archiveAllData: new Map(), _archiveAllDelta: new Map(), ARCHIVE_ALL_FETCH_TIMEOUT_MS: 45000};
  const context = {sharedState: state, window: {}, performance, URLSearchParams, AbortController,
    setTimeout: () => 0, clearTimeout() {}, _clientLog() {}, _scheduleArchiveSidebarCache() {},
    backgroundApiFetch: async () => { reads++; return response; }};
  vm.createContext(context);
  vm.runInContext(source, context);
  const loading = context.loadArchiveAll({window: '7d', afterPaint});
  await new Promise(setImmediate);
  assert.equal(reads, 1);
  assert.equal(parses, 0);
  assert.equal(state._archiveAllData.size, 0);
  releasePaint();
  assert.equal((await loading)[0].id, 'one');
  assert.equal(parses, 1);
  assert.equal(state._archiveAllInflight.size, 0);
});
test('list reads go to the reader port first and fall back to the dashboard (CCC-679)',async()=>{
  const run=start({search:'?ccc_app=demo'});
  const {window}=run; const dash=[];
  window.location={protocol:'http:',hostname:'127.0.0.1',origin:'http://127.0.0.1:8091'};
  const via=url=>{dash.push(url);return Promise.resolve({ok:true,status:200,via:'dash'});};
  // No port injected: the dashboard serves it.
  await window.__cccListFetch('/api/conversations/list?window=7d',{},via);
  assert.deepEqual(dash,['/api/conversations/list?window=7d']);
  assert.equal(run.reads.length,0);
  window.__CCC_LIST_READER_PORT__=18091;
  await window.__cccListFetch('/api/conversations/list?window=7d',{},via);
  assert.equal(run.reads.at(-1).url,'http://127.0.0.1:18091/api/conversations/list?window=7d');
  assert.equal(run.reads.at(-1).init.credentials,'include');
  assert.equal(dash.length,1);
  // Other URLs never go direct.
  await window.__cccListFetch('/api/sessions',{},via);
  assert.equal(dash.at(-1),'/api/sessions');
  // A decline (503) is retried on the dashboard and parks direct reads.
  run.response.ok=false; run.response.status=503;
  const res=await window.__cccListFetch('/api/conversations/list?window=8h',{},via);
  assert.equal(res.via,'dash');
  const before=run.reads.length;
  await window.__cccListFetch('/api/conversations/list?window=8h',{},via);
  assert.equal(run.reads.length,before,'parked after a decline');
});

test('a direct list read is a CORS simple request; the dashboard read keeps its headers (OPS-1118)',async()=>{
  const run=start({search:'?ccc_app=demo'});
  const {window}=run; const dash=[];
  window.location={protocol:'https:',hostname:'box.example',origin:'https://box.example'};
  window.__CCC_LIST_READER_PORT__=18091;
  const headers={'If-None-Match':'"e 1"','X-CCC-Abort-On-Disconnect':'1','X-CCC-Archive-Boot':'ab12','Accept':'*/*'};
  const via=(url,init)=>{dash.push({url,init});return Promise.resolve({ok:true,status:200,via:'dash'});};
  await window.__cccListFetch('/api/conversations/list?window=7d&since=t1',{headers},via);
  const sent=run.reads.at(-1);
  // Only CORS-safelisted request headers may remain, or the browser sends an
  // OPTIONS round trip before every read.
  const safelisted=new Set(['accept','accept-language','content-language']);
  assert.deepEqual(Object.keys(sent.init.headers||{}).filter(h=>!safelisted.has(h.toLowerCase())),[]);
  assert.equal(sent.init.cache,'no-store');
  const query=new URL(sent.url).searchParams;
  assert.equal(query.get('since'),'t1');
  assert.deepEqual([query.get('h_inm'),query.get('h_abort'),query.get('h_boot')],['"e 1"','1','ab12']);
  // The same-origin dashboard read is unchanged: headers stay headers.
  run.response.ok=false; run.response.status=503;
  await window.__cccListFetch('/api/conversations/list?window=7d&since=t1',{headers},via);
  assert.equal(dash.at(-1).url,'/api/conversations/list?window=7d&since=t1');
  assert.deepEqual(dash.at(-1).init.headers,headers);
});

test('a silent reader falls back; a busy live reader keeps its read (CCC-681)',async()=>{
  const tick=()=>new Promise(setImmediate);
  const setup=()=>{
    const run=start({search:'?ccc_app=demo'});
    run.window.location={protocol:'https:',hostname:'box.example',origin:'https://box.example'};
    run.window.__CCC_LIST_READER_PORT__=18091;
    run.dash=[];
    run.via=url=>{run.dash.push(url);return Promise.resolve({ok:true,status:200,via:'dash'});};
    run.fire=async()=>{await tick();await tick();run.timers.at(-1)();await tick();await tick();};
    return run;
  };
  const hang=init=>new Promise((_,reject)=>init.signal.addEventListener('abort',()=>reject(Error('aborted'))));
  const isPing=url=>url.endsWith('/api/conv-reader/ping');
  // Wedged connection: no headers and no ping answer -> dashboard.
  let run=setup();
  run.window.__fetchImpl=(url,init)=>hang(init);
  let res=run.window.__cccListFetch('/api/conversations/list?window=7d',{},run.via);
  await run.fire();          // patience elapsed: ping sent
  await run.fire();          // ping timed out: direct aborted
  assert.equal((await res).via,'dash');
  assert.ok(run.reads.some(r=>isPing(r.url)));
  // Parked: the next read goes straight to the dashboard.
  await run.window.__cccListFetch('/api/conversations/list?window=7d',{},run.via);
  assert.equal(run.dash.length,2);
  // Busy but alive (cold build): the ping answers, the read is kept.
  run=setup(); let release;
  run.window.__fetchImpl=(url,init)=>isPing(url)?Promise.resolve({ok:true,status:200})
    :new Promise(resolve=>{release=resolve;});
  res=run.window.__cccListFetch('/api/conversations/list?window=7d',{},run.via);
  await run.fire();
  await run.fire();
  release({ok:true,status:304});
  assert.equal((await res).status,304);
  assert.equal(run.dash.length,0,'a live reader never moves its build to the dashboard');
});
test('direct body stall falls back; healthy direct body keeps url and header time (CCC-681)',async()=>{
  const tick=()=>new Promise(setImmediate);
  const setup=()=>{
    const run=start({search:'?ccc_app=demo'});
    run.window.location={protocol:'https:',hostname:'box.example',origin:'https://box.example'};
    run.window.__CCC_LIST_READER_PORT__=18091;
    run.fire=async()=>{await tick();await tick();run.timers.at(-1)();await tick();await tick();};
    return run;
  };
  const streamed=(chunks,hang)=>(url,init)=>{
    if(url.endsWith('/api/conv-reader/ping'))
      return new Promise((_,reject)=>init.signal.addEventListener('abort',()=>reject(Error('aborted'))));
    const body=new ReadableStream({async pull(c){
      if(chunks.length){c.enqueue(new TextEncoder().encode(chunks.shift()));return;}
      if(hang) return new Promise((_,reject)=>init.signal.addEventListener('abort',()=>{c.error(Error('aborted'));reject(Error('aborted'));}));
      c.close();
    }});
    const r=new Response(body,{status:200,headers:{'ETag':'"e1"'}});
    Object.defineProperty(r,'url',{value:url});
    return Promise.resolve(r);
  };
  const dash=[];
  const via=url=>{dash.push(url);return Promise.resolve({ok:true,status:200,via:'dash'});};
  // Stalled body after headers, silent reader: falls back.
  let run=setup();
  run.window.__fetchImpl=streamed(['{"conv'],true);
  let res=run.window.__cccListFetch('/api/conversations/list?window=7d',{},via);
  await run.fire(); await run.fire();
  assert.equal((await res).via,'dash');
  // Healthy body: buffered copy keeps the reader URL, ETag and header time.
  run=setup();
  run.window.__fetchImpl=streamed(['{"conversations":','[{"id":"a"}]}'],false);
  res=await run.window.__cccListFetch('/api/conversations/list?window=7d',{},via);
  assert.equal(res.url,'https://box.example:18091/api/conversations/list?window=7d');
  assert.equal(res.headers.get('ETag'),'"e1"');
  assert.ok(Number.isFinite(res._cccHeadersAt));
  assert.deepEqual(await res.json(),{conversations:[{id:'a'}]});
  assert.equal(dash.length,1);
  // A caller abort propagates; it never retries on the dashboard.
  run=setup(); const ctl=new AbortController();
  run.window.__fetchImpl=(url,init)=>new Promise((_,reject)=>init.signal.addEventListener('abort',()=>reject(Error('aborted'))));
  res=run.window.__cccListFetch('/api/conversations/list?window=7d',{signal:ctl.signal},via);
  ctl.abort();
  await assert.rejects(res);
  assert.equal(dash.length,1);
});

test('a stalled direct read hedges instead of restarting; first complete read wins (CCC-694)',async()=>{
  const tick=()=>new Promise(setImmediate);
  const setup=()=>{
    const run=start({search:'?ccc_app=demo'});
    run.window.location={protocol:'https:',hostname:'box.example',origin:'https://box.example'};
    run.window.__CCC_LIST_READER_PORT__=18091;
    run.fire=async()=>{await tick();await tick();run.timers.at(-1)();await tick();await tick();};
    return run;
  };
  const isPing=url=>url.endsWith('/api/conv-reader/ping');
  const hang=init=>new Promise((_,reject)=>init.signal.addEventListener('abort',()=>reject(Error('aborted'))));
  // Slow link: headers and part of the body arrive, then the body stalls and
  // the ping (queued behind it) times out. The dashboard read starts alongside.
  const slowBody=()=>{
    let finish;
    const impl=(url,init)=>{
      if(isPing(url)) return hang(init);
      const chunks=['{"conversations":'];
      const body=new ReadableStream({async pull(c){
        if(chunks.length){c.enqueue(new TextEncoder().encode(chunks.shift()));return;}
        // A real fetch body errors when its request is aborted.
        const aborted=await new Promise(resolve=>{finish=()=>resolve(false);
          init.signal.addEventListener('abort',()=>resolve(true),{once:true});});
        if(aborted){c.error(Error('aborted'));return;}
        c.enqueue(new TextEncoder().encode('[{"id":"a"}]}')); c.close();
      }});
      const r=new Response(body,{status:200});
      Object.defineProperty(r,'url',{value:url});
      return Promise.resolve(r);
    };
    return {impl, finish:()=>finish()};
  };
  // 1. The direct read finishes first: it wins and the hedge is cancelled.
  let run=setup(); let slow=slowBody(); const hedges=[];
  run.window.__fetchImpl=slow.impl;
  let via=(url,init)=>{hedges.push(init);return hang(init);};
  let res=run.window.__cccListFetch('/api/conversations/list?window=7d',{},via);
  await run.fire();          // body stalled: ping sent
  await run.fire();          // ping timed out: hedge starts, direct kept
  assert.equal(hedges.length,1,'dashboard read started alongside');
  slow.finish();
  res=await res;
  assert.deepEqual(await res.json(),{conversations:[{id:'a'}]});
  assert.equal(res.url,'https://box.example:18091/api/conversations/list?window=7d');
  assert.equal(hedges[0].signal.aborted,true,'losing dashboard read cancelled');
  assert.equal(res._cccDirectLeg.winner,'direct');
  assert.equal(res._cccDirectLeg.ping_fails,1);
  assert.ok(Number.isFinite(res._cccDirectLeg.hedge_ms));
  assert.equal(res._cccDirectLeg.bytes,'{"conversations":[{"id":"a"}]}'.length);
  const before=run.reads.filter(r=>!isPing(r.url)).length;
  run.window.__fetchImpl=(url)=>Promise.resolve(Object.assign(new Response(null,{status:304}),{}));
  await run.window.__cccListFetch('/api/conversations/list?window=7d',{},via);
  assert.equal(run.reads.filter(r=>!isPing(r.url)).length,before+1,'a direct win does not park the reader');
  // 2. The dashboard read finishes first: it wins, its body is complete, the
  // direct read is cancelled and direct reads park.
  run=setup(); slow=slowBody(); let directInit;
  run.window.__fetchImpl=(url,init)=>{if(!isPing(url))directInit=init;return slow.impl(url,init);};
  via=()=>{const r=new Response('{"conversations":[]}',{status:200});
    Object.defineProperty(r,'url',{value:'https://box.example/api/conversations/list?window=7d'});return Promise.resolve(r);};
  res=run.window.__cccListFetch('/api/conversations/list?window=7d',{},via);
  await run.fire(); await run.fire();
  res=await res;
  assert.deepEqual(await res.json(),{conversations:[]});
  assert.equal(res.url,'https://box.example/api/conversations/list?window=7d');
  assert.equal(directInit.signal.aborted,true,'losing direct read cancelled');
  assert.equal(res._cccDirectLeg.winner,'dashboard');
  assert.equal(res._cccDirectLeg.end,'hedged');
  const parked=run.reads.length; const dash=[];
  await run.window.__cccListFetch('/api/conversations/list?window=7d',{},url=>{dash.push(url);return Promise.resolve({ok:true,status:200});});
  assert.equal(run.reads.length,parked,'parked after the dashboard won');
  assert.equal(dash.length,1);
  // 3. A failed hedge leaves the direct read to finish.
  run=setup(); slow=slowBody();
  run.window.__fetchImpl=slow.impl;
  via=()=>Promise.reject(Error('offline'));
  res=run.window.__cccListFetch('/api/conversations/list?window=7d',{},via);
  await run.fire(); await run.fire();
  slow.finish();
  res=await res;
  assert.deepEqual(await res.json(),{conversations:[{id:'a'}]});
  assert.equal(res._cccDirectLeg.winner,'direct');
  // 4. A failed hedge with a direct read stalled past the limit settles on
  // the hedge's answer rather than hanging.
  run=setup(); slow=slowBody();
  run.window.__fetchImpl=slow.impl;
  via=()=>Promise.resolve({ok:false,status:502,via:'dash'});
  res=run.window.__cccListFetch('/api/conversations/list?window=7d',{},via);
  await run.fire(); await run.fire();
  // The harness clock advances 10 ms per read: fire the watchdog past the
  // 20 s no-progress limit until the read settles.
  let settledRes=null; res.then(r=>{settledRes=r;});
  for(let i=0;i<4000&&!settledRes;i++){ await run.fire(); }
  assert.equal(settledRes&&settledRes.status,502);
  assert.equal(settledRes._cccDirectLeg.winner,'dashboard');
});
test('a live reader whose read makes no progress is hedged after the hedge limit (CCC-694)',async()=>{
  const tick=()=>new Promise(setImmediate);
  const run=start({search:'?ccc_app=demo'});
  run.window.location={protocol:'https:',hostname:'box.example',origin:'https://box.example'};
  run.window.__CCC_LIST_READER_PORT__=18091;
  const fire=async()=>{await tick();await tick();run.timers.at(-1)();await tick();await tick();};
  const isPing=url=>url.endsWith('/api/conv-reader/ping');
  run.window.__fetchImpl=(url,init)=>isPing(url)?Promise.resolve({ok:true,status:200})
    :new Promise((_,reject)=>init.signal.addEventListener('abort',()=>reject(Error('aborted'))));
  const hedges=[];
  const via=(url,init)=>{hedges.push(init);return Promise.resolve({ok:true,status:200,via:'dash'});};
  const res=run.window.__cccListFetch('/api/conversations/list?window=7d',{},via);
  await fire(); await fire();
  assert.equal(hedges.length,0,'an answered ping keeps a short stall on the reader');
  let settled=null; res.then(r=>{settled=r;});
  // The harness clock advances 10 ms per read; fire past the 8 s limit.
  for(let i=0;i<2000&&!settled;i++) await fire();
  assert.equal(settled&&settled.via,'dash');
  assert.equal(hedges.length,1);
  assert.equal(settled._cccDirectLeg.winner,'dashboard');
  assert.equal(settled._cccDirectLeg.ping_fails,0);
  assert.ok(settled._cccDirectLeg.pings>=2);
});

test('conditional background polls release a header stall with or without the reader', async () => {
  const setup = (direct) => {
    let now = 0;
    const scheduled = new Map(), signals = [];
    const wait = (init) => {
      signals.push(init.signal);
      return new Promise((_, reject) => init.signal.addEventListener('abort', () => reject(init.signal.reason)));
    };
    const run = start({search:'?ccc_app=demo', clock: {
      performance: {now: () => now},
      setTimeout(fn, ms) {
        const key = Symbol();
        scheduled.set(key, {at: now + ms, fn});
        return key;
      },
      clearTimeout: key => scheduled.delete(key),
    }});
    run.window.location = {protocol:'https:', hostname:'box.example', origin:'https://box.example'};
    if (direct) run.window.__CCC_LIST_READER_PORT__ = 18091;
    run.window.__fetchImpl = (_, init) => wait(init);
    const advance = async (target) => {
      for (;;) {
        const [key, next] = [...scheduled].sort((a, b) => a[1].at - b[1].at)[0] || [];
        if (!next || next.at > target) break;
        now = next.at;
        scheduled.delete(key);
        next.fn();
        await new Promise(setImmediate);
      }
      now = target;
    };
    return {run, wait, advance, signals, delayTimersUntil: time => { now = time; }};
  };
  const url = '/api/conversations/list?window=1d&stale_ok=1';
  const init = {headers: {'If-None-Match': '"sidebar"'}};
  for (const direct of [true, false]) {
    const stalled = setup(direct);
    const result = stalled.run.window.__cccListFetch(url, init, (_, options) => stalled.wait(options), true);
    const rejected = assert.rejects(result, err => {
      assert.equal(err.name, 'ArchivePollTimeout');
      assert.equal(err._cccDirectLeg.hedge_ms, direct ? 1500 : null);
      assert.equal(err._cccDirectLeg.ms, 3000);
      return true;
    });
    await stalled.advance(2999);
    assert.deepEqual(stalled.signals.map(signal => signal.aborted), direct ? [false, false] : [false]);
    await stalled.advance(3000);
    assert.deepEqual(stalled.signals.map(signal => signal.aborted), direct ? [true, true] : [true]);
    await rejected;
    stalled.run.window.__fetchImpl = () => Promise.resolve(new Response(null, {status:304}));
    assert.equal((await stalled.run.window.__cccListFetch(url, init, null, true)).status, 304);

    // Fetch continuations can run before overdue timers after a browser stall.
    for (const hedge of direct ? [false, true] : [false]) {
      const late = setup(direct);
      let signal, deliver;
      const delayed = (_, options) => {
        signal = options.signal;
        return new Promise(resolve => { deliver = resolve; });
      };
      if (!hedge) late.run.window.__fetchImpl = delayed;
      const poll = late.run.window.__cccListFetch(url, init, delayed, true);
      if (hedge) await late.advance(1500);
      late.delayTimersUntil(4330);
      deliver(new Response('slow body'));
      await assert.rejects(poll, error => {
        assert.equal(error.name, 'ArchivePollTimeout');
        assert.equal(error._cccDirectLeg.ms, 4330);
        return true;
      });
      assert.equal(signal.aborted, true);
      assert.ok(late.signals.every(other => other.aborted));
    }

    // Timely headers let the dashboard finish buffering the body.
    const downloading = setup(direct);
    let request, finish;
    const body = downloading.run.window.__cccListFetch(url, init, (_, options) => {
      request = options;
      return new Promise(resolve => { finish = resolve; });
    }, true);
    await downloading.advance(2800);
    const response = new Response('{"conversations":[]}', {status:200});
    request.cccOnHeaders(response);
    await downloading.advance(4000);
    assert.equal(request.signal.aborted, false);
    finish(response);
    assert.deepEqual(await (await body).json(), {conversations:[]});
  }
});

test('cached sidebar refresh races one backup when the dashboard returns no headers', async () => {
  const run = start({search:'?ccc_app=demo'});
  const url = '/api/conversations/list?window=1d&since=token';
  const headers = {'If-None-Match': '"sidebar"'};
  const requests = [];
  const response = new Response(null, {status:304});
  const read = run.window.__cccListFetch(url, {headers}, (target, init) => {
    requests.push({target, init});
    if (requests.length === 2) return Promise.resolve(response);
    return new Promise((_, reject) => {
      init.signal.addEventListener('abort', () => reject(init.signal.reason));
    });
  }, false, true);

  assert.equal(requests.length, 1);
  run.timers[0]();
  assert.equal(await read, response);
  assert.deepEqual(requests.map(r => r.target), [url, url]);
  assert.deepEqual(requests.map(r => r.init.headers), [headers, headers]);
  assert.deepEqual(requests.map(r => r.init.signal.aborted), [true, false]);
  assert.equal(response._cccDirectLeg.dashboard_backup_won, true);
});

test('a delayed reader refresh races the dashboard only for a validated bounded window', async () => {
  const setup = () => {
    const scheduled = new Map();
    const run = start({search:'?ccc_app=demo', clock:{
      setTimeout(fn, ms) {
        const id = Symbol();
        scheduled.set(id, {fn, ms});
        return id;
      },
      clearTimeout: id => scheduled.delete(id),
    }});
    run.window.location = {protocol:'https:', hostname:'box.example', origin:'https://box.example'};
    run.window.__CCC_LIST_READER_PORT__ = 18091;
    return {run, scheduled};
  };
  const headers = {'If-None-Match': '"sidebar"'};
  const url = '/api/conversations/list?window=7d&since=token';
  const {run, scheduled} = setup();
  const response = new Response(null, {status:304});
  run.window.__fetchImpl = (_, init) => new Promise((_, reject) => {
    init.signal.addEventListener('abort', () => reject(init.signal.reason), {once:true});
  });
  const dashboards = [];
  const read = run.window.__cccListFetch(url, {headers}, (target, init) => {
    dashboards.push({target, headers:init.headers});
    return Promise.resolve(response);
  }, false, true);
  const [timerId, timer] = [...scheduled][0];
  assert.equal(timer.ms, 600);
  assert.equal(dashboards.length, 0);
  scheduled.delete(timerId);
  timer.fn();
  assert.equal(await read, response);
  assert.equal(response._cccDirectLeg.winner, 'dashboard');
  assert.equal(run.reads[0].init.signal.aborted, true);
  assert.deepEqual(dashboards, [{target:url, headers}]);
  assert.equal(scheduled.size, 0);

  run.window.__fetchImpl = () => Promise.resolve(new Response(null, {status:304}));
  assert.equal((await run.window.__cccListFetch(url, {headers}, null, false, true))._cccDirectLeg.winner, 'direct');
  assert.equal(scheduled.size, 0, 'usable headers prevent a backup');

  for (const [target, cached] of [[url, false], [url.replace('7d', 'all'), true], [url.split('&')[0], true]]) {
    const ordinary = setup();
    const controller = new AbortController();
    ordinary.run.window.__fetchImpl = (_, init) => new Promise((_, reject) => {
      init.signal.addEventListener('abort', () => reject(init.signal.reason), {once:true});
    });
    const result = ordinary.run.window.__cccListFetch(target, {headers, signal:controller.signal}, null, false, cached);
    assert.equal([...ordinary.scheduled.values()][0].ms, 2000);
    controller.abort();
    await assert.rejects(result, {name:'AbortError'});
  }
});

test('cached sidebar refresh keeps a download with headers and honors caller aborts', async () => {
  const run = start({search:'?ccc_app=demo'});
  const url = '/api/conversations/list?window=1d&since=token';
  const controller = new AbortController();
  const response = new Response('[]');
  let requests = 0;
  let finish;
  const read = run.window.__cccListFetch(url, {signal:controller.signal}, (target, init) => {
    requests++;
    init.cccOnHeaders(response);
    return new Promise((resolve, reject) => {
      finish = resolve;
      init.signal.addEventListener('abort', () => reject(init.signal.reason));
    });
  }, false, true);
  assert.deepEqual(run.cleared, [1], 'headers stop the backup timer while the body downloads');
  finish(response);
  assert.equal(await read, response);
  assert.equal(requests, 1);
  assert.equal(response._cccDirectLeg.dashboard_backup_won, undefined);

  const aborted = run.window.__cccListFetch(url, {signal:controller.signal}, (target, init) => {
    requests++;
    return new Promise((_, reject) => init.signal.addEventListener('abort', () => reject(init.signal.reason)));
  }, false, true);
  controller.abort();
  await assert.rejects(aborted, {name:'AbortError'});
  assert.equal(requests, 2, 'aborts do not start a backup');
});

test('cached sidebar refresh retries a network error and reports it if the backup fails', async () => {
  const url = '/api/conversations/list?window=1d&since=token';
  for (const status of [304, 502]) {
    const run = start({search:'?ccc_app=demo'});
    const originalError = new TypeError('Load failed');
    let requests = 0;
    const read = run.window.__cccListFetch(url, {}, async () => {
      if (++requests === 1) throw originalError;
      return new Response(null, {status});
    }, false, true);
    if (status === 304) assert.equal((await read).status, 304);
    else await assert.rejects(read, error => error === originalError && error._cccDirectLeg.end === 'dashboard-error');
    assert.equal(requests, 2, 'one retry without waiting for the timer');
  }
});

test('dash_boot sets aside time an app covered the dashboard (CCC-751)',async()=>{
  const loader=functions(['_decodeArchiveRowLayouts','_perfListDirect','_sendDashBoot','loadArchiveAll','_perfActiveElapsed']);
  // [covered spans, still covered since, hidden spans] -> [ms, covered_ms, hidden_ms, app_open]
  const cases=[
    [[[0,3419000]],null,[],[398,3419000,undefined,undefined]],
    [[],0,[],[0,3419398,undefined,true]],
    [[[1000,201000]],null,[[150000,250000]],[3170398,149000,100000,undefined]],
    [[],null,[],[3419398,undefined,undefined,undefined]]];
  for(const [segs,since,hidden,[ms,coveredMs,hiddenMs,appOpen]] of cases){
    const events=[];
    const response={ok:true,status:200,headers:{get:()=>null},json:async()=>({conversations:[{id:'one'}]})};
    const state={_archiveAllInflight:new Map(),_archiveAllEtag:new Map(),_archiveAllData:new Map(),
      _archiveAllDelta:new Map(),_archiveBootstrapConsumed:true,ARCHIVE_ALL_FETCH_TIMEOUT_MS:45000,
      _perfHiddenSegs:hidden,_perfHiddenSince:null,_perfCoveredSegs:segs,_perfCoveredSince:since};
    const win={__cccPerfRow(){},location:{search:''}};
    win.top=win;
    let calls=0;
    const context={sharedState:state,window:win,navigator:{userAgent:'Mozilla/5.0 (X11; Linux x86_64)'},
      performance:{now:()=>calls++===0?3419398:3419500,getEntriesByType:()=>[]},
      URLSearchParams,AbortController,setTimeout:()=>0,clearTimeout(){},
      _archiveWindow:()=> 'all',_clientLog(){},_perfLongTaskMs:()=>0,_convResourceTiming:()=>null,
      _perfEvent:(kind,ms,extra)=>events.push({kind,ms,...extra}),
      backgroundApiFetch:async()=>response};
    vm.createContext(context); vm.runInContext(loader,context);
    await context.loadArchiveAll({});
    const boot=events.find(e=>e.kind==='dash_boot');
    assert.equal(boot.ms,ms,JSON.stringify(segs)+since);
    assert.equal(boot.detail.wall_ms,3419398);
    assert.equal(boot.detail.covered_ms,coveredMs);
    assert.equal(boot.detail.hidden_ms,hiddenMs);
    assert.equal(boot.detail.app_open,appOpen);
  }
});
