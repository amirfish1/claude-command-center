const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('static/app-kit.js', 'utf8');
const start = source.indexOf("  var AGENT_KEY =");
const end = source.indexOf('  // Freezes:', start);
assert.ok(start > 0 && end > start);

function harness({ hidden = false, brokenAgent = false, waitFrom, parentOrigin, webdriver = false } = {}) {
  const beacons = [], events = [];
  const nav = { startTime: 0, requestStart: 5.4, responseStart: 30.6,
    responseEnd: 50, domInteractive: 110, duration: 0, name: 'private-navigation' };
  const resource = (name, startTime, responseEnd) => ({ name, startTime, responseEnd,
    requestStart: startTime + 2, responseStart: responseEnd - 10, duration: responseEnd - startTime });
  const performance = (resources) => ({ now: () => 1600, timeOrigin: 100000,
    getEntriesByType: type => type === 'navigation' ? [nav] : resources });
  const origin = 'http://localhost:8090';
  const agent = { performance: performance([
    resource(origin + '/static/app.js?secret=never-report', 50, 300),
    resource(origin + '/api/conversations/session-1?tail=200&private=value', 500, 900),
    resource(origin + '/api/conversations/other-session?tail=200', 500, 1000),
    resource('https://other.example/static/app.js', 10, 400),
  ]) };
  agent.performance.timeOrigin += 100;
  if (brokenAgent) Object.defineProperty(agent, 'performance', { get() { throw Error('denied'); } });
  const ctx = {
    APP: 'example', thumb: false, drawer: false, agentId: 'session-1', frameFor: { 'session-1': { contentWindow: agent } },
    performance: performance([resource(origin + '/static/app-kit.js', 30, 80)]),
    document: { hidden, addEventListener() {} },
    location: { origin, href: origin + '/view/example' },
    URL, Number, Math, Date,
    CustomEvent: function (type, init) { this.type = type; this.detail = init.detail; },
    fetch: (url, init) => { beacons.push(JSON.parse(init.body)); return Promise.resolve({}); },
    // Beacons read navigator.webdriver (32c24588); a missing global throws
    // inside the send's try and silently drops the beacon.
    navigator: { webdriver },
  };
  ctx.window = ctx;
  ctx.parent = ctx;
  if (waitFrom !== undefined) {
    // Framed by the dashboard, whose page began before this one.
    ctx.frameElement = { hidden: false, dataset: { waitFrom } };
    ctx.parent = { performance: { timeOrigin: parentOrigin }, postMessage() {} };
  }
  ctx.dispatchEvent = event => events.push(event);
  vm.createContext(ctx);
  vm.runInContext(source.slice(start, end), ctx);
  return { ctx, beacons, events };
}

test('readiness waits for both content and agent and retains their original clocks', () => {
  const { ctx, beacons } = harness();
  ctx.noteContent({ ms: 200, cached: true });
  assert.equal(beacons.length, 0);
  vm.runInContext("ready.agent = 'yes'; ready.agentStart = 100; ready.agentAt = 1600; sendReady(); sendReady();", ctx);
  assert.equal(beacons.length, 1);
  const event = beacons[0];
  assert.equal(event.ms, 200);
  assert.equal(event.detail.ready_on, 'agent_open');
  assert.equal(event.detail.full_ms, 1600);
  assert.equal(event.detail.content_ms, 200);
  assert.equal(event.detail.agent_ms, 1600);
  assert.equal(event.detail.agent_start_ms, 100);
  assert.equal(event.detail.cached, true);
  assert.equal(event.detail.agent_timing.resources[1].responseEnd, 900);
  assert.equal(event.detail.page_timing.navigation.responseStart, 31);
  assert.equal(event.detail.agent_timing.origin_offset_ms, 100);
  assert.ok(event.detail.load_id);
  assert.equal(event.automated, false);
});

test('a late pane opening sets usable time but the beacon waits for the conversation', () => {
  const { ctx, beacons } = harness();
  vm.runInContext("ready.agent = 'yes'; ready.agentStart = 500; noteContent({ms: 200});", ctx);
  assert.equal(beacons.length, 0);
  vm.runInContext("ready.agentAt = 1600; sendReady();", ctx);
  assert.equal(beacons.length, 1);
  assert.equal(beacons[0].ms, 500);
  assert.equal(beacons[0].detail.full_ms, 1600);
});

test('scripted browsers mark their ready beacon as automated', () => {
  const { ctx, beacons } = harness({ webdriver: true });
  vm.runInContext("ready.agent = 'yes'; ready.agentAt = 1600; noteContent({ms: 200});", ctx);
  assert.equal(beacons.length, 1);
  assert.equal(beacons[0].automated, true);
});

