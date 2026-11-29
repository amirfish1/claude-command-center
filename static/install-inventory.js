/* Copyright (c) 2026 Amir Fish. All rights reserved.
 * SPDX-License-Identifier: LicenseRef-CCC-Software-License
 *
 * Settings > Maintenance > What's installed. Lists every piece CCC put on
 * this computer (GET /api/install-inventory, ccc_server/install_inventory.py),
 * required vs optional, with size and location, what CCC sends over the
 * network, and how to remove it all. Optional pieces that can go alone get a
 * Remove button (POST /api/install-inventory/remove).
 */
(function () {
  'use strict';
  let $modal = null;

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => (
      { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function size(n) {
    if (!n) return '';
    const units = ['B', 'KB', 'MB', 'GB'];
    let i = 0;
    while (n >= 1024 && i < units.length - 1) { n /= 1024; i += 1; }
    return (i ? n.toFixed(1) : n) + ' ' + units[i];
  }

  function itemHtml(item) {
    const paths = (item.paths || []).map((p) => '<code>' + esc(p) + '</code>').join(' ');
    const remove = item.removable_here
      ? '<button type="button" class="upd-btn" data-inv-remove="' + esc(item.id) + '">Remove</button>'
      : '';
    return '<div class="cfgc-item">'
      + '<div class="cfgc-head"><span class="cfgc-name">' + esc(item.title) + '</span>'
      + '<span class="cfgc-badge">' + (item.required ? 'required' : 'optional') + '</span>'
      + (item.size ? '<span class="cfgc-muted">' + esc(size(item.size)) + '</span>' : '')
      + '<span class="cfgc-choices">' + remove + '</span></div>'
      + '<div class="cfgc-summary">' + esc(item.what) + '</div>'
      + (paths ? '<div class="cfgc-files">' + paths + '</div>' : '')
      + '</div>';
  }

  function render(data) {
    const body = $modal.querySelector('[data-role="inv-body"]');
    const items = (data.items || []).filter((i) => i.present);
    const notInstalled = (data.items || []).filter((i) => !i.present && !i.required);
    const req = items.filter((i) => i.required);
    const opt = items.filter((i) => !i.required);
    let html = '<div class="cfgc-intro">Everything CCC put on this computer: '
      + esc(size(data.total_size)) + ' in all. Your Claude Code transcripts in '
      + '<code>~/.claude/projects</code> are yours and never counted or removed.</div>';
    html += '<div class="cfgc-section"><div class="cfgc-sec-title">Required</div>'
      + req.map(itemHtml).join('') + '</div>';
    html += '<div class="cfgc-section"><div class="cfgc-sec-title">Optional</div>'
      + (opt.length ? opt.map(itemHtml).join('') : '<div class="cfgc-muted">None installed.</div>')
      + (notInstalled.length ? '<div class="cfgc-muted">Not installed: '
        + notInstalled.map((i) => esc(i.title)).join(', ') + '.</div>' : '')
      + '</div>';
    html += '<div class="cfgc-section"><div class="cfgc-sec-title">What CCC sends over the network</div>'
      + (data.network || []).map((line) => '<div class="cfgc-summary">' + esc(line) + '</div>').join('')
      + '</div>';
    html += '<div class="cfgc-section"><div class="cfgc-sec-title">Remove everything</div>'
      + '<div class="cfgc-summary">In the Mac app, choose <strong>Uninstall CCC…</strong> from the app menu. '
      + 'From a terminal, run <code>' + esc(data.uninstall_command || 'ccc uninstall') + '</code> '
      + '(add <code>--purge-data</code> to delete your CCC data too). It works even after the app is deleted.</div>'
      + '</div>';
    body.innerHTML = html;
  }

  function load() {
    const body = $modal.querySelector('[data-role="inv-body"]');
    const err = $modal.querySelector('[data-role="inv-error"]');
    err.classList.remove('visible');
    body.innerHTML = '<div class="cfgc-muted">Checking…</div>';
    return fetch('/api/install-inventory', { cache: 'no-store' })
      .then((r) => r.json())
      .then((data) => {
        if (!data || !data.ok) throw new Error((data && data.error) || 'could not read the list');
        render(data);
      })
      .catch((e) => { err.textContent = String(e.message || e); err.classList.add('visible'); });
  }

  function removeItem(id, btn) {
    btn.disabled = true;
    btn.textContent = 'Removing…';
    fetch('/api/install-inventory/remove', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id }),
    }).then((r) => r.json().catch(() => ({ ok: false, error: 'HTTP ' + r.status })))
      .then((res) => {
        if (!res.ok) throw new Error(res.error || 'could not remove it');
        return load();
      })
      .catch((e) => {
        const err = $modal.querySelector('[data-role="inv-error"]');
        err.textContent = String(e.message || e);
        err.classList.add('visible');
        btn.disabled = false;
        btn.textContent = 'Remove';
      });
  }

  function close() { if ($modal) $modal.classList.remove('open'); }

  function ensureModal() {
    if ($modal) return $modal;
    $modal = document.createElement('div');
    $modal.id = 'installedModal';
    $modal.className = 'upd-overlay';
    $modal.setAttribute('style', 'z-index:10001');
    $modal.setAttribute('role', 'dialog');
    $modal.setAttribute('aria-modal', 'true');
    $modal.setAttribute('aria-labelledby', 'installedTitle');
    $modal.innerHTML = '<div class="upd-backdrop" data-role="inv-backdrop"></div>'
      + '<div class="upd-dialog cfgc-dialog">'
      + '<div class="upd-title" id="installedTitle">What’s installed</div>'
      + '<div class="cfgc-body" data-role="inv-body"></div>'
      + '<div class="upd-error" data-role="inv-error"></div>'
      + '<div class="upd-actions cfgc-actions"><span class="cfgc-spacer"></span>'
      + '<button type="button" class="upd-btn upd-primary" data-role="inv-close">Close</button>'
      + '</div></div>';
    document.body.appendChild($modal);
    $modal.querySelector('[data-role="inv-backdrop"]').addEventListener('click', close);
    $modal.querySelector('[data-role="inv-close"]').addEventListener('click', close);
    $modal.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-inv-remove]');
      if (btn) removeItem(btn.getAttribute('data-inv-remove'), btn);
    });
    $modal.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.stopPropagation(); close(); } });
    return $modal;
  }

  function open() {
    ensureModal().classList.add('open');
    load();
  }

  window.CCCInstallInventory = { open };
  document.addEventListener('click', (e) => {
    if (e.target.closest('#installedBtn')) open();
  });
})();
