const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const puppeteer = require('../require-puppeteer.js');
const {findChromePath} = require('../puppeteer-browser-config.js');

const question = (n, open) => ({n, tag: `[Q${n}:repair]`, slug: 'repair', answered: !open, mentions: [],
  first: {sid: 'parent', ts: '2026-01-01T00:00:00Z', uuid: 'ask', text: `[Q${n}:repair] Approve the plan?`},
  ticket: {ref: 'OPS-7', title: 'Repair', open, session_id: 'worker'}});

async function load(browser, questions, html) {
  const page = await browser.newPage();
  await page.setContent(html);
  await page.evaluate(list => {
    window.opened = []; window.focused = []; window.sent = [];
    window.questionReads = [];
    window.fetch = async (url) => {
      const request = new URL(url, 'https://example.test');
      if (request.pathname !== '/api/question-tags') return {json: async () => ({ok: true})};
      questionReads.push(request.search);
      const detail = Number(request.searchParams.get('detail'));
      const questions = listFor(request.searchParams.get('view'), detail);
      return {json: async () => ({ok: true, questions})};
    };
    function listFor(view, detail) {
      if (view !== 'compact') return window.list;
      return window.list.map(q => {
        if (q.n === detail) return q;
        const {first, mentions, ...summary} = q;
        return {...summary, first: {sid: first.sid, ts: first.ts}};
      });
    }
    window.list = list;
    window.cccOpenTicket = ref => { opened.push(ref); return true; };
    window.cccFocusComposer = async sid => { focused.push(sid); return true; };
    window.cccSendQuestionAnswer = async (sid, text) => { sent.push(text); return {ok: true}; };
  }, questions);
  await page.addScriptTag({path: 'static/question-tags.js'});
  await page.waitForFunction(() => document.querySelector('.qtag-chip:not(.qtag-unknown)')?.dataset.qn === String(window.list[0].n));
  return page;
}

const needsYou = '<div class="session-state-block"><div class="ssb-row ssb-next"><span class="ssb-key">Needs you</span>'
  + 'Answer [Q9:repair]: approve the plan. <span class="ssb-actions"><button class="ssb-action">Approve plan</button></span></div></div>';

test('question preview and ticket navigation each take one tap on desktop and phone', async () => {
  const browser = await puppeteer.launch({executablePath: findChromePath(), args: ['--no-sandbox']});
  try {
    for (const width of [1440, 390]) {
      const q = question(9, true);
      q.first.text += '\nOptions: repair only, or leave unchanged. Keep the existing limits.';
      const page = await load(browser, [q], '<style>' + fs.readFileSync('static/question-tags.css','utf8') + '</style>' + needsYou);
      await page.setViewport({width,height:850});
      assert.equal(await page.$eval('.qtag-chip', c => c.textContent), 'Q9');
      assert.equal(await page.$eval('.qtag-ticket-chip', c => c.textContent), 'OPS-7');
      assert.deepEqual(await page.evaluate(() => questionReads), ['?view=compact']);
      await page.click('.qtag-chip');
      await page.waitForSelector('.qtag-sheet:not([hidden]) .qtag-text');
      assert.match(await page.$eval('.qtag-text', c => c.textContent), /Options: repair only, or leave unchanged/);
      assert.deepEqual(await page.evaluate(() => questionReads), ['?view=compact', '?view=compact&detail=9']);
      assert.deepEqual(await page.evaluate(() => opened), [], 'preview must not navigate away to a ticket');
      assert.equal(await page.$('[data-qsend]'), null, 'ticket answers retain the existing ticket flow');
      if (process.env.QUESTION_CHIP_SCREENSHOTS) await page.screenshot({path:process.env.QUESTION_CHIP_SCREENSHOTS+'/'+width+'.png'});
      await page.click('.qtag-close');
      await page.click('.qtag-ticket-chip');
      assert.deepEqual(await page.evaluate(() => opened), ['OPS-7']);
      assert.deepEqual(await page.evaluate(() => sent), [], 'preview and navigation send nothing');
      await page.close();
    }
  } finally { await browser.close(); }
});

