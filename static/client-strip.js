/* Client strip: who this Clients conversation is with, where they stand
 * (contacts directory stage and next step) and whether Becky sends on her
 * own (Auto) or waits for approval (Manual). Reads and writes the same
 * client inbox APIs as the standalone inbox, so both views stay in sync. */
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
      const get = url => fetch(url, { cache: 'no-store' }).then(r => r.ok ? r.json() : null).catch(() => null);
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

  // One draft at a time, oldest first, with its own send button. The owner
  // approves exactly the text shown; later drafts wait their turn.
  function draftMarkup(info, items) {
    const d = items.slice().sort((a, b) => a.id - b.id)[0];
    const busy = ['queued', 'checking'].includes(d.review), ready = d.review === 'current';
    const act = ready ? 'approve' : 'check';
    const label = busy ? 'Checking…' : ready ? 'Send' : 'Check, then send';
    const more = items.length - 1;
    return '<summary><b>Draft waiting</b>' + (more ? ' (1 of ' + items.length + ')' : '') + ' · ' +
      esc(d.text.trim().slice(0, 100)) + '</summary>' +
      '<div class="ccs-copy"><p>' + esc(d.text) + '</p>' + (d.has_media ? '<p class="ccs-meta">Includes a screenshot.</p>' : '') +
      '<div class="ccs-bar"><button type="button" class="ccs-send" data-id="' + esc(d.id) + '" data-rev="' + esc(d.revision) +
      '" data-act="' + act + '"' + (busy ? ' disabled' : '') + '>' + label + '</button>' +
      '<span class="ccs-status" role="status"></span>' +
      (more ? '<span class="ccs-meta">' + (more === 1 ? '1 more unsent draft' : more + ' more unsent drafts') + ' waiting behind this one</span>' : '') +
      '<a href="/view/client-inbox?client=' + encodeURIComponent(info.client.client) +
      '&amp;view=drafts">Edit in Inbox</a></div></div>';
  }

  async function sendDraft(btn) {
    const status = btn.parentElement.querySelector('.ccs-status');
    const panel = btn.closest('.ccs-drafts');
    const text = panel ? panel.querySelector('.ccs-copy p').textContent : '';
    btn.disabled = true;
    status.textContent = btn.dataset.act === 'approve' ? 'Sending…' : 'Checking…';
    try {
      const res = await fetch('/proxy/client-inbox-history/api/reply-drafts', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: Number(btn.dataset.id), revision: Number(btn.dataset.rev),
          action: btn.dataset.act, text, actor: 'owner-ui' })
      });
      if (!res.ok) throw new Error('HTTP ' + res.status);
      const result = await res.json();
      status.textContent = result.review === 'changed'
        ? 'The conversation changed. Review the refreshed draft.'
        : btn.dataset.act === 'approve' ? 'Sent for delivery.' : 'Checked. Refreshing…';
    } catch (_) {
      status.textContent = 'Could not confirm. Check the Inbox before retrying.';
    }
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
        const panel = old || document.createElement('details');
        panel.className = 'ccs-drafts';
        panel.innerHTML = state.markup = markup;
        if (!old) strip.append(panel);
      } catch (_) {
        if (current()) strip.querySelector('.ccs-drafts')?.remove();
      } finally {
        if (current()) state.timer = setTimeout(update, 15000);
      }
    }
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
    const name = (contact && contact.name) || (client && client.name) || row.client || 'Client';
    const inboxId = client ? client.client : contact ? 'contact:' + contact.id : 'rows:' + row.client;
    let stage = contact
      ? '<span class="ccs-stage is-none" title="In the contacts directory, but no stage is recorded yet">No stage set</span>'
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
          ? 'Auto: new replies send after the relevance check. Click to require your approval.'
          : 'Manual: replies wait for your approval. Click to let new replies send automatically.')
        + '"><span class="ccs-knob" aria-hidden="true"></span>' + (auto ? 'Auto' : 'Manual') + '</button>';
    }
    return '<span class="ccs-name">' + esc(name) + '</span>' + stage + next + mode
      + '<a class="ccs-open" href="/view/client-inbox?client=' + encodeURIComponent(inboxId)
      + '" title="Open this client in the inbox (pipeline, stage editing, drafts)">Inbox</a>';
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
    if (toAuto && !root.confirm('Turn on Auto? New replies to this client will send without your approval once they pass the relevance check.')) return;
    btn.disabled = true;
    try {
      const res = await fetch('/proxy/client-inbox-history/api/client-mode', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ client, mode: toAuto ? 'auto' : 'moderated', actor: 'owner-ui' })
      });
      if (!res.ok) throw new Error('HTTP ' + res.status);
    } catch (_) {
      btn.disabled = false;
      btn.title = 'Could not change the mode. Try again or use the inbox.';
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

  root.CCCClientStrip = Object.freeze({ render, _resolve: resolve, _waiting: waiting, _draftMarkup: draftMarkup });
})(window);
