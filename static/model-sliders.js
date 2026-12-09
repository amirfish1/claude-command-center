// Model / effort pickers as stepped sliders; engine pickers as an icon bar
// with the selected engine's name beside it.
//
// The native <select> stays the source of truth: every caller keeps reading
// and writing select.value, re-rendering options, and listening for 'change'.
// This module only paints a control next to each known select, hides the
// select visually (it keeps its layout `display`, so app code that shows and
// hides it still decides whether the slider shows), and writes picks back
// through select.value + a bubbling 'change' event.
//
// A select falls back to its native look when it has too many choices to
// read as a ladder, or when its current value is not one of the stops.
(function () {
  'use strict';
  if (window.CCCModelSliders) return;

  const ENGINE_IDS = ['convInputEngineSelect', 'kptToolbarEngineSelect', 'spawnDefaultsEngine', 'spawnDefaultsWorkerEngine', 'onbEngineSelect'];
  const MODEL_IDS = ['convInputModelSelect', 'spawnDefaultsModel', 'spawnDefaultsWorkerModel', 'fqConfigModel'];
  const EFFORT_IDS = ['convInputEffortSelect', 'spawnDefaultsEffort', 'spawnDefaultsWorkerEffort', 'fqConfigEffort'];
  const MAX_STOPS = 7;
  const EFFORT_SHORT = { '': 'Auto', minimal: 'Min', low: 'Low', medium: 'Med', high: 'High', xhigh: 'XHigh', max: 'Max', none: 'Off' };

  const ENGINE_NAMES = { opencode: 'OpenCode' };
  // Engines with their own mark in getEngineSvg(). The rest get a letter, so
  // two engines never share the same generic icon.
  const ENGINE_MARKS = ['claude', 'codex', 'hermes', 'cursor', 'kimi', 'copilot', 'grok', 'freehand', 'devin', 'opencode', 'antigravity'];

  const attached = new Map(); // select -> state
  const valueDesc = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value');
  const indexDesc = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'selectedIndex');

  function kindOf(select) {
    if (select.dataset.cccSlider) return select.dataset.cccSlider;
    if (ENGINE_IDS.includes(select.id)) return 'engine';
    if (MODEL_IDS.includes(select.id)) return 'model';
    if (EFFORT_IDS.includes(select.id)) return 'effort';
    return '';
  }

  // "$4/$20" (option labels) or "$4.00 in / 1M, $20.00 out / 1M" (catalog).
  function priceOf(text) {
    const m = /\$(\d+(?:\.\d+)?)\s*\/\s*\$(\d+(?:\.\d+)?)/.exec(text || '')
      || /\$(\d+(?:\.\d+)?)\s*in\b.*?\$(\d+(?:\.\d+)?)\s*out\b/.exec(text || '');
    return m ? { label: '$' + Number(m[1]) + '/$' + Number(m[2]), input: Number(m[1]) } : null;
  }

  function nameOf(text) {
    return String(text || '').split(' · ')[0].replace(/\s*\((paid|free)\)\s*$/i, '').trim();
  }

  function cap(word) {
    return word ? word.charAt(0).toUpperCase() + word.slice(1) : word;
  }

  // "Claude Opus 5.5" / "sonnet-5-5" -> "Opus" / "Sonnet": drop words every
  // stop shares and version numbers, keeping versions only to break ties.
  function shortModelLabels(names) {
    const split = names.map(n => n.split(/[\s_-]+/).filter(Boolean));
    const lower = split.map(words => words.map(w => w.toLowerCase()));
    // Vendor words ("Claude", "GPT") appear on most stops; drop any word that
    // at least half the stops share.
    const counts = new Map();
    lower.forEach(ws => new Set(ws).forEach(w => counts.set(w, (counts.get(w) || 0) + 1)));
    const shared = new Set([...counts].filter(([, n]) => n >= 2 && n * 2 >= names.length).map(([w]) => w));
    const isVersion = w => /^v?\d+(\.\d+)*[a-z]?$/i.test(w);
    const pick = keepVersions => split.map((words, i) => {
      const kept = words.filter((w, j) => !(names.length > 1 && shared.has(lower[i][j]) && !isVersion(w)) && (keepVersions || !isVersion(w)));
      return kept.length ? kept.map(cap).join(' ') : names[i];
    });
    const plain = pick(false);
    if (new Set(plain.map(s => s.toLowerCase())).size === plain.length) return plain;
    const versioned = pick(true);
    return new Set(versioned.map(s => s.toLowerCase())).size === versioned.length ? versioned : names;
  }

  function effortLabel(opt) {
    if (opt.value in EFFORT_SHORT) return EFFORT_SHORT[opt.value];
    return cap(String(opt.textContent || opt.value).replace(/\s*effort$/i, '').trim());
  }

  // Options like "Other..." (value "__other__") open a free-text field
  // elsewhere; they are offered as a small link, not as a ladder stop.
  const isSpecial = value => /^__/.test(value);

  // Settings selects list the same model ids without prices; remember prices
  // seen on any priced select so every model ladder sorts the same way.
  const knownPrices = new Map();
  const priceKey = value => String(value || '').replace(/^claude-/, '').toLowerCase();

  function codexComposerStops(stops) {
    const families = new Map();
    for (const stop of stops) {
      const match = /^gpt-(\d+)(?:\.(\d+))?-(luna|terra|sol|astra)$/.exec(stop.value);
      if (!match) continue;
      const [, major, minor, family] = match;
      const version = Number(major) * 1000 + Number(minor || 0);
      if ((families.get(family)?.version ?? -1) >= version) continue;
      const solVersion = minor ? major + '.' + minor : major;
      const label = family === 'sol' ? 'Sol ' + solVersion : cap(family);
      families.set(family, { stop: { ...stop, label }, version });
    }
    const standardFamilies = ['luna', 'terra', 'sol'];
    if (!standardFamilies.every(family => families.has(family))) return null;
    return [...standardFamilies, 'astra'].map(family => families.get(family)?.stop).filter(Boolean);
  }

  function readStops(select, kind) {
    const opts = Array.from(select.options).filter(o => !o.hidden && !o.disabled && !(kind === 'model' && isSpecial(o.value)));
    const stops = opts.map((o, i) => {
      let price = priceOf(o.textContent);
      if (kind === 'model' && o.value) {
        if (price) knownPrices.set(priceKey(o.value), price);
        else price = knownPrices.get(priceKey(o.value)) || priceOf(window.cccModelCatalogCost?.(o.value));
      }
      return { value: o.value, text: o.textContent.trim(), order: i, price };
    });
    if (kind === 'model') {
      if (select.id === 'convInputModelSelect') {
        const codexStops = codexComposerStops(stops);
        if (codexStops) return codexStops;
      }
      const named = stops.filter(s => s.value);
      const labels = shortModelLabels(named.map(s => nameOf(s.text).replace(/^claude[\s-]+/i, '')));
      named.forEach((s, i) => { s.label = labels[i]; });
      stops.forEach(s => { if (!s.value) s.label = 'Default'; });
      // Cheapest to most capable reads left to right when every named stop
      // has a catalog price; the unnamed default stays first.
      if (named.length >= 2 && named.every(s => s.price)) {
        stops.sort((a, b) => (a.value ? 1 : 0) - (b.value ? 1 : 0) || (a.price && b.price ? a.price.input - b.price.input : a.order - b.order));
      }
    } else {
      stops.forEach(s => { s.label = effortLabel({ value: s.value, textContent: s.text }); });
    }
    return stops;
  }

  function engineName(opt) {
    // Settings options append availability notes after " · ".
    const text = opt.textContent.trim().split(' · ')[0];
    return ENGINE_NAMES[opt.value] || cap(text);
  }

  function buildEngineUi(state) {
    const root = el('div', 'ccc-engine-bar');
    const seg = el('div', 'ccc-engine-seg');
    seg.setAttribute('role', 'radiogroup');
    seg.setAttribute('aria-label', state.select.getAttribute('aria-label') || 'Engine');
    const name = el('span', 'ccc-engine-name');
    root.append(seg, name);
    Object.assign(state, { root, seg, name });
    seg.addEventListener('click', event => {
      const button = event.target.closest('button[data-value]');
      if (!button) return;
      event.preventDefault();
      choose(state, state.stops.findIndex(s => s.value === button.dataset.value));
    });
    seg.addEventListener('keydown', event => {
      const step = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[event.key];
      if (!step) return;
      event.preventDefault();
      const n = state.stops.length;
      const next = (Math.max(0, state.index) + step + n) % n;
      choose(state, next);
      state.seg.children[next]?.focus();
    });
  }

  function syncEngine(state) {
    const { select } = state;
    const stops = Array.from(select.options)
      .filter(o => o.value === select.value || (!o.hidden && !o.disabled && !isSpecial(o.value)))
      .map(o => ({ value: o.value, label: engineName(o), text: o.textContent.trim() }));
    const index = stops.findIndex(s => s.value === select.value);
    const usable = stops.length >= 1;
    place(state, usable);
    if (!usable) { state.sig = ''; return; }
    const icon = window.cccEngineSvg;
    const sig = (icon ? 'svg' : 'text') + stops.map(s => s.value + '\u0001' + s.label).join('\u0002');
    if (sig !== state.sig) {
      state.sig = sig;
      state.seg.innerHTML = '';
      stops.forEach(s => {
        const button = el('button', 'ccc-engine-btn');
        button.type = 'button';
        button.dataset.value = s.value;
        button.setAttribute('role', 'radio');
        button.setAttribute('aria-label', s.label);
        button.style.setProperty('--ccc-engine-color', 'var(--engine-' + (s.value || 'none') + ', var(--text))');
        if (!s.value) {
          button.classList.add('is-text');
          button.textContent = 'Default';
        } else if (icon && ENGINE_MARKS.includes(s.value)) {
          button.innerHTML = icon(s.value);
        } else {
          button.textContent = s.label.charAt(0);
        }
        state.seg.append(button);
      });
    }
    state.stops = stops;
    state.index = index;
    Array.from(state.seg.children).forEach((button, i) => {
      button.setAttribute('aria-checked', i === index ? 'true' : 'false');
      button.tabIndex = i === Math.max(0, index) ? 0 : -1;
      button.disabled = select.disabled;
    });
    state.name.textContent = stops[index]?.label || '';
    Array.from(state.seg.children).forEach((button, i) => { button.title = cap(stops[i].text); });
    state.name.title = stops[index] ? cap(stops[index].text) : '';
    state.root.title = select.title || '';
  }

  // Follow the select: same parent slot, right after it, same visibility.
  function place(state, usable) {
    const { select, root } = state;
    if (root.previousSibling !== select) select.after(root);
    const shown = usable && getComputedStyle(select).display !== 'none' && !select.hidden;
    select.classList.toggle('ccc-slider-source', usable);
    root.hidden = !shown;
    root.classList.toggle('is-disabled', select.disabled);
  }

  function el(tag, cls) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    return node;
  }

  function buildUi(state) {
    const root = el('div', 'ccc-slider ccc-slider-' + state.kind);
    const track = el('div', 'ccc-slider-track');
    track.setAttribute('role', 'slider');
    track.tabIndex = 0;
    track.setAttribute('aria-label', state.select.getAttribute('aria-label') || (state.kind === 'model' ? 'Model' : 'Reasoning effort'));
    const rail = el('div', 'ccc-slider-rail');
    const fill = el('div', 'ccc-slider-fill');
    const ticks = el('div', 'ccc-slider-ticks');
    const thumb = el('span', 'ccc-slider-thumb');
    ticks.append(thumb);
    rail.append(fill, ticks);
    const labels = el('div', 'ccc-slider-labels');
    track.append(rail, labels);
    root.append(track);
    if (state.kind === 'model') {
      const price = el('span', 'ccc-slider-price');
      price.title = 'Catalog price: USD per 1M input / output tokens';
      const other = el('button', 'ccc-slider-other');
      other.type = 'button';
      other.addEventListener('click', () => {
        const opt = Array.from(state.select.options).find(o => isSpecial(o.value) && !o.disabled && !o.hidden);
        if (!opt) return;
        valueDesc.set.call(state.select, opt.value);
        state.select.dispatchEvent(new Event('input', { bubbles: true }));
        state.select.dispatchEvent(new Event('change', { bubbles: true }));
        sync(state);
      });
      root.append(price, other);
      Object.assign(state, { price, other });
    }
    Object.assign(state, { root, track, rail, fill, ticks, thumb, labels });

    const indexAt = clientX => {
      const r = ticks.getBoundingClientRect();
      const n = state.stops.length;
      if (n < 2 || !r.width) return 0;
      return Math.max(0, Math.min(n - 1, Math.round((clientX - r.left) / r.width * (n - 1))));
    };
    track.addEventListener('pointerdown', event => {
      if (event.button !== 0 || state.select.disabled) return;
      event.preventDefault();
      track.focus({ preventScroll: true });
      const label = event.target.closest('[data-i]');
      choose(state, label ? Number(label.dataset.i) : indexAt(event.clientX));
      if (label) return;
      track.setPointerCapture?.(event.pointerId);
      root.classList.add('is-dragging');
      const move = e => choose(state, indexAt(e.clientX));
      const up = () => {
        root.classList.remove('is-dragging');
        track.removeEventListener('pointermove', move);
        track.removeEventListener('pointerup', up);
        track.removeEventListener('pointercancel', up);
      };
      track.addEventListener('pointermove', move);
      track.addEventListener('pointerup', up);
      track.addEventListener('pointercancel', up);
    });
    track.addEventListener('keydown', event => {
      const i = state.index < 0 ? 0 : state.index;
      const last = state.stops.length - 1;
      const next = { ArrowLeft: i - 1, ArrowDown: i - 1, ArrowRight: i + 1, ArrowUp: i + 1, Home: 0, End: last }[event.key];
      if (next === undefined) return;
      event.preventDefault();
      choose(state, Math.max(0, Math.min(last, next)));
    });
    return root;
  }

  function choose(state, index) {
    const stop = state.stops[index];
    if (!stop || stop.value === state.select.value) return;
    valueDesc.set.call(state.select, stop.value);
    state.select.dispatchEvent(new Event('input', { bubbles: true }));
    state.select.dispatchEvent(new Event('change', { bubbles: true }));
    sync(state);
  }

  function frac(i, n) { return n < 2 ? 0.5 : i / (n - 1); }

  function sync(state) {
    const { select, kind } = state;
    if (!select.isConnected) { detach(select); return; }
    if (kind === 'engine') { syncEngine(state); return; }
    const stops = readStops(select, kind);
    const index = stops.findIndex(s => s.value === select.value);
    const usable = stops.length >= 2 && stops.length <= MAX_STOPS && index >= 0;
    place(state, usable);
    if (!usable) { state.sig = ''; return; }

    const sig = stops.map(s => s.value + '\u0001' + s.label).join('\u0002');
    if (sig !== state.sig) {
      state.sig = sig;
      state.stops = stops;
      state.ticks.querySelectorAll('i').forEach(node => node.remove());
      state.labels.innerHTML = '';
      state.labels.style.setProperty('--ccc-slider-intervals', String(stops.length - 1));
      stops.forEach((s, i) => {
        const tick = el('i');
        tick.style.setProperty('--p', frac(i, stops.length));
        state.ticks.insertBefore(tick, state.thumb);
        const label = el('span', 'ccc-slider-label');
        label.dataset.i = String(i);
        label.style.setProperty('--p', frac(i, stops.length));
        label.textContent = s.label;
        label.title = s.text;
        state.labels.append(label);
      });
    }
    state.index = index;
    state.rail.style.setProperty('--p', frac(index, stops.length));
    state.labels.querySelectorAll('.ccc-slider-label').forEach((node, i) => node.classList.toggle('is-active', i === index));
    state.track.setAttribute('aria-valuemin', '0');
    state.track.setAttribute('aria-valuemax', String(stops.length - 1));
    state.track.setAttribute('aria-valuenow', String(index));
    state.track.setAttribute('aria-valuetext', stops[index].text || stops[index].label);
    state.track.setAttribute('aria-disabled', select.disabled ? 'true' : 'false');
    state.root.title = select.title || '';
    if (state.price) {
      const price = stops[index].price;
      state.price.textContent = price ? price.label : '';
      state.price.hidden = !price;
      const special = Array.from(select.options).find(o => isSpecial(o.value) && !o.disabled && !o.hidden);
      state.other.hidden = !special;
      if (special) state.other.textContent = special.textContent.trim().replace(/\.\.\.$/, '…');
    }
  }

  let pending = false;
  function scheduleAll() {
    if (pending) return;
    pending = true;
    requestAnimationFrame(() => {
      pending = false;
      scan();
      attached.forEach(sync);
    });
  }

  function attach(select) {
    if (attached.has(select)) return;
    const kind = kindOf(select);
    if (!kind) return;
    const state = { select, kind, stops: [], index: -1, sig: '' };
    attached.set(select, state);
    if (kind === 'engine') buildEngineUi(state);
    else buildUi(state);
    select.after(state.root);
    // Programmatic value writes fire no event; route them through a resync.
    Object.defineProperty(select, 'value', {
      configurable: true,
      get() { return valueDesc.get.call(this); },
      set(v) { valueDesc.set.call(this, v); scheduleAll(); },
    });
    Object.defineProperty(select, 'selectedIndex', {
      configurable: true,
      get() { return indexDesc.get.call(this); },
      set(v) { indexDesc.set.call(this, v); scheduleAll(); },
    });
    select.addEventListener('change', scheduleAll);
    state.observer = new MutationObserver(scheduleAll);
    state.observer.observe(select, { attributes: true, attributeFilter: ['style', 'hidden', 'disabled', 'class'], childList: true, subtree: true });
    sync(state);
  }

  function detach(select) {
    const state = attached.get(select);
    if (!state) return;
    state.observer?.disconnect();
    state.root?.remove();
    delete select.value;
    delete select.selectedIndex;
    select.classList.remove('ccc-slider-source');
    attached.delete(select);
  }

  function scan() {
    for (const id of [...ENGINE_IDS, ...MODEL_IDS, ...EFFORT_IDS]) {
      const node = document.getElementById(id);
      if (node instanceof HTMLSelectElement) attach(node);
    }
    document.querySelectorAll('select[data-ccc-slider]').forEach(attach);
  }

  function start() {
    scan();
    // Selects move between slots (the new-session panel lifts them into its
    // floating panel) and dialogs render them late; one batched pass per frame
    // re-places the sliders and picks up new selects.
    // Streaming replies add many nodes, so only react to added subtrees that
    // carry a select.
    new MutationObserver(records => {
      for (const record of records) {
        for (const node of record.addedNodes) {
          if (node.nodeType === 1 && (node.tagName === 'SELECT' || node.querySelector('select'))) { scheduleAll(); return; }
        }
      }
    }).observe(document.body, { childList: true, subtree: true });
    window.addEventListener('resize', scheduleAll);
  }

  window.CCCModelSliders = { refresh: scheduleAll, _shortModelLabels: shortModelLabels };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true });
  else start();
})();
