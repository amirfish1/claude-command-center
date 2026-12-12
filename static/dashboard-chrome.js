// Keep only the compact brand and quick actions while browsing a long list.
(function initMobileHomeCollapse() {
  const sidebar = document.querySelector('.sidebar');
  const title = sidebar?.querySelector('.sh-title-row');
  if (!sidebar || !title) return;
  const query = matchMedia('(max-width: 1200px) and (pointer: coarse), (max-width: 700px)');
  const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
  const searchRow = sidebar.querySelector('.new-session-primary-row');
  const keyboardSearch = () => document.documentElement.classList.contains('ccc-software-keyboard-open')
    && searchRow?.matches('.is-search-open:has(> #sidebarSearchField)');
  let folds = [];
  let progress = 0;
  const bands = () => [sidebar.querySelector('.mobile-home-status'), sidebar.querySelector('.worker-activity-line'), sidebar.querySelector(':scope > .new-session-panel')].filter(Boolean);
  const finishFolds = () => {
    for (const {animation, cleanup} of folds) {
      animation.cancel();
      cleanup();
    }
    folds = [];
  };
  const setProgress = next => {
    next = Math.max(0, Math.min(1, next));
    if (next === progress) return;
    const previous = progress;
    progress = next;
    if (!next && folds.length && performance.now() - lastScrollAt < 160 && !reducedMotion.matches) {
      // At the top mid-flick: the folds already show the open header, so
      // keep them until the scroll rests (settle() removes them).
      for (const {animation} of folds) animation.currentTime = 0;
      settleWhenIdle();
      return;
    }
    if (!next || reducedMotion.matches) {
      finishFolds();
      document.body.classList.toggle('mobile-home-collapsed', next > 0.5);
      for (const el of bands()) el.inert = next > 0.5;
      return;
    }
    if (!folds.length && (previous === 0 || previous === 1)) {
      // Measure the two endpoints once. Scroll events only scrub transforms
      // and clipping; they never resize the header on each frame.
      document.body.classList.remove('mobile-home-collapsed');
      const lists = [...sidebar.querySelectorAll(':scope > #convListPanel, :scope > #simpleHome, :scope > #simpleHistory')];
      const before = lists.map(el => el.getBoundingClientRect());
      const bandRects = bands().map(el => ({el, rect:el.getBoundingClientRect()}));
      const sidebarRect = sidebar.getBoundingClientRect();
      const roof = sidebar.querySelector('.sidebar-header-brand')?.getBoundingClientRect().bottom || sidebarRect.top;
      document.body.classList.add('mobile-home-collapsed');
      const after = lists.map(el => el.getBoundingClientRect());
      const run = (el, frames, cleanup) => {
        const animation = el.animate(frames, {duration:1, fill:'both', easing:'linear'});
        animation.pause();
        folds.push({animation, cleanup});
      };
      lists.forEach((el, i) => {
        const delta = before[i].top - after[i].top;
        if (!before[i].height || !after[i].height || Math.abs(delta) < 0.5) return;
        // Keep the bottom filled even while the list is translated down.
        el.style.setProperty('--mobile-home-fold-height', Math.max(before[i].height, after[i].height) + 'px');
        el.classList.add('mobile-home-list-moving');
        run(el, [{transform:`translateY(${delta}px)`}, {transform:'translateY(0)'}], () => {
          el.classList.remove('mobile-home-list-moving');
          el.style.removeProperty('--mobile-home-fold-height');
        });
      });
      for (const {el, rect} of bandRects) {
        if (!rect.height) continue;
        for (const [key, value] of Object.entries({top:rect.top - sidebarRect.top, left:rect.left - sidebarRect.left, width:rect.width, height:rect.height})) {
          el.style.setProperty('--mobile-home-fold-' + key, value + 'px');
        }
        el.classList.add('mobile-home-folding');
        const travel = Math.max(rect.height, rect.bottom - roof);
        const startClip = Math.max(0, Math.min(1, (rect.top - roof) / travel));
        // Each band slides behind the brand's lower edge, rather than
        // fading in place or vanishing as soon as a threshold is crossed.
        const frames = [{offset:0, transform:'translateY(0)', clipPath:'inset(0px 0 0)'}];
        if (startClip > 0) frames.push({offset:startClip, transform:`translateY(${-travel * startClip}px)`, clipPath:'inset(0px 0 0)'});
        frames.push({offset:1, transform:`translateY(${-travel}px)`, clipPath:`inset(${rect.height}px 0 0)`});
        run(el, frames, () => {
          el.classList.remove('mobile-home-folding');
          for (const key of ['top', 'left', 'width', 'height']) el.style.removeProperty('--mobile-home-fold-' + key);
        });
      }
      document.getElementById('localCiMobileList')?.classList.remove('is-expanded');
      document.querySelector('#localCiMobileList .local-ci-mobile-toggle')?.setAttribute('aria-expanded', 'false');
    }
    for (const el of bands()) el.inert = true;
    for (const {animation} of folds) animation.currentTime = next;
    // Tearing the folds down changes the list's box and compositing layers.
    // iOS ends a momentum scroll when that happens, so wait for rest.
    if (next === 1) settleWhenIdle();
  };
  // Endpoint cleanup and the unfold at the top run only once scrolling stops.
  let lastScrollAt = 0;
  let idleTimer = 0;
  let unfoldFrame = 0;
  let activeScroller = null;
  const settle = () => {
    idleTimer = 0;
    const wait = 160 - (performance.now() - lastScrollAt);
    if (wait > 0) { idleTimer = setTimeout(settle, wait); return; }
    if (progress === 1 && folds.length) finishFolds();
    else if (progress === 0 && folds.length) {
      finishFolds();
      document.body.classList.remove('mobile-home-collapsed');
      for (const el of bands()) el.inert = false;
    }
    if (progress === 1 && !folds.length && activeScroller && activeScroller.scrollTop <= 4) unfold();
  };
  function settleWhenIdle() { if (!idleTimer) idleTimer = setTimeout(settle, 160); }
  function unfold() {
    if (reducedMotion.matches) { setProgress(0); return; }
    const start = performance.now();
    const step = now => {
      const t = Math.min(1, (now - start) / 220);
      setProgress(1 - (1 - Math.pow(1 - t, 3)));
      unfoldFrame = t < 1 ? requestAnimationFrame(step) : 0;
    };
    unfoldFrame = requestAnimationFrame(step);
  }
  let revealBands = () => {};
  for (const [kind, label, glyph] of [['search','Search sessions','⌕'], ['new','New session','+']]) {
    const button = document.createElement('button');
    button.type = 'button'; button.className = 'mobile-home-quick mobile-home-' + kind;
    button.setAttribute('aria-label', label); button.textContent = glyph;
    button.addEventListener('click', () => {
      if (kind === 'new') document.getElementById('sidebarNewBtn')?.click();
      else { setProgress(0); revealBands(); document.getElementById('sidebarSearchBtn')?.click(); document.getElementById('convSearch')?.focus(); }
    });
    title.append(button);
  }
  sidebar.addEventListener('scroll', event => {
    if (!query.matches || document.body.classList.contains('mobile-show-main')) return;
    if (document.body.classList.contains('mobile-home-scrollaway') || keyboardSearch()) return;
    const scroller = event.target;
    if (!scroller.matches('#convList, #simpleHome, #simpleHistory, .conv-archived-list, [data-role="current-sessions-scroll"], .fq-recent-rows')) return;
    if (document.activeElement?.matches('input,textarea,select')) return;
    lastScrollAt = performance.now();
    activeScroller = scroller;
    if (unfoldFrame) { cancelAnimationFrame(unfoldFrame); unfoldFrame = 0; }
    settleWhenIdle();
    // Fully folded: don't rebuild the folds during a flick back up (that
    // stopped the momentum). The header unfolds once the list rests at the top.
    if (progress === 1 && !folds.length && !reducedMotion.matches) return;
    if (scroller.scrollTop <= 4) setProgress(0);
    else if (progress || scroller.scrollHeight > scroller.clientHeight + 180) {
      setProgress((scroller.scrollTop - 4) / 160);
    }
  }, {capture:true, passive:true});
  query.addEventListener('change', () => setProgress(0));
  let viewportWidth = innerWidth;
  window.addEventListener('resize', () => {
    if (innerWidth === viewportWidth) return;
    viewportWidth = innerWidth;
    setProgress(0);
  });
  reducedMotion.addEventListener('change', () => { const next = progress; setProgress(0); setProgress(next); });
  new MutationObserver(() => {
    if (document.body.classList.contains('mobile-show-main')) setProgress(0);
  }).observe(document.body, {attributes:true, attributeFilter:['class']});

  // Main session list on phones: the status, workers and new-session bands
  // are pinned over a spacer at the top of #convList and slide away with it.
  // Scroll events only move those bands; the list's own box and layers never
  // change while it scrolls, so iOS momentum is fully native. The fold above
  // stays for the other phone lists.
  const list = document.getElementById('convList');
  const panel = document.getElementById('convListPanel');
  const brand = sidebar.querySelector('.sidebar-header-brand');
  if (!list || !panel || !brand) return;
  const body = document.body;
  let placed = [];
  let roof = 0;
  let spacer = 0;
  let travel = 0;
  let shift = -1;
  const scrollawayBands = () => [sidebar.querySelector('.sidebar-header .mobile-home-status'),
    sidebar.querySelector('.sidebar-header .worker-activity-line'),
    sidebar.querySelector(':scope > .new-session-panel')].filter(el => el && el.getClientRects().length);
  const wanted = () => query.matches && !body.classList.contains('mobile-show-main')
    && !body.classList.contains('ccc-simple-mode') && !keyboardSearch() && panel.getClientRects().length > 0
    && document.getElementById('todayTray')?.hidden !== false;
  const leave = () => {
    body.classList.remove('mobile-home-scrollaway');
    brand.classList.remove('mobile-home-folded');
    for (const {el} of placed) {
      for (const key of ['transform', 'clip-path', '--mhs-top', '--mhs-left', '--mhs-width']) el.style.removeProperty(key);
      el.inert = false;
    }
    placed = [];
    shift = -1;
    sidebar.style.removeProperty('--mhs-spacer');
  };
  const applyShift = () => {
    if (!placed.length) return;
    const focused = document.activeElement !== body && placed.some(({el}) => el.contains(document.activeElement));
    const next = focused ? 0 : Math.max(0, Math.min(travel, Math.round(list.scrollTop)));
    if (next === shift) return;
    shift = next;
    for (const {el, top, height} of placed) {
      // Each band slides under the brand's lower edge as the list moves up.
      const clip = Math.max(0, Math.min(height, roof - (top - next)));
      el.style.transform = next ? `translate3d(0,${-next}px,0)` : '';
      el.style.clipPath = clip ? `inset(${clip}px 0 0)` : '';
      el.inert = clip >= height;
    }
    brand.classList.toggle('mobile-home-folded', travel > 0 && next >= travel - 1);
  };
  // Search lives in a band: make it focusable; focusin then shows the bands.
  revealBands = () => { for (const {el} of placed) el.inert = false; };
  let measuring = false;
  // Layout work happens only on view, size and header changes, never per scroll.
  const measure = () => {
    if (measuring || (!query.matches && !body.classList.contains('mobile-home-scrollaway'))) return;
    measuring = true;
    // leave() drops the folded header for a moment, and the layout reads below
    // commit that state, so the quick search/+ buttons would vanish and fade
    // back in on every remeasure (CCC-683). No transitions while rebuilding.
    body.classList.add('mobile-home-measuring');
    try {
      const top = list.scrollTop;
      const previousSpacer = body.classList.contains('mobile-home-scrollaway') ? spacer : null;
      leave();
      if (wanted()) {
        if (progress) {
          finishFolds();
          progress = 0;
          body.classList.remove('mobile-home-collapsed');
          for (const el of bands()) el.inert = false;
        }
        const natural = scrollawayBands().map(el => ({el, rect:el.getBoundingClientRect()}));
        const panelTop = panel.getBoundingClientRect().top;
        roof = brand.getBoundingClientRect().bottom;
        body.classList.add('mobile-home-scrollaway');
        placed = natural.map(({el, rect}) => {
          el.style.setProperty('--mhs-top', rect.top + 'px');
          el.style.setProperty('--mhs-left', rect.left + 'px');
          el.style.setProperty('--mhs-width', rect.width + 'px');
          return {el, top:rect.top, height:rect.height};
        });
        spacer = Math.max(0, Math.round(panelTop - panel.getBoundingClientRect().top));
        // Bands stop once the last one is fully under the brand.
        travel = Math.max(0, Math.ceil(Math.max(...placed.map(({top, height}) => top + height), roof) - roof));
        sidebar.style.setProperty('--mhs-spacer', spacer + 'px');
      }
      // Live bands can come and go above the part of the list the user is
      // reading. Keep that content in place, and show the full header at top.
      const spacerChange = top > 0 && previousSpacer !== null && placed.length
        ? spacer - previousSpacer : 0;
      list.scrollTop = top + spacerChange;
      applyShift();
    } finally {
      for (const quick of brand.querySelectorAll('.mobile-home-quick')) getComputedStyle(quick).opacity;
      body.classList.remove('mobile-home-measuring');
      measuring = false;
    }
  };
  let measureFrame = 0;
  const remeasure = () => { if (!measureFrame) measureFrame = requestAnimationFrame(() => { measureFrame = 0; measure(); }); };
  list.addEventListener('scroll', applyShift, {passive:true});
  sidebar.addEventListener('focusin', applyShift);
  sidebar.addEventListener('focusout', () => setTimeout(applyShift));
  query.addEventListener('change', remeasure);
  window.addEventListener('resize', remeasure);
  // Only view switches matter; other body classes change often and a
  // remeasure mid-flick would end the momentum this mode protects.
  const viewKey = () => query.matches
    ? [body.classList.contains('mobile-show-main'), body.classList.contains('ccc-simple-mode'), keyboardSearch(), panel.getClientRects().length > 0].join()
    : '';
  let lastViewKey = viewKey();
  const viewChanges = new MutationObserver(() => {
    if (measuring) return;
    const key = viewKey();
    if (key !== lastViewKey) { lastViewKey = key; remeasure(); }
  });
  const viewAttributes = {attributes:true, attributeFilter:['class']};
  viewChanges.observe(body, viewAttributes);
  viewChanges.observe(document.documentElement, viewAttributes);
  if (searchRow) viewChanges.observe(searchRow, viewAttributes);
  const header = sidebar.querySelector('.sidebar-header');
  if (header) new MutationObserver(remeasure).observe(header, {childList:true});
  const tray = document.getElementById('todayTray');
  if (tray) new MutationObserver(remeasure).observe(tray, {attributes:true, attributeFilter:['hidden']});
  // Band heights change when the CI line expands or the workers line appears.
  const sized = new WeakMap();
  const resizes = new ResizeObserver(entries => {
    if (measuring) return;
    let changed = false;
    for (const entry of entries) {
      const height = Math.round(entry.borderBoxSize?.[0]?.blockSize ?? entry.contentRect.height);
      if (sized.get(entry.target) !== height) { sized.set(entry.target, height); changed = true; }
    }
    if (changed) remeasure();
  });
  const watchBands = () => { for (const el of [sidebar.querySelector('.sidebar-header .mobile-home-status'), sidebar.querySelector('.sidebar-header .worker-activity-line'), sidebar.querySelector(':scope > .new-session-panel'), brand]) if (el) resizes.observe(el); };
  watchBands();
  if (header) new MutationObserver(watchBands).observe(header, {childList:true});
  setTimeout(remeasure);
})();