test('attribution allowlists resource categories and omits URLs and session identifiers', () => {
  const { ctx, beacons } = harness();
  vm.runInContext("ready.agent = 'yes'; ready.agentAt = 1600; noteContent({ms: 200});", ctx);
  const detail = beacons[0].detail;
  assert.deepEqual(detail.agent_timing.resources.map(r => r.kind), ['dashboard_script', 'conversation']);
  const serialized = JSON.stringify(detail);
  for (const privateValue of ['secret', 'session-1', 'other-session', 'private', 'localhost', 'other.example']) {
    assert.equal(serialized.includes(privateValue), false, privateValue);
  }
});

test('missing or inaccessible timing APIs never prevent the existing ready beacon', () => {
  const { ctx, beacons } = harness({ brokenAgent: true });
  vm.runInContext("ready.agent = 'yes'; ready.agentAt = 1600; noteContent({ms: 200});", ctx);
  assert.equal(beacons.length, 1);
  assert.equal(beacons[0].detail.agent_timing, null);
});

test('apps without agents still finish with no invented agent timing', () => {
  const { ctx, beacons } = harness();
  vm.runInContext("ready.agent = 'none'; noteContent({ms: 200});", ctx);
  assert.equal(beacons[0].ms, 200);
  assert.equal(beacons[0].detail.agent_timing, null);
  assert.equal(beacons[0].detail.agent_start_ms, null);
});

test('background loads remain excluded and timing resources are bounded', () => {
  const { ctx, beacons, events } = harness({ hidden: true });
  vm.runInContext("ready.agent = 'none'; noteContent({ms: 200});", ctx);
  assert.equal(beacons.length, 0);
  assert.equal(events.length, 1);
  const entry = { name: 'http://localhost:8090/static/app.js', duration: Infinity,
    serverTiming: [{ name: 'app', duration: 120 }, { name: 'private-server-path', duration: 12 }] };
  const timing = ctx.timingSnapshot({ performance: { getEntriesByType: type => type === 'navigation' ? [] : Array(20).fill(entry) } }, '');
  assert.equal(timing.resources.length, 8);
  assert.equal('duration' in timing.resources[0], false);
  assert.equal(timing.resources[0].server.app, 120);
  assert.equal(Object.keys(timing.resources[0].server).length, 1);
});

test('critical styles and agent boot retain bounded transport and server attribution', () => {
  const { ctx } = harness();
  const entries = [
    { name: 'http://localhost:8090/static/app.css?v=private', nextHopProtocol: 'h2',
      encodedBodySize: 300000, decodedBodySize: 1400000,
      serverTiming: [{name: 'app', duration: 60}, {name: 'cpu', duration: 20}] },
    { name: 'http://localhost:8090/static/conversation-base.css?v=private',
      encodedBodySize: 160000, decodedBodySize: 1200000 },
    { name: 'http://localhost:8090/static/app-embed-boot.js', nextHopProtocol: 'private-protocol' },
    { name: 'http://localhost:8090/static/unrelated-private-file.js' },
  ];
  const result = ctx.timingSnapshot({ performance: {
    getEntriesByType: type => type === 'resource' ? entries : [],
  } }, '');
  assert.deepEqual(Array.from(result.resources, r => r.kind), ['dashboard_style', 'dashboard_style', 'agent_boot']);
  assert.equal(result.resources[0].protocol, 'h2');
  assert.equal(result.resources[0].encodedBodySize, 300000);
  assert.equal(result.resources[0].decodedBodySize, 1400000);
  assert.deepEqual({...result.resources[0].server}, {app: 60, cpu: 20});
  assert.equal(result.resources[1].encodedBodySize, 160000);
  assert.equal('protocol' in result.resources[2], false);
  assert.equal(JSON.stringify(result).includes('private'), false);
});

test('navigation keeps reader build and encoding clocks without arbitrary server metadata', () => {
  const { ctx } = harness();
  const entry = { serverTiming: [
    {name: 'page_build', duration: 120.4}, {name: 'page_build_cpu', duration: 21.2},
    {name: 'page_encode', duration: 8.6}, {name: 'page_encode_cpu', duration: 7.8},
    {name: 'private-path', duration: 4}, {name: 'cpu', duration: NaN},
  ] };
  const result = ctx.timingSnapshot({ performance: {
    getEntriesByType: type => type === 'navigation' ? [entry] : [],
  } }, '');
  assert.deepEqual({...result.navigation.server}, {
    page_build: 120, page_build_cpu: 21, page_encode: 9, page_encode_cpu: 8,
  });
});

