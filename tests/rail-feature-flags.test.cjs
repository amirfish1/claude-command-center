const assert = require('node:assert/strict');
const { test } = require('node:test');
const puppeteer = require('../require-puppeteer.js');
const { findChromePath } = require('../puppeteer-browser-config.js');

const tabs = ['metadata', 'ask', 'log'];
const fixture = `<!doctype html><main id="statusRail">
  ${tabs.map(tab => `<button data-rail-tab="${tab}">${tab}</button>
  <section data-rail-pane="${tab}"></section>`).join('')}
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
          hasRail: document.querySelector('.ccc-side-nav') !== null,
          offset: style.getPropertyValue('--ccc-rail-w').trim(),
          padding: style.paddingLeft,
        };
      });
      assert.deepEqual(layout, enabled
        ? { hasRail: true, offset: '104px', padding: '104px' }
        : { hasRail: false, offset: '0px', padding: '0px' });
    }
    await page.setViewport({ width: 600, height: 800 });
    const mobilePadding = await page.evaluate(() => {
      document.body.classList.add('has-mobile-bottom-nav');
      return getComputedStyle(document.body).paddingLeft;
    });
    assert.equal(mobilePadding, '0px');

    await page.addScriptTag({ path: require.resolve('../static/conversation-services.js') });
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
  } finally {
    await browser.close();
  }
});