// Phones: the reader toolbar (last message + speaker) above the transcript
// scrolls away with it, like the session list header. It overlays the top of
// the transcript instead of sitting in a grid row, so hiding it never moves or
// resizes the scroller: iOS ends a momentum flick when that happens. Scroll
// events only translate and clip it. It hides as you scroll either way and
// slides back in over the last stretch above the latest message (and at the
// very top), always 1:1 with the content.
(function initMobileReaderScrollaway() {
  const query = matchMedia('(max-width: 1200px) and (pointer: coarse), (max-width: 700px)');
  const body = document.body;
  const STICKY = ['conv-sticky-header', 'conv-live-tool-strip', 'conv-cache-preview'];
  const tracked = new Set();
  const toolbarOf = pane => pane?.querySelector(':scope > .conv-presentation-toolbar');
  const viewOf = pane => pane?.querySelector(':scope > .conversations-view');
  // Sticky items already stick below the transcript's top padding (the
  // toolbar's height); follow the toolbar up as it slides away.
  const setSticky = (view, shift) => {
    for (const cls of STICKY) for (const el of view.getElementsByClassName(cls)) {
      const top = shift ? -shift + 'px' : '';
      if (el.style.top !== top) el.style.top = top;
    }
  };
  const clearSticky = view => {
    for (const cls of STICKY) for (const el of view.getElementsByClassName(cls)) el.style.top = '';
  };
  const reset = (pane, bar, view) => {
    pane.classList.remove('reader-scrollaway');
    pane.style.removeProperty('--ctb-h');
    if (bar) { bar.style.transform = ''; bar.style.clipPath = ''; bar.inert = false; }
    if (view) { clearSticky(view); view._ctb = null; }
  };
  const applyShift = view => {
    const state = view._ctb;
    if (!state) return;
    const top = view.scrollTop;
    const dist = Math.max(0, view.scrollHeight - view.clientHeight - top);
    state.hidden = Math.min(state.height, state.hidden + Math.abs(top - state.last));
    state.last = top;
    const focused = state.bar.contains(document.activeElement);
    const shift = focused ? 0 : Math.round(Math.min(state.hidden, dist, Math.max(0, top)));
    if (dist <= 0 || top <= 0) state.hidden = shift;
    if (shift === state.shift) return;
    state.shift = shift;
    state.bar.style.transform = shift ? `translate3d(0,${-shift}px,0)` : '';
    state.bar.style.clipPath = shift ? `inset(${shift}px 0 0 0)` : '';
    state.bar.inert = shift >= state.height;
    setSticky(view, shift);
  };
  // Runs only on toolbar size/class changes and viewport changes, never per scroll.
  const measure = pane => {
    const bar = toolbarOf(pane);
    const view = viewOf(pane);
    if (!bar || !view || !pane.isConnected) { tracked.delete(pane); return reset(pane, bar, view); }
    const height = bar.offsetHeight;
    const ok = query.matches && height > 0 && bar.classList.contains('is-reader-only')
      && getComputedStyle(pane).display === 'grid';
    if (!ok) return reset(pane, bar, view);
    const prev = view._ctb?.height || 0;
    if (!pane.classList.contains('reader-scrollaway')) pane.classList.add('reader-scrollaway');
    pane.style.setProperty('--ctb-h', height + 'px');
    // Keep the reading position when the padding above the transcript grows.
    if (prev && height !== prev && view.scrollTop > 0) view.scrollTop += height - prev;
    view._ctb = {bar, height, hidden: view._ctb?.hidden || 0, last: view.scrollTop, shift: -1};
    applyShift(view);
  };
  const sizes = new ResizeObserver(entries => {
    for (const entry of entries) { const pane = entry.target.parentElement; if (pane) measure(pane); }
  });
  const classes = new MutationObserver(records => {
    for (const r of records) { const pane = r.target.parentElement; if (pane) measure(pane); }
  });
  const track = pane => {
    if (!pane || tracked.has(pane)) return;
    const bar = toolbarOf(pane);
    if (!bar) return;
    tracked.add(pane);
    sizes.observe(bar);
    classes.observe(bar, {attributes: true, attributeFilter: ['class', 'hidden']});
    measure(pane);
  };
  const scan = () => { for (const pane of document.querySelectorAll('.conv-pane')) track(pane); };
  document.addEventListener('scroll', event => {
    const view = event.target;
    if (!view.classList?.contains('conversations-view')) return;
    if (!view._ctb) { track(view.parentElement); return; }
    applyShift(view);
  }, {capture: true, passive: true});
  const refocus = event => {
    const pane = event.target.closest?.('.conv-pane.reader-scrollaway');
    const view = viewOf(pane);
    if (view?._ctb) { view._ctb.shift = -1; applyShift(view); }
  };
  document.addEventListener('focusin', refocus);
  document.addEventListener('focusout', () => setTimeout(() => {
    for (const pane of tracked) { const view = viewOf(pane); if (view?._ctb) { view._ctb.shift = -1; applyShift(view); } }
  }));
  query.addEventListener('change', () => { for (const pane of [...tracked]) measure(pane); scan(); });
  new MutationObserver(scan).observe(document.getElementById('convSplit') || body, {childList: true});
  scan();
})();

