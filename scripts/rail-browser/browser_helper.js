// Remote-rendered browser for the status-rail preview pane.
//
// Spawned on demand by server.py (ccc_server/rail_browser.py). Speaks plain
// HTTP on 127.0.0.1 so the stdlib-only dashboard server can proxy it without
// a websocket dependency. Owns ONE headless Chromium page and POSTs input
// events to /input.
//
// Frames come from CDP Page.startScreencast, so Chromium pushes a JPEG when
// the compositor repaints (no screenshot polling). We ack every frame to
// Chromium immediately and keep only the newest one; a client long-polls
// /frame?after=<seq> and gets the newest frame as soon as one is newer than
// the one it has. A slow client therefore skips stale frames instead of
// queueing them. After ~250ms with no repaint we publish one sharper still.
//
// Lifecycle: writes a state file (port + pid) to
// ~/.claude/command-center/rail-browser.json on listen, removes it on exit,
// and self-exits after IDLE_MS without a request.

'use strict';

const http = require('http');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { randomUUID } = require('node:crypto');
const puppeteer = require('../../require-puppeteer.js');
const { findChromePath } = require('../../puppeteer-browser-config.js');

const STATE_DIR = path.join(os.homedir(), '.claude', 'command-center');
const STATE_FILE = path.join(STATE_DIR, 'rail-browser.json');
const IDLE_MS = 10 * 60 * 1000;
const LIVE_JPEG_QUALITY = 70;   // screencast frames during interaction
const IDLE_JPEG_QUALITY = 88;   // one sharper frame once the page settles
const IDLE_SHARPEN_MS = 250;
const FRAME_WAIT_MAX_MS = 20000; // long-poll cap; client simply re-asks
const MAX_BODY = 64 * 1024;

let browser = null;
let page = null;
let cdp = null;           // CDPSession driving the screencast
let screencastSize = '';  // "WxH" the active screencast was started with
let lastFrame = null;     // Buffer
let frameSeq = 0;
let frameWaiters = [];    // pending long-poll resolvers
let sharpenTimer = null;
let sharpening = false;   // Page.captureScreenshot in flight
let echoUntil = 0;        // ignore repaint echoes of the sharp capture until
let lastRequestAt = Date.now();
let shuttingDown = false;
let captureWarned = false;
let inputChain = Promise.resolve(); // keeps forwarded input in order
let previewId = null;
let lifecycle = Promise.resolve();

function changePreview(operation) {
  const next = lifecycle.then(operation);
  lifecycle = next.catch(() => {});
  return next;
}

async function closePreview() {
  previewId = null;
  const current = browser;
  if (sharpenTimer) clearTimeout(sharpenTimer);
  sharpenTimer = null;
  cdp = null;
  if (current) await current.close().catch(() => {});
  browser = page = lastFrame = null;
  screencastSize = '';
  sharpening = false;
  echoUntil = 0;
}

function touch() {
  lastRequestAt = Date.now();
}

function stateRemove() {
  try { fs.unlinkSync(STATE_FILE); } catch (_) {}
}

async function ensurePage(width, height) {
  const w = Math.max(200, Math.min(1920, Math.round(width || 900)));
  const h = Math.max(200, Math.min(1600, Math.round(height || 700)));
  if (!browser) {
    // --no-sandbox matches every other puppeteer caller in this repo
    // (AppArmor hosts); the helper is loopback-only with an ephemeral profile.
    browser = await puppeteer.launch({
      executablePath: findChromePath() || undefined,
      args: ['--no-sandbox', '--disable-dev-shm-usage', '--mute-audio'],
    });
    browser.on('disconnected', () => { browser = null; page = null; });
  }
  // deviceScaleFactor 1: a Retina-sized frame is 4x the pixels to encode,
  // ship and decode for no visible gain in a side pane.
  if (!page || page.isClosed()) {
    page = await browser.newPage();
    await page.setViewport({ width: w, height: h, deviceScaleFactor: 1 });
    cdp = null;
    screencastSize = '';
  } else {
    const vp = page.viewport();
    if (!vp || vp.width !== w || vp.height !== h) {
      await page.setViewport({ width: w, height: h, deviceScaleFactor: 1 });
    }
  }
  await startScreencast(w, h);
  return page;
}

function logCaptureError(e) {
  if (captureWarned) return;
  captureWarned = true;
  process.stderr.write('[rail-browser] capture error: ' + String(e && e.message || e) + '\n');
}

function publishFrame(buf) {
  if (!buf || !buf.length) return;
  lastFrame = buf;
  frameSeq += 1;
  const waiters = frameWaiters;
  frameWaiters = [];
  for (const w of waiters) w();
}

