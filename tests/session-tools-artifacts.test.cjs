const { test, before, after } = require('node:test');
const assert = require('node:assert/strict');
const puppeteer = require('../require-puppeteer.js');
const { findChromePath } = require('../puppeteer-browser-config.js');
let browser;
before(async () => {
  browser = await puppeteer.launch({ executablePath: findChromePath(), args: ['--no-sandbox'] });
});
after(async () => { await browser?.close(); });

async function setup(t, width = 1300, rail = false) {
  const page = await browser.newPage();
  t.after(() => page.close());
  await page.setViewport({ width, height: 820 });
  await page.setRequestInterception(true);
  page.on('request', r => {
    if (r.isNavigationRequest()) return r.respond({ contentType: 'text/html', body:
      r.url().startsWith('https://claude.site/') ? '<button>Published</button>' :
      '<textarea id="draft"></textarea><button data-session-work="Artifacts">Workspace</button>' +
      '<div class="conversations-view"><a href="https://claude.ai/public/artifacts/demo-sample">Demo</a></div>' });
    r.abort();
  });
  await page.goto('http://ccc.test/');
  await page.evaluate(() => {
    window.cccWorkspaceContext = () => ({ sid: 'parent', repo: '/project', input: document.querySelector('#draft') });
    window.fetch = async (url, options) => {
      if (url === '/api/sessions/spawn') {
        window.spawn = JSON.parse(options.body);
        return Response.json({ session_id: 'child' });
      }
      if (url.startsWith('/api/conversations/')) return Response.json({events: [
        { type: 'assistant', blocks: [{ kind: 'text', text: 'Current approach' }] },
        { type: 'tool', text: 'hidden' },
      ]});
      throw Error('Unexpected URL');
    };
    localStorage.clear();
  });
  if (rail) {
    const html = require('node:fs').readFileSync(require.resolve('../static/index.html'), 'utf8');
    const tabs = html.match(/<div class="status-rail-tabs"[\s\S]*?<\/div>/)[0];
    await page.addScriptTag({ path: 'static/conversation-services.js' });
    await page.evaluate(tabs => {
      document.body.classList.add('status-pos-right');
      document.body.insertAdjacentHTML('beforeend', `
        <aside id="statusRail">${tabs}
          <div id="statusRailWorkspacePane" data-rail-pane="workspace" hidden></div>
        </aside>`);
      const { setStatusRailTab } = window.CCCConversationServices.createController({
        state: { ff: () => false }, helpers: {},
      });
      for (const tab of document.querySelectorAll('[data-rail-tab]')) {
        tab.onclick = () => setStatusRailTab(tab.dataset.railTab);
      }
    }, tabs);
  }
  await page.addStyleTag({ path: 'static/session-workspace.css' });
  for (const name of ['artifacts', 'workspace']) await page.addScriptTag({ path: 'static/session-' + name + '.js' });
  return page;
}
const click = (page, name) => page.evaluate(name => {
  [...document.querySelectorAll('#sessionWork button')].find(b => b.textContent === name).click();
}, name);

test('Claude URL handling on a phone and untrusted origins', async t => {
  const p = await setup(t, 390);
  await p.click('a');
  await p.waitForSelector('#sessionWork iframe');
  assert.equal(await p.$eval('iframe', e => e.src), 'https://claude.site/public/artifacts/demo-sample/embed');
  assert.equal(await p.evaluate(() => document.querySelector('dialog').scrollWidth <= innerWidth), true);
  assert.deepEqual(await p.evaluate(() => [
    CCCArtifacts.link('https://claude.ai.evil.example/public/artifacts/demo-sample'),
    CCCArtifacts.link('https://claude.ai/artifacts/demo-sample').embed || null,
    CCCArtifacts.link('<iframe src="https://claude.site/public/artifacts/demo-sample/embed"></iframe>').embed,
  ]), [null, null, 'https://claude.site/public/artifacts/demo-sample/embed']);
  await click(p, 'Save link');
  await click(p, 'Library');
  await click(p, 'Demo');
  assert.ok(await p.$('iframe'));
});

test('artifact source runs isolated from the dashboard and restores a version', async t => {
  const p = await setup(t);
  await p.evaluate(() => {
    const block = document.createElement('div');
    block.className = 'cb-wrap';
    block.innerHTML = '<code></code><button class="sw-preview" data-lang="html">Preview</button>';
    block.firstChild.textContent = '<button onclick="this.textContent=42">Run</button><script>parent.document.body.remove()</script>';
    document.body.append(block);
  });
  await p.click('.sw-preview');
  const frame = await (await p.$('iframe')).contentFrame();
  await frame.waitForSelector('button', {timeout: 4000});
  await frame.click('button');
  assert.equal(await frame.$eval('button', e => e.textContent), '42');
  await click(p, 'Code');
  await click(p, 'Save version');
  await click(p, 'Library');
  await click(p, 'html artifact');
  assert.match(await p.$eval('#sessionWork textarea', e => e.value), /parent.document/);
  assert.equal(await p.$eval('iframe', e => e.sandbox.value), 'allow-scripts');
});

