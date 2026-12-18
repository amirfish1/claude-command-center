/* Question tags: turns `[Q<n>:<slug>]` in session messages into chips.
 * Tapping a chip shows the first message that carried the tag (the full
 * explanation) without scrolling up.
 * Backed by GET /api/question-tags (ccc_server/question_tags.py).
 *
 * Decisions owns the current queue count. Question history is reached from
 * its header, while tags found in transcripts remain history (see classify()).
 *
 * Linked questions keep their question preview chip beside a ticket shortcut;
 * "Needs you" also offers Talk to worker.
 *
 * Self-contained: one MutationObserver, a compact index refreshed every 60s
 * while visible, and a detail read when a chip or history is opened.
 */
(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    root.cccQuestionTags = api;
    if (typeof document !== 'undefined') api.boot();
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  // Full tag, slugless [Q<n>], or a bare Q<n> (2+ digits). Agents often
  // restate a question as plain "Q528" (Codex session-state cards do), so the
  // short forms chip too, but only for numbers the index knows (CCC-258).
  var TAG_RE = /\[Q(\d+):([a-z0-9-]+)\]|\[Q(\d+)\]|\bQ(\d{2,})\b/g;
  var HAS_REF_RE = /Q\d/;
  var TARGETS = '.assistant-text, .user-msg, .conv-outcome-step, .wa-preview, .session-state-block';
  var POLL_MS = 60000;
  var index = { byN: {}, list: [], scanning: false };
  var loadGeneration = 0;
  // The owner queue (Decisions). count stays null until a verified read, and
  // keeps its last verified value while a refresh is in flight or unverified.
  var queue = { count: null, rows: [], at: 0 };
  var queueGeneration = 0;
  var RECENT_MS = 48 * 3600 * 1000;

  // known(n) gates the short forms; without it only full tags split out.
  function splitTags(text, known) {
    var out = [], last = 0, m;
    TAG_RE.lastIndex = 0;
    while ((m = TAG_RE.exec(text))) {
      var n = +(m[1] || m[3] || m[4]);
      if (!m[1] && !(known && known(n))) continue;
      if (m.index > last) out.push({ text: text.slice(last, m.index) });
      out.push({ n: n, slug: m[2] || '', tag: m[0], short: !m[1] });
      last = m.index + m[0].length;
    }
    if (last < text.length) out.push({ text: text.slice(last) });
    return out;
  }

  function knownQuestion(n) { return !!index.byN[n]; }

  function openQuestions(list) { return (list || []).filter(function (q) { return !q.answered; }); }

  // Tag numbers and ticket refs the owner queue already carries.
  function queueKeys(rows) {
    var keys = { n: {}, ref: {} };
    (rows || []).forEach(function (r) {
      if (r.origin_id) keys.ref[r.origin_id] = true;
      (r.aliases || []).concat([(r.body || '').trim()]).forEach(function (t) {
        var m = /^\[Q(\d+)[:\]]/.exec(t || '');
        if (m) keys.n[m[1]] = true;
      });
    });
    return keys;
  }

  function lastAsked(q) {
    return (q.mentions || []).reduce(function (a, m) { return m.ts > a ? m.ts : a; }, q.first.ts);
  }

  // Where one transcript tag stands relative to the owner queue:
  //   answered  settled
  //   queue     in Decisions (counted by the tab)
  //   ticket    tied to an open ticket that is not an owner wait
  //   recent    asked in the last 48h, never reached the queue (may be live)
  //   history   older and unresolved; nothing tracks it as a to-do
  function classify(q, keys, now) {
    if (q.answered) return 'answered';
    if (keys.n[q.n] || (q.ticket && keys.ref[q.ticket.ref])) return 'queue';
    if (q.ticket && q.ticket.open) return 'ticket';
    var at = Date.parse(lastAsked(q));
    return !isNaN(at) && (now || Date.now()) - at < RECENT_MS ? 'recent' : 'history';
  }

  function groups(list, rows, now) {
    var keys = queueKeys(rows), out = { queue: [], ticket: [], recent: [], history: [] };
    (list || []).forEach(function (q) { var g = classify(q, keys, now); if (out[g]) out[g].push(q); });
    return out;
  }

  // The verified Decisions count, never the transcript backlog.
  function queueCount() { return queue.count; }

  function loadQueue(userInitiated) {
    var generation = ++queueGeneration;
    return fetch('/api/decision-inbox/requests', userInitiated ? {cccPriority:'user'} : undefined).then(function (r) { return r.json(); }).then(function (d) {
      if (generation !== queueGeneration || !d || !d.ok) return queue;
      var rows = d.requests || [];
      // An unverified source reports no count: keep what was last verified.
      if (d.source_current === true && Number.isInteger(d.needs_answer_count) && d.needs_answer_count >= 0) {
        queue.count = d.needs_answer_count;
        queue.rows = rows.filter(function (r) { return r.needs_answer; });
        queue.at = Date.now();
      }
      updateQueueControls();
      return queue;
    }).catch(function () { return queue; });
  }

  function chipify(rootEl, skipPaint) {
    var hosts = rootEl.matches && rootEl.matches(TARGETS) ? [rootEl] : [];
    if (rootEl.querySelectorAll) hosts = hosts.concat(Array.from(rootEl.querySelectorAll(TARGETS)));
    hosts.forEach(function (host) {
      var walker = document.createTreeWalker(host, NodeFilter.SHOW_TEXT, {
        acceptNode: function (n) {
          if (!HAS_REF_RE.test(n.nodeValue)) return NodeFilter.FILTER_REJECT;
          if (n.parentElement && n.parentElement.closest('.qtag-chip, .qtag-ticket-chip, pre, code, textarea, script')) return NodeFilter.FILTER_REJECT;
          return NodeFilter.FILTER_ACCEPT;
        },
      });
      var nodes = [], n;
      while ((n = walker.nextNode())) nodes.push(n);
      nodes.forEach(function (node) {
        var parts = splitTags(node.nodeValue, knownQuestion);
        if (!parts.some(function (p) { return p.tag; })) return;
        var frag = document.createDocumentFragment();
        parts.forEach(function (p) {
          if (!p.tag) { frag.appendChild(document.createTextNode(p.text)); return; }
          var b = document.createElement('button');
          b.type = 'button';
          b.className = 'qtag-chip';
          b.setAttribute('data-qn', p.n);
          var q = index.byN[p.n];
          var full = p.short && q && q.tag ? q.tag : p.tag;
          b.textContent = p.short || host.closest('.conv-item') ? 'Q' + p.n : p.tag;
          if (!p.short && host.matches('.assistant-text')) b.dataset.replyTag = p.tag;
          b.title = full + ' — view question and answer';
          b.setAttribute('aria-label', b.title);
          frag.appendChild(b);
        });
        node.parentNode.replaceChild(frag, node);
      });
    });
    if (!skipPaint) paintChips();
  }

  // "BECKY-1 is blocked on BECKY-1" says nothing: right after its own ticket
  // ref, the chip names the question instead.
  function followsRef(chip, ref) {
    var host = chip.closest(TARGETS);
    if (!host) return false;
    var range = document.createRange();
    range.setStart(host, 0);
    range.setEndBefore(chip);
    return range.toString().slice(-60).indexOf(ref) >= 0;
  }

  function paintTicketChip(chip, q) {
    // Question context and ticket navigation are separate actions. Preserve
    // the original explanation even when this question blocks a ticket.
    var nearby = followsRef(chip, q.ticket.ref);
    var label = (!nearby && chip.dataset.replyTag) || 'Q' + q.n;
    if (chip.textContent !== label) chip.textContent = label;
    chip.title = q.tag + ' — view question and answer';
    chip.setAttribute('aria-label', chip.title);
    var ticket = chip.nextElementSibling;
    if (!ticket || ticket.getAttribute('data-qtag-ticket-for') !== String(q.n)) ticket = null;
    if (nearby) {
      if (ticket) ticket.remove();
      return;
    }
    if (!ticket) {
      ticket = document.createElement('button');
      ticket.type = 'button';
      ticket.className = 'qtag-ticket-chip';
      ticket.setAttribute('data-qtag-ticket-for', q.n);
      chip.insertAdjacentElement('afterend', ticket);
    }
    ticket.setAttribute('data-qtag-ticket', q.ticket.ref);
    if (ticket.textContent !== q.ticket.ref) ticket.textContent = q.ticket.ref;
    ticket.title = q.ticket.ref + ' — open ticket';
    ticket.setAttribute('aria-label', ticket.title);
    ticket.classList.toggle('qtag-answered', !!q.answered);
  }

  function talkButton(n) {
    var b = document.createElement('button');
    b.type = 'button';
    b.className = 'ssb-action';
    b.setAttribute('data-qtalk', n);
    b.title = 'Open the worker\'s session to discuss this. Nothing is sent.';
    b.textContent = 'Talk to worker';
    return b;
  }

  function paintNeedsYou() {
    document.querySelectorAll('.ssb-next').forEach(function (row) {
      var talk = row.querySelector('[data-qtalk]');
      var waiting = Array.prototype.map.call(row.querySelectorAll('.qtag-chip'), function (c) {
        return index.byN[c.getAttribute('data-qn')];
      }).filter(function (q) { return q && q.ticket && q.ticket.open; })[0];
      if (!waiting) { if (talk) talk.remove(); return; }
      if (talk) return;
      var actions = row.querySelector('.ssb-actions');
      if (!actions) {
        actions = document.createElement('span');
        actions.className = 'ssb-actions';
        row.append(' ', actions);
      }
      actions.append(' ', talkButton(waiting.n));
    });
  }

  function paintChips() {
    document.querySelectorAll('.qtag-chip').forEach(function (c) {
      var q = index.byN[c.getAttribute('data-qn')];
      c.classList.toggle('qtag-answered', !!(q && q.answered));
      c.classList.toggle('qtag-unknown', !q);
      if (q && q.ticket) paintTicketChip(c, q);
      else {
        var ticket = c.nextElementSibling;
        if (ticket && ticket.getAttribute('data-qtag-ticket-for') === c.getAttribute('data-qn')) ticket.remove();
      }
    });
    paintNeedsYou();
    paintChoices();
  }

  function readQuestions(query, userInitiated) {
    return fetch('/api/question-tags' + query, userInitiated ? {cccPriority:'user'} : undefined)
      .then(function (r) { return r.json(); });
  }

  function load(n) {
    var generation = ++loadGeneration;
    var query = '?view=compact' + (n == null ? '' : '&detail=' + encodeURIComponent(n));
    return readQuestions(query, n != null).then(function (d) {
      if (generation !== loadGeneration) return index;
      if (!d || !d.ok) return index;
      var before = index.list.length;
      index.list = d.questions || [];
      index.byN = {};
      index.list.forEach(function (q) { index.byN[q.n] = q; });
      // Short refs chip only once their number is known: rescan when the
      // set of known questions grows (first load, new questions).
      if (index.list.length > before && typeof document !== 'undefined') chipify(document.body);
      index.scanning = !!d.scanning;
      index.refreshing = !!d.refreshing;
      paintChips();
      updateQueueControls();
      return index;
    }).catch(function () { return index; });
  }

  /* ---------------- UI ---------------- */
  var sheet, activeQuestion, historyRequest, booted = false;

  function questionName(q) { return q.ticket ? q.tag + ' · ' + q.ticket.ref : q.tag; }

  // The Decisions tab is a progressive-disclosure flag (default off); while
  // it is off, queue navigation falls back to the question-history sheet.
  function decisionsTabOn() {
    try { return !!(window.cccFF && window.cccFF('decisions_tab')); } catch (_) { return false; }
  }

  // The Decisions menu items go to the current queue.
  function openQueue() {
    if (sheet) sheet.hidden = true;
    var tab = document.querySelector('[data-conv-tab="decisions2"]');
    try {
      if (tab) tab.click();
      else if (decisionsTabOn() && window.CCCNavigation && window.CCCNavigation.setTab) window.CCCNavigation.setTab('decisions2');
      else return openHistory();
    } catch (_) { return openHistory(); }
  }

  // "- [Q9:gap-month] If a member skips..." -> "If a member skips...".
  function plain(text) {
    return String(text || '').replace(/\[Q\d+(?::[a-z0-9-]+)?\]/g, '').replace(/[#*`]/g, '')
      .replace(/^[\s\-:.,;|]+/, '').replace(/\s*\|\s*/g, ' · ').replace(/\s+/g, ' ').trim();
  }
  function humanSlug(q) { return String(q.slug || '').replace(/-/g, ' '); }
  function headline(q) {
    if (q.ticket && q.ticket.title) return q.ticket.title;
    // The tag's own line, or the next ones when it is only a label ("Topic: [Q1:x], [Q2:y].").
    var lines = q.first.text.split('\n'), at = Math.max(0, lines.findIndex(function (l) { return l.indexOf(q.tag) >= 0; }));
    for (var i = at; i < Math.min(lines.length, at + 4); i++) {
      var t = plain(lines[i]);
      if (/^(NEXT_ACTION|NEXT_STEP_USER|COMPLETION|DID|INSIGHT)\b/.test(t)) continue;  // footer lines that merely mention a tag
      if (t.replace(/[^A-Za-z]/g, '').length >= 12) return t.slice(0, 140);
    }
    return humanSlug(q);
  }
  function fmtDay(ts) {
    try { return new Date(ts).toLocaleDateString(undefined, { month: 'short', day: 'numeric' }); } catch (_) { return ''; }
  }

  // A reply chip for a question a ticket is waiting on must answer the ticket:
  // a chat message reaches the worker but leaves the ticket blocked. Returns
  // null for any other reply, which stays an ordinary chat message. A chip
  // in another session also sends that conversation a decision receipt.
  var pendingAnswers = new Map();
  function answerTicket(reply, sourceSessionId) {
    var tag = /\[Q(\d+)[:\]]/.exec(reply || '');
    var q = tag && index.byN[tag[1]];
    if (!q || !q.ticket) return null;
    var ref = q.ticket.ref;
    if (pendingAnswers.has(ref)) return pendingAnswers.get(ref);
    if (!q.ticket.open) return null;
    var pending = fetch('/api/ux-fixes/answer', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ref: q.ticket.ref, text: reply }),
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(async function (d) {
        if (!r.ok || !d.ok) throw new Error(d.error || 'HTTP ' + r.status);
        q.ticket.open = false;
        q.answered = true;
        try { paintChips(); loadQueue(); } catch (_) { /* A repaint cannot undo an accepted answer. */ }
        // The endpoint already notifies the ticket's worker. Only a distinct
        // originating conversation needs a second message, and it must say
        // the answer was recorded so its agent does not submit it again.
        if (sourceSessionId && sourceSessionId !== q.ticket.session_id) {
          var receipt = 'Decision recorded on ' + ref + ':\n\n' + reply
            + '\n\nThis answer is already recorded on the ticket. This is the receipt for this conversation; do not submit the answer again.';
          try {
            var sent = await window.cccSendQuestionAnswer(sourceSessionId, receipt, {echo:true});
            if (!sent || !sent.ok) throw new Error(sent && sent.error || 'Send was not confirmed');
          } catch (cause) {
            var error = new Error(ref + ' was answered, but this conversation\'s receipt was not confirmed: '
              + (cause.message || cause) + '. Check the conversation before retrying.');
            error.ticketAnswered = true;
            throw error;
          }
        }
        return ref;
      });
    }).finally(function () { pendingAnswers.delete(ref); });
    pendingAnswers.set(ref, pending);
    return pending;
  }

  // Keep each group scoped to its originating transcript, even in a split pane.
  var inlinePending = new Set();
  var inlineSent = new Set();
  function paintChoices() {
    document.querySelectorAll('.qtag-choices').forEach(function (group) {
      var n = group.dataset.question, q = index.byN[n];
      var done = inlineSent.has(n) || q?.answered || (q?.ticket && !q.ticket.open);
      group.querySelectorAll('button').forEach(function (button) {
        button.disabled = !!done || inlinePending.has(n);
      });
    });
  }

  async function sendChoice(button) {
    var group = button.closest('.qtag-choices');
    if (!group || button.disabled) return;
    var n = group.dataset.question, sid = group.dataset.source, reply = button.dataset.qreply;
    if (!sid || inlinePending.has(n) || inlineSent.has(n)) return;
    var note = group.querySelector('[role=status]');
    inlinePending.add(n);
    paintChoices();
    note.textContent = 'Sending…';
    try {
      if (!index.byN[n]) await load(+n);
      var q = index.byN[n];
      if (q?.answered || (q?.ticket && !q.ticket.open)) throw new Error('Already answered or closed.');
      if (q && !reply.startsWith(q.tag + ' ') && !reply.startsWith('[Q' + n + '] ')) {
        throw new Error('Question tag changed. Review the question first.');
      }
      var ticket = answerTicket(reply, sid);
      if (ticket) {
        note.textContent = 'Answered ' + await ticket;
      } else {
        var result = await window.cccSendQuestionAnswer(sid, reply, {echo:true});
        if (!result?.ok) throw new Error(result?.error || 'Send was not confirmed.');
        note.textContent = result.queued ? 'Queued' : 'Sent';
      }
      inlineSent.add(n);
    } catch (error) {
      if (error.ticketAnswered) inlineSent.add(n);
      note.textContent = error.message || 'Answer failed.';
    } finally {
      inlinePending.delete(n);
      paintChoices();
    }
  }

  function talkToWorker(n) {
    var q = index.byN[n];
    if (!q) return;
    if (sheet) sheet.hidden = true;
    window.cccFocusComposer(q.ticket && q.ticket.session_id || q.first.sid);
  }

  function esc(s) {
    return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; });
  }
  function fmtTs(ts) { try { return new Date(ts).toLocaleString(); } catch (_) { return ts || ''; } }

  function ensureSheet() {
    if (sheet) return sheet;
    sheet = document.createElement('div');
    sheet.className = 'qtag-sheet';
    sheet.hidden = true;
    sheet.addEventListener('click', function (ev) {
      if (ev.target === sheet || ev.target.closest('.qtag-close')) { sheet.hidden = true; return; }
      var jump = ev.target.closest('[data-qjump]');
      if (jump) { jumpTo(+jump.getAttribute('data-qjump')); return; }
      if (ev.target.closest('[data-qlist]')) { openHistory(); return; }
      if (ev.target.closest('[data-qqueue]')) { openQueue(); return; }
      var ticket = ev.target.closest('[data-qticket]');
      if (ticket) { sheet.hidden = true; window.cccOpenTicket(ticket.getAttribute('data-qticket')); return; }
      var send = ev.target.closest('[data-qsend]');
      if (send) { sendAnswer(+send.getAttribute('data-qsend'), send); return; }
      var add = ev.target.closest('[data-qadd]');
      if (add) { addAnswer(+add.getAttribute('data-qadd')); return; }
      var open = ev.target.closest('[data-qshow]');
      if (open) openQuestion(+open.getAttribute('data-qshow'));
    });
    document.body.appendChild(sheet);
    return sheet;
  }

  // A tag from a message written seconds ago may not be indexed yet: the
  // server rescans in the background, so retry a few times before giving up.
  function lookup(n, attempt, context) {
    load(n).then(function () {
      if (context !== activeQuestion || sheet.hidden) return;
      var q = index.byN[n];
      if (q && typeof q.first.text === 'string') { showQuestion(n, false, q); return; }
      if (attempt >= 4 || (!q && !(index.scanning || index.refreshing))) { showQuestion(n); return; }
      showQuestion(n, true);
      setTimeout(function () { if (!sheet.hidden && context === activeQuestion && sheet.getAttribute('data-qwait') === String(n)) lookup(n, attempt + 1, context); }, 3000);
    });
  }

  // Navigation only. Never infer approval or open a URL outside the app viewer.
  async function addReviewLink(q, actions) {
    if (!actions || q.answered) return;
    var lines = q.first.text.split('\n').filter(function (line) {
      var tags = line.match(/\[Q\d+(?::[a-z0-9-]+)?\]/g);
      return tags?.length === 1 && tags[0] === q.tag && !line.includes('<!--');
    });
    var text = activeQuestion?.review || lines.join('\n');
    var links = [...text.matchAll(/(?:^|[\s(])(\/view\/[a-z0-9_-]+(?:\?[^\s)<>"'\\#]*)?)(?=$|[\s)])/g)];
    var href, label;
    if (links.length === 1) {
      href = links[0][1];
      label = 'Open ' + href.split('?')[0].slice(6).replace(/[-_]/g, ' ');
      if (href.split('?')[0] === '/view/client-inbox') {
        var params = new URLSearchParams(href.split('?')[1]);
        href = '/?clients=' + encodeURIComponent(params.get('client') || '') +
          (params.get('view') === 'drafts' ? '&view=drafts' : '');
        label = 'Open Clients';
      }
    } else if (!links.length) {
      var ids = [...new Set(Array.from(text.matchAll(/\bdraft\s+#?(\d+)\b/gi), m => m[1]))];
      if (ids.length !== 1) return;
      try {
        var res = await fetch('/proxy/client-inbox-history/api/outbox', {cccPriority:'user', cache:'no-store'});
        if (!res.ok) return;
        var matches = (await res.json()).drafts.filter(d => {
          if (!d.client) return false;
          if (d.merged && Array.isArray(d.source_drafts)) {
            return d.source_drafts.some(id => String(id) === ids[0]) &&
              (!q.ticket?.ref || !d.ticket || d.ticket.split(', ').includes(q.ticket.ref));
          }
          return String(d.id) === ids[0] && (!d.ticket || d.ticket === q.ticket?.ref);
        });
        if (matches.length !== 1) return;
        href = '/?clients=' + encodeURIComponent(matches[0].client) + '&view=drafts';
        label = (matches[0].merged ? 'Review combined draft ' : 'Review draft ') + matches[0].id + ' in Clients';
      } catch (_) { return; }
    } else return;
    var link = document.createElement('a');
    link.className = 'qtag-btn qtag-review';
    link.href = href;
    link.textContent = label;
    actions.prepend(link);
  }

  function showQuestion(n, waiting, q) {
    var s = ensureSheet();
    s.removeAttribute('data-qhistory');
    var body;
    if (!q) {
      body = '<p class="qtag-empty">' + (waiting ? 'Looking for Q' + n + '…' : 'No explanation found for Q' + n + ' yet.') + '</p>';
    } else {
      var md = typeof window.cccRenderMarkdown === 'function' ? window.cccRenderMarkdown(q.first.text) : null;
      var where = classify(q, queueKeys(queue.rows));
      body = '<div class="qtag-meta">' + ({
        answered: '<span class="qtag-st qtag-st-done">answered</span>',
        queue: '<span class="qtag-st qtag-st-open">waiting on you · in Decisions</span>',
        ticket: '<span class="qtag-st">tied to an open ticket, not waiting on you</span>',
        recent: '<span class="qtag-st qtag-st-open">asked recently · not in Decisions</span>',
        history: '<span class="qtag-st">old history · not a to-do</span>',
      })[where]
        + ' first asked ' + esc(fmtTs(q.first.ts)) + ' · ' + q.mentions.length + ' reminder' + (q.mentions.length === 1 ? '' : 's') + '</div>'
        + '<div class="qtag-text assistant-text-plain">' + (md || '<p style="white-space:pre-wrap">' + esc(q.first.text) + '</p>') + '</div>'
        // A ticket question is answered on the ticket: a chat reply can't unblock it.
        + (q.ticket ? '<div class="qtag-actions"><button type="button" class="qtag-btn qtag-primary" data-qticket="' + esc(q.ticket.ref) + '">Open ticket</button>'
          + (q.ticket.open ? '<button type="button" class="qtag-btn" data-qtalk="' + q.n + '">Talk to worker</button>' : '')
          : '<label class="qtag-ans-label" for="qtagAns">Your answer</label>'
          + '<textarea id="qtagAns" class="qtag-ans" rows="3" placeholder="Type your answer, then choose Send answer or Add to composer."></textarea>'
          + '<div class="qtag-actions"><button type="button" class="qtag-btn qtag-primary" data-qsend="' + q.n + '">Send answer</button>'
          + '<button type="button" class="qtag-btn" data-qadd="' + q.n + '">Add to composer</button>')
        + (where === 'queue' ? '<button type="button" class="qtag-btn" data-qqueue="1">Open Decisions</button>' : '')
        + '<button type="button" class="qtag-btn" data-qjump="' + q.n + '">Jump to original</button>'
        + '<button type="button" class="qtag-btn" data-qlist="1">Question history</button>'
        + '</div><div class="qtag-added" aria-live="polite"></div>';
    }
    s.innerHTML = '<div class="qtag-card"><div class="qtag-head"><strong>' + (q ? esc(questionName(q)) : 'Q' + n) + '</strong>'
      + '<button type="button" class="qtag-close" aria-label="Close">×</button></div>' + body + '</div>';
    if (q) addReviewLink(q, s.querySelector('.qtag-actions'));
    if (waiting) s.setAttribute('data-qwait', n); else s.removeAttribute('data-qwait');
    s.hidden = false;
  }

  function addAnswer(n) {
    var q = index.byN[n], ta = document.getElementById('qtagAns'), note = sheet.querySelector('.qtag-added');
    var txt = ta && ta.value.trim();
    if (!q || !txt) { if (note) note.textContent = 'Type an answer first.'; return; }
    if (note) note.textContent = 'Adding…';
    // Tag the line so the agent (and the open/answered tracker) can tell which question it answers.
    var answerSid = activeQuestion && activeQuestion.n === n && activeQuestion.sid || q.first.sid;
    window.cccAppendToComposer(answerSid, '[Q' + n + '] ' + txt).then(function (ok) {
      if (!note) return;
      if (ok) { ta.value = ''; note.textContent = 'Added to the composer for that session (not sent). Add more answers, or close and send when ready.'; }
      else note.textContent = 'Could not reach that session\'s composer. Open the session and try again.';
    });
  }

  var sending = new Set();
  function sendAnswer(n, button) {
    var q = index.byN[n], ta = document.getElementById('qtagAns'), note = sheet.querySelector('.qtag-added');
    var txt = ta && ta.value.trim();
    if (!q || !txt) { if (note) note.textContent = 'Type an answer first.'; return; }
    var sid = activeQuestion && activeQuestion.n === n && activeQuestion.sid || q.first.sid;
    var key = sid + ':' + n;
    if (sending.has(key)) return;
    sending.add(key);
    button.disabled = true;
    if (note) note.textContent = 'Sending…';
    Promise.resolve().then(function () {
      return window.cccSendQuestionAnswer(sid, '[Q' + n + '] ' + txt);
    }).then(function (result) {
      if (!result || !result.ok) throw new Error(result && result.error || 'Send failed');
      if (ta.value.trim() === txt) ta.value = '';
      if (note) note.textContent = result.queued ? 'Queued for this session.' : 'Sent to this session.';
    }).catch(function (error) {
      if (note) note.textContent = 'Could not send: ' + error.message + '. Your answer is still here.';
    }).finally(function () { sending.delete(key); button.disabled = false; });
  }

  function historyRow(q) {
    var sub = q.ticket ? plain(q.first.text).slice(0, 140) : '';
    return '<li><button type="button" class="qtag-row" data-qshow="' + q.n + '"><span class="qtag-row-title">'
      + (q.ticket ? '<span class="qtag-chip-static">' + esc(q.ticket.ref) + '</span> ' : '') + esc(headline(q)) + '</span>'
      + '<span class="qtag-sub">asked ' + esc(fmtDay(q.first.ts)) + (sub && sub !== headline(q) ? ' · ' + esc(sub) : '') + '</span></button></li>';
  }

  function byRecent(a, b) { return lastAsked(b) < lastAsked(a) ? -1 : 1; }

  // Not a to-do list: the record of tagged questions found in session
  // transcripts, split by how they relate to the owner queue.
  function showPanel(history) {
    var s = ensureSheet();
    s.setAttribute('data-qhistory', '1');
    var g = groups(history && history.questions, queue.rows);
    var live = g.recent.concat(g.ticket).sort(byRecent), old = g.history.sort(byRecent);
    var count = queueCount();
    s.innerHTML = '<div class="qtag-card"><div class="qtag-head"><strong>Question history</strong>'
      + '<button type="button" class="qtag-close" aria-label="Close">×</button></div>'
      + '<p class="qtag-intro">Your to-do list is <strong>Decisions</strong>'
      + (count === null ? '.' : ': ' + (count ? count + ' need' + (count === 1 ? 's' : '') + ' you' : 'nothing needs you') + '.')
      + ' This page is only a record of questions found in session transcripts.</p>'
      + '<button type="button" class="qtag-btn qtag-primary" data-qqueue="1">Open Decisions</button>'
      + (live.length ? '<h4 class="qtag-h">Asked in a session, not in Decisions (' + live.length + ')</h4>'
        + '<p class="qtag-note">Recent questions, or ones tied to an open ticket that is not waiting on you. Not included in the Decisions count.</p>'
        + '<ul class="qtag-list">' + live.map(historyRow).join('') + '</ul>' : '')
      + (old.length ? '<details class="qtag-old"><summary>Older tagged questions (' + old.length + ') — history, not a to-do list</summary>'
        + '<ul class="qtag-list">' + old.map(historyRow).join('') + '</ul></details>' : '')
      + (!live.length && !old.length ? '<p class="qtag-empty">' + (!history || history.scanning ? 'Loading question history…' : !history.ok ? 'Could not load question history.' : 'No unresolved tagged questions outside Decisions.') + '</p>' : '')
      + '</div>';
    s.hidden = false;
  }

  function chipsFor(n) {
    return Array.prototype.slice.call(document.querySelectorAll('.qtag-chip[data-qn="' + n + '"]'));
  }

  // The chip inside the very first message that carried the tag: matched by the
  // event's own timestamp (the dashboard stamps rendered events with data-ts-epoch).
  function firstReferenceChip(q) {
    var want = Date.parse(q.first.ts);
    var chips = chipsFor(q.n);
    if (!isNaN(want)) {
      for (var i = 0; i < chips.length; i++) {
        var ev = chips[i].closest('[data-ts-epoch]');
        if (ev && Math.abs(Number(ev.getAttribute('data-ts-epoch')) - want) <= 5000) return chips[i];
      }
    }
    return null;
  }

  function flash(el) {
    el.scrollIntoView({ block: 'center', behavior: 'smooth' });
    el.classList.add('qtag-flash');
    setTimeout(function () { el.classList.remove('qtag-flash'); }, 2500);
  }

  // Already in the session: keep pressing "Load earlier messages" until the
  // first reference is rendered, then scroll to it. Falls back to the topmost
  // chip when the history is exhausted without a timestamp match.
  function jumpTo(n) {
    var q = index.byN[n];
    if (!q) return;
    sheet.hidden = true;
    var front = typeof window.cccFrontSessionId === 'function' ? window.cccFrontSessionId() : '';
    if (front !== q.first.sid && typeof window.cccOpenSession === 'function') window.cccOpenSession(q.first.sid);
    var started = Date.now(), loads = 0, lastLoadAt = 0;
    (function seek() {
      var hit = firstReferenceChip(q);
      if (hit) { flash(hit); return; }
      var banner = document.querySelector('.conv-load-earlier');
      var loading = banner && (banner.disabled || document.querySelector('.conv-loading-overlay'));
      var timedOut = Date.now() - started > 90000 || loads >= 60;
      if (banner && !loading && !timedOut && Date.now() - lastLoadAt > 400) {
        loads++; lastLoadAt = Date.now();
        banner.click();
      } else if ((!banner && Date.now() - started > 2500) || timedOut) {
        var all = chipsFor(n);
        if (all.length) flash(all[0]);
        return;
      }
      setTimeout(seek, 300);
    })();
  }

  function updateQueueControls() {
    var n = queueCount();
    var known = n !== null;
    var on = decisionsTabOn();
    // Phone menu entries retain the current Decisions count.
    document.querySelectorAll('[data-qtag-menu]').forEach(function (el) {
      el.hidden = !on || !known || n === 0;
      el.textContent = 'Decisions (' + (known ? n : 0) + ')';
    });
    document.querySelectorAll('[data-qtag-badge]').forEach(function (el) {
      el.setAttribute('data-qtag-count', on && known && n ? String(n) : '');
    });
  }

  function boot() {
    if (booted) return;
    booted = true;

    document.addEventListener('click', function (ev) {
      var choice = ev.target.closest && ev.target.closest('.assistant-text .qtag-choices button[data-qreply]');
      if (choice) {
        ev.preventDefault();
        ev.stopPropagation();
        sendChoice(choice);
        return;
      }
      if (ev.target.closest && ev.target.closest('[data-qtag-menu]')) {
        ev.preventDefault();
        openQueue();
        return;
      }
      var talk = ev.target.closest && ev.target.closest('[data-qtalk]');
      if (talk) {
        ev.preventDefault();
        ev.stopPropagation();
        talkToWorker(+talk.getAttribute('data-qtalk'));
        return;
      }
      var ticket = ev.target.closest && ev.target.closest('[data-qtag-ticket]');
      if (ticket) {
        ev.preventDefault();
        ev.stopPropagation();
        if (window.cccOpenTicket) window.cccOpenTicket(ticket.getAttribute('data-qtag-ticket'));
        return;
      }
      var chip = ev.target.closest && ev.target.closest('.qtag-chip[data-qn]');
      if (!chip) return;
      ev.preventDefault();
      ev.stopPropagation();
      var row = chip.closest('.conv-item[data-session-id]');
      var sid = row ? row.getAttribute('data-session-id')
        : (typeof window.cccFrontSessionId === 'function' ? window.cccFrontSessionId() : '');
      // A reminder can supply a newer destination than the first ask.
      var line = chip.closest('li, h1, h2, h3, h4, h5, h6, .assistant-text > div');
      var review = '';
      if (line && line.querySelectorAll('.qtag-chip').length === 1) {
        var paths = Array.from(line.querySelectorAll('a'), a => a.dataset.path || a.getAttribute('href') || '')
          .filter(path => path.startsWith('/view/'));
        if (paths.length === 1) review = paths[0];
        else if (/\bdraft\s+#?\d+\b/i.test(line.textContent) || line.textContent.includes('/view/')) review = line.textContent;
      }
      openQuestion(+chip.getAttribute('data-qn'), sid, review);
    }, true); // capture: sidebar rows stop click propagation before it bubbles here

    var pending = new Set(), queued = false;
    var mo = new MutationObserver(function (muts) {
      muts.forEach(function (m) {
        m.addedNodes.forEach(function (nd) {
          if (nd.nodeType === 1 && nd.className !== 'qtag-chip') pending.add(nd);
          else if (nd.nodeType === 3 && nd.parentElement) pending.add(nd.parentElement);
        });
        if (m.type === 'characterData' && m.target.parentElement) pending.add(m.target.parentElement);
      });
      if (queued || !pending.size) return;
      queued = true;
      // Microtask, not rAF: chip before the browser paints, so freshly rendered
      // text never shows one frame of raw "[Q12:slug]" then reflows (CCC-335).
      Promise.resolve().then(function () {
        queued = false;
        var batch = Array.from(pending); pending.clear();
        mo.disconnect();
        // One transcript render adds hundreds of nodes under a few hosts:
        // visit each host once and repaint once, not once per node (CCC-143).
        var roots = new Set();
        batch.forEach(function (el) {
          if (!el.isConnected) return;
          roots.add((el.closest ? el.closest(TARGETS) : null) || el);
        });
        roots.forEach(function (root) { chipify(root, true); });
        if (roots.size) paintChips();
        mo.observe(document.body, { childList: true, subtree: true, characterData: true });
      });
    });
    mo.observe(document.body, { childList: true, subtree: true, characterData: true });
    chipify(document.body);
    load();
    loadQueue();
    // Decisions reports its own count the moment it changes (an answer, a
    // close); keep menu controls current, then confirm against the source.
    window.addEventListener('ccc:decision-count', function (ev) {
      var c = ev.detail && ev.detail.count;
      if (Number.isInteger(c) && c >= 0) { queue.count = c; updateQueueControls(); loadQueue(); }
    });
    if (new URLSearchParams(window.location.search).get('question_history') === '1') openHistory();
    setInterval(function () { if (!document.hidden) { load(); loadQueue(); } }, POLL_MS);
  }

  function openHistory() {
    activeQuestion = null;
    var history;
    var request = {};
    historyRequest = request;
    showPanel();
    var refresh = function () {
      if (request === historyRequest && !sheet.hidden && sheet.hasAttribute('data-qhistory')) showPanel(history);
    };
    var read = readQuestions('', true).then(function (data) {
      history = data;
    }).catch(function () {
      history = {ok: false};
    }).then(refresh);
    return Promise.all([read, loadQueue(true).then(refresh)]);
  }

  function openQuestion(n, sid, review) {
    activeQuestion = {n: n, sid: sid, review: review};
    showQuestion(n, true);
    lookup(n, 0, activeQuestion);
  }

  return {
    open: openQuestion, history: openHistory, queue: openQueue, answerTicket: answerTicket, boot: boot, splitTags: splitTags, openQuestions: openQuestions, chipify: chipify,
    isAnswered: function (n) { return !!index.byN[n]?.answered; },
    classify: classify, groups: groups, queueKeys: queueKeys, plain: plain,
    // Test seams: the verified count and the queue it reads.
    _setQueue: function (count, rows) { queue.count = count; queue.rows = rows || []; },
    _pillCount: queueCount,
  };
});
