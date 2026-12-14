// Browser checks for progressive disclosure, retry and reply navigation.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = path.resolve(__dirname, '..');
const puppeteer = require('../require-puppeteer.js');
const { findChromePath } = require('../puppeteer-browser-config.js');
(async () => {
  const browser = await puppeteer.launch({ executablePath: findChromePath(), args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 390, height: 844 });
    await page.setContent('<main id="modal"></main>');
    await page.addStyleTag({ content: fs.readFileSync(path.join(root, 'static/ticket-prose.css'), 'utf8') });
    await page.addScriptTag({ path: path.join(root, 'static/ticket-prose.js') });
    await page.evaluate(() => {
      window.calls = [];
      window.fail = true;
      window.fetch = async (url, args) => {
        window.calls.push({ url, body: JSON.parse(args.body) });
        return { ok: true, json: async () => window.fail ? { ok: false } : {
          ok: true, reading: { question: 'Show shorter completed task rows?', proposal: 'Load details on open.',
            consequence: 'You will open a task to see its full history.', context: 'Loading has slowed down.',
            alternatives: [{ label: 'Keep current rows', explanation: 'No change is proposed for this option.' }] }
        } };
      };
      const source = '[Q12:rows] Loading slowed down. Recommended: shorter rows. Approve the change?';
      const root = document.querySelector('#modal');
      root.innerHTML = window.CCCTicketProse.renderBlocked(source) + '<input class="uxq-answer-input" aria-label="Reply">';
      window.CCCTicketProse.hydrateBlocked(root, source);
    });
    await page.waitForSelector('.tp-reading-error');
    assert.equal(await page.$eval('.tp-blocked-source', e => !!e.offsetHeight), true);
    assert.equal(await page.evaluate(() => calls.length), 1);
    await page.evaluate(() => { window.fail = false; });
    await page.click('.tp-explain');
    await page.waitForSelector('.tp-reading-question');
    assert.equal(await page.$eval('.tp-reading-source', e => e.open), false);
    await page.click('.tp-reading-source > summary');
    assert.equal(await page.$eval('.tp-reading-source', e => e.open), true);
    await page.click('.tp-reading-reply');
    assert.equal(await page.evaluate(() => document.activeElement.className), 'uxq-answer-input');
    assert.equal(await page.evaluate(() => calls.length), 2); // navigation never submits
    assert.equal(await page.$eval('.tp-blocked', e => e.scrollWidth <= e.clientWidth), true);
    await page.evaluate(() => {
      const root = document.querySelector('#modal');
      root.replaceChildren();
      window.calls = [];
      window.fetch = async (url, args) => {
        const body = JSON.parse(args.body);
        calls.push({url, body});
        return {ok:true, json:async () => body.cached_only ? {ok:true,cached:false} : {
          ok:true, reading:{question:'Archive duplicate reports?', story:'Two identical reports were found.',
            last_word:'Keep all source files.', context:'The answer conflicts with the request.',
            proposal:'Verify both copies first.', opposition:'This delays cleanup.', confidence:'0.8, copies verified.',
            risk:'Low impact, medium risk.', relevance:'Unknown. <img src=x>'}
        }};
      };
      window.CCCTicketProse.mountDecisionBrief(root, {ref:'EX-1', block_question:'Archive duplicate reports?',
        text:'Clean up duplicate entries.'}, [{event:'answer', text:'Keep all source files.'}]);
    });
    assert.equal(await page.evaluate(() => calls.length === 1 && calls[0].body.cached_only), true);
    await page.click('.tp-decision-brief button');
    await page.waitForSelector('.tp-decision-brief .tp-reading-question');
    assert.equal(await page.evaluate(() => calls.length === 2 && calls[1].url === '/api/queue/decision-brief'
      && !calls[1].body.cached_only && calls[1].body.ticket_context.includes('Keep all source files.')), true);
    assert.equal(await page.$('.tp-decision-brief img'), null);
    for (const width of [390, 1040]) {
      await page.setViewport({width, height:844});
      assert.equal(await page.$eval('.tp-decision-brief', e => e.scrollWidth <= e.clientWidth && e.innerText.includes('Why not')), true);
      if (process.env.BRIEF_CAPTURE) await page.screenshot({path:process.env.BRIEF_CAPTURE + width + '.png',fullPage:true});
    }
    await page.evaluate(() => {
      const root = document.querySelector('#modal');
      const question = ['[Q12:rows] Change the rows?', 'What happened: Slow list', 'Last word: Hold',
        'Why blocked: Need scope', 'Recommendation: Short rows', 'Why not: Less detail',
        'Confidence: 0.8 <img src=x>', 'Time relevance: Unknown', 'Impact and risk: L/L',
        'Your call: Keep or change'].join('\n');
      root.innerHTML = window.CCCTicketProse.renderBlocked(question) + '<input class="uxq-answer-input">';
      window.CCCTicketProse.mountDecisionBrief(root, {block_question:question}, []);
      window.CCCTicketProse.hydrateBlocked(root, question);
    });
    await page.waitForFunction(() => document.querySelector('.tp-decision-brief').innerText.includes('Less detail'));
    assert.equal(await page.$('.tp-decision-brief .tp-explain, .tp-decision-brief img'), null);
    await page.click('.tp-decision-brief .tp-reading-reply');
    assert.equal(await page.evaluate(() => document.activeElement.className), 'uxq-answer-input');
    assert.equal(await page.evaluate(() => calls.length), 2, 'worker brief needs no generation or cache request');
    console.log('PASS: fallback, retry, disclosure, mobile width, reply focus without submission');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
