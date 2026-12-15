const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const puppeteer = require('../require-puppeteer.js');
const { findChromePath } = require('../puppeteer-browser-config.js');

test('Waiting on follows the transcript pane through background updates and session switches', async () => {
  const staticDir = path.join(__dirname, '../static');
  const css = fs.readFileSync(path.join(staticDir, 'app.css'), 'utf8');
  assert.match(css, /\.is-ticket-titles \.clls-row\.is-ticket \.clls-text \{[^}]*white-space:\s*normal/);
  const app = fs.readFileSync(path.join(staticDir, 'app.js'), 'utf8');
  const marker = '\n})();\n\n/* === Hero: Fleet Pulse === */';
  assert.ok(app.includes(marker));
  const exposed = app.replace(marker, `
    window.waitingOnTest = {
      splitState, renderSplitLayout, renderConversationEvents, getConvViewForPane,
      setRows: rows => { conversationsData = rows; },
      setStatus: status => { liveStatus = status; },
    };
  ` + marker);
  const browser = await puppeteer.launch({ executablePath: findChromePath(), args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1440, height: 900 });
    await page.setRequestInterception(true);
    page.on('request', request => {
      const { pathname } = new URL(request.url());
      if (request.isNavigationRequest()) return request.respond({
        contentType: 'text/html', body: fs.readFileSync(path.join(staticDir, 'index.html'), 'utf8'),
      });
      if (pathname === '/static/app.js') return request.respond({
        contentType: 'application/javascript', body: exposed,
      });
      if (/^\/static\/[\w.-]+\.js$/.test(pathname)) {
        const file = path.join(staticDir, path.basename(pathname));
        if (fs.existsSync(file)) return request.respond({
          contentType: 'application/javascript', body: fs.readFileSync(file, 'utf8'),
        });
      }
      return request.respond({ contentType: 'application/json', body: '[]' });
    });
    await page.goto('http://ccc-waiting-on.test/', { waitUntil: 'load' });
    await page.waitForFunction(() => !!window.waitingOnTest);
    const result = await page.evaluate(() => {
      const h = window.waitingOnTest;
      const [left, right] = ['left', 'right'].map((id, index) => Object.assign(
        window.CCCConversationState.createPane('p' + (index + 1)),
        { conversationId: id, currentSession: { id, source: 'claude' } },
      ));
      Object.assign(h.splitState, { orientation: 'vertical', panes: [left, right], activeIndex: 0 });
      h.renderSplitLayout();
      h.setRows([
        { id: 'left:agent-one', parent_session_id: 'left', is_live: true },
        { id: 'left:agent-two', parent_session_id: 'left', is_live: true },
      ]);
      h.setStatus({ forSessionId: 'left', live: true, backgroundWaits: [{ id: 'watch', label: 'Monitor left' }] });
      let line = 10;
      function render(pane) {
        h.renderConversationEvents([{ type: 'assistant', line: ++line, text: 'Transcript update' }], pane.id);
      }
      function snapshot(pane) {
        const strip = h.getConvViewForPane(pane.id).querySelector(':scope > .conv-live-lane-strip');
        return strip ? {
          session: strip.dataset.sid,
          agents: [...strip.querySelectorAll('[data-conv-open]')].map(el => el.dataset.convOpen),
          commands: [...strip.querySelectorAll('[data-bg-wait]')].map(el => el.dataset.bgWait),
        } : null;
      }
      render(left);
      render(right);
      const rightInBackground = snapshot(right);
      h.splitState.activeIndex = 1;
      h.setStatus({ forSessionId: 'right', live: true, ticketWaits: [{ ref: 'TASK-1' }] });
      render(right);
      render(left);
      const leftInBackground = snapshot(left);
      const rightTicket = h.getConvViewForPane(right.id).querySelector('.clls-row.is-ticket')?.dataset.watchtowerTicket;
      h.getConvViewForPane(left.id).querySelector('[data-bg-toggle]')?.click();
      const leftExpanded = !!h.getConvViewForPane(left.id).querySelector('.clls-bg.is-open');
      Object.assign(left, { conversationId: 'replacement', currentSession: { id: 'replacement', source: 'claude' } });
      render(left);
      h.setStatus({
        forSessionId: 'right',
        live: true,
        ticketWaits: [
          { ref: 'GUT-58', title: 'addons-regulars-packs: offer add-ons in the client portal, use prepaid' },
          { ref: 'GUT-62', title: 'copy each therapist schedule from Mindbody tonight' },
          { ref: 'TASK-9', title: 'Short title' },
        ],
      });
      render(right);
      const ticketView = () => h.getConvViewForPane(right.id);
      const ticketRows = () => [...ticketView().querySelectorAll('.clls-row.is-ticket')].map(el => ({
        ref: el.querySelector('.clls-ref')?.textContent || '',
        text: el.querySelector('.clls-text')?.textContent || '',
        tip: el.getAttribute('title') || '',
      }));
      const compactTickets = ticketRows();
      const toggle = ticketView().querySelector('[data-tickets-toggle]');
      const beforeToggle = toggle ? { label: toggle.textContent, expanded: toggle.getAttribute('aria-expanded') } : null;
      toggle?.click();
      const expandedTickets = ticketRows();
      const afterToggle = ticketView().querySelector('[data-tickets-toggle]');
      const expandedState = afterToggle ? {
        label: afterToggle.textContent,
        expanded: afterToggle.getAttribute('aria-expanded'),
        open: ticketView().querySelector('.conv-live-lane-strip')?.classList.contains('is-ticket-titles') || false,
      } : null;
      afterToggle?.click();
      const collapsedAgain = ticketRows().map(row => row.text);
      return {
        rightInBackground, leftInBackground, rightTicket, leftExpanded, afterSwitch: snapshot(left),
        compactTickets, beforeToggle, expandedTickets, expandedState, collapsedAgain,
      };
    });
    assert.deepEqual(result, {
      rightInBackground: null,
      leftInBackground: { session: 'left', agents: ['left:agent-one', 'left:agent-two'], commands: ['watch'] },
      rightTicket: 'TASK-1',
      leftExpanded: true,
      afterSwitch: null,
      compactTickets: [
        {
          ref: 'GUT-58',
          text: 'offer add-ons',
          tip: 'GUT-58 · addons-regulars-packs: offer add-ons in the client portal, use prepaid. WatchTower messages this session when this ticket moves. Click to open it.',
        },
        {
          ref: 'GUT-62',
          text: 'copy each',
          tip: 'GUT-62 · copy each therapist schedule from Mindbody tonight. WatchTower messages this session when this ticket moves. Click to open it.',
        },
        {
          ref: 'TASK-9',
          text: 'Short title',
          tip: 'TASK-9 · Short title. WatchTower messages this session when this ticket moves. Click to open it.',
        },
      ],
      beforeToggle: { label: 'Show titles', expanded: 'false' },
      expandedTickets: [
        {
          ref: 'GUT-58',
          text: 'addons-regulars-packs: offer add-ons in the client portal, use prepaid',
          tip: 'GUT-58 · addons-regulars-packs: offer add-ons in the client portal, use prepaid. WatchTower messages this session when this ticket moves. Click to open it.',
        },
        {
          ref: 'GUT-62',
          text: 'copy each therapist schedule from Mindbody tonight',
          tip: 'GUT-62 · copy each therapist schedule from Mindbody tonight. WatchTower messages this session when this ticket moves. Click to open it.',
        },
        {
          ref: 'TASK-9',
          text: 'Short title',
          tip: 'TASK-9 · Short title. WatchTower messages this session when this ticket moves. Click to open it.',
        },
      ],
      expandedState: { label: 'Hide titles', expanded: 'true', open: true },
      collapsedAgain: ['offer add-ons', 'copy each', 'Short title'],
    });
  } finally {
    await browser.close();
  }
});
