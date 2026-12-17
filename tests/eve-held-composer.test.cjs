const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const code = fs.readFileSync(require.resolve('../static/conversation-composer.js'), 'utf8');

function harness(value, kind='held', status='queued') {
  const label = {}, calls = [];
  const turn = { dataset: { heldAt:'now', heldText:'The report is ready.' },
    isConnected:true, classList:{contains:key=>key==='eve-'+kind},
    closest:()=>({dataset:{jsonlLine:'17'}}), querySelector:()=>label };
  const input = { value, closest:()=>null };
  const pane = {querySelector:()=>input,querySelectorAll:()=>[turn]};
  const ctx = {document:{querySelector:()=>pane},setTimeout:fn=>fn(),
    fetch:async(url,options)=>{
      const body=JSON.parse(options.body);
      calls.push({url,...body});
      return {ok:true,json:async()=>({status:body.action==='status'?'sent':status})};
    }};
  vm.runInNewContext(code,ctx);
  const state = {currentSession:{id:'demo',source:'eve',eve_writable:true},currentConversation:'demo',conversationsData:[]};
  const helpers = new Proxy({guardComposerSend:()=>true,rememberComposerCommand(){throw Error('normal private note');}},
    {get:(obj,k)=>obj[k]||(()=>{})});
  return {send:ctx.CCCConversationComposer.createComposer({state,helpers}).sendToTerminal,label,input,calls};
}
test('explicit confirmation submits held copy once, then only checks status',async()=>{
  const h=harness("Yes that's good, send it");
  await Promise.all([h.send(),h.send()]);
  assert.deepEqual(h.calls.map(c=>c.action),['approve','status']);
  assert.equal(h.calls[0].text,'The report is ready.');
  assert.equal(h.calls[0].line,17);
  assert.equal(h.input.value,'');
  assert.equal(h.label.textContent,'Sent to chat');
});
test('no approval for discussion, a question or a changed last turn',async()=>{
  for(const note of ['yes','do not send it','send it?','send it with edits','please rewrite this']){
    const h=harness(note);
    await assert.rejects(h.send(),/normal private note/);
    assert.equal(h.calls.length,0);
  }
  const h=harness('send it','received');
  await h.send();
  assert.equal(h.calls.length,0);
});
test('a stale confirmation stays private and leaves input intact',async()=>{
  const h=harness('Yes, send it','held','review_required');
  await h.send();
  assert.equal(h.calls.length,1);
  assert.equal(h.input.value,'Yes, send it');
  assert.match(h.label.textContent,/review the latest/);
});
test('reload restores the receipt timestamp only on matching held turns', async()=>{
  const mock = {ok:true,json:async()=>({receipts:[{line:17,timestamp:'a',sent_at:1735689600}]})};
  const ctx = {fetch:async()=>mock, clearTimeout:()=>{}};
  vm.runInNewContext(fs.readFileSync(require.resolve('../static/conversation-events.js'),'utf8'),ctx);
  const label={};
  const turn={dataset:{heldAt:'b'},closest:()=>({dataset:{jsonlLine:'17'}}),
    querySelector:()=>label,classList:{remove:()=>{},add:()=>{}}};
  const refresh=()=>ctx.CCCConversationEvents.refreshEveReceipts({querySelectorAll:()=>[turn]},'demo');
  await refresh();
  assert.equal(label.textContent,undefined);
  turn.dataset.heldAt='a';
  await refresh();
  assert.match(label.textContent,/Sent to chat · /);
  assert.equal(label.title,'2025-01-01T00:00:00.000Z');
});
test('an open view keeps checking until the held reply is delivered', async()=>{
  let receipts=[], timers=[], fetches=0;
  const ctx = {fetch:async()=>{fetches++;return {ok:true,json:async()=>({receipts})};},
    setTimeout:fn=>timers.push(fn), clearTimeout:()=>{}};
  vm.runInNewContext(fs.readFileSync(require.resolve('../static/conversation-events.js'),'utf8'),ctx);
  const label={}, classes=new Set(['eve-held']);
  const turn={isConnected:true, dataset:{heldAt:'a'}, closest:()=>({dataset:{jsonlLine:'17'}}), querySelector:()=>label,
    classList:{contains:k=>classes.has(k),remove:k=>classes.delete(k),add:k=>classes.add(k)}};
  const view={querySelectorAll:()=>classes.has('eve-held')?[turn]:[]};
  await ctx.CCCConversationEvents.refreshEveReceipts(view,'demo');
  assert.equal(timers.length,1);
  receipts=[{line:17,timestamp:'a',sent_at:1735689600}];
  await timers.shift()();
  assert.match(label.textContent,/Sent to chat · /);
  assert.equal(timers.length,0);
  assert.equal(fetches,2);
});
