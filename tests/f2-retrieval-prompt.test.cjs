// Continue-in-a-new-session prompt: an unknown origin size must not be
// treated as "small" (that told agents to read ~150k transcripts directly).
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const src = fs.readFileSync(path.join(__dirname, '..', 'static', 'conversation-controls.js'), 'utf8');
const ctx = { console };
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(src, ctx);

const state = {
  F2_TOKEN_THRESHOLD: 100000,
  F2_ENGINE_LOCATE: { claude: { label: 'Claude', note: 'note', cmd: sid => 'ls ' + sid } },
  f2FmtTokens: n => Math.round(n / 1000) + 'k',
};
const { f2RetrievalPrompt } = ctx.CCCConversationControls.createController({ state, helpers: {} });
const sid = 'abcdef12-0000-0000-0000-000000000000';

const unknown = f2RetrievalPrompt({ sid, text: 'go ahead' }, { tokens: 0, engine: 'claude' });
assert.match(unknown, /Retrieve context SELECTIVELY/);
assert.match(unknown, /size is unknown/);
assert.doesNotMatch(unknown, /transcript is small/);
assert.doesNotMatch(unknown, /~0 tokens/);

const missing = f2RetrievalPrompt({ sid, text: 'go ahead' }, { engine: 'claude' });
assert.match(missing, /Retrieve context SELECTIVELY/);

const large = f2RetrievalPrompt({ sid, text: 'go ahead' }, { tokens: 154000, engine: 'claude' });
assert.match(large, /which ran long/);
assert.match(large, /~154k tokens/);

const small = f2RetrievalPrompt({ sid, text: 'go ahead' }, { tokens: 40000, engine: 'claude' });
assert.match(small, /transcript is small \(~40k tokens\)/);

// An origin on an engine without a recipe keeps its own name and gets a
// generic search, not the Claude projects folder.
const ag = f2RetrievalPrompt({ sid, text: 'go ahead' }, { tokens: 0, engine: 'claude', sourceEngine: 'antigravity' });
assert.match(ag, /earlier Antigravity session/);
assert.doesNotMatch(ag, /ls ~\/\.claude\/projects/);
assert.match(ag, /-path "\*abcdef12/);
const legacy = f2RetrievalPrompt({ sid, text: 'go ahead' }, { tokens: 150000, engine: 'claude' });
assert.match(legacy, /earlier Claude session/);

console.log('ok f2-retrieval-prompt');