function scheduleSharpen() {
  if (sharpenTimer) clearTimeout(sharpenTimer);
  sharpenTimer = setTimeout(async () => {
    sharpenTimer = null;
    if (!cdp || !page || page.isClosed()) return;
    const cast = cdp;
    sharpening = true;
    try {
      const r = await cast.send('Page.captureScreenshot', {
        format: 'jpeg', quality: IDLE_JPEG_QUALITY, optimizeForSpeed: true,
      });
      if (cast === cdp && r && r.data) publishFrame(Buffer.from(r.data, 'base64'));
    } catch (e) {
      if (cast === cdp) logCaptureError(e);
    } finally {
      if (cast === cdp) {
        sharpening = false;
        echoUntil = Date.now() + 150;
      }
    }
  }, IDLE_SHARPEN_MS);
}

async function startScreencast(w, h) {
  if (!page || page.isClosed()) return;
  const size = w + 'x' + h;
  if (cdp && screencastSize === size) return;
  try {
    if (!cdp) {
      const cast = cdp = await page.target().createCDPSession();
      cast.on('Page.screencastFrame', (ev) => {
        // Ack first so Chromium keeps producing; we only ever keep the newest.
        cast.send('Page.screencastFrameAck', { sessionId: ev.sessionId }).catch(() => {});
        if (cast !== cdp) return;
        // Capturing the sharp still makes Chromium repaint the same pixels,
        // and that echo can arrive before or just after the capture returns.
        // Publishing it would replace the sharp frame and, by rescheduling
        // the sharpen, loop at ~4 fps on an idle page. The capture itself is
        // at least as new as anything in that window.
        if (sharpening || Date.now() < echoUntil) return;
        publishFrame(Buffer.from(ev.data, 'base64'));
        scheduleSharpen();
      });
    } else {
      await cdp.send('Page.stopScreencast').catch(() => {});
    }
    await cdp.send('Page.startScreencast', {
      format: 'jpeg', quality: LIVE_JPEG_QUALITY, maxWidth: w, maxHeight: h, everyNthFrame: 1,
    });
    screencastSize = size;
  } catch (e) {
    logCaptureError(e);
  }
}

function waitForFrame(after, timeoutMs) {
  if (lastFrame && frameSeq > after) return Promise.resolve();
  return new Promise((resolve) => {
    let done = false;
    const finish = () => { if (!done) { done = true; clearTimeout(t); resolve(); } };
    const t = setTimeout(() => {
      frameWaiters = frameWaiters.filter((w) => w !== finish);
      finish();
    }, timeoutMs);
    frameWaiters.push(finish);
  });
}

async function dispatchInput(page, body) {
  const kind = String(body.kind || '');
  const x = Number(body.x) || 0;
  const y = Number(body.y) || 0;
  if (kind === 'click') {
    await page.mouse.click(x, y, { button: body.button === 'right' ? 'right' : 'left' });
  } else if (kind === 'move') {
    await page.mouse.move(x, y);
  } else if (kind === 'wheel') {
    await page.mouse.move(x, y);
    await page.mouse.wheel({ deltaX: Number(body.dx) || 0, deltaY: Number(body.dy) || 0 });
  } else if (kind === 'key') {
    const key = String(body.key || '');
    if (key) await page.keyboard.press(key);
  } else if (kind === 'type') {
    await page.keyboard.type(String(body.text || ''));
  } else if (kind === 'keydown' || kind === 'keyup') {
    const key = String(body.key || '');
    if (key) await page.keyboard[kind === 'keydown' ? 'down' : 'up'](key);
  }
}
const INPUT_KINDS = new Set(['click', 'move', 'wheel', 'key', 'type', 'keydown', 'keyup']);

function readBody(req) {
  return new Promise((resolve, reject) => {
    let size = 0;
    const chunks = [];
    req.on('data', (c) => {
      size += c.length;
      if (size > MAX_BODY) { reject(new Error('body too large')); req.destroy(); return; }
      chunks.push(c);
    });
    req.on('end', () => {
      try { resolve(chunks.length ? JSON.parse(Buffer.concat(chunks).toString('utf8')) : {}); }
      catch (e) { reject(e); }
    });
    req.on('error', reject);
  });
}

function sendJson(res, status, obj) {
  const body = Buffer.from(JSON.stringify(obj));
  res.writeHead(status, { 'Content-Type': 'application/json', 'Content-Length': body.length });
  res.end(body);
}

async function statusPayload() {
  let title = '';
  let url = '';
  try {
    if (page && !page.isClosed()) { title = await page.title(); url = page.url(); }
  } catch (_) {}
  return { ok: true, ready: Boolean(page && !page.isClosed()), url, title, seq: frameSeq };
}

