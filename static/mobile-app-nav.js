/* Keep app navigation in the dashboard shell, using the rail catalog. */
(function () {
  'use strict';
  if (window.self !== window.top) return;
  const mobile = () => matchMedia('(max-width: 1200px) and (pointer: coarse), (max-width: 700px)').matches || new URLSearchParams(location.search).get('mobile') === '1';
  let apps = window.cccRailApps || [], active = '', frame;
  const dashboard = !!document.getElementById('mobileBottomNav');
  // A URL-scoped trial applies to one app in this dashboard window.
  const preview = new URLSearchParams(location.search).get('workspace_preview');
  const attached = new Map();
  // Every session an app has used as its agent, current one included.
  const history = new Map();
  const usedBy = (item, session) => attached.get(item.id) === session || !!history.get(item.id)?.includes(session);
  const closedKey = id => 'ccc-closed-app-session:' + id;
  function isClosed(id, session) {
    try { return sessionStorage.getItem(closedKey(id)) === session; } catch (_) { return false; }
  }
  const selectedSessions = new WeakMap();
  let shownSession = '';
  const appFor = session => session && (apps.find(item => attached.get(item.id) === session)
    || apps.find(item => usedBy(item, session)));
  // The phone layout hides pane title bars, so its header carries the button.
  function syncPhoneButton() {
    const title = document.getElementById('mobileConvTitle');
    if (!title) return;
    const pane = document.querySelector('.conv-pane');
    const app = appFor(shownSession || (pane && (selectedSessions.get(pane) || pane.dataset.convId)));
    let button = title.parentNode.querySelector(':scope > .ccc-reopen-app');
    if (!app) { button?.remove(); return; }
    if (!button) {
      button = document.createElement('button');
      button.type = 'button';
      button.className = 'ccc-reopen-app ccc-reopen-app-phone';
      button.onclick = () => open(button.dataset.app, true, false, undefined, button.dataset.session);
      title.after(button);
    }
    button.dataset.app = app.id;
    button.dataset.session = shownSession || (pane && (selectedSessions.get(pane) || pane.dataset.convId)) || "";
    button.textContent = 'Open ' + app.label;
  }
  function syncAppButtons() {
    if (!dashboard) return;
    syncPhoneButton();
    for (const pane of document.querySelectorAll('.conv-pane')) {
      const bar = pane.querySelector('[data-role="pane-titlebar"]');
      if (!bar) continue;
      const session = selectedSessions.get(pane) || pane.dataset.convId;
      // The app this session runs now wins over one that used it earlier.
      const app = appFor(session);
      let button = bar.querySelector('.ccc-reopen-app');
      if (!app) { button?.remove(); continue; }
      if (!button) {
        button = document.createElement('button');
        button.type = 'button';
        button.className = 'ccc-reopen-app';
        button.onclick = () => open(button.dataset.app, true, false, undefined, button.dataset.session);
        bar.append(button);
      }
      button.dataset.app = app.id;
      button.dataset.session = session;
      button.textContent = 'Open ' + app.label;
    }
  }
  if (dashboard) {
    window.addEventListener('ccc:conversation-selected', event => {
      if (event.detail.paneEl) selectedSessions.set(event.detail.paneEl, event.detail.threadId);
      shownSession = event.detail.threadId || '';
      syncAppButtons();
    });
    // The overview resolves saved attachments and session handoffs on the server.
    fetch('/api/apps/routines', {cache:'no-store'}).then(r => r.json()).then(r => {
      for (const [id, info] of Object.entries(r.apps || {})) {
        if (!attached.has(id)) attached.set(id, info.agent);
        history.set(id, (info.related_sessions || info.sessions || []).concat(history.get(id) || []));
      }
      syncAppButtons();
    }).catch(() => {});
    window.cccOpenPreviewSession = session => {
      const match = apps.find(app => {
        const bound = frame?.dataset.previewApp === app.id ? frame.dataset.previewSession : attached.get(app.id);
        return bound === session && !isClosed(app.id, session);
      });
      return !!session && !!match && open(match.id, true, false, 'agent');
    };
    window.addEventListener('ccc:app-attachment', event => {
      if (frame && event.detail.frame === frame) {
        attached.set(event.detail.app, event.detail.session);
        if (event.detail.session) history.set(event.detail.app, (history.get(event.detail.app) || []).concat(event.detail.session));
        syncAppButtons();
      }
    });
    window.cccCloseAppView = async (source, id, session, returnTo) => {
      if (source !== frame || frame.hidden) return;
      await window.__cccEnsureDashboard?.();
      if (source !== frame || frame.hidden || frame.dataset.previewApp !== id) return;
      if (session) {
        try { sessionStorage.setItem(closedKey(id), session); } catch (_) {}
      }
      if (!active) active = id; // A deep link can paint before dashboard navigation boots.
      close(true);
      if (returnTo || session) window.cccOpenSession(returnTo || session);
    };
  }
  // Warm the last app once the dashboard is idle.
  const LAST_KEY = 'ccc-app-last', WARM_DAYS = 3, WARM_AFTER_MS = 2500;
  const style = document.createElement('style');
  style.textContent = `
    #cccMobileAppFrame { position:fixed; top:calc(var(--app-vv-top, 0px) + env(safe-area-inset-top, 0px)); left:env(safe-area-inset-left, 0px); width:calc(100% - env(safe-area-inset-left, 0px) - env(safe-area-inset-right, 0px)); height:max(0px, calc(var(--app-vh, 100dvh) - env(safe-area-inset-top, 0px) - var(--ccc-mobile-app-nav-height, 70px))); border:0; background:var(--bg,#0f1115); z-index:900; }
    .ccc-reopen-app-phone { max-width:40%; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; margin-right:6px; }
    html:not(.has-mobile-bottom-nav) .ccc-reopen-app-phone { display:none; }
    .ccc-reopen-app { flex:none; font:inherit; font-size:12px; color:var(--accent); background:var(--surface); border:1px solid var(--border); border-radius:5px; padding:4px 8px; cursor:pointer; }
    #cccMobileAppFrame[hidden] { display:none; }
    html:not(.has-mobile-bottom-nav) #cccMobileAppFrame { top:0; left:var(--ccc-app-left, var(--ccc-rail-w, 76px)); width:calc(100% - var(--ccc-app-left, var(--ccc-rail-w, 76px))); height:100%; }
    body.ccc-mobile-app-open #pwaInstallBanner { display:none !important; }
    body.has-mobile-bottom-nav #mobileBottomNav { bottom:auto; top:calc(var(--app-vv-top, 0px) + var(--app-vh, 100dvh)); transform:translateY(-100%); padding:4px max(4px, env(safe-area-inset-right, 0px)) max(2px, env(safe-area-inset-bottom, 0px)) max(4px, env(safe-area-inset-left, 0px)); }
    body.ccc-mobile-app-open.has-mobile-bottom-nav #mobileBottomNav { display:flex !important; z-index:950; }
    html.ccc-mobile-app-open.has-mobile-bottom-nav #cccMobileAppFrame[data-agent-panel] { --ccc-mobile-app-nav-height: env(safe-area-inset-bottom, 0px); }
    /* Retain the measured nav height so switching back fits the frame in the same layout pass. */
    html.ccc-mobile-app-open.has-mobile-bottom-nav.ccc-app-agent-panel #mobileBottomNav { visibility:hidden; }
    body.has-mobile-nav-menu-open #pwaInstallBanner { display:none !important; }
    #mobileBottomNav .mobile-nav-menu { max-height:calc(100dvh - 100px); overflow-y:auto; overscroll-behavior:contain; min-width:220px; max-width:calc(100vw - 16px); }
    #mobileBottomNav .ccc-mobile-app-list { display:flex; flex-direction:column; border-top:1px solid var(--border); margin-top:6px; padding-top:6px; }
    #mobileBottomNav .ccc-mobile-settings { border-top:1px solid var(--border); margin-top:6px; border-radius:0; position:sticky; bottom:-6px; z-index:1; background:var(--surface, #161b22); }
    #mobileBottomNav .ccc-mobile-app-list .mobile-nav-btn, #mobileBottomNav .ccc-mobile-settings, #mobileBottomNav .ccc-mobile-system, #mobileBottomNav .ccc-guided-decisions-shortcut { flex:none; flex-direction:row; justify-content:flex-start; gap:12px; min-height:44px; padding:8px 12px; }
    #mobileBottomNav .ccc-mobile-app-list .mobile-nav-label, #mobileBottomNav .ccc-mobile-settings .mobile-nav-label, #mobileBottomNav .ccc-mobile-system .mobile-nav-label, #mobileBottomNav .ccc-guided-decisions-shortcut .mobile-nav-label { font-size:15px; }
    #mobileBottomNav .ccc-mobile-app-heading { padding:8px 12px; color:var(--text-muted); font-size:12px; }
    #mobileBottomNav[data-ccc-apps-open] .mobile-nav-menu:not([hidden]) { display:flex; }
    body.ccc-mobile-app-open #mobileBottomNav > [data-mobile-nav] { color:var(--text-muted); }
    body.ccc-mobile-app-open #mobileBottomNav > [data-mobile-nav="launchpad"] { color:var(--green); }
  `;
  document.head.appendChild(style);
  // index.html starts the frame itself when the page loads on an open app.
  frame = (dashboard && document.getElementById('cccMobileAppFrame')) || undefined;
  if (frame) frame.removeAttribute('style');
  function syncAgentPanel() {
    document.documentElement.classList.toggle('ccc-app-agent-panel', !!frame && !frame.hidden && frame.hasAttribute('data-agent-panel'));
  }
  window.addEventListener('ccc:app-agent-panel', event => {
    if (event.detail.frame === frame) syncAgentPanel();
  });
  syncAgentPanel();

  function appURL(app) {
    // External apps already have a same-origin /app/<id> wrapper from /api/apps.
    try { const u = new URL(app.nav || app.url, location.origin); return u.origin === location.origin ? u : null; } catch (_) { return null; }
  }
  function setMenu(open) {
    const nav = document.getElementById('mobileBottomNav');
    if (!nav) return;
    nav.toggleAttribute('data-ccc-apps-open', open);
    nav.querySelector('.mobile-nav-menu').hidden = !open;
    nav.querySelectorAll('[data-mobile-nav-menu], :scope > [data-mobile-nav="more"]').forEach(b => b.setAttribute('aria-expanded', String(open)));
    if (open && typeof window.cccRefreshRail === 'function') window.cccRefreshRail();
  }
  function mark() {
    document.querySelectorAll('[data-mobile-app]').forEach(el => {
      const on = el.dataset.mobileApp === active;
      el.classList.toggle('is-active', on);
      if (on) el.setAttribute('aria-current','page'); else el.removeAttribute('aria-current');
    });
    if (active && typeof window.cccMarkRailActive === 'function') window.cccMarkRailActive(active);
  }
  function close(push, coreId = 'sessions') {
    if (!active) return;
    active = '';
    if (frame) frame.hidden = true;
    syncAgentPanel();
    document.documentElement.classList.remove('ccc-mobile-app-open');
    document.body.classList.remove('ccc-mobile-app-open');
    if (typeof window.cccSwitchCoreApp === 'function') window.cccSwitchCoreApp(coreId, {push:false,force:true});
    mark();
    if (push) history.pushState({}, '', '/');
  }
  function open(id, push, pageLoad, entryMode, session) {
    const app = apps.find(a => a.id === id), url = app && appURL(app);
    if (!app || !url) return false;
    setMenu(false);
    if (id === 'apps' && dashboard && window.cccFF?.('app_rail') && window.cccOpenLaunchpad) {
      if (mobile() || !push) close(false);
      if (!push && frame?.dataset.early && !active) {
        frame.hidden = true;
        document.documentElement.classList.remove('ccc-mobile-app-open');
        document.body.classList.remove('ccc-mobile-app-open');
      }
      if (!push || (mobile() && new URLSearchParams(location.search).has('ccc_app'))) history.replaceState({}, '', '/');
      return window.cccOpenLaunchpad();
    }
    if (id === 'sessions' || id === 'queues') {
      close(false, id);
      return typeof window.cccSwitchCoreApp === 'function' && window.cccSwitchCoreApp(id, {push, force:true});
    }
    if (!dashboard) { location.href = '/?ccc_app=' + encodeURIComponent(id); return; }
    if (typeof window.cccSwitchCoreApp !== 'function') return false;
    window.cccSwitchCoreApp('sessions', {push:false});
    document.body.classList.remove('mobile-ask-open');
    if (!frame) {
      frame = document.createElement('iframe'); frame.id = 'cccMobileAppFrame';
      document.body.appendChild(frame);
    }
    if (push && entryMode !== 'agent') {
      try { sessionStorage.removeItem(closedKey(id)); } catch (_) {}
    }
    const trial = id === preview && url.pathname.startsWith('/view/');
    if (trial) url.searchParams.set('workspace_preview', id);
    const mode = entryMode || 'app';
    frame.dataset.workspaceMode = mode;
    // The session whose "Open app" button was pressed stays beside the app.
    frame.dataset.entrySession = session || '';
    const target = url.pathname + url.search + url.hash;
    const kept = frame.dataset.appUrl === target;
    if (!kept) {
      frame.removeAttribute('data-agent-panel');
      delete frame.dataset.previewApp;
      delete frame.dataset.previewSession;
      // When the wait for this app began, for its load time: the page request
      // on a link to the app, this moment on a tap.
      frame.dataset.waitFrom = pageLoad ? '0' : String(Math.round(performance.now()));
      // Replacing the child location keeps app switching to one history entry.
      try { frame.contentWindow.location.replace(target); } catch (_) { frame.src = target; }
      frame.dataset.appUrl = target;
    }
    const wasParked = frame.hidden || frame.dataset.parked === '1';
    delete frame.dataset.parked; frame.style.visibility = ''; frame.style.pointerEvents = '';
    frame.removeAttribute('aria-hidden'); frame.removeAttribute('tabindex');
    frame.title = app.label; frame.hidden = false; active = id;
    syncAgentPanel();
    if (kept && wasParked) { try { frame.contentWindow.dispatchEvent(new Event('ccc:app-shown')); } catch (_) {} }
    try { localStorage.setItem(LAST_KEY, JSON.stringify({id, at: Date.now()})); } catch (_) {}
    document.documentElement.classList.add('ccc-mobile-app-open');
    document.body.classList.add('ccc-mobile-app-open');
    document.title = app.label + ' · CCC';
    mark();
    if (kept && url.pathname.startsWith('/view/') && (push || pageLoad || entryMode)) frame.contentWindow.dispatchEvent(new Event('ccc:workspace-entry'));
    if (push) {
      const params = new URLSearchParams({ccc_app:id});
      if (preview) params.set('workspace_preview', preview);
      const state = {cccMobileApp:id};
      if (url.pathname.startsWith('/view/')) state.workspaceMode = mode;
      history.pushState(state, '', '/?' + params);
    }
    return true;
  }
  if (dashboard) window.cccOpenApp = id => open(id, true);
  let restored = false;
  function restore(e) {
    // The app frame can be ready before the surrounding dashboard boots.
    // Keep it mounted until the core navigation functions are installed.
    if (window.__cccDeferDashboardBoot) {
      const id = new URLSearchParams(location.search).get('ccc_app');
      if (id && (id === 'apps' || !apps.some(app => app.id === id)) && window.__cccEnsureDashboard) {
        window.__cccEnsureDashboard();
      }
      return;
    }
    // Until the page's own app has opened (the app list can arrive after the
    // first try), a restore belongs to the page load; later ones are back/forward.
    const pageLoad = !restored && !(e && e.type === 'popstate');
    const id = new URLSearchParams(location.search).get('ccc_app');
    if (!id) { restored = true; close(false, location.pathname === '/q2.html' ? 'queues' : 'sessions'); return; }
    const opened = open(id, false, pageLoad, (pageLoad || e?.type === 'popstate') ? history.state?.workspaceMode : undefined);
    if (opened || !pageLoad) restored = true;
    // The early frame came from a saved app list: drop it if the app is gone.
    if (!opened && frame && !active && frame.dataset.early) {
      document.documentElement.classList.remove('ccc-mobile-app-open');
      document.body.classList.remove('ccc-mobile-app-open');
      frame.remove(); frame = undefined;
    }
  }
  function prewarm() {
    if (frame || active || document.hidden || mobile()) return;
    if (navigator.connection && navigator.connection.saveData) return;
    let last = null;
    try { last = JSON.parse(localStorage.getItem(LAST_KEY) || 'null'); } catch (_) {}
    if (!last || !(Date.now() - last.at < WARM_DAYS * 864e5)) return;
    const app = apps.find(a => a.id === last.id), url = app && appURL(app);
    if (!app || app.enabled === false || !url || !url.pathname.startsWith('/view/')) return;
    frame = document.createElement('iframe'); frame.id = 'cccMobileAppFrame'; frame.title = app.label;
    frame.dataset.appUrl = url.pathname + url.search + url.hash;
    // Laid out at full size but not shown, so its first layout is the real one.
    frame.dataset.parked = '1'; frame.style.visibility = 'hidden'; frame.style.pointerEvents = 'none';
    frame.setAttribute('aria-hidden', 'true'); frame.tabIndex = -1;
    frame.src = frame.dataset.appUrl;
    document.body.appendChild(frame);
  }
  function render() {
    if (!dashboard) {
      if (!mobile()) return;
      const current = apps.filter(a => a.id !== 'sessions').find(a => {
        const u = appURL(a); return u && u.pathname === location.pathname;
      });
      if (current) location.replace('/?ccc_app=' + encodeURIComponent(current.id));
      return;
    }
    const nav = document.getElementById('mobileBottomNav'), menu = nav.querySelector('.mobile-nav-menu');
    if (!menu) return;
    let list = menu.querySelector('.ccc-mobile-app-list');
    if (!list) { list = document.createElement('div'); list.className = 'ccc-mobile-app-list'; list.setAttribute('role','group'); list.setAttribute('aria-label','Apps'); menu.appendChild(list); }
    list.replaceChildren();
    const heading = document.createElement('span'); heading.className = 'ccc-mobile-app-heading'; heading.textContent = 'Apps'; list.appendChild(heading);
    menu.querySelectorAll('[data-guided-decisions-shortcut]').forEach(el => el.remove());
    apps.filter(a => a.enabled !== false && appURL(a)).forEach(app => {
      const a = document.createElement('a'); a.className = 'mobile-nav-btn'; a.dataset.mobileApp = app.id;
      a.href = app.id === 'sessions' ? '/' : '/?ccc_app=' + encodeURIComponent(app.id); a.setAttribute('role','menuitem');
      const icon = document.createElement('span'); icon.className = 'mobile-nav-icon'; icon.textContent = app.icon || ''; icon.setAttribute('aria-hidden','true');
      const label = document.createElement('span'); label.className = 'mobile-nav-label'; label.textContent = app.label;
      a.append(icon,label);
      if (app.id === 'decision-guide') {
        a.classList.add('ccc-guided-decisions-shortcut');
        a.dataset.guidedDecisionsShortcut = '';
        menu.prepend(a);
      } else list.appendChild(a);
    });
    // Settings sits at the bottom of the full (advanced) menu; Simple mode
    // already has its own Settings entry at the top.
    let settings = menu.querySelector('[data-mobile-settings]');
    if (!settings) {
      settings = document.createElement('button'); settings.type = 'button'; settings.className = 'mobile-nav-btn ccc-mobile-settings';
      settings.dataset.mobileNav = 'more'; settings.dataset.mobileSettings = ''; settings.dataset.navChrome = 'advanced';
      settings.setAttribute('role','menuitem'); settings.setAttribute('aria-label','Settings');
      const icon = document.createElement('span'); icon.className = 'mobile-nav-icon'; icon.textContent = '⚙'; icon.setAttribute('aria-hidden','true');
      const label = document.createElement('span'); label.className = 'mobile-nav-label'; label.textContent = 'Settings';
      settings.append(icon,label);
    }
    menu.appendChild(settings);
    mark();
    if (document.readyState === 'complete') restore();
  }
  window.addEventListener('ccc:apps', e => { apps = e.detail; render(); syncAppButtons(); });
  if (!dashboard) window.addEventListener('resize', render);
  window.addEventListener('popstate', restore);
  window.addEventListener('ccc:dashboard-ready', restore);
  window.addEventListener('load', restore);
  if (dashboard) {
    const warmSoon = () => setTimeout(() => (window.requestIdleCallback || setTimeout)(prewarm, {timeout: 4000}), WARM_AFTER_MS);
    if (document.readyState === 'complete') warmSoon(); else window.addEventListener('load', warmSoon);
    const nav = document.getElementById('mobileBottomNav');
    const simpleMore = nav.querySelector(':scope > [data-mobile-nav="more"]');
    if (simpleMore) {
      simpleMore.setAttribute('aria-label','More'); simpleMore.title = 'More'; simpleMore.setAttribute('aria-haspopup','menu');
      simpleMore.querySelector('.mobile-nav-label').textContent = 'More';
      const settings = simpleMore.cloneNode(true); settings.removeAttribute('aria-haspopup'); settings.title = 'Settings'; settings.setAttribute('aria-label','Settings'); settings.setAttribute('role','menuitem'); settings.querySelector('.mobile-nav-label').textContent = 'Settings';
      nav.querySelector('.mobile-nav-menu').prepend(settings);
    }
    // Keep diagnostics reachable from Simple Home as well as the session list.
    // The canonical launcher owns the dialog and its restart safeguards.
    const system = document.createElement('button'); system.type = 'button';
    system.id = 'mobileSystemHealthBtn'; system.className = 'mobile-nav-btn ccc-mobile-system';
    system.setAttribute('role', 'menuitem');
    const systemLabel = document.createElement('span'); systemLabel.className = 'mobile-nav-label';
    systemLabel.textContent = 'System Health & restart…'; system.append(systemLabel);
    system.addEventListener('click', event => {
      event.preventDefault(); event.stopPropagation(); setMenu(false);
      document.getElementById('systemStatusBtn')?.click();
    });
    nav.querySelector('.mobile-nav-menu').prepend(system);
    const measure = () => document.documentElement.style.setProperty('--ccc-mobile-app-nav-height', nav.getBoundingClientRect().height + 'px');
    new ResizeObserver(measure).observe(nav);
    nav.addEventListener('click', e => {
      const app = e.target.closest('[data-mobile-app]');
      if (app) { if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return; e.preventDefault(); e.stopImmediatePropagation(); open(app.dataset.mobileApp, true); return; }
      if (e.target.closest('[data-mobile-nav-menu]') || e.target.closest('[data-mobile-nav]') === simpleMore) {
        e.preventDefault(); e.stopImmediatePropagation(); setMenu(nav.querySelector('.mobile-nav-menu').hidden); return;
      }
      if (e.target.closest('[data-mobile-nav]')) { close(true); setMenu(false); }
    }, true);
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && !nav.querySelector('.mobile-nav-menu').hidden) { setMenu(false); (document.body.classList.contains('ccc-simple-mode') ? simpleMore : nav.querySelector('[data-mobile-nav-menu]')).focus(); } });
  }
  render();
})();