test('side chat sends only reviewed context to a separate session', async t => {
  const p = await setup(t);
  await p.keyboard.down('Control');
  await p.keyboard.press(';');
  await p.keyboard.up('Control');
  await p.waitForFunction(() => document.querySelectorAll('dialog textarea')[1]?.value.includes('Current approach'));
  await p.type('dialog textarea', 'Explain');
  await click(p, 'Ask separately');
  await p.waitForFunction(() => window.spawn);
  const data = await p.evaluate(() => window.spawn);
  assert.equal(data.parent_session_id, 'parent');
  assert.match(data.prompt, /Explain[\s\S]*Agent: Current approach/);
  assert.doesNotMatch(data.prompt, /hidden/);
  assert.equal(await p.$eval('#draft', e => e.value), '');
  await click(p, 'Project');
  await p.type('dialog textarea', 'Keep it readable');
  await click(p, 'Save notes');
  await click(p, 'Add to draft');
  assert.equal(await p.$eval('#draft', e => e.value), 'Keep it readable');
});

test('selecting an element prepares feedback without dispatching it', async t => {
  const p = await setup(t);
  await p.evaluate(() => {
    const block = document.createElement('div');
    block.className = 'cb-wrap';
    block.innerHTML = '<code></code><button class="sw-preview" data-lang="html">Preview</button>';
    block.firstChild.textContent = '<button id="buy">Order</button>';
    document.body.append(block);
  });
  await p.click('.sw-preview');
  const frame = await (await p.$('iframe')).contentFrame();
  await frame.waitForSelector('#buy');
  await click(p, 'Select element');
  await frame.waitForFunction(() => document.documentElement.style.cursor === 'crosshair', { timeout: 3000 });
  await frame.click('#buy');
  await p.waitForSelector('[aria-label="Describe the change"]', { visible: true, timeout: 3000 });
  await p.type('[aria-label="Describe the change"]', 'Make it green');
  await click(p, 'Add feedback to draft');
  const feedback = await p.$eval('#draft', el => el.value);
  assert.match(feedback, /#buy/);
  assert.match(feedback, /Make it green/);
  assert.equal(await p.evaluate(() => window.spawn), undefined);
});

test('legacy artifact markup and fenced code stay inert until preview', () => {
  require('../static/conversation-text.js');
  const renderer = globalThis.CCCConversationText.createRenderer({});
  const output = renderer.renderMarkdown('<antArtifact identifier="demo" type="application/vnd.ant.react">export default () => <p>Hello</p></antArtifact>');
  assert.match(output, /data-lang="jsx"/);
  assert.doesNotMatch(output, /<p>Hello/);
  assert.match(renderer.renderMarkdown('```svg\n<svg><script>alert(1)</script></svg>\n```'), /data-lang="svg"/);
  assert.doesNotMatch(renderer.renderMarkdown('```js\nalert(1)\n```'), /sw-preview/);
});

test('quick entry waits for an explicit project and submit', async t => {
  const p = await setup(t);
  await p.evaluate(() => {
    const original = window.fetch;
    window.fetch = (url, options) => url === '/api/repo/list'
      ? Promise.resolve(Response.json({ repos: [{ path: '/second' }] })) : original(url, options);
  });
  await p.click('[data-session-work]');
  await click(p, 'Quick task');
  await click(p, 'Choose project');
  await p.waitForFunction(() => Array.from(document.querySelectorAll('dialog button')).some(b => b.textContent === '/second'), {timeout: 3000});
  await click(p, '/second');
  assert.equal(await p.evaluate(() => window.spawn), undefined);
  await p.type('dialog textarea', 'Read my project');
  await click(p, 'Start task');
  assert.equal(await p.evaluate(() => window.spawn.cwd), '/second');
});

test('right rail keeps the composer usable and restores unsaved work by session', async t => {
  const p = await setup(t, 1350, true);
  assert.deepEqual(await p.$$eval('.status-rail-tabs > [data-rail-tool]', els => els.map(e => e.textContent)),
    ['Artifacts', 'Side chat', 'PRs', 'Editor', 'Project', 'Extensions', 'Quick task']);
  await p.click('[data-rail-tab=artifacts]');
  assert.equal(await p.$eval('#sessionWork nav', n => n.offsetHeight), 0);
  assert.ok(await p.$('#statusRailWorkspacePane #sessionWork[open]:not(:modal)'));
  await p.type('#draft', 'still typing');
  await p.click('[data-rail-tab=project]');
  await p.type('dialog textarea', 'unsaved');
  p.once('dialog', dialog => dialog.dismiss());
  await p.click('[data-rail-tab=editor]');
  assert.equal(await p.$eval('[data-rail-tab].is-active', n => n.dataset.railTab), 'project');
  await p.click('[data-rail-tab=metadata]');
  await p.click('[data-rail-tab=project]');
  const switchTo = sid => p.evaluate(sid => {
    window.cccWorkspaceContext = () => ({sid, repo: '/project', input: document.querySelector('#draft')});
    window.dispatchEvent(new Event('ccc:conversation-drawn'));
  }, sid);
  await switchTo('another');
  await p.click('[data-rail-tab=project]');
  assert.equal(await p.$eval('dialog textarea', n => n.value), '');
  await switchTo('parent');
  assert.equal(await p.$eval('dialog textarea', n => n.value), 'unsaved');
  await click(p, 'Save notes');
  await click(p, 'Close');
  assert.equal(await p.$eval('#statusRailWorkspacePane', n => n.hidden), true);
  assert.equal(await p.$eval('#draft', n => n.value), 'still typing');
  await p.click('a');
  assert.ok(await p.$('#statusRailWorkspacePane iframe'));
  await p.setViewport({ width: 390, height: 820 });
  await p.waitForSelector('body > #sessionWork:modal', { timeout: 3000 });
  await click(p, 'Close');
  assert.equal(await p.$eval('#statusRailWorkspacePane', n => n.hidden), true);
});