test('a chip right after its ticket ref names the question, not the ticket again', async () => {
  const browser = await puppeteer.launch({executablePath: findChromePath(), args: ['--no-sandbox']});
  try {
    const page = await load(browser, [question(9, true)],
      '<p class="assistant-text"><a>OPS-7</a> stays blocked on [Q9:repair].</p>');
    assert.equal(await page.$eval('.assistant-text', p => p.textContent), 'OPS-7 stays blocked on Q9.');
  } finally { await browser.close(); }
});

test('Talk to worker focuses the worker session and sends nothing', async () => {
  const browser = await puppeteer.launch({executablePath: findChromePath(), args: ['--no-sandbox']});
  try {
    const page = await load(browser, [question(9, true)], needsYou);
    await page.waitForSelector('.ssb-actions [data-qtalk]');
    assert.deepEqual(await page.$$eval('.ssb-actions button', b => b.map(x => x.textContent)), ['Approve plan', 'Talk to worker']);
    await page.click('[data-qtalk]');
    assert.deepEqual(await page.evaluate(() => [focused, sent]), [['worker'], []]);
  } finally { await browser.close(); }
});

test('Talk to worker leaves once the ticket stops waiting, and never appears for a past question', async () => {
  const browser = await puppeteer.launch({executablePath: findChromePath(), args: ['--no-sandbox']});
  try {
    const page = await load(browser, [question(9, false)], needsYou);
    assert.equal(await page.$('[data-qtalk]'), null);
    const live = await load(browser, [question(9, true)], needsYou);
    await live.waitForSelector('[data-qtalk]');
    await live.evaluate(() => { window.list = window.list.map(q => ({...q, ticket: {...q.ticket, open: false}})); });
    await live.evaluate(() => { document.querySelector('.ssb-next').append(document.createElement('i')); });
    await live.evaluate(() => window.cccQuestionTags.open(9, 'parent'));
    await live.waitForFunction(() => !document.querySelector('.ssb-next [data-qtalk]'));
  } finally { await browser.close(); }
});

test('the question sheet leads to the ticket instead of a chat answer', async () => {
  const browser = await puppeteer.launch({executablePath: findChromePath(), args: ['--no-sandbox']});
  try {
    const page = await load(browser, [question(9, true)], needsYou);
    await page.evaluate(() => window.cccQuestionTags.open(9, 'parent'));
    await page.waitForSelector('.qtag-sheet:not([hidden]) [data-qticket]');
    assert.equal(await page.$('[data-qsend]'), null);
    assert.equal(await page.$eval('.qtag-head strong', h => h.textContent), '[Q9:repair] · OPS-7');
    await page.click('.qtag-sheet [data-qtalk]');
    assert.deepEqual(await page.evaluate(() => focused), ['worker']);
    assert.notEqual(await page.$('.qtag-sheet[hidden]'), null);
  } finally { await browser.close(); }
});

test('a reply chip answers the waiting ticket instead of the chat', async () => {
  const browser = await puppeteer.launch({executablePath: findChromePath(), args: ['--no-sandbox']});
  try {
    const page = await load(browser, [question(9, true)], needsYou);
    await page.waitForSelector('[data-qtalk]');
    const result = await page.evaluate(async () => {
      const posts = [], plain = window.fetch;
      window.fetch = async (url, options) => {
        if (url !== '/api/ux-fixes/answer') return plain(url, options);
        posts.push(JSON.parse(options.body));
        return {ok: true, json: async () => ({ok: true})};
      };
      const ref = await window.cccQuestionTags.answerTicket('[Q9:repair] yes, approved.');
      return {ref, posts, again: window.cccQuestionTags.answerTicket('[Q9:repair] yes, approved.')};
    });
    assert.equal(result.ref, 'OPS-7');
    assert.deepEqual(result.posts, [{ref: 'OPS-7', text: '[Q9:repair] yes, approved.'}]);
    assert.equal(result.again, null, 'an answered ticket falls back to chat');
    await page.waitForFunction(() => !document.querySelector('[data-qtalk]'));
  } finally { await browser.close(); }
});

