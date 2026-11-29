/* Stale-tab auto-reload (CCC-738).
 *
 * A dashboard tab left open for days kept running the scripts it loaded at
 * boot: it missed every client fix and kept sending reads the current code
 * no longer makes. The server stamps the main page with a content digest
 * (window.__CCC_BUILD__) and serves the current one at GET /api/client-build.
 * When they differ on two consecutive checks (a deploy has settled), this
 * tab reloads itself, but only when nobody is using it: the tab is hidden or
 * has had no input for IDLE_MS, nothing typed is still unsent, no dialog is
 * open and no audio is playing. The reload is silent; there is no button.
 */
(function () {
  'use strict';

  var own = window.__CCC_BUILD__;
  // App shells and embedded frames are reloaded by their own top page.
  if (!own || typeof own !== 'string' || window.top !== window) return;

  var CHECK_MS = 10 * 60 * 1000;     // background build check
  var CONFIRM_MS = 2 * 60 * 1000;    // re-check a new build before acting
  var IDLE_MS = 30 * 60 * 1000;      // visible tab counts as unused after this
  var QUIET_MS = 60 * 1000;          // hidden tab: let a just-sent request land
  var RETRY_MS = 60 * 1000;          // pending reload: re-test safety
  var GUARD_KEY = 'ccc-build-reload';
  var GUARD_MS = 6 * 60 * 60 * 1000; // at most one reload per target build

  var lastInput = Date.now();
  var edited = new Set();
  var seen = '';      // build seen once, awaiting confirmation
  var target = '';    // confirmed newer build
  var checking = false;
  var lastCheck = Date.now();
  var retryTimer = 0;

  function noteInput() { lastInput = Date.now(); }
  ['pointerdown', 'keydown', 'wheel', 'touchstart'].forEach(function (type) {
    window.addEventListener(type, noteInput, { capture: true, passive: true });
  });
  document.addEventListener('input', function (e) {
    noteInput();
    if (e.isTrusted && e.target) edited.add(e.target);
  }, true);

  // A leftover search filter is cheap to lose and must not pin old code.
  function isSearch(el) {
    if (el.type === 'search' || el.getAttribute('role') === 'searchbox') return true;
    return /search|filter/i.test([el.id, el.className, el.getAttribute('aria-label'),
      el.getAttribute('placeholder')].join(' '));
  }

  function hasText(el) {
    if (isSearch(el)) return false;
    if (el.isContentEditable) return !!(el.textContent || '').trim();
    return typeof el.value === 'string' && !!el.value.trim();
  }

  // Unsent text the user typed in this page: a composer draft, a ticket
  // note, a settings field mid-edit. A sent composer is cleared, so it no
  // longer counts.
  function unsentText() {
    var found = false;
    edited.forEach(function (el) {
      if (!el.isConnected) { edited.delete(el); return; }
      if (hasText(el)) found = true;
    });
    if (found) return true;
    var active = document.activeElement;
    return !!(active && active !== document.body &&
      (active.isContentEditable || /^(TEXTAREA|INPUT)$/.test(active.tagName)) && hasText(active));
  }

  function visible(el) {
    if (typeof el.checkVisibility === 'function') return el.checkVisibility();
    return el.getClientRects().length > 0;
  }

  function busy() {
    var dialogs = document.querySelectorAll(
      'dialog[open], [aria-modal="true"], [class*="modal"].open, [class*="overlay"].open');
    for (var i = 0; i < dialogs.length; i++) if (visible(dialogs[i])) return 'dialog';
    var media = document.querySelectorAll('audio, video');
    for (var j = 0; j < media.length; j++) if (!media[j].paused && !media[j].ended) return 'media';
    try { if (window.speechSynthesis && window.speechSynthesis.speaking) return 'speech'; } catch (_) {}
    try {
      if (sessionStorage.getItem('ccc-updating') || sessionStorage.getItem('ccc-restarting')) return 'restart';
    } catch (_) {}
    return '';
  }

  function unusedFor() {
    var quiet = Date.now() - lastInput;
    if (document.visibilityState === 'hidden') return quiet >= QUIET_MS ? 'hidden' : '';
    return quiet >= IDLE_MS ? 'idle' : '';
  }

  function guarded(build) {
    try {
      var prior = JSON.parse(sessionStorage.getItem(GUARD_KEY) || 'null');
      return !!(prior && prior.build === build && Date.now() - prior.at < GUARD_MS);
    } catch (_) { return false; }
  }

  function log(msg) {
    try {
      fetch('/api/client-log', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ msg: msg }),
        keepalive: true,
      }).catch(function () {});
    } catch (_) {}
  }

  function scheduleRetry() {
    if (retryTimer) return;
    retryTimer = setTimeout(function () { retryTimer = 0; maybeReload(); }, RETRY_MS);
  }

  function maybeReload() {
    if (!target || target === own) return;
    // A reload that still served an older page must not loop.
    if (guarded(target)) return;
    var why = unusedFor();
    if (!why || unsentText() || busy()) { scheduleRetry(); return; }
    try {
      sessionStorage.setItem(GUARD_KEY, JSON.stringify({ build: target, from: own, at: Date.now() }));
    } catch (_) { return; }  // no loop guard available: never reload blind
    log('[BUILD-RELOAD] ' + own + ' -> ' + target + ' (' + why + ')');
    location.reload();
  }

  // CCC-741: pre-cache the confirmed build's changed scripts and styles
  // (immutable URLs) a few at a time before any reload, so the reload, or
  // the next launch of an installed app, boots from cache instead of
  // fetching ~1 MB over a slow link while the user waits.
  var warmed = '';
  var WARM_PARALLEL = 2;
  function warm(build) {
    if (warmed === build) return Promise.resolve();
    warmed = build;
    try {
      var c = navigator.connection;
      if (c && c.saveData) return Promise.resolve();
    } catch (_) {}
    var have = new Set();
    document.querySelectorAll('script[src], link[rel="stylesheet"][href]').forEach(function (el) {
      try {
        var u = new URL(el.src || el.href, location.href);
        if (u.origin === location.origin) have.add(u.pathname + u.search);
      } catch (_) {}
    });
    return fetch('/api/client-build?assets=1', { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (!d || d.build !== build || !Array.isArray(d.assets)) return;
        var todo = d.assets.filter(function (u) {
          return typeof u === 'string' && /^\/static\/[^?]+\?v=/.test(u) && !have.has(u);
        });
        var t0 = Date.now();
        var done = 0;
        function next() {
          var u = todo.shift();
          if (!u) return Promise.resolve();
          return fetch(u, { credentials: 'same-origin', priority: 'low' })
            .then(function (r) { return r.ok ? r.arrayBuffer() : null; })
            .then(function (b) { if (b) done++; }, function () {})
            .then(next);
        }
        var n = todo.length;
        var lanes = [];
        for (var i = 0; i < WARM_PARALLEL; i++) lanes.push(next());
        return Promise.all(lanes).then(function () {
          if (n) log('[BUILD-WARM] ' + own + ' -> ' + build + ' cached ' + done + '/' + n + ' in ' + (Date.now() - t0) + 'ms');
        });
      })
      .catch(function () {});
  }

  function check() {
    if (checking) return;
    checking = true;
    lastCheck = Date.now();
    fetch('/api/client-build', { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        var build = d && typeof d.build === 'string' ? d.build : '';
        if (!build) return;
        if (build === own) { seen = ''; target = ''; return; }
        if (build === seen || build === target) {
          target = build;
          return warm(build).then(maybeReload);
        } else {
          // A deploy can land files one by one: act only on a build that
          // is still current a little later.
          seen = build;
          setTimeout(check, CONFIRM_MS);
        }
      })
      .catch(function () {})
      .then(function () { checking = false; });
  }

  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState !== 'hidden') {
      // An installed phone app resumes this page instead of launching anew;
      // look for a new build then, so its next launch starts warm.
      if (!target && Date.now() - lastCheck >= CONFIRM_MS) check();
      return;
    }
    if (target) setTimeout(maybeReload, QUIET_MS);
    else if (Date.now() - lastCheck >= CONFIRM_MS) check();
  });
  setInterval(check, CHECK_MS);

  // Test hook (read-only state plus the decision inputs).
  window.__cccClientBuild = {
    own: own,
    state: function () { return { seen: seen, target: target, unused: unusedFor(), unsent: unsentText(), busy: busy() }; },
    check: check,
    warm: warm,
  };
})();
