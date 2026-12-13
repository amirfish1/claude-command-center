const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const test = require('node:test');

const source = fs.readFileSync(require.resolve('../static/conversation-events.js'), 'utf8');

function loadPeel() {
  const context = vm.createContext({ console });
  vm.runInContext(source, context);
  return context.CCCConversationEvents.peelCompactSenderHeader;
}

test('a compact sender line becomes attribution and leaves the message', () => {
  const peel = loadPeel();
  const event = {
    type: 'user_text',
    text: '[sender: 08d72a68-6a84-4f63-b5c9-4544936f2265 (session) · msg bc009c85-cba8-4e7b-bc89-539389ff2532 · reply: ccc send rr_fcd5eba0c5284072a5c0cd3c]\nOPS-1690 (from the OPS queue worker): commit only your own files.',
  };
  peel(event);
  assert.equal(event.text, 'OPS-1690 (from the OPS queue worker): commit only your own files.');
  assert.equal(event.attribution.author.kind, 'session');
  assert.equal(event.attribution.message_id, 'bc009c85-cba8-4e7b-bc89-539389ff2532');
  assert.equal(event.peer.msg_id, 'bc009c85-cba8-4e7b-bc89-539389ff2532');
  assert.equal(event.attribution.reply_to.addr, 'rr_fcd5eba0c5284072a5c0cd3c');
  assert.equal(event.attribution_local, true);
});

test('typed text and an already decorated turn stay as they are', () => {
  const peel = loadPeel();
  const typed = { type: 'user_text', text: 'hello\n[sender: not a header' };
  peel(typed);
  assert.equal(typed.text, 'hello\n[sender: not a header');
  assert.equal(typed.attribution, undefined);

  const decorated = {
    type: 'user_text',
    text: '[sender: kept because the server already attributed]\nbody',
    attribution: { author: { kind: 'session', name_at_send: 'Lane' } },
  };
  peel(decorated);
  assert.match(decorated.text, /^\[sender:/);
  assert.equal(decorated.attribution.author.name_at_send, 'Lane');
});
