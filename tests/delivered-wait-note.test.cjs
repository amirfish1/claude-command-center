const fs=require('fs');const vm=require('vm');
const path=require('path');
const assert=require('assert');
const src=fs.readFileSync(path.join(__dirname,'..','static','conversation-core.js'),'utf8');
const m=src.match(/function syncDeliveredWaitNote[\s\S]*?\n  }\n/);
if(!m){console.error('fn not found');process.exit(1)}
const mk=(t)=>({dataset:{engineLabel:'Claude'},textContent:t});
const run=(live,match)=>{const n=mk('');const ctx={sharedState:{liveStatus:live},liveStatusMatchesOpenConv:()=>match,Date,Math};
 vm.createContext(ctx);vm.runInContext(m[0]+';this.f=syncDeliveredWaitNote',ctx);
 ctx.f({querySelectorAll:()=>[n]});return n.textContent};
const now=Date.now()/1000;
const tool={sidecarInFlight:true,sidecarTool:'Bash'};
assert.strictEqual(run({...tool,sidecarTs:now-500},true),'✓ Delivered - queued behind Bash (running 8m).');
assert.strictEqual(run({...tool,sidecarTs:now-45},true),'✓ Delivered - queued behind Bash (running 45s).');
const idle='✓ Delivered - waiting for Claude to pick it up.';
assert.strictEqual(run({...tool,sidecarTs:now-5},true),idle);
assert.strictEqual(run({...tool,sidecarInFlight:false,sidecarTs:now-500},true),idle);
assert.strictEqual(run({...tool,sidecarTs:now-500},false),idle);
console.log('delivered-wait-note ok');
