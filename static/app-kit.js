// Copyright (c) 2026 Amir Fish. All rights reserved.
// SPDX-License-Identifier: FSL-1.1-MIT
//
// App kit: gives a user app (/view/<id>) the standard app shell.
//
//   <script src="/static/app-kit.js" data-app="my-app" defer></script>
//
// It adds two things to the page:
//   1. The app's one builder agent in a resizable pane on the right
//      (started on first use; the session stays loaded).
//      If app.json lists "suggestions", they show above the agent as chips:
//      things you can ask for. Clicking one puts it in the message box.
//   2. A Routines section: one card per routine in app.json with its
//      schedule, last result, an on/off switch and "Run now". Click a card
//      for its last runs, to edit it or delete it. The last card asks the
//      agent to build a new routine.
//
// Mark the page's own content with data-ccc-content (default: <main>) and,
// optionally, where the routine cards go with data-ccc-routines. A page with
// neither has its body's own elements wrapped, and then shows routine cards
// only where it marks data-ccc-routines.
// The server adds this tag to every user app page that lacks it.
//
// data-layout="drawer" leaves the page as it is and adds an Agent button that
// opens the same agent in a panel on the right (no routine cards). The server
// uses it for apps with "agent": false in app.json; CCC's own app pages and
// external-app frames carry it in their HTML.
//
// Load time. The kit reports how long the app took to be ready to use (its
// own content drawn and the agent pane open and loading in place) as the
// app_ready perf event, once the pane shows its conversation; full_ms is
// the wait until that conversation appeared. By default "content drawn" is the first frame after
// the page's HTML is parsed.
// A page that draws from data it fetches says when itself: add
// data-ready="event" to the script tag and, once drawn, run
//   window.cccAppContentReady = { ms: performance.now() };
//   window.dispatchEvent(new CustomEvent('ccc:app-ready', { detail: window.cccAppContentReady }));
// Loaded with #thumb (the Apps home preview) it skips the agent pane.
(function () {
  'use strict';
  var me = document.currentScript;
  var APP = me && me.dataset.app;
  if (!APP) return;
  // Conversation previews already have their own session next to the page.
  // Keep the app shell out of these frames at every width.
  if (window.frameElement?.hasAttribute('data-ccc-content-preview')) return;
  var workspacePreview = new URLSearchParams(location.search).get('workspace_preview') === APP;
  var thumb = location.hash === '#thumb';
  var drawer = me.dataset.layout === 'drawer';
  if (drawer && thumb) return;
  var $ = function (tag, cls, html) { var e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
  var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); };
  var api = function (path, body) {
    return fetch(path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : { cache: 'no-store' })
      .then(function (r) { return r.json().catch(function () { return { ok: false, error: 'HTTP ' + r.status }; }); })
      .catch(function (e) { return { ok: false, error: String(e.message || e) }; });
  };
  var rel = function (t) {
    var s = Math.abs(Date.now() / 1000 - t), f = t > Date.now() / 1000;
    var txt = s < 90 ? 'a minute' : s < 5400 ? Math.round(s / 60) + ' min' : s < 129600 ? Math.round(s / 3600) + ' h' : Math.round(s / 86400) + ' d';
    return f ? 'in ' + txt : txt + ' ago';
  };

  var css = [
    ':root{--k-bg:#0f1115;--k-panel:#161a21;--k-line:#2b323d;--k-text:#edf0f5;--k-muted:#a8b2c2;--k-accent:#80b9ff;--k-good:#8bd8ac;--k-bad:#ff8f8f;--k-tile:#1d232d}',
    '[data-theme="light"]{--k-bg:#f5f6f8;--k-panel:#fff;--k-line:#d9dee6;--k-text:#1a1f29;--k-muted:#5d6878;--k-accent:#1f6fd0;--k-good:#1c8a50;--k-bad:#c62828;--k-tile:#eef1f5}',
    '.ccck-shell{display:grid;grid-template-columns:minmax(0,1fr) 5px var(--ccck-w,36%);width:100%;max-width:none;height:100vh;color:var(--k-text)}',
    /* A page's body {max-width;margin:auto;padding} is for its document. Once the
       shell wraps that document, the same box would also shrink the agent pane
       and center the whole app in the window (CCC-888). A body class, not
       body:has(), so the dashboard's selector guard still holds. */
    'body.ccck-shell-open{max-width:none!important;width:auto!important;min-width:0!important;margin:0!important;padding:0!important}',
    '@media(min-width:901px){.ccck-shell{grid-template-columns:minmax(0,1fr) 5px min(var(--ccck-w,36%),75%)}.ccck-shell[data-conversation-side="left"]{grid-template-columns:min(var(--ccck-w,36%),75%) 5px minmax(0,1fr)}.ccck-shell[data-conversation-side="left"] .ccck-side{order:-2}.ccck-shell[data-conversation-side="left"] .ccck-grip{order:-1}}',
    '.ccck-content{min-width:0;overflow:auto;height:100vh}',
    '.ccck-wrapped{display:flex;flex-direction:column}.ccck-wrapped>iframe{flex:1;min-height:0}',
    '.ccck-grip{cursor:col-resize;background:var(--k-line);touch-action:none}.ccck-grip:hover,body.ccck-drag .ccck-grip{background:var(--k-accent)}',
    'body.ccck-drag iframe{pointer-events:none}body.ccck-drag{user-select:none;cursor:col-resize}',
    '.ccck-side{min-width:0;display:flex;flex-direction:column;background:var(--k-panel);height:100vh}',
    '.ccck-bar{display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:8px 12px;border-bottom:1px solid var(--k-line);font:600 13px/1.3 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}',
    '.ccck-bar .sp{flex:1}',
    '.ccck-btn{font:inherit;font-weight:500;font-size:13px;color:var(--k-text);background:none;border:1px solid var(--k-line);border-radius:8px;padding:5px 11px;cursor:pointer}',
    '.ccck-btn:hover{border-color:var(--k-accent)}.ccck-btn:disabled{opacity:.55;cursor:default}',
    '.ccck-btn.pri{background:var(--k-accent);border-color:var(--k-accent);color:var(--k-bg);font-weight:600}',
    '.ccck-frames{flex:1;min-height:0;position:relative}',
    '.ccck-frames iframe{position:absolute;inset:0;width:100%;height:100%;border:0}.ccck-frames iframe[hidden]{display:none}',
    '.ccck-hero{position:absolute;inset:0;z-index:1;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:12px;padding:24px;text-align:center;color:var(--k-muted);font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;background:var(--k-panel)}',
    '.ccck-suggestions{display:flex;justify-content:center;flex-wrap:wrap;gap:6px;max-width:100%}.ccck-suggestions button{max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.ccck-hero{overflow:auto;justify-content:safe center}',
    '.ccck-hero .big{font-size:46px}.ccck-hero[hidden]{display:none}',
    '.ccck-tips{display:flex;flex-wrap:wrap;align-items:center;gap:6px;padding:8px 12px;border-bottom:1px solid var(--k-line);font:13px/1.3 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;color:var(--k-muted)}',
    '.ccck-tip{font:inherit;color:var(--k-text);background:var(--k-tile);border:1px solid var(--k-line);border-radius:999px;padding:4px 11px;cursor:pointer}.ccck-tip:hover{border-color:var(--k-accent)}',
    '.ccck-modes{display:none}',
    '.ccck-picker{position:absolute;inset:0;display:flex;flex-direction:column;text-align:left;color:var(--k-text)}.ccck-picker .ccck-bar{padding:8px 12px}',
    '.ccck-q{margin:10px 12px 6px;font:inherit;color:var(--k-text);background:var(--k-bg);border:1px solid var(--k-line);border-radius:8px;padding:7px 10px}',
    '.ccck-picker .ccck-note{margin:0 12px}',
    '.ccck-picks{flex:1;min-height:0;overflow:auto;padding:4px 8px 12px}',
    '.ccck-picks-head{font-size:11px;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:var(--k-muted);padding:10px 8px 4px}',
    '.ccck-pick{display:flex;flex-direction:column;gap:2px;width:100%;text-align:left;font:inherit;color:var(--k-text);background:none;border:1px solid transparent;border-radius:8px;padding:7px 8px;cursor:pointer}',
    '.ccck-pick:hover,.ccck-pick[aria-current]{background:var(--k-tile);border-color:var(--k-line)}',
    '.ccck-pick .t{display:flex;gap:6px;align-items:center;font-size:13px}.ccck-pick .m{font-size:12px;color:var(--k-muted)}',
    '@media(max-width:900px){.ccck-shell{grid-template-columns:1fr;grid-template-rows:auto minmax(0,1fr)}.ccck-modes{display:flex;gap:6px;padding:8px 12px;border-bottom:1px solid var(--k-line);background:var(--k-panel)}.ccck-grip,.ccck-swap{display:none}.ccck-content,.ccck-side{height:auto;min-height:0}.ccck-shell[data-mode="app"] .ccck-side,.ccck-shell[data-mode="agent"] .ccck-content{display:none}}',
    '.ccck-app-tools{display:flex;flex-wrap:wrap;align-items:center;gap:6px;padding:6px 10px;background:var(--k-panel);border-bottom:1px solid var(--k-line);grid-column:1/-1;order:-3}',
    '.ccck-app-tools .ccck-identity{margin:0 auto 0 0;font:650 17px/1.3 system-ui;color:var(--k-text)}',
    '.ccck-shell{grid-template-rows:auto minmax(0,1fr)}.ccck-shell>.ccck-content,.ccck-shell>.ccck-side{height:100%;min-height:0}',
    '.ccck-tips[hidden],.ccck-actions-toggle{display:none}',
    '.ccck-action-menu{position:absolute;inset:50px 6px auto auto;margin:0;padding:4px;background:var(--k-panel);border:1px solid var(--k-line);border-radius:10px;color:var(--k-text)}',
    '.ccck-action-menu:popover-open{display:grid}.ccck-action-menu .ccck-btn{min-height:44px;text-align:left;border:0}',
    '@media(max-width:900px){.ccck-shell{height:100dvh;grid-template-columns:minmax(0,1fr)}.ccck-app-tools{flex-wrap:nowrap;gap:2px;padding:2px 4px}.ccck-app-tools .ccck-identity{min-width:0;flex:1;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;font-size:15px}.ccck-app-tools .ccck-btn{min-width:44px;min-height:44px;padding:4px}.ccck-modes{position:static;display:flex;gap:0;padding:0;border:0}.ccck-modes [aria-pressed="true"]{background:var(--k-tile)}.ccck-actions-toggle{display:inline-block}.ccck-refresh,.ccck-actions-toggle{font-size:20px}.ccck-refresh span{display:none}.ccck-refresh:before{content:"↻"}.ccck-app-tools>[data-k="name"]{display:none}}',
    '.ccck-modes .ccck-btn[aria-pressed="true"]{border-color:var(--k-accent)}',
    '.ccck-routines{font:14px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;color:var(--k-text)}',
    '.ccck-list{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:12px}',
    '.ccck-r{display:flex;gap:12px;background:var(--k-panel);border:1px solid var(--k-line);border-radius:14px;padding:14px}',
    '.ccck-r.alert{border-color:var(--k-bad);box-shadow:0 0 0 1px var(--k-bad)}.ccck-r.off{opacity:.6}',
    '.ccck-ico{flex:none;width:52px;height:52px;border-radius:50%;background:var(--k-tile);display:grid;place-items:center;font-size:26px}',
    '.ccck-r.running .ccck-ico{animation:ccck-bob 1s ease-in-out infinite}@keyframes ccck-bob{50%{transform:translateY(-4px)}}',
    '@media(prefers-reduced-motion:reduce){.ccck-r.running .ccck-ico{animation:none}}',
    '.ccck-main{flex:1;min-width:0}.ccck-name{font-weight:650;font-size:15px}',
    '.ccck-does,.ccck-when{color:var(--k-muted);font-size:13px}',
    '.ccck-say{margin:8px 0 4px;padding:7px 10px;border-radius:10px;background:var(--k-tile);font-size:13px}',
    '.ccck-r.alert .ccck-say{color:var(--k-bad);font-weight:600}.ccck-r.failed .ccck-say{color:var(--k-bad)}',
    '.ccck-acts{display:flex;gap:8px;align-items:center;margin-top:10px;flex-wrap:wrap}',
    '.ccck-run-actions{display:flex;flex-wrap:wrap;gap:6px;max-width:100%}.ccck-run-actions .ccck-btn{padding-inline:5px}',
    '.ccck-sw{position:relative;width:38px;height:22px;border-radius:11px;border:0;background:var(--k-line);cursor:pointer;padding:0;flex:none}',
    '.ccck-sw::after{content:"";position:absolute;top:3px;left:3px;width:16px;height:16px;border-radius:50%;background:#fff;transition:left .15s}',
    '.ccck-sw[aria-checked="true"]{background:var(--k-good)}.ccck-sw[aria-checked="true"]::after{left:19px}',
    '.ccck-fab{position:fixed;right:16px;bottom:16px;z-index:4999;font:600 13px/1.3 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;color:var(--k-text);background:var(--k-panel);border:1px solid var(--k-line);border-radius:999px;padding:10px 15px;box-shadow:0 4px 16px rgba(0,0,0,.3);cursor:pointer}.ccck-fab:hover{border-color:var(--k-accent)}',
    '.ccck-side.ccck-drawer{position:fixed;top:0;right:0;bottom:0;height:auto;width:var(--ccck-w,420px);max-width:100%;z-index:5000;border-left:1px solid var(--k-line);color:var(--k-text)}',
    '.ccck-drawer .ccck-grip{position:absolute;left:-3px;top:0;bottom:0;width:5px;z-index:2;background:none}.ccck-drawer .ccck-grip:hover,body.ccck-drag .ccck-drawer .ccck-grip{background:var(--k-accent)}',
    'html.ccck-drawer-open body{margin-right:var(--ccck-w,420px)!important;width:auto!important;min-width:0!important}',
    '@media(max-width:900px){.ccck-fab{bottom:calc(76px + env(safe-area-inset-bottom))}.ccck-side.ccck-drawer{width:100%;height:auto}.ccck-drawer .ccck-grip{display:none}html.ccck-drawer-open body{margin-right:0!important}}',
    '.ccck-new{border-style:dashed;flex-direction:column;gap:8px}',
    '.ccck-r{transition:border-color .15s,transform .15s}.ccck-r:not(.ccck-new):hover{border-color:var(--k-accent);transform:translateY(-1px)}',
    '.ccck-ico,.ccck-head{cursor:pointer}.ccck-chev{margin-left:6px;color:var(--k-muted);font-size:11px}',
    '.ccck-r.open{grid-column:1/-1}',
    '.ccck-more{margin-top:12px;border-top:1px solid var(--k-line);padding-top:10px}',
    '.ccck-sub,.ccck-lab{font-size:12px;font-weight:600;color:var(--k-muted);text-transform:uppercase;letter-spacing:.04em;margin:8px 0 4px}',
    '.ccck-run{display:flex;gap:10px;align-items:baseline;font-size:13px;padding:3px 0}.ccck-rwhen{flex:none;width:76px;color:var(--k-muted)}.ccck-rsum{min-width:0;overflow-wrap:anywhere}',
    '.ccck-dot{flex:none;width:9px;height:9px;border-radius:50%;background:var(--k-muted);align-self:center}.ccck-dot.good{background:var(--k-good)}.ccck-dot.bad{background:var(--k-bad)}.ccck-dot.warn{background:#e0a030}',
    '.ccck-btn.danger{color:var(--k-bad)}.ccck-btn.danger:hover{border-color:var(--k-bad)}',
    '.ccck-edit label{display:block;font-size:12px;font-weight:600;color:var(--k-muted);text-transform:uppercase;letter-spacing:.04em}',
    '.ccck-edit input,.ccck-edit select{font:inherit;font-size:14px;color:var(--k-text);background:var(--k-bg);border:1px solid var(--k-line);border-radius:8px;padding:6px 9px}',
    '.ccck-edit label input{display:block;width:100%;box-sizing:border-box;margin-top:4px;font-weight:400;text-transform:none;letter-spacing:0}',
    '.ccck-icons{display:flex;flex-wrap:wrap;gap:6px;align-items:center}.ccck-icons input{width:64px;text-align:center}',
    '.ccck-ic{font-size:20px;width:38px;height:38px;border-radius:10px;border:1px solid var(--k-line);background:var(--k-tile);cursor:pointer;padding:0}.ccck-ic:hover,.ccck-ic[aria-pressed="true"]{border-color:var(--k-accent);box-shadow:0 0 0 1px var(--k-accent)}',
    '.ccck-when-row{display:flex;flex-wrap:wrap;gap:8px;align-items:center}.ccck-when-row input[type=number]{width:72px}[hidden]{display:none!important}',
    '.ccck-new textarea{width:100%;min-height:54px;resize:vertical;font:inherit;color:var(--k-text);background:var(--k-bg);border:1px solid var(--k-line);border-radius:10px;padding:8px 10px}',
    '.ccck-note{color:var(--k-muted);font-size:13px;margin-top:8px}'
  ].join('\n');
  document.head.appendChild($('style', null, css));

  var state = null, agentId = '', shell = null, frames = null, hero = null, barName = null, backBtn = null;
  var frameFor = {}, tips = null, tipsDrawn = '', lastFilled = '';

  // ---- load time ---------------------------------------------------------
  // agent: 'unknown' until this browser's remembered agent or the server
  // says whether the app has one; then 'yes' or 'none'.
  var AGENT_KEY = 'ccc-app-agent:' + APP;
  var ready = { content: null, cached: false, agentAt: null, agentStart: null, discoveryAt: null,
    remembered: false, bootstrapped: false, agent: 'unknown', sent: false, hidden: document.hidden };
  var loadId = Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 10);
  // Keep timing attribution with the readiness sample. Never include URLs,
  // session IDs or response bodies; the embedded pane has its own time origin.
  function timingSnapshot(target, sessionId) {
    try {
      var perf = target.performance;
      var nav = perf.getEntriesByType('navigation')[0];
      var out = { navigation: null, resources: [] };
      if (Number.isFinite(perf.timeOrigin) && Number.isFinite(window.performance.timeOrigin)) {
        out.origin_offset_ms = Math.round(perf.timeOrigin - window.performance.timeOrigin);
      }
      function timing(entry) {
        var result = {};
        ['startTime', 'duration', 'requestStart', 'responseStart', 'responseEnd',
          'domInteractive', 'domContentLoadedEventEnd', 'transferSize', 'encodedBodySize', 'decodedBodySize'].forEach(function (key) {
          if (typeof entry[key] === 'number' && Number.isFinite(entry[key])) result[key] = Math.round(entry[key]);
        });
        if (['http/1.0', 'http/1.1', 'h2', 'h3'].indexOf(entry.nextHopProtocol) !== -1) {
          result.protocol = entry.nextHopProtocol;
        }
        (entry.serverTiming || []).forEach(function (item) {
          if (['app', 'cpu', 'req_wait', 'page_build', 'page_build_cpu',
            'page_encode', 'page_encode_cpu'].indexOf(item.name) !== -1 && Number.isFinite(item.duration)) {
            if (!result.server) result.server = {};
            result.server[item.name] = Math.round(item.duration);
          }
        });
        return result;
      }
      if (nav) out.navigation = timing(nav);
      perf.getEntriesByType('resource').forEach(function (entry) {
        var url = new URL(entry.name, location.href);
        if (url.origin !== location.origin) return;
        var kind = url.pathname === '/static/app.js' ? 'dashboard_script'
          : url.pathname === '/static/app-kit.js' ? 'app_kit'
          : (url.pathname === '/static/app.css' || url.pathname === '/static/conversation-base.css') ? 'dashboard_style'
          : url.pathname === '/static/app-embed-boot.js' ? 'agent_boot'
          : url.pathname === '/api/apps/routines' ? 'routines'
          : sessionId && url.pathname === '/api/conversations/' + encodeURIComponent(sessionId) ? 'conversation' : '';
        if (!kind) return;
        out.resources.push(Object.assign({ kind: kind }, timing(entry)));
      });
      out.resources = out.resources.slice(0, 8);
      return out;
    } catch (_) { return null; }
  }
  if (document.hidden) ready.hidden = true;
  document.addEventListener('visibilitychange', function () { if (document.hidden) ready.hidden = true; });
  // The dashboard loads the app someone used last in the background and
  // keeps an open one parked when they switch away. Nobody waited for a
  // background load, and a parked app has nothing to keep fresh.
  function hostFrame() { try { return window.frameElement; } catch (_) { return null; } }
  function parked() { var f = hostFrame(); return !!f && (f.hidden || f.dataset.parked === '1'); }
  if (parked()) ready.hidden = true;
  // On a link to an open app the dashboard page loads first, and after a tap
  // in the rail the frame takes a moment to start. The dashboard notes when
  // the wait began (its own clock, in data-wait-from); the gap up to this
  // page's start is part of what someone waited. Read once: a later reload
  // inside the frame is a fresh load with no lead.
  var shellLead = (function () {
    try {
      var f = hostFrame();
      if (!f || f.dataset.waitFrom == null) return 0;
      var from = Number(f.dataset.waitFrom);
      delete f.dataset.waitFrom;
      var lead = window.performance.timeOrigin - (window.parent.performance.timeOrigin + from);
      return Number.isFinite(lead) && lead > 0 && lead < 60000 ? Math.round(lead) : 0;
    } catch (_) { return 0; }
  })();
  function noteContent(d) {
    if (ready.content != null) return;
    ready.content = d && typeof d.ms === 'number' ? d.ms : performance.now();
    ready.cached = !!(d && d.cached);
    sendReady();
  }
  function sendReady() {
    if (ready.sent || thumb || drawer || ready.content == null || ready.agent === 'unknown') return;
    if (ready.agent === 'yes' && ready.agentAt == null) return;
    ready.sent = true;
    // ms is the wait until the app is usable: its own content drawn and the
    // agent pane open and loading in place (Q1831, CCC-462). full_ms keeps
    // the wait until the pane showed its conversation. This sample is still
    // sent once that conversation is on screen, so the dashboard keeps
    // deferring its own assets until then.
    var agentOpen = ready.agentStart != null ? ready.agentStart : ready.agentAt;
    var out = { app: APP, ms: Math.round(Math.max(ready.content, agentOpen || 0)) + shellLead,
      full_ms: Math.round(Math.max(ready.content, ready.agentAt || 0)) + shellLead,
      ready_on: agentOpen == null ? 'content' : 'agent_open', shell_lead_ms: shellLead,
      content_ms: Math.round(ready.content),
      agent_ms: ready.agentAt == null ? null : Math.round(ready.agentAt), cached: ready.cached, framed: window.parent !== window,
      load_id: loadId, page_timing: timingSnapshot(window, ''),
      agent_start_ms: ready.agentStart == null ? null : Math.round(ready.agentStart),
      agent_discovery_ms: ready.discoveryAt == null ? null : Math.round(ready.discoveryAt),
      agent_remembered: ready.remembered,
      agent_bootstrapped: ready.bootstrapped,
      agent_cached: !!ready.agentCached,
      agent_timing: ready.agentAt == null ? null : timingSnapshot(frameFor[agentId] && frameFor[agentId].contentWindow, agentId) };
    window.cccAppReady = out;
    window.dispatchEvent(new CustomEvent('ccc:app-fully-ready', { detail: out }));
    if (window.parent !== window) {
      try { window.parent.postMessage({ type: 'ccc:app-fully-ready', app: APP, ms: out.ms }, location.origin); } catch (_) {}
    }
    // A tab that was in the background while loading had its timers
    // throttled: not a real sample of what someone waited for.
    // Minutes, not seconds: a tab that slept or a page redrawn in place long
    // after its navigation. Nobody watched that, so it is not a load time.
    if (ready.hidden || out.ms > 120000) return;
    try {
      fetch('/api/perf-event', { method: 'POST', headers: { 'Content-Type': 'application/json' }, keepalive: true,
        body: JSON.stringify({ kind: 'app_ready', ms: out.ms, detail: out, automated: !!navigator.webdriver }) }).catch(function () {});
    } catch (_) {}
  }
  // Freezes: a timer that should tick four times a second. A long gap while
  // the page is in front means the browser thread was blocked, which is what
  // someone calls "it hangs". Reported from one second up, at most 20 a load.
  (function () {
    if (thumb || drawer) return;
    var TICK = 250, last = performance.now(), lastWall = Date.now(), sawHidden = document.hidden, sent = 0;
    document.addEventListener('visibilitychange', function () { sawHidden = true; });
    // A late timer alone cannot tell a script that held the thread from a
    // browser that never ran the page (sleep, a starved machine). Where the
    // browser lists its long tasks, the report says which of the two it was.
    // 'longtask' also sees the agent pane's frame; 'long-animation-frame'
    // sees only this page, but names the script.
    var long = [], watching = [], seenBy = [];
    function keep(entries) {
      entries.forEach(function (e) {
        var top = null;
        (e.scripts || []).forEach(function (x) { if (!top || x.duration > top.duration) top = x; });
        long.push({ start: e.startTime, end: e.startTime + e.duration,
          pane: e.name === 'same-origin-descendant',
          script: top ? (String(top.sourceURL || '').split(/[?#]/)[0].split('/').pop() + ':' +
            (top.sourceFunctionName || top.invokerType || '')).slice(0, 120) : '' });
      });
      long = long.slice(-80);
    }
    ['longtask', 'long-animation-frame'].forEach(function (type) {
      try {
        if (PerformanceObserver.supportedEntryTypes.indexOf(type) < 0) return;
        var o = new PerformanceObserver(function (list) { keep(list.getEntries()); });
        o.observe({ type: type });
        watching.push(o); seenBy.push(type);
      } catch (_) {}
    });
    function report(from, to, blocked, detail) {
      watching.forEach(function (o) { keep(o.takeRecords()); });
      // Both kinds describe the same stall, so count each moment once.
      var busy = 0, reached = from, worst = null;
      long.slice().sort(function (a, b) { return a.start - b.start; }).forEach(function (t) {
        var start = Math.max(t.start, from), end = Math.min(t.end, to);
        if (end <= start) return;
        if (t.script && (!worst || end - start > worst.ms)) worst = { ms: end - start, script: t.script };
        if (t.pane) detail.in_pane = true;
        if (end > reached) { busy += end - Math.max(start, reached); reached = end; }
      });
      detail.observer = seenBy.join(',') || 'none';
      detail.busy_ms = watching.length ? Math.round(busy) : null;
      if (worst) detail.script = worst.script;
      try {
        fetch('/api/perf-event', { method: 'POST', headers: { 'Content-Type': 'application/json' }, keepalive: true,
          body: JSON.stringify({ kind: 'app_freeze', ms: Math.round(blocked), automated: !!navigator.webdriver,
            detail: detail }) }).catch(function () {});
      } catch (_) {}
    }
    setInterval(function () {
      var now = performance.now(), from = last, blocked = now - last - TICK;
      // Some clocks stop while the machine sleeps; the wall clock does not.
      var wall = Date.now() - lastWall;
      var skip = sawHidden || document.hidden || parked();
      last = now; lastWall += wall; sawHidden = document.hidden;
      // Over a minute is a sleeping laptop, not a blocked thread.
      if (skip || blocked < 1000 || blocked > 60000 || wall > 60000 || sent >= 20) return;
      sent++;
      var detail = { app: APP, at_s: Math.round(now / 1000), framed: window.parent !== window,
        focused: !!(document.hasFocus && document.hasFocus()), wall_ms: Math.round(wall - TICK) };
      // The entry for the task that just ended is delivered a moment later.
      setTimeout(function () { report(from, now, blocked, detail); }, 200);
    }, TICK);
  })();
  if (window.cccAppContentReady) noteContent(window.cccAppContentReady);
  window.addEventListener('ccc:app-ready', function (e) { noteContent(e.detail); });
  if (me.dataset.ready !== 'event') {
    // Not the load event: that one also waits for the agent pane's frame.
    var drawn = function () { requestAnimationFrame(function () { noteContent(); }); };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', drawn); else drawn();
  }
  // The agent pane says when its conversation is on screen.
  window.addEventListener('message', function (e) {
    var d = e.data, f = frameFor[agentId];
    if (e.origin !== location.origin || !d || d.type !== 'ccc:embed-ready' || !f || e.source !== f.contentWindow) return;
    if (ready.agentAt == null) { ready.agentCached = !!d.cached; ready.agentAt = performance.now(); sendReady(); }
  });
  function publishPreviewSession(id) {
    if (window.frameElement?.id === 'cccMobileAppFrame') {
      window.frameElement.dataset.previewApp = APP;
      window.frameElement.dataset.previewSession = id;
      window.parent.dispatchEvent(new CustomEvent('ccc:app-attachment', {
        detail: {frame: window.frameElement, app: APP, session: id}
      }));
    }
  }
  function rememberAgent(id) {
    publishPreviewSession(id);
    try { if (id) localStorage.setItem(AGENT_KEY, id); else localStorage.removeItem(AGENT_KEY); } catch (_) {}
  }
  function dropFrame(id) {
    var f = frameFor[id];
    if (f) { f.remove(); delete frameFor[id]; }
  }

  // "Try asking" chips: what this app's agent can do, from app.json.
  function drawTips() {
    if (!tips || !state) return;
    var list = state.suggestions || [];
    var html = list.length ? '<span>Try asking:</span>' + list.map(function (x, i) {
      return '<button type="button" class="ccck-tip" data-tip="' + i + '" title="' + esc(x.prompt) + '">' + esc(x.label) + '</button>';
    }).join('') : '';
    if (html === tipsDrawn) return;
    tipsDrawn = html; tips.innerHTML = html; tips.hidden = !html;
  }
  // Put a suggestion in the agent's message box for the user to finish and
  // send. The session view is a same-origin frame that may still be loading.
  function fillComposer(text) {
    (agentId ? Promise.resolve(agentId) : startAgent(false)).then(function (sid) {
      if (!sid) return;
      showSession(sid, 'Agent'); setMode('agent');
      var f = frameFor[sid], tries = 0;
      (function put() {
        var box = null;
        try { box = f.contentDocument.getElementById('convInput'); } catch (_) {}
        if (box && box.offsetParent !== null) {
          var mine = !box.value.trim() || box.value === lastFilled;
          box.value = lastFilled = mine ? text : box.value.replace(/\s+$/, '') + '\n' + text;
          box.dispatchEvent(new f.contentWindow.Event('input', { bubbles: true }));
          box.focus();
          try { box.setSelectionRange(box.value.length, box.value.length); } catch (_) {}
          return;
        }
        if (++tries < 60) setTimeout(put, 500);
      })();
    });
  }

  // ---- agent pane -------------------------------------------------------
  function showSession(id, label) {
    if (!frames) return;
    var f = frameFor[id];
    if (!f) {
      f = frameFor[id] = $('iframe');
      if (id === agentId && ready.agentAt == null) ready.agentStart = performance.now();
      f.title = 'Agent session';
      // embed=app: the dashboard page boots lean there, with no chrome of its
      // own and no reads for panels this pane never shows.
      var url = '/?ccc_popout=conversation&embed=app&conv=' + encodeURIComponent(id);
      frames.appendChild(f);
      var supplied, opened = false;
      try {
        supplied = JSON.parse(document.getElementById('cccAppConversationDocument')?.textContent || 'null');
        if (window.parent !== window && typeof window.parent.__cccOpenAppDocument === 'function') {
          opened = window.parent.__cccOpenAppDocument(f, url, supplied);
        }
      } catch (_) {}
      if (!opened) f.src = url;
    }
    Object.keys(frameFor).forEach(function (k) { frameFor[k].hidden = k !== id; });
    hero.hidden = true;
    barName.textContent = id === agentId ? '' : label;
    backBtn.hidden = id === agentId || !agentId;
  }
  // Opened from a session's own "Open app" button: keep that session in the
  // pane. The app's agent stays one press away and is not changed.
  var visiting = '';
  function readEntry() {
    var sid = '';
    try { sid = window.frameElement?.dataset.entrySession || ''; } catch (_) {}
    visiting = /^[A-Za-z0-9_.:-]{1,200}$/.test(sid) ? sid : '';
  }
  function showHome() {
    if (visiting && visiting !== agentId) showSession(visiting, 'The session you came from');
    else if (agentId) showSession(agentId, 'Agent');
  }
  function showHero(html) { hero.hidden = false; hero.innerHTML = html; }
  function noAgent() {
    showHero('<div class="big">🤖</div><div><b>This app has no agent yet.</b><br>The agent builds and changes the app for you.</div><button type="button" class="ccck-btn pri" data-k="start">Start the agent</button><button type="button" class="ccck-btn" data-k="pick">Use a session you have</button><div class="ccck-suggestions" role="group" aria-label="Suggested sessions"></div><div class="ccck-note" data-k2="err" role="alert" hidden></div>');
    drawSuggestedSessions();
  }
  function drawSuggestedSessions() {
    var box = hero && hero.querySelector('.ccck-suggestions');
    if (!box || parked() || hero.hidden) return;
    suggestedSessions().then(function (rows) {
      if (!box.isConnected) return;
      box.replaceChildren();
      rows.forEach(function (row) {
        var chip = $('button', 'ccck-tip');
        chip.type = 'button';
        chip.dataset.sid = row.session_id;
        chip.textContent = sessionTitle(row);
        chip.title = 'Attach ' + sessionTitle(row) + ' · ' + rel(row.mtime || row.modified || 0);
        box.append(chip);
      });
    });
  }
  // Pick one of the owner's sessions (last 7 days, or any by id) as the agent.
  var picked = null, picking = null, recommendations = null;
  function recentSessions() {
    if (!picking) picking = api('/api/conversations/list?window=7d&stale_ok=1').then(function (r) {
      if (!Array.isArray(r.conversations)) { picking = null; return []; }
      picked = r.conversations.filter(function (c) { return c && c.session_id && !c.trashed; })
        .sort(function (a, b) { return (b.mtime || b.modified || 0) - (a.mtime || a.modified || 0); });
      return picked;
    });
    return picking;
  }
  function suggestedSessions() {
    if (recommendations) return recommendations;
    var name = shell.querySelector('.ccck-identity')?.textContent || APP;
    var words = Array.from(new Set((name + ' ' + APP).toLowerCase().match(/[\p{L}\p{N}]+/gu) || []));
    var query = words.join(' ');
    recommendations = Promise.all([recentSessions(), api('/api/memory/recall?scope=local&limit=40&q=' + encodeURIComponent(query))])
      .then(function (data) {
        var recall = new Map((data[1].results || []).map(function (hit, index) { return [hit.session_id, 1 / (1 + index / 8)]; }));
        var now = Date.now() / 1000;
        var ranked = data[0].filter(function (row) {
          // The attach endpoint accepts sessions with a local Claude transcript.
          return !row.archived && (row.engine === 'claude' || (!row.engine && row.source === 'interactive'));
        }).map(function (row) {
          var title = new Set((sessionTitle(row) + ' ' + (row.folder_label || '')).toLowerCase().match(/[\p{L}\p{N}]+/gu) || []);
          var matches = words.filter(function (word) { return title.has(word); }).length;
          var days = Math.max(0, now - (row.mtime || row.modified || 0)) / 86400;
          return {row: row, score: 3 * matches / Math.max(1, words.length) + 2 * (recall.get(row.session_id) || 0) + 1 / (1 + days / 7)};
        }).sort(function (a, b) { return b.score - a.score; });
        var unique = new Map();
        for (var candidate of ranked) {
          unique.set(candidate.row.session_id, candidate.row);
          if (unique.size === 3) break;
        }
        if (!unique.size) recommendations = null;
        return Array.from(unique.values());
      });
    return recommendations;
  }
  function sessionTitle(c) { return c.display_name || c.ai_title || (c.first_message || '').slice(0, 90) || c.session_id; }
  function drawPicks(q) {
    var box = hero.querySelector('.ccck-picks');
    if (!box) return;
    if (!picked) { box.innerHTML = '<div class="ccck-note">Loading your sessions…</div>'; return; }
    q = (q || '').trim().toLowerCase();
    var rows = picked.filter(function (c) {
      return !q || c.session_id.toLowerCase().indexOf(q) === 0 ||
        (sessionTitle(c) + ' ' + (c.folder_label || '')).toLowerCase().indexOf(q) >= 0;
    }).slice(0, 40);
    function pickRow(c) {
      var meta = c.known === false ? 'Older than 7 days'
        : esc(c.folder_label || '') + ' · ' + esc(rel(c.mtime || c.modified || 0)) + ' · ' + esc(c.session_id.slice(0, 8));
      return '<button type="button" class="ccck-pick" data-sid="' + esc(c.session_id) + '"' + (c.session_id === agentId ? ' aria-current="true"' : '') + '>' +
        '<span class="t">' + (c.is_live ? '<span class="ccck-dot good" title="Running"></span>' : '') + esc(sessionTitle(c)) + '</span>' +
        '<span class="m">' + meta + '</span></button>';
    }
    var html = rows.map(pickRow).join('');
    // With no search text, lead with the sessions this app has used before.
    var used = q ? [] : ((state && state.sessions) || []).slice(0, 5).map(function (sid) {
      return picked.find(function (c) { return c.session_id === sid; }) || { session_id: sid, known: false };
    });
    if (used.length) {
      html = '<div class="ccck-picks-head">Used with this app</div>' + used.map(pickRow).join('') +
        '<div class="ccck-picks-head">Recent sessions</div>' + html;
    }
    if (!rows.length && /^[A-Za-z0-9_.:-]{8,200}$/.test(q)) {
      html = '<button type="button" class="ccck-pick" data-sid="' + esc(q) + '"><span class="t">Use session ' + esc(q) + '</span><span class="m">Not in the last 7 days</span></button>';
    }
    box.innerHTML = html || '<div class="ccck-note">No session matches. Paste a full session id to use an older one.</div>';
  }
  function pickSession() {
    showHero('<div class="ccck-picker"><div class="ccck-bar"><span>Use a session you have</span><span class="sp"></span><button type="button" class="ccck-btn" data-k="unpick">Cancel</button></div>' +
      '<input class="ccck-q" placeholder="Search by title or folder, or paste a session id" aria-label="Find a session"><div class="ccck-note" data-k2="err" hidden></div><div class="ccck-picks"></div></div>');
    var q = hero.querySelector('.ccck-q');
    q.addEventListener('input', function () { drawPicks(q.value); });
    q.focus();
    drawPicks('');
    if (!picked) recentSessions().then(function () { if (q.isConnected) drawPicks(q.value); });
  }
  function usePicked(sid) {
    var err = hero.querySelector('[data-k2="err"]');
    api('/api/apps/agent/attach', { app: APP, session_id: sid }).then(function (r) {
      if (!r.ok) {
        // A 404 with no JSON means CCC is still running code from before this
        // route existed; it needs a restart rather than a different session.
        var why = /HTTP 404/.test(r.error || '') ? 'CCC needs a restart before it can use an existing session.' : 'Could not use it: ' + (r.error || 'unknown error');
        if (err) { err.hidden = false; err.textContent = why; }
        return;
      }
      if (agentId && agentId !== r.session_id) dropFrame(agentId);
      visiting = '';
      agentId = r.session_id; rememberAgent(agentId); ready.agent = 'yes'; showSession(agentId, 'Agent');
    });
  }
  function startAgent(fresh) {
    showHero('<div class="big">🤖</div><div>Starting the agent…</div>');
    return api('/api/apps/agent', { app: APP, fresh: !!fresh }).then(function (r) {
      if (!r.ok) {
        // No agent program on this computer (someone who installed a shared
        // app): say what to install instead of naming a CLI and an env var.
        var why = /CLI not found/i.test(r.error || '')
          ? '<b>The agent needs Claude Code, which is not on this computer.</b><br>The page works without it. <a href="https://claude.com/claude-code" target="_blank" rel="noopener">Install Claude Code</a>, then press Try again.'
          : 'Could not start the agent: ' + esc(r.error);
        showHero('<div class="big">🤖</div><div>' + why + '</div><button type="button" class="ccck-btn" data-k="start">Try again</button>'); return '';
      }
      visiting = '';
      agentId = r.session_id; rememberAgent(agentId); showSession(agentId, 'Agent'); return agentId;
    });
  }
  var compactAppLayout = matchMedia('(max-width:900px)');
  function syncAgentPanel() {
    var frame = window.frameElement;
    if (frame?.id === 'cccMobileAppFrame') {
      frame.toggleAttribute('data-agent-panel', compactAppLayout.matches && shell.dataset.mode === 'agent');
      window.parent.dispatchEvent(new CustomEvent('ccc:app-agent-panel', {detail: {frame}}));
    }
  }
  function setMode(m) {
    shell.dataset.mode = m;
    shell.querySelectorAll('.ccck-modes .ccck-btn').forEach(function (b) { b.setAttribute('aria-pressed', String(b.dataset.mode === m)); });
    syncAgentPanel();
  }
  // Read before body.ccck-shell-open clears the page's own box.
  function keepDocumentMeasure(content) {
    var body = document.body;
    if (!body || content.parentNode !== body) return;
    var cs = getComputedStyle(body);
    var max = cs.maxWidth;
    if (max && max !== 'none' && getComputedStyle(content).maxWidth === 'none') {
      content.style.boxSizing = 'border-box';
      content.style.width = '100%';
      content.style.maxWidth = max;
      content.style.marginLeft = 'auto';
      content.style.marginRight = 'auto';
    }
    if ([cs.paddingTop, cs.paddingRight, cs.paddingBottom, cs.paddingLeft].some(function (p) { return p && p !== '0px'; })) {
      content.style.boxSizing = 'border-box';
      content.style.padding = cs.paddingTop + ' ' + cs.paddingRight + ' ' + cs.paddingBottom + ' ' + cs.paddingLeft;
    }
    body.classList.add('ccck-shell-open');
  }
  function buildShell(content) {
    keepDocumentMeasure(content);
    shell = $('div', 'ccck-shell');
    shell.dataset.mode = 'app';
    content.parentNode.insertBefore(shell, content);
    var modes = $('nav', 'ccck-modes', '<button type="button" class="ccck-btn" data-mode="app" aria-pressed="true">App</button><button type="button" class="ccck-btn" data-mode="agent" aria-pressed="false">Agent</button>');
    var grip = $('div', 'ccck-grip'); grip.setAttribute('role', 'separator'); grip.setAttribute('aria-orientation', 'vertical'); grip.title = 'Drag to resize';
    var side = $('aside', 'ccck-side', '<div class="ccck-app-tools"><span data-k="name"></span><button type="button" class="ccck-btn" data-k="sessions" title="Your session list, this conversation and the app as a preview" hidden>Sessions</button><button type="button" class="ccck-btn" data-k="back" hidden>Back to the app’s agent</button><button type="button" class="ccck-btn" data-k="pick" title="Use one of your sessions as this app’s agent">Use a session</button><button type="button" class="ccck-btn" data-k="fresh" title="Start a new agent for this app">New agent</button></div><div class="ccck-tips" hidden></div><div class="ccck-frames"><div class="ccck-hero"></div></div>');
    content.classList.add('ccck-content');
    shell.append(modes, content, grip, side);
    var swap = $('button', 'ccck-btn ccck-swap');
    swap.type = 'button';
    swap.textContent = 'Swap panes';

    var orderKey = 'ccc-workspace-conversation-side';
    function applyOrder(value) {
      shell.dataset.conversationSide = value === 'left' || value === 'right'
        ? value : (workspacePreview ? 'left' : 'right');
    }
    applyOrder(null);
    try { applyOrder(localStorage.getItem(orderKey)); } catch (_) {}
    swap.onclick = function () {
      applyOrder(shell.dataset.conversationSide === 'left' ? 'right' : 'left');
      try { localStorage.setItem(orderKey, shell.dataset.conversationSide); } catch (_) {}
    };
    window.addEventListener('storage', function (event) {
      if (event.key === orderKey || event.key === null) applyOrder(event.newValue);
    });
    if (workspacePreview) {
      shell.classList.add('ccck-workspace-preview');
      modes.querySelector('[data-mode="agent"]').textContent = 'Conversation';
    }
    var enter = function () {
      setMode(window.frameElement?.dataset.workspaceMode === 'agent' ? 'agent' : 'app');
      readEntry();
      if (frames) showHome();
    };
    enter();
    window.addEventListener('ccc:workspace-entry', enter);
    var tools = side.querySelector('.ccck-app-tools');
    // Opened on its own, the page has no session list to go back to (CCC-921).
    // Inside the dashboard the app rail already leads there.
    tools.querySelector('[data-k="sessions"]').hidden = window.parent !== window;
    var catalog;
    try {
      catalog = window.parent.cccRailApps?.find(function (app) { return app.id === APP; })
        || window.parent.__cccStartupApp;
    } catch (_) {}
    var label = catalog?.id === APP ? catalog.label : document.title.split(' · ')[0] || APP;
    var heading = content.querySelector('h1');
    var icon = catalog?.id === APP ? catalog.icon : '';
    var identity = $('h1', 'ccck-identity');
    identity.textContent = [icon, label].filter(Boolean).join(' ');
    if (heading && !heading.children.length) {
      var plain = function (text) { return text.replace(/^[^\p{L}\p{N}]+/u, '').trim(); };
      if (plain(heading.textContent) === label) {
        if (!icon) identity.textContent = heading.textContent;
        heading.hidden = true;
      }
    }
    tools.prepend(identity);
    tools.append(swap);
    var reload = $('button', 'ccck-btn', 'Refresh app');
    reload.type = 'button';
    reload.onclick = function () {
      var embedded = content.classList.contains('ccck-wrapped') && content.querySelector(':scope > iframe:only-child');
      if (embedded) embedded.src = embedded.src;
      else location.reload();
    };
    reload.classList.add('ccck-refresh');
    reload.innerHTML = '<span>Refresh app</span>';
    reload.setAttribute('aria-label', 'Refresh app');
    tools.append(reload);
    if (window.frameElement?.id === 'cccMobileAppFrame') {
      var close = $('button', 'ccck-btn', 'Close app');
      close.type = 'button';
      close.onclick = function () { window.parent.cccCloseAppView?.(window.frameElement, APP, agentId, visiting); };
      tools.append(close);
    }
    var more = $('button', 'ccck-btn ccck-actions-toggle', '⋯');
    more.type = 'button';
    more.setAttribute('aria-label', 'More app actions');
    var menu = $('div', 'ccck-action-menu');
    menu.id = 'ccck-action-menu';
    menu.setAttribute('popover', 'auto');
    more.setAttribute('popovertarget', menu.id);
    tools.append(more, menu);
    identity.after(modes);
    var secondary = Array.from(tools.querySelectorAll('button[data-k]'));
    if (close) secondary.push(close);
    function layoutActions() {
      if (menu.matches(':popover-open')) menu.hidePopover();
      secondary.forEach(function (button) {
        if (compactAppLayout.matches) menu.append(button);
        else tools.insertBefore(button, button === close ? more : swap);
      });
    }
    layoutActions();
    compactAppLayout.addEventListener('change', function () { layoutActions(); syncAgentPanel(); });
    menu.addEventListener('click', function (event) {
      if (event.target.closest('button')) menu.hidePopover();
    });
    shell.prepend(tools);
    frames = side.querySelector('.ccck-frames'); hero = side.querySelector('.ccck-hero');
    tips = side.querySelector('.ccck-tips');
    tips.addEventListener('click', function (e) {
      var b = e.target.closest('[data-tip]');
      var sug = b && state && (state.suggestions || [])[+b.dataset.tip];
      if (sug) fillComposer(sug.prompt);
    });
    barName = tools.querySelector('[data-k="name"]'); backBtn = tools.querySelector('[data-k="back"]');
    showHero('<div>Opening the agent…</div>');
    modes.addEventListener('click', function (e) { var b = e.target.closest('[data-mode]'); if (b) setMode(b.dataset.mode); });
    side.addEventListener('click', handleAgentAction);
    tools.addEventListener('click', handleAgentAction);
    resizable(grip, shell);
  }

  function openWithSessions() {
    var query = new URLSearchParams({ app_preview: APP });
    var sid = visiting || agentId;
    if (sid) query.set('session', sid);
    location.assign('/?' + query);
  }

  function handleAgentAction(e) {
    var k = e.target.closest('[data-k]'); k = k && k.dataset.k;
    var pick = e.target.closest('[data-sid]');
    if (pick) { usePicked(pick.dataset.sid); return; }
    if (k === 'sessions') openWithSessions();
    else if (k === 'start') startAgent(false);
    else if (k === 'pick') { setMode('agent'); pickSession(); }
    else if (k === 'unpick') { if (agentId) showSession(agentId, 'Agent'); else noAgent(); }
    else if (k === 'back') { visiting = ''; setMode('agent'); showSession(agentId, 'Agent'); }
    else if (k === 'fresh' && confirm('Start a new agent for this app? The current one stays in your sessions.')) { setMode('agent'); startAgent(true); }
  }
  // Drag to resize; the width is remembered on this browser.
  function resizable(grip, host) {
    var key = 'ccc-app-side-w';
    var set = function (w) {
      var full = drawer ? window.innerWidth : shell.clientWidth;
      w = Math.max(320, Math.min(full * 0.75, w)); host.style.setProperty('--ccck-w', w + 'px'); return w;
    };
    try { var saved = +localStorage.getItem(key); if (saved) set(saved); } catch (_) {}
    grip.addEventListener('pointerdown', function (e) {
      e.preventDefault(); grip.setPointerCapture(e.pointerId); document.body.classList.add('ccck-drag');
      var move = function (ev) {
        var rect = drawer ? { left: 0, right: window.innerWidth } : shell.getBoundingClientRect();
        var w = set(shell.dataset.conversationSide === 'left' ? ev.clientX - rect.left : rect.right - ev.clientX);
        try { localStorage.setItem(key, String(Math.round(w))); } catch (_) {}
      };
      var up = function () { document.body.classList.remove('ccck-drag'); grip.removeEventListener('pointermove', move); grip.removeEventListener('pointerup', up); grip.removeEventListener('pointercancel', up); };
      grip.addEventListener('pointermove', move); grip.addEventListener('pointerup', up); grip.addEventListener('pointercancel', up);
    });
  }

  // ---- drawer ------------------------------------------------------------
  // The page keeps its own layout. Nothing is read or started until the
  // Agent button is pressed; open or closed is remembered per app.
  function buildDrawer() {
    var openKey = 'ccc-app-drawer:' + APP, loaded = false;
    var fab = $('button', 'ccck-fab', '🤖 Agent');
    fab.type = 'button';
    shell = $('aside', 'ccck-side ccck-drawer', '<div class="ccck-grip" role="separator" aria-orientation="vertical" title="Drag to resize"></div><div class="ccck-bar"><span>Agent</span><span data-k="name"></span><span class="sp"></span><button type="button" class="ccck-btn" data-k="back" hidden>Back</button><button type="button" class="ccck-btn" data-k="pick" title="Use one of your sessions as this app’s agent">Use a session</button><button type="button" class="ccck-btn" data-k="fresh" title="Start a new agent for this app">New agent</button><button type="button" class="ccck-btn" data-k="close" aria-label="Close the agent">✕</button></div><div class="ccck-tips" hidden></div><div class="ccck-frames"><div class="ccck-hero"></div></div>');
    shell.setAttribute('aria-label', 'Agent');
    shell.hidden = true;
    document.body.appendChild(fab);
    // Outside <body>, so the body's own margin does not move the panel.
    document.documentElement.appendChild(shell);
    frames = shell.querySelector('.ccck-frames'); hero = shell.querySelector('.ccck-hero');
    tips = shell.querySelector('.ccck-tips');
    barName = shell.querySelector('[data-k="name"]'); backBtn = shell.querySelector('[data-k="back"]');
    function setOpen(open) {
      shell.hidden = !open; fab.hidden = open;
      shell.dataset.mode = open ? 'agent' : 'app';
      document.documentElement.classList.toggle('ccck-drawer-open', open);
      try { localStorage.setItem(openKey, open ? '1' : '0'); } catch (_) {}
      syncAgentPanel();
      // Full-width pages (boards, canvases) measure themselves again.
      window.dispatchEvent(new Event('resize'));
      if (!open || loaded) return;
      loaded = true;
      showHero('<div>Opening the agent…</div>');
      refresh();
    }
    fab.onclick = function () { setOpen(true); };
    shell.addEventListener('click', function (e) {
      if (e.target.closest('[data-k="close"]')) setOpen(false); else handleAgentAction(e);
    });
    tips.addEventListener('click', function (e) {
      var b = e.target.closest('[data-tip]');
      var sug = b && state && (state.suggestions || [])[+b.dataset.tip];
      if (sug) fillComposer(sug.prompt);
    });
    resizable(shell.querySelector('.ccck-grip'), document.documentElement);
    compactAppLayout.addEventListener('change', syncAgentPanel);
    var was = '';
    try { was = localStorage.getItem(openKey); } catch (_) {}
    if (was === '1') setOpen(true);
    setInterval(function () { if (!shell.hidden && !document.hidden && !parked()) refresh(); }, 10000);
  }

  // ---- routines ----------------------------------------------------------
  var list = null, addCard = null, lastDrawn = '';
  var openIds = {}, editId = '', editSched = null;
  var ICONS = ['⏰', '🛎', '🔎', '📬', '☀️', '🌙', '💸', '🧳', '⛷️', '🌦', '📈', '🧹', '🔔', '🤖', '🎯', '✨'];
  var UNITS = { m: 'minutes', h: 'hours', d: 'days' };
  // 'daily 08:00' / 'every 6h' / '' -> the picker's model.
  function schedModel(t) {
    var m = /^daily\s+(\d{1,2}):(\d{2})$/i.exec(t || '');
    if (m) return { mode: 'daily', time: ('0' + m[1]).slice(-2) + ':' + m[2], n: 6, unit: 'h' };
    m = /^every\s+(\d+)\s*(m|min|h|d)$/i.exec(t || '');
    if (m) return { mode: 'every', time: '08:00', n: +m[1], unit: m[2] === 'min' ? 'm' : m[2].toLowerCase() };
    return { mode: t ? 'every' : 'none', time: '08:00', n: 6, unit: 'h' };
  }
  function schedString(m) {
    if (m.mode === 'none') return '';
    if (m.mode === 'daily') return 'daily ' + m.time;
    return 'every ' + Math.max(1, m.n | 0) + m.unit;
  }
  function history(r) {
    var h = (r.history || []).slice(0, 10);
    if (!h.length) return '<div class="ccck-hist"><div class="ccck-note">No runs yet. Press Run now to try it.</div></div>';
    return '<div class="ccck-hist"><div class="ccck-sub">Last ' + h.length + ' run' + (h.length > 1 ? 's' : '') + '</div>' + h.map(function (x) {
      var bad = x.status === 'failed';
      return '<div class="ccck-run"><span class="ccck-dot ' + (bad ? 'bad' : x.alert ? 'warn' : 'good') + '" title="' + (bad ? 'Failed' : 'Worked') + '"></span><span class="ccck-rwhen">' + esc(rel(x.at)) + '</span><span class="ccck-rsum">' + esc(x.summary) + '</span></div>';
    }).join('') + '</div>';
  }
  function editor(r) {
    var m = editSched || schedModel(r.schedule);
    var opts = ICONS.map(function (i) { return '<button type="button" class="ccck-ic" data-ico="' + i + '" aria-pressed="' + (i === r.icon) + '">' + i + '</button>'; }).join('');
    var sel = function (v, label) { return '<option value="' + v + '"' + (m.mode === v ? ' selected' : '') + '>' + label + '</option>'; };
    var unit = function (v) { return '<option value="' + v + '"' + (m.unit === v ? ' selected' : '') + '>' + UNITS[v] + '</option>'; };
    return '<div class="ccck-edit"><label>Name<input data-f="name" maxlength="80" value="' + esc(r.name) + '"></label>' +
      '<div class="ccck-lab">Icon</div><div class="ccck-icons">' + opts + '<input data-f="icon" maxlength="4" value="' + esc(r.icon) + '" aria-label="Or type your own icon"></div>' +
      '<div class="ccck-lab">When</div><div class="ccck-when-row"><select data-f="mode" aria-label="How often">' + sel('daily', 'Every day at') + sel('every', 'Every') + sel('none', 'Only when I press Run now') + '</select>' +
      '<input type="time" data-f="time" value="' + esc(m.time) + '"' + (m.mode === 'daily' ? '' : ' hidden') + '>' +
      '<input type="number" min="1" max="999" data-f="n" value="' + m.n + '"' + (m.mode === 'every' ? '' : ' hidden') + '>' +
      '<select data-f="unit"' + (m.mode === 'every' ? '' : ' hidden') + '>' + unit('m') + unit('h') + unit('d') + '</select></div>' +
      '<div class="ccck-note" data-f="err" hidden></div>' +
      '<div class="ccck-acts"><button type="button" class="ccck-btn pri" data-k="save">Save</button><button type="button" class="ccck-btn" data-k="cancel">Cancel</button></div></div>';
  }
  function card(r) {
    var open = !!openIds[r.id] && !thumb, editing = editId === r.id && open;
    var canSchedule = !thumb && !editing && r.enabled && !r.setup && !r.schedule;
    var run = '<button type="button" class="ccck-btn" data-k="run"' + (r.running ? ' disabled' : '') + '>Run now</button>';
    if (canSchedule) {
      run = '<div class="ccck-run-actions">' + run +
        '<button type="button" class="ccck-btn" data-k="schedule-daily">Run daily at 7 AM</button></div>';
    }
    var cls = 'ccck-r' + (r.alert ? ' alert' : '') + (r.enabled ? '' : ' off') + (r.running ? ' running' : '') + (r.status === 'failed' ? ' failed' : '') + (open ? ' open' : '');
    var say = r.running ? (r.kind === 'agent' ? 'An agent is on it…' : 'Running…')
      : r.status === 'never' ? 'Has not run yet.'
      : (r.status === 'failed' ? 'Failed: ' : '') + r.summary;
    var when = [r.schedule_text];
    if (r.last_run && !r.running) when.push('last ran ' + rel(r.last_run));
    if (!r.enabled) when.push('switched off');
    else if (r.next_run && !r.running) when.push(r.next_run <= Date.now() / 1000 ? 'due now' : 'next ' + rel(r.next_run));
    var more = '';
    if (open) {
      more = '<div class="ccck-more">' + (editing ? editor(r) : history(r) +
        '<div class="ccck-acts"><button type="button" class="ccck-btn" data-k="edit">Edit</button><button type="button" class="ccck-btn danger" data-k="delete">Delete</button></div>') + '</div>';
    }
    return '<div class="' + cls + '" data-id="' + esc(r.id) + '"><div class="ccck-ico" data-k="expand" title="Show history">' + esc(r.icon) + '</div><div class="ccck-main">' +
      '<div class="ccck-head" data-k="expand" role="button" tabindex="0" aria-expanded="' + open + '"><div class="ccck-name">' + esc(r.name) + '<span class="ccck-chev">' + (open ? '▴' : '▾') + '</span></div><div class="ccck-does">' + esc(r.does) + '</div></div>' +
      '<div class="ccck-say">' + esc(say) + '</div><div class="ccck-when">' + esc(when.join(' · ')) + '</div>' +
      '<div class="ccck-acts"><button type="button" class="ccck-sw" role="switch" aria-checked="' + r.enabled + '" aria-label="' + esc(r.name) + ' on or off" data-k="toggle"></button>' +
      run +
      (r.kind === 'agent' && r.session_id && !thumb ? '<button type="button" class="ccck-btn" data-k="open">See its work</button>' : '') +
      '</div>' + (canSchedule ? '<div class="ccck-note" data-k="schedule-error" role="alert" hidden></div>' : '') +
      more + '</div></div>';
  }
  function draw(force) {
    if (!list || !state) return;
    var html = state.routines.map(card).join('');
    if (html === lastDrawn && !force) return;
    // Leave an open editor alone so a background refresh never eats typing.
    if (editId && list.querySelector('.ccck-edit') && !force) return;
    lastDrawn = html;
    Array.prototype.slice.call(list.children).forEach(function (c) { if (c !== addCard) list.removeChild(c); });
    var t = $('div', null, html);
    while (t.firstChild) list.insertBefore(t.firstChild, addCard);
  }
  // Tell the page when its own files changed (the agent edited data, a
  // routine wrote a result), so it can redraw without a refresh button:
  //   window.addEventListener('ccc:app-changed', e => e.detail.page ? ... : ...)
  var lastStamp = null;
  function noteStamp(s) {
    if (!s || typeof s !== 'object') return;
    var was = lastStamp; lastStamp = s;
    if (!was) return;
    var page = s.page !== was.page, files = s.files !== was.files;
    if (page || files) window.dispatchEvent(new CustomEvent('ccc:app-changed', { detail: { page: page, files: files } }));
  }
  function refresh() {
    return api('/api/apps/routines?app=' + encodeURIComponent(APP)).then(function (r) {
      if (!r.ok) {
        // A built-in page has nowhere to keep an agent until one is started.
        if (drawer && shell && !agentId && !hero.dataset.asked) { hero.dataset.asked = '1'; noAgent(); }
        return;
      }
      if (ready.discoveryAt == null) ready.discoveryAt = performance.now();
      state = r; draw(); drawTips(); noteStamp(r.stamp);
      var id = (r.agent && r.agent.session_id) || '';
      if (shell && id !== agentId) {
        // The pane may already be showing the agent this browser remembered.
        if (agentId) dropFrame(agentId);
        agentId = id; rememberAgent(id);
        if (id) showHome();
      }
      if (shell && !id && !hero.dataset.asked) { hero.dataset.asked = '1'; noAgent(); }
      if (shell && ready.agent === 'unknown') { ready.agent = id ? 'yes' : 'none'; sendReady(); }
    });
  }
  function readEditor(c) {
    var g = function (f) { return c.querySelector('[data-f="' + f + '"]'); };
    var m = { mode: g('mode').value, time: g('time').value || '08:00', n: +g('n').value || 1, unit: g('unit').value };
    return { name: g('name').value.trim(), icon: g('icon').value.trim(), model: m };
  }
  function showEditorMode(c) {
    var e = readEditor(c), g = function (f) { return c.querySelector('[data-f="' + f + '"]'); };
    g('time').hidden = e.model.mode !== 'daily'; g('n').hidden = g('unit').hidden = e.model.mode !== 'every';
    editSched = e.model;
  }
  function saveEdit(c, id, b) {
    var e = readEditor(c), err = c.querySelector('[data-f="err"]');
    var fail = function (t) { err.hidden = false; err.textContent = t; err.style.color = 'var(--k-bad)'; };
    if (!e.name) return fail('Give it a name.');
    if (!e.icon) return fail('Pick an icon.');
    b.disabled = true;
    api('/api/apps/routines/update', { app: APP, id: id, name: e.name, icon: e.icon, schedule: schedString(e.model) }).then(function (r) {
      if (!r.ok) { b.disabled = false; return fail(r.error || 'Could not save.'); }
      editId = ''; editSched = null;
      return refresh().then(function () { draw(true); });
    });
  }
  function scheduleDaily(c, id, b) {
    var err = c.querySelector('[data-k="schedule-error"]');
    err.hidden = true;
    b.disabled = true;
    api('/api/apps/routines/update', { app: APP, id: id, schedule: 'daily 07:00', start_next_daily_slot: true }).then(function (r) {
      if (r.ok) return refresh();
      b.disabled = false;
      err.hidden = false;
      err.textContent = r.error || 'Could not save the schedule.';
    });
  }
  function buildRoutines(content) {
    var host = content.querySelector('[data-ccc-routines]');
    if (!host) { host = $('section'); host.innerHTML = '<h2>Routines</h2>'; content.appendChild(host); }
    var box = $('div', 'ccck-routines');
    list = $('div', 'ccck-list');
    box.appendChild(list);
    host.appendChild(box);
    addCard = $('div', 'ccck-r ccck-new', '<div class="ccck-name">＋ New routine</div><textarea placeholder="What should it do, and how often? For example: every morning, tell me if hotel prices dropped." aria-label="Describe the new routine"></textarea><div class="ccck-acts"><button type="button" class="ccck-btn pri">Ask the agent to build it</button></div><div class="ccck-note" hidden></div>');
    if (!thumb) list.appendChild(addCard);
    function toggleOpen(id) {
      if (openIds[id]) { delete openIds[id]; if (editId === id) { editId = ''; editSched = null; } } else openIds[id] = 1;
      draw(true);
    }
    list.addEventListener('keydown', function (e) {
      var h = e.target.closest('.ccck-head');
      if (h && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); toggleOpen(h.closest('.ccck-r').dataset.id); }
    });
    list.addEventListener('change', function (e) {
      var c = e.target.closest('.ccck-edit');
      if (c && e.target.matches('[data-f="mode"],[data-f="unit"],[data-f="n"],[data-f="time"]')) showEditorMode(c);
    });
    list.addEventListener('click', function (e) {
      var ico = e.target.closest('[data-ico]');
      if (ico) {
        var ed = ico.closest('.ccck-edit');
        ed.querySelector('[data-f="icon"]').value = ico.dataset.ico;
        ed.querySelectorAll('[data-ico]').forEach(function (x) { x.setAttribute('aria-pressed', String(x === ico)); });
        return;
      }
      var b = e.target.closest('[data-k]'), c = e.target.closest('.ccck-r');
      if (!b || !c || c === addCard) return;
      var id = c.dataset.id, r = state.routines.filter(function (x) { return x.id === id; })[0];
      if (!r) return;
      var k = b.dataset.k;
      if (k === 'expand') { if (!thumb) toggleOpen(id); }
      else if (k === 'run') { b.disabled = true; api('/api/apps/routines/run', { app: APP, id: id }).then(function () { setTimeout(refresh, 400); setTimeout(refresh, 2500); }); }
      else if (k === 'schedule-daily') scheduleDaily(c, id, b);
      else if (k === 'toggle') api('/api/apps/routines/toggle', { app: APP, id: id, enabled: !r.enabled }).then(refresh);
      else if (k === 'open' && shell) { showSession(r.session_id, r.name); setMode('agent'); }
      else if (k === 'edit') { editId = id; editSched = null; draw(true); var f = list.querySelector('.ccck-edit [data-f="name"]'); if (f) f.focus(); }
      else if (k === 'cancel') { editId = ''; editSched = null; draw(true); }
      else if (k === 'save') saveEdit(c.querySelector('.ccck-edit'), id, b);
      else if (k === 'delete' && confirm('Delete "' + r.name + '"? It stops running and its history is erased.')) {
        api('/api/apps/routines/delete', { app: APP, id: id }).then(function (res) {
          if (!res.ok) { alert(res.error || 'Could not delete.'); return; }
          delete openIds[id]; editId = '';
          return refresh().then(function () { draw(true); });
        });
      }
    });
    if (thumb) return;
    var ta = addCard.querySelector('textarea'), go = addCard.querySelector('button'), note = addCard.querySelector('.ccck-note');
    go.addEventListener('click', function () {
      var want = ta.value.trim();
      if (!want) { ta.focus(); return; }
      go.disabled = true; note.hidden = false; note.textContent = 'Asking the agent…';
      (agentId ? Promise.resolve(agentId) : startAgent(false)).then(function (sid) {
        if (!sid) throw new Error('no agent');
        return api('/api/inject-input', { session_id: sid, text: 'Add a new routine to this app: "' + want + '". Use a script routine when a script is enough, and an agent routine only when it needs judgement or looking things up. Give it a short friendly name and an icon, follow the Routines section of the applications doc, test it once, then tell me in two lines what you built and when it first runs.' });
      }).then(function (r) {
        if (r && r.ok === false) throw new Error(r.error || 'send failed');
        ta.value = ''; note.textContent = 'Sent. The agent is building it; the new card appears here when it is ready.';
        if (shell) { showSession(agentId, 'Agent'); setMode('agent'); }
      }).catch(function (e) { note.textContent = 'Could not reach the agent: ' + (e.message || e); })
        .then(function () { go.disabled = false; });
    });
  }

  // A page with no <main> (say, one full-size iframe onto a local server)
  // still gets the agent pane: its own elements move into a wrapper. The
  // rail's elements (class ccc-*) and scripts stay where they are.
  function wrapBody() {
    var body = document.body;
    if (!body) return null;
    var keep = /^(SCRIPT|STYLE|LINK|TEMPLATE|NOSCRIPT)$/;
    var own = Array.prototype.filter.call(body.childNodes, function (n) {
      if (n.nodeType === 3) return /\S/.test(n.nodeValue);
      if (n.nodeType !== 1 || keep.test(n.tagName)) return false;
      return !/(^|\s)ccc-/.test(n.className || '');
    });
    if (!own.length) return null;
    var w = $('div', 'ccck-wrapped');
    w.setAttribute('data-ccc-content', '');
    body.insertBefore(w, own[0]);
    own.forEach(function (n) { w.appendChild(n); });
    return w;
  }

  function boot() {
    if (drawer) { buildDrawer(); return; }
    var content = document.querySelector('[data-ccc-content]') || document.querySelector('main') || wrapBody();
    if (!content) return;
    if (!thumb) {
      buildShell(content);
      // The no-store app HTML supplies the current id, even in a new browser.
      // Older servers fall back to the last id this browser saw. refresh()
      // still reconciles a replacement that happens after this page request.
      var known = '';
      var provided;
      try {
        var info = JSON.parse(document.getElementById('cccAppAgent')?.textContent || 'null');
        if (info?.app === APP && typeof info.session_id === 'string') provided = info.session_id;
      } catch (_) {}
      ready.bootstrapped = provided !== undefined;
      if (ready.bootstrapped) known = provided;
      else { try { known = localStorage.getItem(AGENT_KEY) || ''; } catch (_) {} }
      publishPreviewSession(known);
      if (/^[A-Za-z0-9_.:-]{1,200}$/.test(known)) {
        agentId = known; ready.remembered = !ready.bootstrapped; ready.agent = 'yes';
        readEntry();
        showHome();
      } else if (ready.bootstrapped && !known) {
        ready.agent = 'none'; noAgent();
      }
    } else { ready.agent = 'none'; }
    // A wrapped page is usually one full-size frame: routine cards would push
    // under it. It gets them only where it marks data-ccc-routines.
    if (!content.classList.contains('ccck-wrapped') || content.querySelector('[data-ccc-routines]')) buildRoutines(content);
    refresh();
    // Keep the cards current without a refresh button.
    setInterval(function () { if (!document.hidden && !parked()) refresh(); }, 10000);
    document.addEventListener('visibilitychange', function () { if (!document.hidden && !parked()) refresh(); });
    // The dashboard says when it brings a parked app back to the front.
    window.addEventListener('ccc:app-shown', function () { refresh(); drawSuggestedSessions(); });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
