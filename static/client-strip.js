/* Client strip: who this Clients conversation is with, where they stand
 * (contacts directory stage and next step) and whether Becky sends on her
 * own (Auto) or waits for approval (Manual). The expanded panel is loaded on demand. */
(function (root) {
  'use strict';
  const TTL = 30000;
  let cache = null, cachedAt = 0, inflight = null;
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g,
    c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  async function load(force) {
    if (!force && cache && Date.now() - cachedAt < TTL) return cache;
    if (inflight) return inflight;
    inflight = (async () => {
      const get = url => fetch(url, { cache: 'no-store', cccPriority: 'user' }).then(r => r.ok ? r.json() : null).catch(() => null);
      const [conv, reg] = await Promise.all([
        get('/api/client-conversations'), get('/proxy/client-inbox-history/api/clients')]);
      if (conv || reg) { cache = { conv: conv || {}, clients: (reg && reg.clients) || [] }; cachedAt = Date.now(); }
      return cache;
    })().finally(() => { inflight = null; });
    return inflight;
  }

  // Session -> conversation row -> registered client (by chat) and contact.
  function resolve(data, sessionId) {
    const rows = data.conv.rows || [], contacts = data.conv.contacts || [];
    const row = rows.find(r => r.session_id === sessionId);
    if (!row) return null;
    const client = data.clients.find(c => (c.routes || []).some(rt => rt.address && rt.address === row.chat))
      || (row.contact && data.clients.find(c => c.contact === row.contact)) || null;
    const contactId = row.contact || (client && client.contact);
    let contact = contactId ? contacts.find(e => e.id === contactId) : null;
    if (!contact && client) contact = contacts.find(e => e.client && e.client === client.client) || null;
    const status = contact && contact.status_contact && contact.status_contact !== contact.id
      ? contacts.find(e => e.id === contact.status_contact) || contact : contact;
    return { row, client, contact: status };
  }

  function stripFor(pane) {
    let strip = pane.querySelector(':scope > [data-role="conv-client-strip"]');
    if (!strip) {
      // Directly above the composer, so the read-aloud bar can't cover it on phones.
      const goal = pane.querySelector(':scope > .conv-input-bar') || pane.querySelector(':scope > [data-role="conv-goal-strip"]');
      if (!goal) return null;
      strip = document.createElement('div');
      strip.className = 'conv-client-strip';
      strip.dataset.role = 'conv-client-strip';
      strip.hidden = true;
      goal.before(strip);
      strip.addEventListener('click', onClick);
      strip.addEventListener('toggle', e => { if (e.target.open) fitDraft(e.target); }, true);
      strip.addEventListener('input', e => { const d = e.target.closest('.ccs-drafts'); if (d && e.target.matches('textarea.ccs-body')) fitDraft(d); });
    }
    return strip;
  }

  // Contact-only matches may point at a different conversation. Show only
  // pending drafts for this registered chat and its exact transport.
  function waiting(info, drafts) {
    const { client, row } = info;
    if (!client || !row.chat) return [];
    return drafts.filter(d => d.status === 'pending' && d.client === client.client &&
      d.address === row.chat && d.channel && (client.routes || []).some(route =>
        route.address === d.address && route.channel === d.channel));
  }

  // One waiting message: its images, its words, and Send / Save edit / Reject.
  // The owner sends exactly the text on screen with every image shown.
  const isImage = m => /^image/.test(m.mediaType || '') || /\.(png|jpe?g|gif|webp)$/i.test(m.name || '');
  function mediaMarkup(d) {
    const media = d.media || [];
    if (!media.length) return '';
    const u = m => '/proxy/client-inbox-history/api/draft-media?sha=' + encodeURIComponent(m.sha256);
    return '<div class="ccs-media">' + media.map(m => isImage(m)
      ? '<a href="' + u(m) + '" target="_blank" rel="noopener"><img alt="' + esc(m.name) + '" loading="lazy" src="' + u(m) + '"></a>'
      : '<span class="ccs-file">' + esc(m.name) + '</span>').join('') + '</div>';
  }

  function draftOne(d) {
    const shas = (d.media || []).map(m => m.sha256).join(',');
    return '<div class="ccs-draft" data-id="' + esc(d.id) + '" data-rev="' + esc(d.revision) + '" data-media="' + esc(shas) + '">' +
      mediaMarkup(d) +
      '<textarea class="ccs-body" aria-label="Message" rows="' + (shas && !d.text ? 1 : 3) + '"' +
      (shas ? ' placeholder="Caption (optional)"' : '') + '>' + esc(d.text) + '</textarea>' +
      '<p class="ccs-error" role="alert" hidden></p>' +
      '<div class="ccs-bar"><button type="button" class="ccs-send" data-act="approve">Send</button>' +
      '<button type="button" class="ccs-send ccs-save" data-act="edit">Save edit</button>' +
      '<button type="button" class="ccs-send ccs-reject" data-act="reject">Reject</button></div></div>';
  }

  // Every waiting message, oldest first.
  function draftMarkup(info, items) {
    const list = items.slice().sort((a, b) => a.id - b.id);
    return '<summary><b>' + (list.length === 1 ? '1 draft waiting' : list.length + ' drafts waiting') + '</b></summary>' +
      '<div class="ccs-copy">' + list.map(draftOne).join('') + '</div>';
  }

  function fitDraft(panel) {
    panel.querySelectorAll('textarea.ccs-body').forEach(ta => { ta.style.height = 'auto'; ta.style.height = (ta.scrollHeight + 4) + 'px'; });
  }

  const FAILED = { approve: 'Could not send this. Try again.', edit: 'Could not save this. Try again.', reject: 'Could not reject this. Try again.' };
  async function sendDraft(btn) {
    const panel = btn.closest('.ccs-draft'), act = btn.dataset.act;
    const area = panel.querySelector('.ccs-body'), line = panel.querySelector('.ccs-error');
    if (act === 'reject' && !root.confirm('Reject this draft?')) return;
    const buttons = panel.querySelectorAll('button');
    buttons.forEach(b => { b.disabled = true; });
    line.hidden = true;
    let ok = false;
    try {
      const res = await fetch('/proxy/client-inbox-history/api/reply-drafts', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: Number(panel.dataset.id), revision: Number(panel.dataset.rev), action: act,
          text: area.value, media: (panel.dataset.media || '').split(',').filter(Boolean), actor: 'owner-ui' })
      });
      ok = res.ok;
    } catch (_) {}
    const strip = panel.closest('[data-role="conv-client-strip"]');
    if (ok) { panel.dataset.done = '1'; watchers.get(strip)?.update?.(); return; }
    // The only line ever shown under a draft: an action that really failed.
    line.textContent = FAILED[act];
    line.hidden = false;
    buttons.forEach(b => { b.disabled = false; });
  }

  const watchers = new WeakMap();
  function watchDrafts(strip, info) {
    const key = JSON.stringify([strip.dataset.session, info.row.chat, info.client?.client, info.client?.routes]);
    if (watchers.get(strip)?.key === key) return;
    stopWatching(strip);
    if (!info.client || !info.row.chat) return;
    const state = { key };
    watchers.set(strip, state);
    const current = () => watchers.get(strip) === state;
    async function update() {
      if (!current()) return;
      if (!strip.isConnected) return stopWatching(strip);
      try {
        if (document.hidden || !strip.getClientRects().length) return;
        const res = await fetch('/proxy/client-inbox-history/api/reply-drafts?client=' +
          encodeURIComponent(info.client.client), { cache: 'no-store' });
        if (!res.ok) throw new Error('Drafts unavailable');
        const items = waiting(info, (await res.json()).drafts);
        if (!current()) return;
        const old = strip.querySelector('.ccs-drafts');
        if (!items.length) { old?.remove(); return; }
        const markup = draftMarkup(info, items);
        if (old && state.markup === markup) return;
        // Never redraw over text the owner is typing or has not saved yet.
        if (old && [...old.querySelectorAll('.ccs-draft:not([data-done]) textarea.ccs-body')].some(ta =>
          ta === document.activeElement || ta.value !== ta.defaultValue)) return;
        const panel = old || document.createElement('details');
        panel.className = 'ccs-drafts';
        panel.innerHTML = state.markup = markup;
        if (!old) { panel.open = true; strip.append(panel); }
        fitDraft(panel);
      } catch (_) {
        if (current()) strip.querySelector('.ccs-drafts')?.remove();
      } finally {
        if (current()) { clearTimeout(state.timer); state.timer = setTimeout(update, 15000); }
      }
    }
    state.update = update;
    void update();
  }

  function stopWatching(strip) {
    clearTimeout(watchers.get(strip)?.timer);
    watchers.delete(strip);
    strip.querySelector('.ccs-drafts')?.remove();
  }

  function paint(strip, info) {
    const markup = html(info);
    if (strip._identity !== markup) {
      const panel = strip.querySelector('.ccs-drafts');
      strip.innerHTML = strip._identity = markup;
      if (panel) strip.append(panel);
    }
    strip.hidden = false;
    watchDrafts(strip, info);
  }

  function hide(strip) { stopWatching(strip); delete strip._identity; strip.hidden = true; strip.innerHTML = ''; delete strip.dataset.session; }

  function html(info) {
    const { row, client, contact } = info;
    let stage = contact
      ? ''
      : '<span class="ccs-stage is-none" title="Not in the contacts directory, so no stage is recorded">No contact</span>';
    if (contact && contact.stage) {
      stage = '<span class="ccs-stage ccs-' + esc(contact.stage) + '">' + esc(contact.stage) + '</span>';
    }
    let next = '';
    if (contact && contact.next_step) {
      const flag = contact.overdue ? ' <b class="ccs-due">overdue ' + esc(contact.check_date || '') + '</b>'
        : contact.due ? ' <b class="ccs-due">due</b>' : contact.check_date ? ' · ' + esc(contact.check_date) : '';
      next = '<span class="ccs-next" title="' + esc(contact.next_step) + '">' + esc(contact.next_step) + flag + '</span>';
    }
    let mode = '';
    if (client && typeof client.owner_send_live === 'boolean' && (client.routes || []).length) {
      const auto = client.owner_send_live;
      mode = '<button type="button" class="ccs-mode' + (auto ? ' is-auto' : '') + '" role="switch" aria-checked="' + auto
        + '" data-client="' + esc(client.client) + '" title="' + (auto
          ? 'Auto: new replies send on their own. Click to require your approval.'
          : 'Manual: replies wait for your approval. Click to let new replies send automatically.')
        + '"><span class="ccs-knob" aria-hidden="true"></span>' + (auto ? 'Auto' : 'Manual') + '</button>';
    }
    return stage + next + mode;
  }

  async function render(pane, row) {
    if (!pane) return;
    const strip = stripFor(pane);
    if (!strip) return;
    const sid = row && (row.source === 'eve' || row.engine === 'eve') && (row.session_id || row.id);
    if (!sid) return hide(strip);
    if (strip.dataset.session !== sid) hide(strip);
    strip.dataset.session = sid;
    const data = await load(false);
    if (strip.dataset.session !== sid) return;
    const info = data && resolve(data, sid);
    if (!info) return hide(strip);
    paint(strip, info);
  }

  async function onClick(event) {
    const send = event.target.closest('.ccs-send');
    if (send && !send.disabled) return sendDraft(send);
    const btn = event.target.closest('.ccs-mode');
    if (!btn || btn.disabled) return;
    const strip = btn.closest('[data-role="conv-client-strip"]');
    const client = btn.dataset.client, toAuto = btn.getAttribute('aria-checked') !== 'true';
    if (toAuto && !root.confirm('Turn on Auto? New replies to this client will send without your approval.')) return;
    btn.disabled = true;
    try {
      const res = await fetch('/proxy/client-inbox-history/api/client-mode', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ client, mode: toAuto ? 'auto' : 'moderated', actor: 'owner-ui' })
      });
      if (!res.ok) throw new Error('HTTP ' + res.status);
    } catch (_) {
      btn.disabled = false;
      btn.title = 'Could not change the mode. Try again.';
      btn.classList.add('is-error');
      return;
    }
    await load(true);
    const sid = strip && strip.dataset.session;
    if (strip && sid) {
      const info = cache && resolve(cache, sid);
      if (info) paint(strip, info);
    }
  }

  function openPanel(client = '', view = '') {
    const dialog = document.createElement('dialog');
    dialog.className = 'client-panel';
    dialog.setAttribute('aria-label', 'Clients');
    const close = document.createElement('button');
    close.type = 'button';
    close.textContent = 'Close ×';
    close.onclick = () => dialog.close();
    const frame = document.createElement('iframe');
    frame.title = 'Client details and approvals';
    frame.src = '/client-panel.html?' + new URLSearchParams({client, view});
    dialog.append(close, frame);
    document.body.append(dialog);
    dialog.onclose = async () => {
      dialog.remove();
      const data = await load(true);
      for (const el of document.querySelectorAll('[data-role="conv-client-strip"][data-session]')) {
        const info = data && resolve(data, el.dataset.session);
        if (info) { stopWatching(el); paint(el, info); }
      }
    };
    dialog.showModal();
  }

  let routed = false;
  async function route(activate) {
    if (routed || !root.location?.search.includes('clients=')) return;
    const params = new URLSearchParams(root.location.search);
    if (!params.has('clients')) return;
    routed = true;
    const id = params.get('clients');
    activate('clients');
    openPanel(id, params.get('view') || '');
    if (!id) return;
    const data = await load(false);
    const client = data?.clients.find(c => c.client === id);
    const row = data?.conv.rows?.find(r => r.session_id && (
      client?.routes?.some(rt => rt.address && rt.address === r.chat) ||
      (r.contact && id === 'contact:' + r.contact) || id === 'rows:' + r.client));
    if (row && document.querySelector('dialog.client-panel[open]')) root.cccOpenSession(row.session_id);
  }

  root.CCCClientStrip = Object.freeze({ render, route, openPanel, _resolve: resolve, _waiting: waiting, _draftMarkup: draftMarkup });
})(window);