const server = http.createServer(async (req, res) => {
  touch();
  const u = new URL(req.url, 'http://127.0.0.1');
  const p = u.pathname.replace(/\/+$/, '') || '/';
  try {
    if (req.method === 'GET' && p === '/status') {
      sendJson(res, 200, await statusPayload());
      return;
    }
    if (req.method === 'GET' && p === '/frame') {
      // ?after=<seq>: hold the request until a newer frame exists (long-poll).
      // Without it, answer at once with whatever we have (legacy behaviour).
      const after = Number(u.searchParams.get('after'));
      if (Number.isFinite(after) && u.searchParams.has('after')) {
        const wait = Math.max(0, Math.min(FRAME_WAIT_MAX_MS, Number(u.searchParams.get('wait')) || FRAME_WAIT_MAX_MS));
        let gone = false;
        req.on('close', () => { gone = true; });
        await waitForFrame(after, wait);
        if (gone) return;
        if (frameSeq <= after) { touch(); res.writeHead(204, { 'X-Frame-Seq': String(frameSeq) }).end(); return; }
      }
      if (!lastFrame) { res.writeHead(204).end(); return; }
      res.writeHead(200, {
        'Content-Type': 'image/jpeg',
        'Content-Length': lastFrame.length,
        'Cache-Control': 'no-store',
        'X-Frame-Seq': String(frameSeq),
      });
      res.end(lastFrame);
      return;
    }
    if (req.method !== 'POST') { sendJson(res, 405, { ok: false, error: 'method' }); return; }
    const body = await readBody(req);
    const ownsPreview = () => !body.preview_id || body.preview_id === previewId;

    if (p === '/open' || p === '/nav') {
      const url = String(body.url || '');
      const payload = await changePreview(async () => {
        const pg = await ensurePage(body.width, body.height);
        await pg.goto(url, { waitUntil: 'domcontentloaded', timeout: 30000 }).catch((e) => {
          // A navigation timeout can still leave a page to render.
          if (!/timeout/i.test(String(e))) throw e;
        });
        if (p === '/open') previewId = randomUUID();
        return { ...await statusPayload(), preview_id: previewId };
      });
      sendJson(res, 200, payload);
      return;
    }
    if (p === '/close' && body.preview_id) {
      // Cleanup for a replaced pane can arrive after the next open. Scope it
      // to the preview it belongs to, including across helper restarts.
      await changePreview(() => body.preview_id === previewId ? closePreview() : undefined);
      sendJson(res, 200, { ok: true });
      return;
    }
    if (!ownsPreview()) {
      sendJson(res, 409, { ok: false, error: 'preview is no longer active' });
      return;
    }
    if (p === '/back' || p === '/forward' || p === '/reload') {
      if (!page || page.isClosed()) { sendJson(res, 409, { ok: false, error: 'no page' }); return; }
      if (p === '/back') await page.goBack({ waitUntil: 'domcontentloaded', timeout: 15000 }).catch(() => {});
      else if (p === '/forward') await page.goForward({ waitUntil: 'domcontentloaded', timeout: 15000 }).catch(() => {});
      else await page.reload({ waitUntil: 'domcontentloaded', timeout: 15000 }).catch(() => {});
      sendJson(res, 200, await statusPayload());
      return;
    }
    if (p === '/resize') {
      const payload = await changePreview(async () => {
        if (!ownsPreview()) return null;
        await ensurePage(body.width, body.height);
        return statusPayload();
      });
      sendJson(res, payload ? 200 : 409, payload || { ok: false, error: 'preview is no longer active' });
      return;
    }
    if (p === '/input') {
      if (!page || page.isClosed()) { sendJson(res, 409, { ok: false, error: 'no page' }); return; }
      if (!INPUT_KINDS.has(String(body.kind || ''))) {
        sendJson(res, 400, { ok: false, error: 'unknown input kind' });
        return;
      }
      // Queue in order and acknowledge immediately: the visual result arrives
      // through the screencast, so the client never waits on a round-trip.
      inputChain = inputChain.then(() => {
        if (page && ownsPreview()) return dispatchInput(page, body);
      }).catch((e) => logCaptureError(e));
      sendJson(res, 200, { ok: true, seq: frameSeq });
      return;
    }
    if (p === '/close') {
      sendJson(res, 200, { ok: true });
      shutdown();
      return;
    }
    sendJson(res, 404, { ok: false, error: 'not found' });
  } catch (e) {
    sendJson(res, 500, { ok: false, error: String(e && e.message || e) });
  }
});

async function shutdown() {
  if (shuttingDown) return;
  shuttingDown = true;
  for (const w of frameWaiters) w();
  frameWaiters = [];
  try { if (browser) await browser.close(); } catch (_) {}
  stateRemove();
  setTimeout(() => process.exit(0), 100).unref();
}

setInterval(() => {
  if (Date.now() - lastRequestAt > IDLE_MS) shutdown();
}, 30000).unref();

process.on('SIGTERM', shutdown);
process.on('SIGINT', shutdown);
process.on('exit', stateRemove);

server.listen(0, '127.0.0.1', () => {
  const port = server.address().port;
  try {
    fs.mkdirSync(STATE_DIR, { recursive: true });
    fs.writeFileSync(STATE_FILE, JSON.stringify({ port, pid: process.pid, at: Date.now() }));
  } catch (_) {}
  process.stdout.write('rail-browser ready port=' + port + '\n');
});
