// Remote browser pane: the Open button rewrites loopback URLs to the host the
// dashboard was reached on, and the helper's screencast stream is
// event-driven (an idle page produces no frames, so the long-poll waits).
const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const http = require('node:http');
const { spawn } = require('node:child_process');

const views = fs.readFileSync(path.join(__dirname, '..', 'static', 'conversation-views.js'), 'utf8');

function reachableFn(hostname) {
  const start = views.indexOf('const _isLoopbackName');
  const end = views.indexOf('const $fileViewerOpenExt', start);
  assert.ok(start >= 0 && end > start, 'Open URL rewrite helper present');
  const src = views.slice(start, end);
  const window = { location: { hostname, href: `https://${hostname}/` } };
  return new Function('window', 'URL', `${src}; return _reachableFromThisDevice;`)(window, URL);
}

test('Open rewrites loopback hosts to the dashboard host and keeps the port', () => {
  const fn = reachableFn('ccc-host.example.ts.net');
  assert.equal(fn('http://127.0.0.1:3000/a?b=1#c'), 'http://ccc-host.example.ts.net:3000/a?b=1#c');
  assert.equal(fn('http://localhost:5173/'), 'http://ccc-host.example.ts.net:5173/');
  assert.equal(fn('https://example.com/x'), 'https://example.com/x');
});

test('Open leaves loopback URLs alone when the dashboard itself is on loopback', () => {
  const fn = reachableFn('127.0.0.1');
  assert.equal(fn('http://localhost:3000/'), 'http://localhost:3000/');
});

function req(port, method, p, body) {
  return new Promise((resolve, reject) => {
    const data = body ? Buffer.from(JSON.stringify(body)) : null;
    const r = http.request({ host: '127.0.0.1', port, method, path: p,
      headers: data ? { 'Content-Type': 'application/json', 'Content-Length': data.length } : {} }, (res) => {
      const chunks = [];
      res.on('data', (c) => chunks.push(c));
      res.on('end', () => resolve({ status: res.statusCode, headers: res.headers, body: Buffer.concat(chunks) }));
    });
    r.on('error', reject);
    if (data) r.write(data);
    r.end();
  });
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

test('helper streams on repaint, stays quiet when idle, and survives navigation', { timeout: 60000 }, async () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'rail-browser-test-'));
  fs.symlinkSync(path.join(os.homedir(), '.cache'), path.join(home, '.cache'));
  const helper = path.join(__dirname, '..', 'scripts', 'rail-browser', 'browser_helper.js');
  const child = spawn('node', [helper], { env: { ...process.env, HOME: home }, stdio: ['ignore', 'pipe', 'ignore'] });
  let port = 0;
  try {
    port = await new Promise((resolve, reject) => {
      child.stdout.on('data', (d) => { const m = /port=(\d+)/.exec(String(d)); if (m) resolve(Number(m[1])); });
      child.on('exit', () => reject(new Error('helper exited')));
    });
    const doc = (t) => 'data:text/html,' + encodeURIComponent(`<h1>${t}</h1>` + '<p>x</p>'.repeat(200));
    const firstOpen = await req(port, 'POST', '/open', { url: doc('one'), width: 640, height: 480 });
    const firstId = JSON.parse(firstOpen.body).preview_id;
    assert.ok(firstId, 'open identifies the preview it owns');
    const first = await req(port, 'GET', '/frame?after=-1&wait=5000');
    assert.equal(first.status, 200);
    assert.equal(first.headers['content-type'], 'image/jpeg');

    // Let the idle sharpen land, then an idle page must not produce frames
    // (the sharp capture's repaint echo used to loop at ~4 fps).
    await sleep(800);
    const idleSeq = JSON.parse((await req(port, 'GET', '/status')).body).seq;
    const idle = await req(port, 'GET', `/frame?after=${idleSeq}&wait=1200`);
    assert.equal(idle.status, 204, 'idle long-poll times out instead of returning a frame');

    // Input is acknowledged immediately and its repaint arrives via the stream.
    const t0 = Date.now();
    const ack = await req(port, 'POST', '/input', { kind: 'wheel', x: 100, y: 100, dx: 0, dy: 200 });
    assert.equal(ack.status, 200);
    const moved = await req(port, 'GET', `/frame?after=${idleSeq}&wait=5000`);
    assert.equal(moved.status, 200);
    assert.ok(Date.now() - t0 < 1000, `repaint arrived in ${Date.now() - t0} ms`);

    const navSeq = Number(moved.headers['x-frame-seq']);
    await req(port, 'POST', '/nav', { url: doc('two') });
    const afterNav = await req(port, 'GET', `/frame?after=${navSeq}&wait=5000`);
    assert.equal(afterNav.status, 200, 'screencast keeps streaming after navigation');

    // The old rail disposes of its stream after a second link finishes opening.
    const nextUrl = doc('replacement');
    const nextOpen = await req(port, 'POST', '/open', { url: nextUrl });
    const nextId = JSON.parse(nextOpen.body).preview_id;
    assert.ok(nextId && nextId !== firstId);
    await req(port, 'POST', '/close', { preview_id: firstId });
    let status = JSON.parse((await req(port, 'GET', '/status')).body);
    assert.equal(status.url, nextUrl, 'old cleanup leaves the replacement page open');
    assert.equal((await req(port, 'POST', '/resize', { preview_id: firstId })).status, 409);

    const close = req(port, 'POST', '/close', { preview_id: nextId });
    const reopen = req(port, 'POST', '/open', { url: doc('reopened') });
    assert.equal((await close).status, 200);
    assert.equal((await reopen).status, 200);
    status = JSON.parse((await req(port, 'GET', '/status')).body);
    assert.equal(status.url, doc('reopened'), 'closing and reopening do not race');
  } finally {
    if (port) await req(port, 'POST', '/close', {}).catch(() => {});
    child.kill();
  }
});