test('a link to an open app counts the dashboard page that loaded first', () => {
  // The dashboard page was requested 300 ms before this app page began.
  const { ctx, beacons } = harness({ waitFrom: '0', parentOrigin: 100000 - 300 });
  assert.equal(ctx.frameElement.dataset.waitFrom, undefined, 'the lead is read once');
  ctx.noteContent({ ms: 200, cached: false });
  vm.runInContext("ready.agent = 'yes'; ready.agentAt = 700; sendReady();", ctx);
  assert.equal(beacons[0].ms, 1000);
  assert.equal(beacons[0].detail.shell_lead_ms, 300);
  assert.equal(beacons[0].detail.agent_ms, 700, 'parts stay on the app page clock');
  assert.equal(beacons[0].detail.content_ms, 200);
});

test('a tap in the rail counts from the tap, not from the dashboard page', () => {
  // Dashboard open for 90 s; tapped 40 ms before this app page began.
  const { ctx, beacons } = harness({ waitFrom: '90000', parentOrigin: 100000 - 90040 });
  ctx.noteContent({ ms: 200, cached: false });
  vm.runInContext("ready.agent = 'none'; sendReady();", ctx);
  assert.equal(beacons[0].ms, 240);
  assert.equal(beacons[0].detail.shell_lead_ms, 40);
});

test('no lead without a dashboard note, or when the note is implausible', () => {
  for (const options of [{}, { waitFrom: '0', parentOrigin: 100000 - 600000 }, { waitFrom: 'x', parentOrigin: 99000 }]) {
    const { ctx, beacons } = harness(options);
    ctx.noteContent({ ms: 200, cached: false });
    vm.runInContext("ready.agent = 'none'; sendReady();", ctx);
    assert.equal(beacons[0].ms, 200);
    assert.equal(beacons[0].detail.shell_lead_ms, 0);
  }
});

function freezeHarness(supported) {
  const from = source.indexOf('  // Freezes:'), to = source.indexOf('  if (window.cccAppContentReady)', from);
  assert.ok(from > 0 && to > from);
  const beacons = [], observers = {};
  let now = 1000, wallNow = 5000, tick;
  class PerformanceObserver {
    constructor(callback) { this.callback = callback; this.pending = []; }
    observe({ type }) { observers[type] = this; }
    takeRecords() { return this.pending.splice(0); }
  }
  PerformanceObserver.supportedEntryTypes = supported;
  const ctx = {
    APP: 'example', thumb: false, drawer: false, parked: () => false, Math, String,
    performance: { now: () => now }, Date: { now: () => wallNow },
    document: { hidden: false, hasFocus: () => true, addEventListener() {} },
    navigator: { webdriver: false },
    setInterval: fn => { tick = fn; }, setTimeout: fn => fn(),
    fetch: (url, init) => { beacons.push(JSON.parse(init.body)); return Promise.resolve({}); },
    PerformanceObserver,
  };
  ctx.window = ctx;
  ctx.parent = ctx;
  vm.createContext(ctx);
  vm.runInContext(source.slice(from, to), ctx);
  // slept = wall-clock time that passed while the page clock stood still.
  return { beacons, observers, lateTick(ms, slept = 0) { now += 250 + ms; wallNow += 250 + ms + slept; tick(); } };
}

test('a freeze report says how much of the gap the thread was busy', () => {
  const h = freezeHarness(['longtask', 'long-animation-frame']);
  h.observers.longtask.pending.push({ startTime: 1100, duration: 2000, name: 'same-origin-descendant' });
  h.observers['long-animation-frame'].pending.push({ startTime: 1100, duration: 2100, scripts: [
    { duration: 1900, sourceURL: 'http://x/static/conversation-app.js?v=private', sourceFunctionName: 'render' }] });
  h.lateTick(3000);
  const { detail } = h.beacons[0];
  assert.equal(detail.busy_ms, 2100);
  assert.equal(detail.in_pane, true);
  assert.equal(detail.script, 'conversation-app.js:render');
  assert.equal(detail.observer, 'longtask,long-animation-frame');
});

test('an idle gap reads as zero busy time, and an unsupported browser as unknown', () => {
  const idle = freezeHarness(['longtask']);
  idle.lateTick(3000);
  assert.equal(idle.beacons[0].detail.busy_ms, 0);
  const none = freezeHarness([]);
  none.lateTick(3000);
  assert.equal(none.beacons[0].detail.busy_ms, null);
  assert.equal(none.beacons[0].detail.observer, 'none');
});

test('a freeze report carries the wall-clock gap; a long sleep is not a freeze', () => {
  const h = freezeHarness(['longtask']);
  h.lateTick(3000);
  assert.equal(h.beacons[0].detail.wall_ms, 3000);
  // The page clock moved 3 s but the wall clock 2 minutes: the machine slept.
  h.lateTick(3000, 120000);
  assert.equal(h.beacons.length, 1);
  h.lateTick(2000);
  assert.equal(h.beacons[1].detail.wall_ms, 2000, 'the clock re-bases after a sleep');
});