test('other replies stay chat messages, and a refused answer is reported', async () => {
  const browser = await puppeteer.launch({executablePath: findChromePath(), args: ['--no-sandbox']});
  try {
    const page = await load(browser, [question(9, true)], needsYou);
    assert.equal(await page.evaluate(() => window.cccQuestionTags.answerTicket('Keep going.')), null);
    assert.equal(await page.evaluate(() => window.cccQuestionTags.answerTicket('[Q10:other] Yes.')), null);
    const error = await page.evaluate(async () => {
      window.fetch = async () => ({ok: false, status: 400, json: async () => ({error: 'not blocked'})});
      return window.cccQuestionTags.answerTicket('[Q9] Yes.').catch(e => e.message);
    });
    assert.equal(error, 'not blocked');
    await page.waitForSelector('[data-qtalk]');
  } finally { await browser.close(); }
});

test('a cross-session answer sends one receipt to its origin after the ticket accepts it', {timeout:15000}, async () => {
  const browser = await puppeteer.launch({executablePath:findChromePath(),args:['--no-sandbox']});
  try {
    const page = await load(browser,[question(9,true)],needsYou);
    const result = await page.evaluate(async () => {
      const posts=[], notices=[];
      window.fetch=async (url,options) => {
        if(url==='/api/ux-fixes/answer')posts.push(JSON.parse(options.body));
        return {ok:true,json:async()=>({ok:true})};
      };
      let finish;
      window.cccSendQuestionAnswer=async (...args) => {
        notices.push(args);
        await new Promise(resolve=>finish=resolve);
        return {ok:true};
      };
      const first=cccQuestionTags.answerTicket('[Q9:repair] Approve only the repair.','parent');
      while(!finish)await new Promise(resolve=>setTimeout(resolve,0));
      const second=cccQuestionTags.answerTicket('[Q9:repair] Approve only the repair.','parent');
      const shared=first===second;
      finish();
      return {ref:await first,again:await second,shared,posts,notices};
    });
    assert.equal(result.ref,'OPS-7');
    assert.equal(result.shared,true,'a repeat while the origin receipt is pending must not fall back to another chat send');
    assert.equal(result.again,'OPS-7');
    assert.equal(result.posts.length,1);
    assert.equal(result.notices.length,1);
    assert.equal(result.notices[0][0],'parent');
    assert.match(result.notices[0][1],/^Decision recorded on OPS-7:\n\n\[Q9:repair\] Approve only the repair\./);
    assert.match(result.notices[0][1],/do not submit the answer again/);
    assert.deepEqual(result.notices[0][2],{echo:true});
  } finally {await browser.close();}
});

test('the worker session is already notified by the ticket endpoint and is not injected twice', async () => {
  const browser = await puppeteer.launch({executablePath:findChromePath(),args:['--no-sandbox']});
  try {
    const page=await load(browser,[question(9,true)],needsYou);
    await page.evaluate(async () => {
      window.fetch=async()=>({ok:true,json:async()=>({ok:true})});
      await cccQuestionTags.answerTicket('[Q9] Yes.','worker');
    });
    assert.deepEqual(await page.evaluate(()=>sent),[]);
  } finally {await browser.close();}
});

