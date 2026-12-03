const assert = require('node:assert/strict');
const { test } = require('node:test');
const puppeteer = require('../require-puppeteer.js');
const { findChromePath } = require('../puppeteer-browser-config.js');

const tabs = ['metadata', 'ask', 'log'];
const fixture = `<!doctype html><main id="statusRail">
  ${tabs.map(tab => `<button data-rail-tab="${tab}">${tab}</button>
  <section data-rail-pane="${tab}"${tab === 'metadata' ? ' id="statusRailMetadataPane"' : ''}>
    ${tab === 'metadata' ? `
      <div class="csh-ask-original">Opening prompt</div>
      <div class="rail-actions">
        <span id="launchWrapConv" style="display:inline-flex">Launch terminal</span>
        <span class="is-codex-transport">app-server</span>
        <span class="localhost-wrap"><a id="localhostPill" data-dev-server-state="no-nextjs">No dev server</a></span>
      </div>
      <div class="csh-col-activity">Session activity</div>
      <div class="codex-diag">Codex diagnostics</div>` : ''}
  </section>`).join('')}
</main>`;

test('rail layout and tabs follow their opt-in flags', async () => {
  const browser = await puppeteer.launch({ executablePath: findChromePath(), args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    await page.setRequestInterception(true);
    page.on('request', request => {
      if (request.isNavigationRequest()) {
        void request.respond({ contentType: 'text/html', body: fixture });
      } else {
        void request.respond({ contentType: 'application/json', body: '{}' });
      }
    });

    for (const enabled of [false, true]) {
      await page.goto('http://localhost/');
      await page.addStyleTag({ path: require.resolve('../static/app.css') });
      await page.evaluate(enabled => {
        window.__CCC_FLAGS__ = { app_rail: enabled };
        localStorage.setItem('ccc-rail-width', '104');
      }, enabled);
      await page.addScriptTag({ path: require.resolve('../static/app-rail.js') });
      const layout = await page.evaluate(() => {
        const style = getComputedStyle(document.body);
        return {
          hasRail: !!document.querySelector('body > .ccc-side-nav, .ccc-rail-resizer'),
          offset: style.getPropertyValue('--ccc-rail-w').trim(),
          padding: style.paddingLeft,
        };
      });
      assert.deepEqual(layout, { hasRail: false, offset: '0px', padding: '0px' });
    }
    await page.setViewport({ width: 600, height: 800 });
    const mobilePadding = await page.evaluate(() => {
      document.body.classList.add('has-mobile-bottom-nav');
      return getComputedStyle(document.body).paddingLeft;
    });
    assert.equal(mobilePadding, '0px');

    await page.addScriptTag({ path: require.resolve('../static/conversation-services.js') });
    const launchpadTabs = await page.evaluate(() => {
      const { normalizeSidebarTabKey } = window.CCCConversationServices.createController({
        state: { ff: key => Boolean(window.__CCC_FLAGS__[key]), ideaTicketsOn: () => false },
        helpers: {},
      });
      // Turning Launchpad off must retire the selected tab even while
      // the previously loaded catalog is still available.
      const enabled = normalizeSidebarTabKey('launchpad');
      window.__CCC_FLAGS__.app_rail = false;
      window.dispatchEvent(new CustomEvent('ccc:flags'));
      return [enabled, normalizeSidebarTabKey('launchpad')];
    });
    assert.deepEqual(launchpadTabs, ['launchpad', 'coding']);

    for (const [tab, flag] of [['ask', 'mazkir'], ['log', 'rail_log']]) {
      for (const enabled of [false, true]) {
        const state = await page.evaluate(({ tab, flag, enabled }) => {
          const { setStatusRailTab } = window.CCCConversationServices.createController({
            state: { ff: key => enabled && key === flag }, helpers: {},
          });
          setStatusRailTab(tab);
          const button = document.querySelector(`[data-rail-tab="${tab}"]`);
          const panes = [...document.querySelectorAll('[data-rail-pane]:not([hidden])')];
          return {
            hidden: getComputedStyle(button).display === 'none',
            selected: button.getAttribute('aria-selected'),
            panes: panes.map(pane => pane.dataset.railPane),
          };
        }, { tab, flag, enabled });
        assert.deepEqual(state, {
          hidden: !enabled, selected: String(enabled), panes: [enabled ? tab : 'metadata'],
        });
      }
    }
    await page.setViewport({ width: 1360, height: 800 });
    for (const enabled of [false, true]) {
      const visible = await page.evaluate(enabled => {
        const { setStatusRailTab } = window.CCCConversationServices.createController({
          state: { ff: key => enabled && key === 'advanced_session_data' }, helpers: {},
        });
        setStatusRailTab('metadata');
        document.body.classList.add('status-pos-right');
        const panel = document.querySelector('#statusRailMetadataPane');
        const selectors = ['#launchWrapConv', '.is-codex-transport', '.localhost-wrap',
          '.csh-col-activity', '.codex-diag'];
        const advanced = selectors.map(sel => panel.querySelector(sel).checkVisibility());
        const openingPrompt = panel.querySelector('.csh-ask-original').checkVisibility();
        panel.querySelector('#localhostPill').dataset.devServerState = 'running';
        return [advanced, openingPrompt, panel.querySelector('.localhost-wrap').checkVisibility()];
      }, enabled);
      assert.deepEqual(visible, [Array(5).fill(enabled), false, true]);
    }
  } finally {
    await browser.close();
  }
});

test('the full account menu follows the gear slot when the rail is hidden', async () => {
  const browser = await puppeteer.launch({ executablePath: findChromePath(), args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1360, height: 800 });
    await page.setRequestInterception(true);
    const footer = `<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1">
      <aside class="sidebar" style="height:100vh;justify-content:end">
      <div class="sidebar-footer" style="justify-content:end">
        <div class="sidebar-footer-tools">
          <a id="cccProductivityPill" href="/productivity">Productivity</a>
          <button id="cccSystemPill">System</button>
          <a id="cccThroughputPill" href="/throughput">Throughput</a>
        </div>
        <div><button id="settingsBtn" class="sidebar-footer-btn">Settings gear</button></div>
      </div>
    </aside>`;
    page.on('request', request => {
      if (request.isNavigationRequest()) {
        void request.respond({ contentType: 'text/html', body: footer });
      } else if (request.url().endsWith('/api/cloud-relay/indicator')) {
        void request.respond({
          contentType: 'application/json',
          body: JSON.stringify({ paired: true, enabled: true, loop: { state: 'online' } }),
        });
      } else {
        void request.respond({ contentType: 'application/json', body: '{}' });
      }
    });

    async function openDashboard(railEnabled, preview = false, focused = false) {
      await page.goto('http://localhost/');
      await page.addStyleTag({ path: require.resolve('../static/app.css') });
      await page.evaluate(({ railEnabled, preview, focused }) => {
        window.__CCC_FLAGS__ = { app_rail: railEnabled };
        localStorage.setItem('ccc-new-user-preview', preview ? '1' : '0');
        localStorage.setItem('ccc-rail-focus-v1', focused ? '{"app":"sessions"}' : 'null');
        document.getElementById('settingsBtn').onclick = () => { document.body.dataset.settingsOpened = '1'; };
      }, { railEnabled, preview, focused });
      await page.addScriptTag({ path: require.resolve('../static/app-rail.js') });
    }

    async function checkFooterMenu() {
      const trigger = '.sidebar-footer .ccc-account[aria-label="Settings and account"]';
      await page.waitForSelector(trigger, { visible: true });
      await page.waitForSelector('#settingsBtn', { hidden: true });
      await page.waitForSelector(`${trigger} .ccc-account-dot.on`);
      await page.focus(trigger);
      await page.keyboard.press('Enter');
      await page.waitForSelector('#ccc-account-pop', { visible: true });
      assert.deepEqual(await page.$$eval('#ccc-account-pop .acc-actions :is(button, a)', actions =>
        actions.map(action => action.textContent)), [
        'Settings', 'Productivity', 'System', 'Throughput', 'Sign out of this machine', 'Connection settings…',
      ]);
      assert.ok(await page.evaluate(() => {
        const triggerRect = document.querySelector('.sidebar-footer .ccc-account').getBoundingClientRect();
        const menu = document.getElementById('ccc-account-pop').getBoundingClientRect();
        return menu.width > 0 && menu.height > 0 && menu.bottom < triggerRect.top &&
          menu.top >= 0 && menu.left >= 0 && menu.right <= innerWidth;
      }));
      await page.keyboard.press('Escape');
      assert.equal(await page.$eval(trigger, node => node === document.activeElement), true);
      await page.keyboard.press('Enter');
      await page.click('[data-rail-settings]');
      assert.equal(await page.$eval('body', body => body.dataset.settingsOpened), '1');
    }

    await openDashboard(false);
    await checkFooterMenu();
    assert.equal(await page.$('.ccc-side-nav'), null);

    await openDashboard(true, true);
    await checkFooterMenu();
    assert.equal(await page.$('.ccc-side-nav'), null);

    await openDashboard(true);
    await page.waitForSelector('.sidebar-footer .ccc-account', { visible: true });
    await page.setViewport({ width: 620, height: 800 });
    await page.evaluate(() => document.body.classList.add('has-mobile-bottom-nav'));
    await checkFooterMenu();
    await page.setViewport({ width: 1360, height: 800 });
    await page.waitForSelector('.sidebar-footer .ccc-account', { visible: true });
    assert.equal(await page.$$eval('.ccc-account', avatars => avatars.length), 1);

    await openDashboard(true, false, true);
    await page.waitForSelector('.ccc-side-nav.focused');
    await page.click('.ccc-account[aria-label="Apps"]');
    await page.waitForSelector('.focus-toggle', {visible:true});
    await page.waitForSelector('.sidebar-footer-tools #cccSystemPill');
  } finally {
    await browser.close();
  }
});
