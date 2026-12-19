const respondConversationAsset = require('./conversation-assets.cjs');
const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const puppeteer = require('../require-puppeteer.js');
const { findChromePath } = require('../puppeteer-browser-config.js');
const app = fs.readFileSync(require.resolve('../static/app.js'), 'utf8');
const css = fs.readFileSync(require.resolve('../static/app.css'), 'utf8');
const marker = '\n})();\n\n/* === Hero: Fleet Pulse === */';
assert.ok(app.includes(marker));
const exposed = app.replace(marker, '\nwindow.thinkingTest={setConvViewMode,renderConversationEvents,activePaneId,getConvViewForPane,_syncThinkingRuns,_prependConversationEvents,startLiveStatusPolling};' + marker);

test('real renderers replace consecutive thoughts in a steady slot, then preserve activity boundaries', async () => {
  const browser = await puppeteer.launch({ executablePath: findChromePath(), args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    await page.setRequestInterception(true);
    page.on('request', request => {
      const url = new URL(request.url());
      if (request.isNavigationRequest()) return request.respond({ status: 200, contentType: 'text/html',
        body: fs.readFileSync(require.resolve('../static/index.html'), 'utf8') });
      if (respondConversationAsset(request)) return;
      if (url.pathname === '/static/app.js') return request.respond({ status: 200, contentType: 'application/javascript', body: exposed });
      if (url.pathname === '/static/app.css') return request.respond({ status: 200, contentType: 'text/css', body: css });
      // Serve any other real script (e.g. archive helpers) the page loads.
      const staticFile = /^\/static\/[\w.-]+\.js$/.test(url.pathname) && require('node:path').join(__dirname, '..', url.pathname);
      if (staticFile && fs.existsSync(staticFile)) return request.respond({ status: 200, contentType: 'application/javascript', body: fs.readFileSync(staticFile, 'utf8') });
      return request.respond({ status: 200, contentType: 'application/json', body: '[]' });
    });
    await page.goto('http://ccc-thinking.test/', { waitUntil: 'load' });
    await page.waitForFunction(() => !!window.thinkingTest);
    for (const width of [1280, 390]) {
      await page.setViewport({ width, height: 850 });
      await page.evaluate(() => window.cccMobileNav.show());
      await page.waitForFunction(() => !document.querySelector('.main').getAnimations().some(a => a.playState === 'running'));
      for (const merged of [false, true, 'codex']) for (const compact of [false, true]) {
        const result = await page.evaluate(({merged, compact}) => {
          const h = window.thinkingTest, paneId = h.activePaneId(), view = h.getConvViewForPane(paneId);
          const pane = view.closest('.conv-pane');
          pane.classList.toggle('is-webui-session', !!merged);
          pane.classList.toggle('is-codex-session', merged === 'codex');
          document.body.classList.toggle('conv-compact', compact);
          // Keep the real reader visible without requiring sidebar navigation.
          view.style.cssText = 'display:block;position:fixed;inset:60px 16px 100px;overflow:auto;z-index:9999;background:var(--bg)';
          view.replaceChildren();
          let line = 970000;
          const render = blocks => h.renderConversationEvents([{type:'assistant',line:++line,blocks}], paneId, {initialLoad:true});
          const thought = text => ({kind:'thinking',text});
          render([thought('First thought')]);
          // Reveal the work sequence before exercising its thought disclosure.
          view.querySelector('.activity-run-toggle').click();
          const slot = view.querySelector('.thinking-run'), heading = slot.querySelector('button');
          // Opening the Working history shows thinking in full; put it back so
          // the preview checks below still run against the collapsed state.
          if (heading.getAttribute('aria-expanded') !== 'true' || !slot.querySelector('.t-body').checkVisibility()) throw new Error('thinking not expanded with history');
          heading.click();
          const before = heading.getBoundingClientRect().top, height = slot.getBoundingClientRect().height;
          render([thought('Earlier paragraph\n\nNewest thought ' + 'with details '.repeat(80))]);
          const latestParagraph = slot.querySelector('.thinking-run-preview').textContent.startsWith('Newest thought');
          render([thought('Latest short thought')]);
          const stable = slot === view.querySelector('.thinking-run') && heading === slot.querySelector('button')
            && Math.abs(before - heading.getBoundingClientRect().top) < 1
            && Math.abs(height - slot.getBoundingClientRect().height) < 1;
          const preview = slot.querySelector('.thinking-run-preview').textContent;
          const sourceCount = view.querySelectorAll('.thinking-run-source').length;
          const sourcesHidden = [...view.querySelectorAll('.thinking-run-source')].every(el => !el.checkVisibility());
          heading.click();
          const fullVisible = slot.querySelector('.t-body').checkVisibility() && heading.getAttribute('aria-expanded') === 'true';
          render([thought('Another paragraph\n\nUpdated while expanded')]);
          const expansionRetained = heading.getAttribute('aria-expanded') === 'true'
            && slot.querySelector('.t-body').textContent.includes('Another paragraph');
          heading.click();
          render([{kind:'text',text:'A visible reply.'}, thought('After the reply')]);
          render([{kind:'tool_use',name:'Bash',id:'thinking-boundary',detail:'pwd'}, thought('After the tool')]);
          const boundaryCount = view.querySelectorAll('.thinking-run').length;
          const sourceTexts = [...view.querySelectorAll('.thinking-run-source')].map(el => el.textContent);
          const html = view.innerHTML;
          h._syncThinkingRuns(view);
          const idempotent = html === view.innerHTML;
          const overflow = view.scrollWidth > view.clientWidth + 1;
          // Real detach/render/reattach paging must join a thinking run at
          // the page seam, leaving the latest thought in the shared slot.
          h._prependConversationEvents([{type:'assistant',line:960000,blocks:[thought('Older page thought')]}], paneId);
          const joinedPage = view.querySelectorAll('.thinking-run').length === 3
            && view.querySelector('.thinking-run-preview').textContent === 'Updated while expanded';
          h.renderConversationEvents([{type:'result',line:++line}],paneId,{initialLoad:true});
          render([thought('New turn thought')]);
          const turnBoundary = view.querySelectorAll('.thinking-run').length === 4;
          return {stable,latestParagraph,preview,sourceCount,sourcesHidden,fullVisible,expansionRetained,boundaryCount,
            originalsRetained:sourceTexts.some(t=>t.includes('First thought')),idempotent,overflow,joinedPage,turnBoundary};
        }, {merged, compact});
        assert.deepEqual(result, {stable:true,latestParagraph:true,preview:'Latest short thought',sourceCount:3,sourcesHidden:true,
          fullVisible:true,expansionRetained:true,boundaryCount:3,originalsRetained:true,idempotent:true,overflow:false,
          joinedPage:true,turnBoundary:true},
        JSON.stringify({width,merged,compact}));
        await page.evaluate(() => {
          const activity = document.querySelector('.activity-run-toggle[aria-expanded="false"]');
          if (!document.querySelector('.thinking-run > button').checkVisibility()) activity?.click();
          const thinking = document.querySelector('.thinking-run > button');
          if (thinking.getAttribute('aria-expanded') === 'true') thinking.click();
          document.querySelector('.thinking-run > button').scrollIntoView({block:'center'});
        });
        await page.waitForFunction(() => {
          const button = document.querySelector('.thinking-run > button'), rect = button.getBoundingClientRect();
          return rect.width > 0 && rect.top >= 0 && rect.bottom <= innerHeight
            && button.contains(document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2));
        });
        await page.focus('.thinking-run > button');
        await page.keyboard.press('Enter');
        assert.equal(await page.$eval('.thinking-run > button', el => el.getAttribute('aria-expanded')), 'true');
        await page.keyboard.press('Space');
        assert.equal(await page.$eval('.thinking-run > button', el => el.getAttribute('aria-expanded')), 'false');
        if (process.env.CCC_THINKING_SCREENSHOTS) await page.screenshot({path:process.env.CCC_THINKING_SCREENSHOTS + '/thinking-' + width + '-' + merged + '-' + compact + '.png'});
      }
    }
    // Replay the reported alternating thought/command sequence through the
    // shipped renderer. Geometry is measured on the visible disclosure.
    for (const width of [1280, 390]) {
      await page.setViewport({width, height:850});
      await page.evaluate(() => window.cccMobileNav.show());
      await page.waitForFunction(() => !document.querySelector('.main').getAnimations().some(a => a.playState === 'running'));
      for (const merged of [false, true, 'codex']) {
        const result = await page.evaluate(({merged}) => {
          const h = window.thinkingTest, paneId = h.activePaneId(), view = h.getConvViewForPane(paneId);
          const pane = view.closest('.conv-pane');
          pane.classList.toggle('is-webui-session', !!merged);
          pane.classList.toggle('is-codex-session', merged === 'codex');
          document.body.classList.remove('conv-compact');
          view.replaceChildren();
          let line = 980000;
          const render = blocks => h.renderConversationEvents([{type:'assistant',line:++line,blocks}],paneId,{initialLoad:true});
          render([{kind:'thinking',text:'Investigating the playback rate.'}]);
          const slot = view.querySelector('.activity-run'), heading = slot.querySelector('button');
          const top = heading.getBoundingClientRect().top, height = slot.getBoundingClientRect().height;
          const stable = () => slot === view.querySelector('.activity-run') && heading.checkVisibility()
            && Math.abs(top - heading.getBoundingClientRect().top) < 1
            && Math.abs(height - slot.getBoundingClientRect().height) < 1;
          render([{kind:'tool_use',name:'Bash',id:'activity-first',detail:'Read the worklet',command:'cat worklet.js'}]);
          const firstStable = stable();
          const commandEllipsis = slot.querySelector('.activity-run-preview').textContent === 'Read the worklet...';
          // Saved transcripts may insert empty reasoning between commands.
          // These invisible entries must preserve the single activity slot.
          render([{kind:'thinking',text:''}]);
          render([{kind:'tool_use',name:'Bash',id:'activity-second',detail:'Check how rate is used ' + 'and its tests '.repeat(60),command:'rg rate worklet.js'}]);
          const longStable = stable();
          const oneRun = view.querySelectorAll('.activity-run').length === 1;
          const newestCommand = slot.querySelector('.activity-run-preview').textContent.startsWith('Check how rate is used');
          render([{kind:'thinking',text:'Now implement pitch-preserving speed.'}]);
          const thoughtStable = stable();
          // Thinking shows in full on its own while Working is collapsed; the
          // preview line keeps tracking the latest tool.
          const latestThought = slot.querySelector('.activity-run-preview').textContent.startsWith('Check how rate is used')
            && [...view.querySelectorAll('.thinking-run')].some(el => el.checkVisibility() && el.textContent.includes('Now implement pitch-preserving speed'));
          const collapsedSources = [...view.querySelectorAll('.activity-run-source')].every(el=>!el.checkVisibility());
          heading.click();
          const historyVisible = [...view.querySelectorAll('.activity-run-source')].every(el=>el.checkVisibility());
          const commandsRetained = view.textContent.includes('Read the worklet') && view.textContent.includes('Check how rate is used');
          heading.click();
          const html = view.innerHTML;
          h._syncThinkingRuns(view);
          const idempotent = html === view.innerHTML;
          // Narration followed by more work joins the turn's one block as its
          // live note; only a user message starts a new block.
          render([{kind:'text',text:'Playback speed is fixed.'}]);
          const pendingVisible = [...view.querySelectorAll('.assistant-text')].pop().checkVisibility();
          render([{kind:'tool_use',name:'Bash',id:'activity-after-reply',detail:'Run the tests'}]);
          const narrationFolded = pendingVisible && view.querySelectorAll('.activity-run').length === 1
            && slot.querySelector('.activity-run-note:not(:empty)').textContent === 'Playback speed is fixed.'
            && slot.querySelector('.activity-run-preview').textContent === 'Run the tests...'
            && ![...view.querySelectorAll('.assistant-text')].some(el => el.checkVisibility());
          h.renderConversationEvents([{type:'user',line:++line,text:'Also add a test'}],paneId,{initialLoad:true});
          render([{kind:'tool_use',name:'Bash',id:'activity-next-turn',detail:'Write the test'}]);
          const replyBoundary = narrationFolded && view.querySelectorAll('.activity-run').length === 2;
          render([{kind:'tool_use',name:'AskUserQuestion',id:'activity-question',detail:'Which voice do you prefer?'}]);
          const question = [...view.querySelectorAll('.tool-call, .kimi-tool')].find(el=>el.textContent.includes('Which voice'));
          const questionVisible = !!question?.checkVisibility();
          render([{kind:'thinking',text:'Waiting for the preference.'}]);
          const lastSlot = [...view.querySelectorAll('.activity-run')].pop();
          const questionBoundary = !!(question.compareDocumentPosition(lastSlot) & Node.DOCUMENT_POSITION_FOLLOWING);
          render([{kind:'tool_use',name:'Bash',id:'activity-failure',detail:'Run failing check',tool_status:'failed'}]);
          render([{kind:'thinking',text:'Investigating the failed check.'}]);
          const failurePreserved = lastSlot.classList.contains('has-error')
            && lastSlot.querySelector('.activity-run-preview').textContent.startsWith('Failed: ');
          const overflow = view.scrollWidth > view.clientWidth + 1;
          document.body.dataset.convView = 'verbose';
          const verbosePreserved = [...view.querySelectorAll('.activity-run')].every(el=>!el.checkVisibility())
            && [...view.querySelectorAll('.activity-run-source')].every(el=>el.checkVisibility());
          document.body.dataset.convView = 'normal';
          return {firstStable,commandEllipsis,longStable,oneRun,newestCommand,thoughtStable,latestThought,collapsedSources,historyVisible,
            commandsRetained,idempotent,replyBoundary,questionVisible,questionBoundary,failurePreserved,verbosePreserved,overflow};
        },{merged});
        assert.deepEqual(result,{firstStable:true,commandEllipsis:true,longStable:true,oneRun:true,newestCommand:true,thoughtStable:true,latestThought:true,
          collapsedSources:true,historyVisible:true,commandsRetained:true,idempotent:true,replyBoundary:true,
          questionVisible:true,questionBoundary:true,failurePreserved:true,verbosePreserved:true,overflow:false},JSON.stringify({width,merged}));
        await page.focus('.activity-run-toggle');
        await page.keyboard.press('Enter');
        assert.equal(await page.$eval('.activity-run-toggle',el=>el.getAttribute('aria-expanded')),'true');
        await page.keyboard.press('Space');
        assert.equal(await page.$eval('.activity-run-toggle',el=>el.getAttribute('aria-expanded')),'false');
        assert.equal(await page.$eval('.activity-run-toggle',el=>{
          const r=el.getBoundingClientRect();
          return r.left>=0 && r.top>=0 && r.right<=innerWidth && r.bottom<=innerHeight
            && el.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));
        }),true,'the heading is visible and reachable in the actual viewport');
        if (process.env.CCC_THINKING_SCREENSHOTS) await page.screenshot({path:process.env.CCC_THINKING_SCREENSHOTS + '/activity-' + width + '-' + merged + '.png'});
      }
    }
    for (const width of [1280, 390]) {
      await page.setViewport({width, height:850});
      await page.evaluate(() => window.cccMobileNav.show());
      await page.waitForFunction(() => !document.querySelector('.main').getAnimations().some(a => a.playState === 'running'));
      for (const merged of [false, true, 'codex']) for (const narration of [false, true]) {
        const result = await page.evaluate(({merged, narration}) => {
          const h = window.thinkingTest, paneId = h.activePaneId(), view = h.getConvViewForPane(paneId);
          const pane = view.closest('.conv-pane');
          pane.classList.toggle('is-webui-session', !!merged);
          pane.classList.toggle('is-codex-session', merged === 'codex');
          document.body.classList.add('conv-compact');
          document.body.dataset.convView = 'compact';
          view.replaceChildren();
          let line = 990000;
          const render = block => h.renderConversationEvents([{type:'assistant',line:++line,blocks:[block]}], paneId, {initialLoad:true});
          const tool = (id, detail) => render({kind:'tool_use',name:'Bash',id,detail});
          const noteText = 'Checking the report against the settings and the latest activity. '.repeat(4).trim();
          if (narration) render({kind:'text',text:noteText});
          const findPreview = () => view.querySelector('.activity-run-preview');
          tool('compact-first','Read the report');
          const slot = view.querySelector('.activity-run');
          const note = slot.querySelector('.activity-run-note:not(.activity-run-opening-note)');
          const noteReadable = () => !narration || (note.textContent === noteText && note.checkVisibility()
            && note.clientHeight >= note.scrollHeight
            && note.clientHeight > parseFloat(getComputedStyle(note).lineHeight));
          const compactNote = noteReadable();
          const first = findPreview()?.textContent;
          render({kind:'thinking', text:'Compare the report with the recorded activity.'});
          const thought = findPreview()?.textContent;
          tool('compact-second','Look up the OAuth project owner…');
          const preview = findPreview();
          const before = preview?.getBoundingClientRect();
          const second = preview?.textContent;
          tool('compact-third','Check the latest entries ' + 'and compare timestamps '.repeat(20));
          const latest = findPreview();
          const after = latest?.getBoundingClientRect();
          const stable = !!before && !!after && Math.abs(before.top - after.top) < 1
            && Math.abs(before.height - after.height) < 1 && after.height > 0;
          const description = latest?.textContent.startsWith('Check the latest entries ');
          const newestOnly = slot === view.querySelector('.activity-run')
            && view.querySelectorAll('.activity-run-preview').length === 1;
          const overflow = view.scrollWidth > view.clientWidth + 1;
          const oneHeading = !view.querySelector('.cc-run-chip, .cc-run-preview')
            && [...view.querySelectorAll('.tool-call-group-header, .kimi-tool-group-head')].every(el=>!el.checkVisibility())
            && [...view.querySelectorAll('.thinking-run')].every(el=>!el.checkVisibility());
          // Compact shows the whole latest thought, updated in place, with no
          // trailing dots and nothing clipped (CCC-945).
          const thoughtLine = slot.querySelector('.activity-run-thought');
          const lineHeight = thoughtLine.getBoundingClientRect().height;
          const longThought = 'Now verify ' + 'the newest entries '.repeat(30).trim() + '.';
          render({kind:'thinking', text:'An older paragraph.\n\n' + longThought});
          const liveThought = thoughtLine === slot.querySelector('.activity-run-thought') && thoughtLine.checkVisibility()
            && thoughtLine.textContent === longThought && !thoughtLine.querySelector('.activity-run-dots')
            && thoughtLine.scrollHeight <= thoughtLine.clientHeight && thoughtLine.scrollWidth <= thoughtLine.clientWidth
            && thoughtLine.getBoundingClientRect().height > lineHeight;
          h.setConvViewMode('compact');
          h.setConvViewMode('normal');
          const fullInNormal = [...view.querySelectorAll('.thinking-run')].every(el=>el.querySelector('.t-body').checkVisibility());
          h.setConvViewMode('compact');
          const foldedAgain = [...view.querySelectorAll('.thinking-run')].every(el=>!el.checkVisibility());
          slot.querySelector('button').click();
          const expanded = !latest.checkVisibility() && !note.checkVisibility()
            && [...view.querySelectorAll('.tool-call-group-header, .kimi-tool-group-head, .thinking-run')].every(row=>row.checkVisibility());
          slot.querySelector('button').click();
          const collapsed = latest?.checkVisibility();
          document.body.classList.remove('conv-compact');
          document.body.dataset.convView = 'normal';
          const normal = latest?.checkVisibility();
          const normalNote = noteReadable();
          document.body.classList.add('conv-compact');
          document.body.dataset.convView = 'compact';
          return {first,thought,second,stable,description,newestOnly,oneHeading,overflow,expanded,collapsed,normal,compactNote,normalNote,
            liveThought,fullInNormal,foldedAgain};
        }, {merged, narration});
        assert.deepEqual(result,{first:'Read the report...',thought:'Read the report...',
          second:'Look up the OAuth project owner...',stable:true,description:true,newestOnly:true,
          oneHeading:true,overflow:false,expanded:true,collapsed:true,normal:true,compactNote:true,normalNote:true,
          liveThought:true,fullInNormal:true,foldedAgain:true},
          JSON.stringify({width,merged,narration}));
        if (process.env.CCC_THINKING_SCREENSHOTS && narration) {
          await page.screenshot({path:process.env.CCC_THINKING_SCREENSHOTS + '/compact-activity-' + width + '-' + merged + '.png'});
        }
      }
    }
    // Repeated skill loads, narration and raw commands form one disclosure.
    for (const width of [1280, 390]) {
      await page.setViewport({width, height:850});
      await page.evaluate(() => window.cccMobileNav.show());
      await page.waitForFunction(() => !document.querySelector('.main').getAnimations().some(a => a.playState === 'running'));
      const compact = await page.evaluate(() => {
        const h = window.thinkingTest, paneId = h.activePaneId(), view = h.getConvViewForPane(paneId);
        view.closest('.conv-pane').classList.add('is-webui-session', 'is-codex-session');
        h.setConvViewMode('compact');
        view.replaceChildren();
        const cmd = "/bin/bash -lc 'wt find APP-12'";
        const skill = {kind:'skill_loaded', name:'project-guide', path:'docs/SKILL.md'};
        h.renderConversationEvents([
          {type:'result', line:1300000, duration_ms:12000, token_usage:{input_tokens:800,output_tokens:200}},
          {type:'user_text', line:1300001, text:'Why did the build stop?'},
          ...[
            {kind:'text',text:'I’ll check the build log and the latest test results.'},
            skill,
            {kind:'tool_use',name:'Bash',id:'log',command:'cat build.log',detail:'cat build.log'},
            {kind:'text',text:'The build stopped while running the tests. I’ll check the failure report.'},
            skill,
            {kind:'tool_use',name:'Bash',id:'lookup',detail:cmd,command:cmd},
          ].map((block,i) => ({type:'assistant',line:1300002+i,blocks:[block]})),
        ], paneId, {initialLoad:true});
        const visible = selector => [...view.querySelectorAll(selector)].filter(el => el.checkVisibility());
        return {headings:visible('.activity-run-toggle').map(el=>el.textContent),
          skills:visible('.skill-loaded-card').length, commands:visible('.activity-run-preview').length,
          labels:visible('.activity-run-orchestration .cc-orch-chip').map(el=>el.dataset.ccOrch),
          notes:visible('.activity-run-note').length, toolbars:visible('.kimi-answer-meta').length, tokens:visible('.turn-token-total').length,
          breakdown:visible('.turn-token-breakdown').length, fits:view.scrollWidth <= view.clientWidth + 1};
      });
      if (process.env.CCC_THINKING_SCREENSHOTS) {
        await page.screenshot({path:process.env.CCC_THINKING_SCREENSHOTS + '/skills-' + width + '.png'});
      }
      assert.deepEqual(compact,{headings:['4 actions'],skills:0,commands:0,labels:['project-guide','wt find · APP-12'],
        notes:2,toolbars:0,tokens:1,breakdown:0,fits:true});
      const expanded = await page.evaluate(() => {
        const h = window.thinkingTest, view = h.getConvViewForPane(h.activePaneId());
        view.querySelector('.activity-run-toggle').click();
        const cards = [...view.querySelectorAll('.skill-loaded-card')];
        const visible = cards.length === 2 && cards.every(el=>el.checkVisibility());
        const call = view.querySelector('[data-tool-use-id="lookup"]');
        call.querySelector('.kimi-tool-head').click();
        const full = call.querySelector('pre').checkVisibility() && call.querySelector('pre').textContent.includes('wt find APP-12');
        view.querySelector('.activity-run-toggle').click();
        h.setConvViewMode('normal');
        const normal = cards.every(el=>el.checkVisibility()) && view.querySelector('.turn-token-breakdown').checkVisibility();
        h.setConvViewMode('compact');
        return {visible,full,normal,regrouped:view.querySelectorAll('.activity-run').length === 1};
      });
      assert.deepEqual(expanded,{visible:true,full:true,normal:true,regrouped:true});
    }
    await page.evaluate(() => window.thinkingTest.startLiveStatusPolling());
    for (const merged of [false, true, 'codex']) {
      await page.evaluate(merged => {
        const h = window.thinkingTest;
        const paneId = h.activePaneId();
        const view = h.getConvViewForPane(paneId);
        const pane = view.closest('.conv-pane');
        pane.classList.toggle('is-webui-session', !!merged);
        pane.classList.toggle('is-codex-session', merged === 'codex');
        view.replaceChildren();
        let line = 1000000;
        const now = Date.now();
        const render = (type, blocks, age) => {
          h.renderConversationEvents([{
            type, line: ++line, blocks, ts: new Date(now - age * 1000).toISOString()
          }], paneId, { initialLoad: true });
        };
        render('assistant', [{ kind: 'text', text: 'Checking the report before starting the release.' }], 30);
        render('assistant', [{ kind: 'tool_use', name: 'Bash', id: 'first', detail: 'Read the report' }], 5);
        window.activityTimerTest = { view, render };
      }, merged);
      const readTimers = () => page.evaluate(() => {
        const { view } = window.activityTimerTest;
        return [...view.querySelectorAll('.activity-run-timer')].filter(timer => timer.checkVisibility()).map(timer => {
          const rect = timer.getBoundingClientRect();
          return { seconds: parseInt(timer.textContent, 10), fits: rect.left >= 0 && rect.right <= innerWidth };
        });
      });
      assert.deepEqual(await readTimers(), [{ seconds: 30, fits: true }, { seconds: 5, fits: true }]);
      const readProgress = () => page.evaluate(() => {
        const { view } = window.activityTimerTest;
        const preview = view.querySelector('.activity-run-preview');
        const timer = view.querySelector('[aria-label="Time since tool update"]');
        const text = document.createRange();
        text.selectNodeContents(preview);
        const dots = [...preview.querySelectorAll('.activity-run-dots > span')];
        return {
          timerGap: timer.getBoundingClientRect().left - text.getBoundingClientRect().right,
          dots: dots.map(dot => dot.textContent),
          animated: dots.filter(dot => dot.getAnimations().some(animation => animation.playState === 'running')).length,
        };
      });
      if (!merged) {
        const progress = await readProgress();
        assert.deepEqual(progress.dots, ['.', '.', '.']);
        assert.equal(progress.animated, 3);
        assert.ok(progress.timerGap >= 0 && progress.timerGap < 32, 'tool timer sits beside the preview text');
        await page.emulateMediaFeatures([{ name: 'prefers-reduced-motion', value: 'reduce' }]);
        assert.equal((await readProgress()).animated, 0);
        await page.emulateMediaFeatures([{ name: 'prefers-reduced-motion', value: 'no-preference' }]);
      }
      await page.waitForFunction(() => {
        const timers = window.activityTimerTest.view.querySelectorAll('.activity-run-timer:not([hidden])');
        return parseInt(timers[0].textContent, 10) > 30 && parseInt(timers[1].textContent, 10) > 5;
      }, { timeout: 5000 });
      await page.evaluate(() => {
        window.activityTimerTest.render('assistant',
          [{ kind: 'tool_use', name: 'Bash', id: 'second', detail: 'Check release settings' }], -1);
      });
      if (process.env.CCC_THINKING_SCREENSHOTS && !merged) {
        await page.screenshot({path:process.env.CCC_THINKING_SCREENSHOTS + '/activity-timers-390.png'});
      }
      const [note, tool] = await readTimers();
      assert.ok(note.seconds > 30 && note.fits && tool.seconds < 5 && tool.fits);
      const statusNotes = await page.evaluate(() => {
        const { view, render } = window.activityTimerTest;
        render('assistant', [{ kind: 'text', text: 'The settings match the report.' }], 2);
        render('assistant', [{ kind: 'tool_use', name: 'Bash', id: 'third', detail: 'Run release checks' }], 1);
        render('assistant', [{ kind: 'text', text: 'Running the final checks.' }], 1);
        render('assistant', [{ kind: 'tool_use', name: 'Bash', id: 'fourth', detail: 'Check results' }], 0);
        const slot = view.querySelector('.activity-run');
        const visibleText = selector => [...view.querySelectorAll(selector)]
          .filter(el => el.checkVisibility()).map(el => el.textContent.trim());
        const collapsed = visibleText('.activity-run-note');
        slot.querySelector('button').click();
        const expanded = visibleText('.assistant-text');
        const previewHidden = !visibleText('.activity-run-note').length;
        slot.querySelector('button').click();
        return { collapsed, expanded, previewHidden };
      });
      assert.deepEqual(statusNotes, {
        collapsed: ['Checking the report before starting the release.', 'Running the final checks.'],
        expanded: ['Checking the report before starting the release.', 'The settings match the report.', 'Running the final checks.'],
        previewHidden: true,
      });
      const statusTimers = await readTimers();
      assert.equal(statusTimers.length, 3);
      assert.ok(statusTimers[0].seconds > 30 && statusTimers.every(timer => timer.fits));
      if (process.env.CCC_THINKING_SCREENSHOTS && !merged) {
        await page.screenshot({path:process.env.CCC_THINKING_SCREENSHOTS + '/activity-opening-note-390.png'});
      }
      await page.evaluate(() => window.activityTimerTest.render('result', [], 0));
      assert.deepEqual(await readTimers(), []);
      if (!merged) assert.equal((await readProgress()).animated, 0);
    }
    // A formatted reply can be followed by another tool in the same turn.
    // The collapsed Working disclosure must leave the original Markdown visible.
    for (const width of [1280, 390]) {
      await page.setViewport({width, height:850});
      const formattedReply = await page.evaluate(() => {
        const h = window.thinkingTest, paneId = h.activePaneId(), view = h.getConvViewForPane(paneId);
        view.closest('.conv-pane').classList.remove('is-webui-session', 'is-codex-session');
        view.replaceChildren();
        const render = (line, block) => h.renderConversationEvents(
          [{type:'assistant',line,blocks:[block]}], paneId, {initialLoad:true}
        );
        render(1100001, {kind:'text',text:'**Progress summary**\n- First item\n- Second item\n\nA separate paragraph.'});
        const report = view.querySelector('.assistant-text');
        render(1100002, {kind:'tool_use',name:'Bash',id:'after-report',detail:'Verify the report'});
        const run = view.querySelector('.activity-run');
        return run.querySelector('.activity-run-preview').textContent === 'Verify the report...'
          && !run.querySelector('.activity-run-note:not(:empty)')
          && report.querySelector('h3').checkVisibility()
          && report.querySelectorAll('li').length === 2
          && report.querySelector(':scope > div:last-child').textContent === 'A separate paragraph.';
      });
      assert.equal(formattedReply, true, 'Markdown remains visible at ' + width + 'px');
    }
    // A tool with no detail (MCP or eve tools whose input has no known field)
    // previews as its name, never as the call's whole text with timestamps,
    // line numbers and the hidden input disclosure.
    const bareTool = await page.evaluate(() => {
      const h = window.thinkingTest, paneId = h.activePaneId(), view = h.getConvViewForPane(paneId);
      view.replaceChildren();
      h.renderConversationEvents([
        {type:'assistant',line:1200001,ts:'2026-12-03T21:04:00Z',blocks:[{kind:'tool_use',name:'check_domains',id:'bare-1',detail:'',has_input:true}]},
        {type:'tool_result',line:1200002,tool_use_id:'bare-1',text:'[{"status": "available"}]'},
      ], paneId, {initialLoad:true});
      return view.querySelector('.activity-run-preview').textContent;
    });
    assert.equal(bareTool, 'check_domains...');
    // Antigravity steps carry a thought plus tools; a compaction marker
    // mid-turn splits the Working blocks. The turn still shows one thought,
    // replaced in place by the newest; an earlier turn keeps its last one
    // (CCC-947).
    for (const width of [1280, 390]) {
      await page.setViewport({width, height:850});
      const turns = await page.evaluate(() => {
        const h = window.thinkingTest, paneId = h.activePaneId(), view = h.getConvViewForPane(paneId);
        h.setConvViewMode('compact');
        view.replaceChildren();
        let line = 1400000;
        const step = (thought, id) => h.renderConversationEvents([{type:'assistant',line:++line,
          blocks:[{kind:'thinking',text:'**Step**\n\n' + thought},{kind:'tool_use',name:'run_command',id,detail:'echo ' + id}]}], paneId, {initialLoad:true});
        const shown = () => [...view.querySelectorAll('.activity-run-thought')]
          .filter(el => el.checkVisibility()).map(el => el.textContent);
        step('Earlier turn thought.', 't0');
        h.renderConversationEvents([{type:'user_text',line:++line,text:'Another question'}], paneId, {initialLoad:true});
        step('Reading the logs.', 't1');
        step('Counting logged decisions.', 't2');
        const beforeBoundary = shown();
        h.renderConversationEvents([{type:'system',subtype:'compact_boundary',line:++line,compact:{trigger:'Antigravity'}}], paneId, {initialLoad:true});
        step('Verifying all numbers.', 't3');
        const afterBoundary = shown();
        const runs = view.querySelectorAll('.activity-run').length;
        h.setConvViewMode('normal');
        return {beforeBoundary, afterBoundary, runs};
      });
      assert.deepEqual(turns, {
        beforeBoundary:['Earlier turn thought.', 'Counting logged decisions.'],
        afterBoundary:['Earlier turn thought.', 'Verifying all numbers.'],
        runs:3,
      }, 'one live thought per turn at ' + width + 'px');
    }
  } finally { await browser.close(); }
});