test('an origin receipt failure preserves the recorded answer and reports which delivery failed', async () => {
  const browser = await puppeteer.launch({executablePath:findChromePath(),args:['--no-sandbox']});
  try {
    const page=await load(browser,[question(9,true)],needsYou);
    const result=await page.evaluate(async () => {
      let answers=0;
      window.fetch=async url=>{
        if(url==='/api/ux-fixes/answer')answers++;
        return {ok:true,json:async()=>({ok:true})};
      };
      window.cccSendQuestionAnswer=async()=>({ok:false,error:'Origin offline'});
      const error=await cccQuestionTags.answerTicket('[Q9] Yes.','parent').catch(e=>({message:e.message,ticketAnswered:e.ticketAnswered}));
      return {error,answers,again:cccQuestionTags.answerTicket('[Q9] Yes.','parent')};
    });
    assert.equal(result.error.ticketAnswered,true);
    assert.match(result.error.message,/OPS-7 was answered.*receipt was not confirmed: Origin offline/);
    assert.equal(result.answers,1);
    assert.equal(result.again,null);
  } finally {await browser.close();}
});


test('question and ticket chips stay distinct through rescans and ticket refreshes', async () => {
  const browser=await puppeteer.launch({executablePath:findChromePath(),args:['--no-sandbox']});
  try {
    const page=await load(browser,[question(9,true)],needsYou);
    await page.evaluate(()=>{
      for(let i=0;i<5;i++)cccQuestionTags.chipify(document.body);
    });
    assert.equal(await page.$$eval('.qtag-ticket-chip',els=>els.length),1);
    await page.evaluate(()=>{window.list=window.list.map(q=>({...q,ticket:{...q.ticket,ref:'OPS-8'}}));cccQuestionTags.open(9,'parent');});
    await page.waitForFunction(()=>document.querySelector('.qtag-ticket-chip')?.textContent==='OPS-8');
    assert.equal(await page.$$eval('.qtag-ticket-chip',els=>els.length),1);
    await page.evaluate(()=>{window.list=window.list.map(q=>({...q,ticket:null}));cccQuestionTags.open(9,'parent');});
    await page.waitForFunction(()=>!document.querySelector('.qtag-ticket-chip'));
    assert.equal(await page.$eval('.qtag-chip',el=>el.textContent),'Q9');
  }finally{await browser.close();}
});

test('a linked question keeps its full tag beside the ticket in a reply', async () => {
  const browser = await puppeteer.launch({executablePath: findChromePath(), args: ['--no-sandbox']});
  try {
    const page = await load(browser, [question(9, true)],
      '<div class="assistant-text"><h3>[Q9:repair] + [Q10:review]</h3></div>');
    await page.waitForSelector('.qtag-ticket-chip');
    assert.deepEqual(await page.evaluate(() => Array.from(document.querySelectorAll('h3 button'), b => b.textContent)),
      ['[Q9:repair]', 'OPS-7', '[Q10:review]']);
  } finally { await browser.close(); }
});

require('../static/conversation-text.js');
const render = globalThis.CCCConversationText.createRenderer({}).renderMarkdown;
const marker = choices => '<!-- Q_ACTION: ' + JSON.stringify(choices) + ' -->';
const choices = tag => ['Keep', 'Remove'].map(label => ({label, reply: tag + ' ' + label + ' the sample.'}));

test('inline choices require assistant context and one matching question, with footer limits', () => {
  const ask = '[Q9:repair] Keep the sample?\n';
  const valid = choices('[Q9:repair]');
  const text = ask + marker(valid);
  assert.doesNotMatch(render(text), /data-qreply/);
  assert.doesNotMatch(render('```' + '\n' + text + '\n```', 'source'), /data-qreply/);
  assert.doesNotMatch(render('[Q10] ' + text, 'source'), /data-qreply/);
  for (const invalid of [{label:'A'.repeat(25)}, {label:'Yes!'}, {reply:'[Q9:repair] ' + 'a'.repeat(389)},
    {reply:'[Q9:other] Yes'}, {reply:'[Q9:repair] Yes [Q10]'}, {reply:'[Q9:repair] Yes\nmore'}]) {
    assert.doesNotMatch(render(ask + marker([valid[0], {...valid[1], ...invalid}]), 'source'), /data-qreply|Q_ACTION/);
  }
  assert.match(render(ask + marker({label:'A'.repeat(24), reply:'[Q9:repair] ' + 'a'.repeat(388)}), 'source'), /data-qreply/);
});

