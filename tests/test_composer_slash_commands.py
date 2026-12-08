"""Exercise the composer's slash-command lookup against the real controller."""

from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]


def test_acp_sessions_use_their_own_slash_catalog_without_claude_fallback():
    program = r"""
const assert = require('node:assert/strict');
require('./static/conversation-controls.js');

async function commandsFor(engine, commands, isNew = false) {
  const session = { id: `${engine}-session`, source: engine };
  const state = {
    activeConvSession: () => isNew ? null : session,
    conversationsData: [],
    currentConversation: isNew ? '__new__' : session.id,
    getSpawnEngine: () => engine,
    SLASH_FALLBACK_COMMANDS: [{ name: '/context' }],
    _slashCommandCache: new Map(),
  };
  const requests = [];
  globalThis.fetch = async url => {
    requests.push(url);
    return { ok: commands !== null, json: async () => ({ commands }) };
  };
  const controller = CCCConversationControls.createController({ state, helpers: {} });
  const items = await controller.slashCommandsForCurrentContext();
  assert.deepEqual(requests, isNew ? [] : [`/api/session/${session.id}/slash-commands`]);
  return items;
}

(async () => {
  for (const engine of ['kimi', 'grok', 'freehand']) {
    assert.deepEqual(await commandsFor(engine, null), [], engine);
    assert.deepEqual(await commandsFor(engine, []), [], engine);
    const native = [{ name: '/native', description: 'An engine command' }];
    assert.deepEqual(await commandsFor(engine, native), native, engine);
    const newSessionItems = await commandsFor(engine, null, true);
    assert.equal(newSessionItems.length, 1, engine);
    assert.equal(newSessionItems[0].disabled, true, engine);
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
"""
    result = subprocess.run(
        ["node", "-e", program], cwd=ROOT, capture_output=True, text=True, timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