// CI, usage and savings share one header line on phones and desktop.
(function initMobileHomeStatus() {
  const header = document.querySelector('.sidebar-header');
  const usage = document.getElementById('headroomBars');
  const ci = document.getElementById('localCiMobileList');
  if (!header || !usage || !ci) return;
  const line = document.createElement('div');
  line.className = 'mobile-home-status';
  line.setAttribute('aria-label', 'CI, engine usage and savings');
  line.tabIndex = 0;
  const query = matchMedia('(max-width: 1200px) and (pointer: coarse), (max-width: 700px)');
  const sync = () => {
    // One status line at every width; only phones have the Simple header.
    const simpleHeader = query.matches && document.body.classList.contains('ccc-simple-mode') && document.getElementById('mobileSimpleHeader');
    const destination = simpleHeader || header;
    if (line.parentNode !== destination) destination.append(line);
    if (ci.parentNode !== line) line.append(ci, usage);
  };
  query.addEventListener('change', sync); sync();
  new MutationObserver(sync).observe(document.body, {attributes:true, attributeFilter:['class']});
  // A mouse wheel has no sideways axis: let it reach entries past the sidebar edge.
  line.addEventListener('wheel', event => {
    if (line.scrollWidth <= line.clientWidth || Math.abs(event.deltaY) <= Math.abs(event.deltaX)) return;
    line.scrollLeft += event.deltaY; event.preventDefault();
  }, {passive:false});
  const wordmark = document.querySelector('.msh-wordmark');
  if (wordmark) wordmark.textContent = 'Claude Command Center';
  const close = () => { ci.classList.remove('is-expanded'); ci.querySelector('.local-ci-mobile-toggle')?.setAttribute('aria-expanded', 'false'); };
  document.addEventListener('click', event => { if (!ci.contains(event.target)) close(); });
  document.addEventListener('keydown', event => { if (event.key === 'Escape' && ci.classList.contains('is-expanded')) { close(); ci.querySelector('.local-ci-mobile-toggle')?.focus(); } });
})();