test('a Q_ACTION marker separated from its question becomes buttons, never raw text', () => {
  const tag = '[Q2012:filer-on-rows]';
  const body = ['## ' + tag + ' How should rows show the filer?', '', 'My recommendation is unchanged.', '',
    '- Option one is heavy.', '- Option two is light.', '', marker(choices(tag)), '', 'Trailing line.'].join('\n');
  const html = render(body, 'source');
  assert.match(html, /data-qreply="\[Q2012:filer-on-rows\] Keep the sample\."/);
  assert.doesNotMatch(html, /Q_ACTION|&lt;!--/);
  // Invalid or orphaned markers are dropped silently.
  assert.doesNotMatch(render('No question here.\n\n' + marker(choices(tag)), 'source'), /Q_ACTION|&lt;!--|data-qreply/);
  assert.doesNotMatch(render(body.replace(/Keep the sample/g, 'x').replace(tag + ' x', '[Q9:other] x'), 'source'), /Q_ACTION|&lt;!--/);
});

test('inline questions send independently to the originating conversation and ticket', async () => {
  const browser = await puppeteer.launch({executablePath: findChromePath(), args: ['--no-sandbox']});
  try {
    const body = ['- [Q9:repair] Keep the sample?', marker(choices('[Q9:repair]')),
      '- [Q10:repair] Keep the sample?', marker(choices('[Q10:repair]')),
      '- [Q11:repair] Review draft 42', '- [Q12:repair] [Review](/view/editor?item=7)'].join('\n');
    const page = await load(browser, [question(9,true), {...question(10,true),ticket:null}, question(11,true), question(12,true)],
      '<div class="assistant-text">' + render(body, 'worker') + '</div>');
    await page.addStyleTag({path:'static/question-tags.css'});
    await page.evaluate(() => {
      const read = window.fetch;
      window.fetch = async (url, options) => {
        if (url.endsWith('/outbox')) return {ok:true,json:async()=>({drafts:[{id:46, merged:true, source_drafts:[42,46], ticket:'OPS-6, OPS-7', client:'example team'}]})};
        if (url.endsWith('/answer')) {
          sent.push(JSON.parse(options.body));
          return {ok:true,json:async()=>({ok:true})};
        }
        return read(url);
      };
      window.cccSendQuestionAnswer = async (sid,text) => {sent.push({sid,text});return {ok:true};};
    });
    assert.equal(await page.$$eval('ul > li > .qtag-choices', els => els.length), 2);
    await page.setViewport({width:375,height:740});
    await page.click('[data-question="10"] button:nth-child(2)');
    await page.click('[data-question="9"] button');
    await page.waitForFunction(() => document.querySelectorAll('.qtag-choices button:disabled').length === 4);
    assert.deepEqual(await page.evaluate(()=>sent), [{sid:'worker',text:'[Q10:repair] Remove the sample.'},
      {ref:'OPS-7',text:'[Q9:repair] Keep the sample.'}]);
    for (const [n, href] of [[11,'/?clients=example%20team&view=drafts'],[12,'/view/editor?item=7']]) {
      await page.click('.qtag-chip[data-qn="' + n + '"]');
      await page.waitForSelector('.qtag-review');
      assert.equal(await page.$eval('.qtag-review', a=>a.getAttribute('href')), href);
      if (n === 11) assert.match(await page.$eval('.qtag-review', a=>a.textContent), /combined draft 46/);
      await page.click('.qtag-close');
    }
    assert.equal(await page.evaluate(()=>sent.length), 2);
  } finally { await browser.close(); }
});
