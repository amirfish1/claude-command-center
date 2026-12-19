// Session task strip (CCC-924).
//
// An agent records the asks of a multi-part message with `ccc tasks add` and
// ticks them off with `ccc tasks done`. This draws that list as one collapsed
// line above the composer; a tap opens it. It appears only while the session
// has a list, and it never edits the list: the agent owns it.
//
// Freshness comes from the source: each change publishes a `session.tasks`
// dashboard event (re-dispatched by app.js as `ccc:session-tasks`). Reader-only
// popouts have no event stream, so there the strip re-reads while visible.
(function () {
  'use strict';
  const POPOUT = /[?&]ccc_popout=/.test(location.search);
  const POPOUT_REFRESH_MS = 20000;
  const SHOW_DONE_TAIL = 3;
  const lists = new Map();      // sid -> latest view
  const openBySid = new Set();  // sids whose strip the user opened
  const paneSid = new Map();    // pane element -> sid

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, c => (
      { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function paneBars() {
    const out = [];
    paneSid.forEach((sid, paneEl) => {
      if (!paneEl.isConnected) { paneSid.delete(paneEl); return; }
      const bar = paneEl.querySelector('.conv-input-bar');
      if (bar) out.push([bar, sid]);
    });
    return out;
  }

  function summaryHtml(view) {
    const head = '<b>Tasks ' + view.done + ' of ' + view.total + '</b>';
    const tail = view.next ? ' · next: ' + esc(view.next) : ' · all done';
    return head + '<span class="session-tasks-next">' + tail + '</span>';
  }

  function itemsHtml(view) {
    const tasks = view.tasks || [];
    let shown = tasks;
    let hiddenDone = 0;
    if (tasks.length > 8) {
      const done = tasks.filter(t => t.done);
      const keep = new Set(done.slice(-SHOW_DONE_TAIL));
      shown = tasks.filter(t => !t.done || keep.has(t));
      hiddenDone = tasks.length - shown.length;
    }
    return shown.map(t => '<li class="' + (t.done ? 'is-done' : '') + '">'
      + '<span class="session-tasks-mark" aria-hidden="true">' + (t.done ? '✓' : '○') + '</span>'
      + '<span class="session-tasks-num">' + esc(t.id) + '</span> ' + esc(t.text) + '</li>').join('')
      + (hiddenDone ? '<li class="session-tasks-more">' + hiddenDone + ' more done</li>' : '');
  }

  function render(bar, sid) {
    let strip = bar.querySelector(':scope > .session-tasks');
    const view = lists.get(sid);
    if (!view || !view.total) {
      if (strip) strip.remove();
      return;
    }
    if (!strip) {
      strip = document.createElement('details');
      strip.className = 'session-tasks';
      strip.innerHTML = '<summary></summary><ol></ol>';
      strip.addEventListener('toggle', () => {
        const owner = strip.dataset.sid;
        if (strip.open) openBySid.add(owner); else openBySid.delete(owner);
      });
      bar.insertBefore(strip, bar.firstChild);
    }
    strip.dataset.sid = sid;
    const summary = summaryHtml(view);
    const sum = strip.querySelector('summary');
    if (sum.innerHTML !== summary) sum.innerHTML = summary;
    sum.title = view.next ? 'Next: ' + view.next : 'Every task is done';
    const items = itemsHtml(view);
    const ol = strip.querySelector('ol');
    if (ol.innerHTML !== items) ol.innerHTML = items;
    const wantOpen = openBySid.has(sid);
    if (strip.open !== wantOpen) strip.open = wantOpen;
  }

  function renderSid(sid) {
    paneBars().forEach(([bar, s]) => { if (s === sid) render(bar, s); });
  }

  async function load(sid) {
    if (!sid) return;
    try {
      const res = await fetch('/api/session/' + encodeURIComponent(sid) + '/tasks', { cache: 'no-store' });
      if (!res.ok) return;
      const view = await res.json();
      if (!view || !view.ok) return;
      lists.set(sid, view);
      renderSid(sid);
    } catch (_) {}
  }

  window.addEventListener('ccc:conversation-selected', (event) => {
    const d = event.detail || {};
    const sid = String(d.threadId || '');
    const paneEl = d.paneEl;
    if (!paneEl || !sid) return;
    paneSid.set(paneEl, sid);
    // Draw what we know at once (or clear the previous session's strip),
    // then confirm against the server.
    const bar = paneEl.querySelector('.conv-input-bar');
    if (bar) render(bar, sid);
    load(sid);
  });

  window.addEventListener('ccc:session-tasks', (event) => {
    const view = event.detail || {};
    const sid = String(view.session_id || '');
    if (!sid) return;
    lists.set(sid, view);
    renderSid(sid);
  });

  if (POPOUT) {
    setInterval(() => {
      if (document.hidden) return;
      new Set(paneSid.values()).forEach(load);
    }, POPOUT_REFRESH_MS);
  }
  // A tab that slept may have missed events; re-read what is on screen.
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) new Set(paneSid.values()).forEach(load);
  });

  // A conversation opened before this script ran missed its selection event.
  function adoptFrontPane() {
    if (paneSid.size || typeof window.cccWorkspaceContext !== 'function') return;
    try {
      const ctx = window.cccWorkspaceContext();
      const paneEl = ctx.input && ctx.input.closest('.conv-pane');
      if (ctx.sid && paneEl) {
        paneSid.set(paneEl, String(ctx.sid));
        load(String(ctx.sid));
      }
    } catch (_) {}
  }
  if (document.readyState === 'complete') adoptFrontPane();
  else window.addEventListener('load', adoptFrontPane, { once: true });

  window.cccSessionTasks = { load, render: renderSid };
})();