// Local activity plus the last two completed workflow runs, shared across devices.
(function initLocalCiProgress() {
  let busy = false;
  let lastData = {jobs:[], completed:[]};
  const snapshotKey = 'ccc-ci-progress-v1';
  const snapshotMaxAge = 5 * 60 * 1000;
  let snapshotAt = 0;
  let showingSaved = false;
  function saveSnapshot(data) {
    try {
      sessionStorage.setItem(snapshotKey, JSON.stringify({at:snapshotAt,
        data:{jobs:data.jobs || [], completed:(data.completed || []).filter(job => !dismissed.has(job.id))}}));
    } catch (_) { /* Storage may be disabled or full; live progress still works. */ }
  }
  let deploymentJob = null;
  window.addEventListener('ccc-vercel-progress', event => {
    const {repoPath, deployment:d} = event.detail;
    const states = {QUEUED:'Queued', INITIALIZING:'Initializing', BUILDING:'Building',
      READY:'Ready', ERROR:'Failed', CANCELED:'Cancelled', CANCELLED:'Cancelled'};
    deploymentJob = d && states[d.state] ? {
      provider:'vercel', id:'vercel:' + repoPath + ':' + (d.url || d.created_at),
      repo:d.project || String(repoPath || '').split('/').pop(),
      name:d.commit_msg || d.commit_sha || 'Production deployment',
      url:d.url && /^https:\/\//.test(d.url) ? d.url : d.url ? 'https://' + d.url : '',
      status:states[d.state], current_step:states[d.state] + (d.commit_sha ? ' · ' + d.commit_sha : ''),
      done:['READY','ERROR','CANCELED','CANCELLED'].includes(d.state),
      conclusion:d.state === 'READY' ? 'success' : d.state === 'ERROR' ? 'failure' : 'cancelled',
      started_at:d.created_at ? new Date(d.created_at).toISOString() : null,
      completed_at:d.ready_at ? new Date(d.ready_at).toISOString() : null, percent:null,
    } : null;
    render(lastData);
  });
  const dismissed = new Set();
  const expandedGroups = new Set();
  const conclusions = {success:'Passed', failure:'Failed', cancelled:'Cancelled',
    timed_out:'Timed out', skipped:'Skipped', neutral:'Neutral', action_required:'Action required',
    startup_failure:'Failed', stale:'Stopped', unknown:'Completed'};
  function updateTimers() {
    if (document.hidden) return;
    for (const timer of document.querySelectorAll('[data-ci-started-at]')) {
      const end = timer.dataset.ciCompletedAt ? Date.parse(timer.dataset.ciCompletedAt) : Date.now();
      const seconds = Math.max(0, Math.floor((end - Date.parse(timer.dataset.ciStartedAt)) / 1000));
      // Write only real changes: finished runs never change, and each
      // write invalidates layout once a second while the user scrolls.
      if (!Number.isFinite(seconds)) { if (timer.textContent) timer.textContent = ''; continue; }
      const hours = Math.floor(seconds / 3600);
      const minutes = Math.floor(seconds / 60) % 60;
      const text = (hours ? hours + ':' + String(minutes).padStart(2, '0') : String(minutes))
        + ':' + String(seconds % 60).padStart(2, '0');
      if (timer.textContent !== text) timer.textContent = text;
      const title = timer.dataset.ciCompletedAt ? 'Total duration' : 'Time elapsed';
      if (timer.title !== title) timer.title = title;
    }
  }
  function dismissButton(jobs, label) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'local-ci-dismiss';
    button.dataset.ciDismiss = jobs.map(job => job.id).join('|');
    button.setAttribute('aria-label', label);
    button.title = label;
    button.innerHTML = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18"/></svg>';
    button.addEventListener('click', async () => {
      button.disabled = true;
      const failedIds = new Set();
      for (const job of jobs) {
        if (dismissed.has(job.id)) continue;
        try {
          if (job.provider !== 'vercel') {
            const response = await fetch('/api/ci/dismiss', {method:'POST', cccPriority:'user',
              headers:{'Content-Type':'application/json'}, body:JSON.stringify({id:job.id})});
            if (!response.ok) throw new Error('Dismiss failed');
          }
          dismissed.add(job.id);
        } catch (_) { failedIds.add(job.id); }
      }
      saveSnapshot(lastData);
      render(lastData);
      if (failedIds.size) {
        const retry = [...document.querySelectorAll('[data-ci-dismiss]')].find(el => el.dataset.ciDismiss.split('|').some(id => failedIds.has(id)));
        if (retry) {
          retry.title = 'Could not dismiss all checks. Try again.';
          retry.setAttribute('aria-label', retry.title);
        }
      }
    });
    return button;
  }
  const githubIcon = '<svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82a7.65 7.65 0 0 1 2-.27c.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z"/></svg>';
  const machineIcon = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8m-4-4v4"/></svg>';
  const unknownIcon = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 3.2 2.4c-.7.3-.7 1.1-.7 1.6m0 3h.01"/></svg>';
  const cloudIcon = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" aria-hidden="true"><path d="M12 2v6m0 8v6M2 12h6m8 0h6M3.34 7l5.2 3m6.92 4 5.2 3M7 3.34l3 5.2m4 6.92 3 5.2M3.34 17l5.2-3m6.92-4 5.2-3M7 20.66l3-5.2m4-6.92 3-5.2"/></svg>';
  const locationTitles = {cloud:'Claude Cloud', github:'GitHub-hosted runner', machine:'Self-hosted runner', unknown:'Runner location unverified'};
  const providerKind = job => job.compute_provider === 'claude_cloud' ? 'cloud'
    : job.execution === 'github_hosted' ? 'github'
    : ['local', 'self_hosted'].includes(job.execution) ? 'machine' : 'unknown';
  const providerLabels = {cloud:'Cloud', github:'GitHub', machine:'Self', unknown:'Unverified'};
  const providerIcons = {cloud:cloudIcon, github:githubIcon, machine:machineIcon, unknown:unknownIcon};
  function render(data) {
    lastData = data;
    const completed = (data.completed || []).filter(job => !dismissed.has(job.id));
    const entries = [...(data.jobs || []).map(job => ({job, done:false})),
      ...completed.map(job => ({job, done:true}))];
    if (deploymentJob && !dismissed.has(deploymentJob.id)) {
      entries.unshift({job:deploymentJob, done:deploymentJob.done});
    }
    const groups = new Map();
    for (const item of entries) {
      const job = item.job;
      const key = job.provider === 'vercel' ? job.id : job.repo + ':' + (job.head_sha || job.id);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(item);
    }
    for (const host of document.querySelectorAll('[data-local-ci-host]')) {
      const statusLine = host.closest('.mobile-home-status');
      const prevScrollLeft = statusLine ? statusLine.scrollLeft : 0;
      const focusedToggle = host.contains(document.activeElement) && document.activeElement.matches('.local-ci-mobile-toggle');
      const focused = host.contains(document.activeElement) ? document.activeElement.dataset.ciDismiss : null;
      const focusedGroup = host.contains(document.activeElement) && document.activeElement.matches('.local-ci-summary')
        ? document.activeElement.parentElement.dataset.ciGroup : null;
      host.replaceChildren();
      for (const [groupKey, members] of groups) {
        let target = host;
        const first = members[0].job;
        if (first.provider !== 'vercel') {
          const shell = document.createElement('div');
          shell.className = 'local-ci-group';
          const group = document.createElement('details');
          group.className = 'local-ci-commit';
          group.dataset.ciGroup = groupKey;
          group.open = expandedGroups.has(groupKey);
          group.addEventListener('toggle', () => {
            if (group.open) expandedGroups.add(groupKey);
            else expandedGroups.delete(groupKey);
          });
          const summary = document.createElement('summary');
          summary.className = 'local-ci-summary';
          const locations = new Set(members.map(({job}) => providerKind(job)));
          shell.dataset.runnerLabel = [...locations].map(location => providerLabels[location]).join('/');
          const runner = document.createElement('span');
          runner.className = 'local-ci-runner';
          runner.setAttribute('role', 'img');
          runner.title = [...locations].map(location => locationTitles[location]).join(' + ');
          if (locations.has('cloud')) runner.title += ' · GitHub Actions receives the cloud test result';
          runner.setAttribute('aria-label', runner.title);
          runner.innerHTML = [...locations].map(location => providerIcons[location]).join('');
          runner.append(document.createTextNode(' ' + shell.dataset.runnerLabel));
          const tickets = [...new Set(members.flatMap(({job}) => [...(job.origin?.tickets || []), ...(job.origin?.pusher?.tickets || [])]))];
          const pusher = members.map(({job}) => job.origin?.pusher).find(Boolean);
          const title = document.createElement('span');
          title.className = 'local-ci-summary-name';
          const ticketLabel = tickets.length ? tickets[0] + (tickets.length > 1 ? ' +' + (tickets.length - 1) : '') : '';
          title.textContent = ['CI', ticketLabel, first.head_sha?.slice(0, 7)].filter(Boolean).join(' · ');
          const live = members.filter(item => !item.done).length;
          const failures = new Set(members.filter(({job, done}) => job.workflow_failed || done && ['failure','timed_out','startup_failure','action_required'].includes(job.conclusion)).map(({job}) => job.id)).size;
          const passed = members.filter(({job, done}) => done && job.conclusion === 'success').length;
          const status = document.createElement('span');
          status.className = 'local-ci-summary-status';
          const counts = [failures && failures + ' failed', live && live + ' running', passed && passed + ' passed'].filter(Boolean).join(' · ') || 'Completed';
          const workflows = new Map();
          for (const member of members) {
            const key = member.job.id;
            if (!workflows.has(key)) workflows.set(key, []);
            workflows.get(key).push(member);
          }
          const values = [...workflows.values()].map(items => {
            if (items.every(item => item.done)) return 100;
            if (items.some(item => !item.done && item.job.compute_provider === 'claude_cloud')) return null;
            const reported = items.find(item => Number.isFinite(item.job.workflow_percent));
            if (reported) return reported.job.workflow_percent;
            if (items.some(item => !item.done && !Number.isFinite(item.job.percent))) return null;
            return items.reduce((sum, item) => sum + (item.done ? 100 : item.job.percent), 0) / items.length;
          });
          const overall = values.some(value => value == null) ? null
            : Math.min(live ? 99 : 100, Math.round(values.reduce((sum, value) => sum + value, 0) / values.length));
          status.textContent = [failures && failures + ' failed', overall == null ? (live ? 'Running' : 'Completed') : overall + '%'].filter(Boolean).join(' · ');
          shell.dataset.outcome = failures ? 'failure' : live ? 'active' : passed === members.length ? 'success' : 'neutral';
          summary.title = [first.repo, first.head_sha, first.commit_subject,
            pusher && [pusher.engine, pusher.session_id, pusher.worker && 'control-plane worker'].filter(Boolean).join(' · '),
            ...tickets, counts, locations.has('cloud') && live ? 'Cloud tests are running; GitHub receiver steps do not measure test progress.'
              : 'Progress averages each workflow once, including finished jobs; queued jobs start at 0%. Step completion, not time remaining.',
            'Expand for individual checks and attribution'].filter(Boolean).join('\n');
          const overallBar = document.createElement('progress');
          overallBar.className = 'local-ci-overall-progress';
          overallBar.max = 100;
          if (overall != null) overallBar.value = overall;
          overallBar.setAttribute('aria-label', overall == null ? 'Overall CI progress unavailable' : 'Overall CI progress: ' + overall + '%');
          summary.append(runner, title, overallBar, status);
          const starts = members.map(({job}) => Date.parse(job.workflow_started_at || job.started_at)).filter(Number.isFinite);
          const ends = members.map(({job}) => Date.parse(job.completed_at)).filter(Number.isFinite);
          if (starts.length && (live || ends.length)) {
            const timer = document.createElement('span');
            timer.className = 'local-ci-elapsed';
            timer.dataset.ciStartedAt = new Date(Math.min(...starts)).toISOString();
            if (!live) timer.dataset.ciCompletedAt = new Date(Math.max(...ends)).toISOString();
            summary.append(timer);
          }
          group.append(summary);
          target = document.createElement('div');
          target.className = 'local-ci-checks';
          group.append(target);
          shell.append(group);
          if (!live) shell.append(dismissButton([...new Map(members.map(({job}) => [job.id, job])).values()], 'Dismiss completed checks for this commit'));
          host.append(shell);
        }
        for (const {job, done} of members) {
        const entry = document.createElement('div');
        entry.className = 'local-ci-entry' + (done ? ' is-completed' : '');
        if (job.provider === 'vercel') entry.dataset.runnerLabel = 'Vercel';
        entry.dataset.runId = job.id || '';
        const row = document.createElement('a');
        row.className = 'local-ci-job';
        const vercelLink = job.provider === 'vercel' && /^https:\/\/[a-z0-9.-]+(?::\d+)?(?:\/[^\s]*)?$/i.test(job.url);
        if (vercelLink || job.url && /^https:\/\/github\.com\/[\w.-]+\/[\w.-]+\/actions\/runs\/\d+$/.test(job.url)) {
          row.href = job.url;
          row.target = '_blank';
          row.rel = 'noopener';
        }
        const label = document.createElement('span');
        label.className = 'local-ci-label';
        const name = document.createElement('span');
        name.className = 'local-ci-name';
        name.textContent = (job.provider === 'vercel' ? 'Vercel · ' : job.compute_provider === 'claude_cloud' ? 'Claude Cloud · ' : 'GitHub Actions · ') + String(job.repo || '').split('/').pop() + ' · ' + job.name;
        const percent = document.createElement('span');
        percent.className = 'local-ci-percent';
        const cloudRunning = !done && job.compute_provider === 'claude_cloud';
        percent.textContent = job.provider === 'vercel' ? job.status : done ? (conclusions[job.conclusion] || 'Completed')
          : cloudRunning ? 'Running in Cloud'
          : job.percent == null ? 'Running' : job.percent + '%';
        const outcome = done ? (job.conclusion === 'success' ? 'success'
          : ['failure','timed_out','startup_failure','action_required'].includes(job.conclusion) ? 'failure' : 'neutral') : 'active';
        entry.dataset.outcome = outcome;
        if (job.provider !== 'vercel') {
          const kind = providerKind(job);
          const provider = document.createElement('span');
          provider.className = 'local-ci-runner local-ci-job-provider';
          provider.title = locationTitles[kind];
          if (kind === 'cloud') provider.title += ' · result receiver: ' +
            ({github_hosted:'GitHub-hosted runner', self_hosted:'Self-hosted runner', local:'This machine'}[job.execution] || 'Runner location unverified');
          provider.setAttribute('role', 'img');
          provider.setAttribute('aria-label', provider.title);
          provider.innerHTML = providerIcons[kind];
          provider.append(document.createTextNode(' ' + providerLabels[kind]));
          label.append(provider);
        }
        label.append(name, percent);
        const bar = document.createElement('progress');
        bar.max = 100;
        if (done) bar.value = 100;
        else if (!cloudRunning && job.percent != null) bar.value = job.percent;
        bar.setAttribute('aria-label', name.textContent + ': ' + (cloudRunning ? 'Cloud test progress unavailable' : job.provider === 'vercel' ? job.status : done ? percent.textContent : 'completed steps'));
        const step = document.createElement('span');
        step.className = 'local-ci-step';
        step.textContent = job.provider === 'vercel' ? job.current_step : (showingSaved ? 'Saved · ' : '') + (done ? 'Completed' + (job.completed_at ? ' · ' + new Date(job.completed_at).toLocaleString([], {month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'}) : '') : job.current_step);
        row.title = job.repo + ' · ' + (done ? percent.textContent : job.current_step)
          + (done || job.provider === 'vercel' ? '' : cloudRunning ? '\nCloud test progress unavailable; GitHub Actions is receiving results.'
            : '\n' + job.completed_steps + '/' + job.total_steps + ' steps complete (not time remaining)');
        const detail = document.createElement('span');
        detail.className = 'local-ci-detail';
        detail.append(step);
        if (job.started_at && Number.isFinite(Date.parse(job.started_at)) && (!done || job.completed_at)) {
          const timer = document.createElement('span');
          timer.className = 'local-ci-elapsed';
          timer.dataset.ciStartedAt = job.started_at;
          if (done) timer.dataset.ciCompletedAt = job.completed_at;
          detail.append(timer);
        }
        row.append(label, bar, detail);
        if (job.provider !== 'vercel' && job === first) {
          const context = document.createElement('span');
          context.className = 'local-ci-context';
          const receiver = {github_hosted:'GitHub-hosted runner', self_hosted:'Self-hosted runner', local:'This machine'}[job.execution] || 'Runner location unverified';
          const location = job.compute_provider === 'claude_cloud' ? 'Claude Cloud · result receiver: ' + receiver : receiver;
          const trigger = [job.event, job.actor, job.head_sha && job.head_sha.slice(0, 7)].filter(Boolean).join(' · ');
          const origin = {sessions:[...new Set(members.flatMap(({job}) => job.origin?.sessions || []))],
            tickets:[...new Set(members.flatMap(({job}) => [...(job.origin?.tickets || []), ...(job.origin?.pusher?.tickets || [])]))]};
          const pusher = members.map(({job}) => job.origin?.pusher).find(Boolean);
          const agents = pusher ? 'Pushed by ' + [pusher.engine, pusher.session_id].filter(Boolean).join(' · ')
            + (pusher.worker ? ' · control-plane worker' : '') + (pusher.spawned_via ? ' · ' + pusher.spawned_via : '')
            : (origin.sessions || []).length ? 'Commit agent: ' + origin.sessions.join(', ') : 'Agent / worker untracked';
          const tickets = [...new Set([...(origin.tickets || []), ...(pusher?.tickets || [])])];
          context.textContent = [location, trigger, job.commit_subject, agents,
            tickets.length ? 'Related tickets: ' + tickets.join(', ') : 'Ticket untracked'].filter(Boolean).join(' · ');
          context.title = context.textContent;
          row.append(context);
        }
        entry.append(row);
        if (done) {
          entry.append(dismissButton([job], 'Dismiss completed ' + (job.provider === 'vercel' ? 'deployment: ' : 'CI run: ') + job.name));
        }
        target.append(entry);
        }
      }
      host.hidden = !host.childElementCount;
      host.title = showingSaved ? 'Saved CI progress; waiting for a live update' : '';
      if (!host.hidden && host.classList.contains('local-ci-mobile')) {
        const rows = [...host.children];
        const toggle = document.createElement('button');
        toggle.type = 'button';
        toggle.className = 'local-ci-mobile-toggle';
        const label = document.createElement('span');
        label.textContent = 'CI: ';
        rows.forEach((row, index) => {
          if (index) label.append(', ');
          const item = document.createElement('span');
          item.className = 'local-ci-inline-run';
          item.dataset.outcome = row.dataset.outcome || 'active';
          const status = row.querySelector('.local-ci-summary-status, .local-ci-percent');
          const icons = document.createElement('span');
          icons.className = 'local-ci-inline-icons';
          icons.setAttribute('aria-hidden', 'true');
          for (const icon of row.querySelectorAll('.local-ci-summary .local-ci-runner svg')) icons.append(icon.cloneNode(true));
          if (icons.childElementCount) item.append(icons);
          item.append((row.dataset.runnerLabel || 'Unverified') + ' ' + (status?.textContent || 'Running') + ' ');
          const timer = row.querySelector('[data-ci-started-at]');
          if (timer) item.append(timer.cloneNode(true));
          else item.append('No timer');
          item.title = row.querySelector('summary, .local-ci-job')?.title || '';
          label.append(item);
        });
        toggle.append(label);
        toggle.title = 'Show or hide CI runs and their details';
        toggle.setAttribute('aria-expanded', String(host.classList.contains('is-expanded')));
        const onHomeLine = !!host.closest('.mobile-home-status');
        let popup;
        if (onHomeLine) {
          popup = document.createElement('div');
          popup.className = 'mobile-ci-details';
          popup.append(...rows); host.append(popup);
        }
        // The details float under the status line; on desktop they keep the sidebar's width.
        const placePopup = () => {
          const box = host.closest('.mobile-home-status').getBoundingClientRect();
          popup.style.top = box.bottom + 'px';
          if (matchMedia('(min-width: 1201px), (min-width: 701px) and (pointer: fine), (min-width: 701px) and (pointer: none)').matches) Object.assign(popup.style, {left:box.left + 'px', right:'auto', width:box.width + 'px'});
        };
        toggle.addEventListener('click', () => {
          toggle.setAttribute('aria-expanded', String(host.classList.toggle('is-expanded')));
          if (popup) placePopup();
        });
        if (popup && host.classList.contains('is-expanded')) placePopup();
        host.prepend(toggle);
        if (focusedToggle) toggle.focus({preventScroll:true});
      }
      if (focused) [...host.querySelectorAll('[data-ci-dismiss]')].find(button => button.dataset.ciDismiss === focused)?.focus({preventScroll:true});
      if (focusedGroup) [...host.querySelectorAll('[data-ci-group]')].find(group => group.dataset.ciGroup === focusedGroup)?.querySelector('summary').focus({preventScroll:true});
      if (statusLine && prevScrollLeft > 0) statusLine.scrollLeft = prevScrollLeft;
    }
    updateTimers();
  }
  // Paint the tab's recent progress before the startup read gate or GitHub
  // polling finishes. Never revive an old snapshot after a long absence.
  try {
    const saved = JSON.parse(sessionStorage.getItem(snapshotKey));
    const age = saved && Date.now() - saved.at;
    if (saved && Number.isFinite(saved.at) && age >= 0 && age < snapshotMaxAge
        && Array.isArray(saved.data?.jobs) && Array.isArray(saved.data?.completed)) {
      snapshotAt = saved.at;
      showingSaved = true;
      render(saved.data);
    }
  } catch (_) { /* Missing or invalid saved progress is a normal cold start. */ }
  async function refresh() {
    updateTimers();
    if (document.hidden || busy || !document.querySelector('[data-local-ci-host]')) return;
    busy = true;
    try {
      // The first visible reading must not wait behind archive hydration.
      const response = await fetch('/api/ci/local', {cache:'no-store',
        cccPriority:snapshotAt ? undefined : 'user', signal:AbortSignal.timeout(45000)});
      if (!response.ok) throw new Error('CI progress unavailable');
      const data = await response.json();
      if (data.unavailable) throw new Error('CI progress unavailable');
      if (data.pending) return; // Keep saved progress until the cold refresh completes.
      snapshotAt = Date.now();
      showingSaved = false;
      saveSnapshot(data);
      render(data);
    } catch (_) {
      showingSaved = true;
      render(lastData);
    } finally { busy = false; }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', refresh);
  else refresh();
  setInterval(refresh, 10000);
  setInterval(updateTimers, 1000);
  document.addEventListener('visibilitychange', refresh);
})();
