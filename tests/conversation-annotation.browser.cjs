// Run with node --test tests/conversation-annotation.browser.cjs.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const test = require('node:test');
const puppeteer = require('../require-puppeteer.js');
const { findChromePath } = require('../puppeteer-browser-config.js');

test('selection annotation can be edited above the narrow reader and added to an existing draft', async () => {
  const browser = await puppeteer.launch({ executablePath: findChromePath(), args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 774, height: 850 });
    await page.setContent(`
      <!doctype html>
      <body class="mobile-show-main">
        <main class="main">
          <section class="conv-pane" data-pane-id="p1">
            <article class="event assistant" data-jsonl-line="12">
              <div class="assistant-text" style="margin: 140px 24px">
                <p><strong>Review the schedule.</strong> Session details follow.</p>
              </div>
            </article>
            <textarea id="convInput">Please check</textarea>
          </section>
        </main>
      </body>
    `);
    await page.addStyleTag({ content: fs.readFileSync(require.resolve('../static/app.css'), 'utf8') });
    await page.addScriptTag({ path: require.resolve('../static/conversation-chrome.js') });
    await page.addScriptTag({ path: require.resolve('../static/conversation-controls.js') });
    await page.addScriptTag({ path: require.resolve('../static/conversation-interactions.js') });
    const text = await page.evaluate(() => {
      const state = { paneByPaneId: () => null, isImeKey: event => event.isComposing };
      Object.assign(state, window.CCCConversationChrome.createController({ state }));
      Object.assign(state, window.CCCConversationControls.createController({ state }));
      const interactions = window.CCCConversationInteractions.createController({ state });
      interactions.installConversationInteraction43();
      const composer = document.querySelector('#convInput');
      composer.setSelectionRange(composer.value.length, composer.value.length);
      return document.querySelector('strong').getBoundingClientRect().toJSON();
    });
    await page.mouse.move(text.left + 2, text.y + text.height / 2);
    await page.mouse.down();
    await page.mouse.move(text.right - 2, text.y + text.height / 2, { steps: 8 });
    await page.mouse.up();
    await page.waitForSelector('.ccc-annotation-trigger', { timeout: 5000 });
    const trigger = await page.$eval('.ccc-annotation-trigger', button => {
      const rect = button.getBoundingClientRect();
      const x = rect.x + rect.width / 2;
      const y = rect.y + rect.height / 2;
      return { x, y, hit: document.elementFromPoint(x, y) === button };
    });
    assert.ok(trigger.hit, 'the selection button receives clicks above the transcript');
    await page.mouse.click(trigger.x, trigger.y);
    await page.waitForSelector('.ccc-annotation-popover-input', { timeout: 5000 });
    const editorIsHittable = await page.$eval('.ccc-annotation-popover-input', input => {
      const rect = input.getBoundingClientRect();
      return document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2) === input;
    });
    assert.ok(editorIsHittable, 'the annotation editor receives clicks above the transcript');
    await page.keyboard.type('Confirm the date');
    await page.keyboard.press('Enter');
    const draft = await page.$eval('#convInput', input => input.value);
    assert.equal(draft, 'Please check [L12] "Review the schedule.": Confirm the date');
  } finally {
    await browser.close();
  }
});
