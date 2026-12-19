const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const code = fs.readFileSync(require.resolve('../static/client-strip.js'), 'utf8');

function load() {
  const ctx = { fetch: async () => ({ ok: false }), confirm: () => true };
  ctx.window = ctx;
  vm.runInNewContext(code.replace(/\}\)\(window\);\s*$/, '})(this);'), ctx);
  return ctx.CCCClientStrip;
}

const data = {
  conv: {
    rows: [
      { session_id: 's1', chat: 'g1@g.us', contact: 'alias', client: 'Tal' },
      { session_id: 's2', chat: 'g2@g.us', contact: null, client: 'Stranger' },
      { session_id: 's3', chat: 'unregistered', contact: 'neda', client: 'Neda' },
    ],
    contacts: [
      { id: 'alias', status_contact: 'tal', name: 'Tal alias' },
      { id: 'tal', status_contact: 'tal', name: 'Tal Hayat', stage: 'trial', next_step: 'Follow up' },
      { id: 'neda', status_contact: 'neda', name: 'Neda', stage: 'paying' },
    ],
  },
  clients: [
    { client: 'tal', name: 'Tal', routes: [{ address: 'g1@g.us' }], owner_send_live: true },
    { client: 'neda-client', contact: 'neda', name: 'Neda', routes: [{ address: 'other' }], owner_send_live: false },
  ],
};

test('maps a session to its client by chat and follows the status contact', () => {
  const r = load()._resolve(data, 's1');
  assert.equal(r.client.client, 'tal');
  assert.equal(r.contact.id, 'tal');
  assert.equal(r.contact.stage, 'trial');
});

test('falls back to the contact link when the chat is not registered', () => {
  const r = load()._resolve(data, 's3');
  assert.equal(r.client.client, 'neda-client');
  assert.equal(r.contact.stage, 'paying');
});

test('unknown chats resolve without a client or contact, and unknown sessions to null', () => {
  const s = load();
  const r = s._resolve(data, 's2');
  assert.equal(r.client, null);
  assert.equal(r.contact, null);
  assert.equal(s._resolve(data, 'missing'), null);
});

test('waiting replies are isolated to the registered client, chat and channel', () => {
  const { _waiting } = load();
  const info = { row: { chat: 'room' }, client: { client: 'demo', routes: [{ address: 'room', channel: 'chat' }] } };
  const pending = { client: 'demo', address: 'room', channel: 'chat', status: 'pending' };
  assert.deepEqual(_waiting(info, [pending, { ...pending, status: 'approved' }, { ...pending, client: 'other' },
    { ...pending, address: 'other' }, { ...pending, channel: 'other' }]), [pending]);
  assert.equal(_waiting({ ...info, row: { chat: 'unregistered' } }, [pending]).length, 0);
});

test('shows every waiting draft, oldest first, each with its own send button', () => {
  const { _draftMarkup } = load();
  const html = _draftMarkup({ client: { client: 'demo' } }, [
    { id: 77, revision: 1, text: 'Third' },
    { id: 73, revision: 2, text: 'First' },
    { id: 74, revision: 1, text: 'Second' },
  ]);
  assert.match(html, /class="ccs-draft" data-id="73" data-rev="2"/);
  assert.match(html, /3 drafts waiting/);
  assert.equal(html.match(/data-act="approve">Send</g).length, 3);
  assert.ok(html.indexOf('First') < html.indexOf('Second') && html.indexOf('Second') < html.indexOf('Third'));
});

test('a message with several images is one draft with one Send and every image', () => {
  const media = ['a', 'b', 'c'].map(c => ({ sha256: c.repeat(64), name: c + '.png', mediaType: 'image/png' }));
  const html = load()._draftMarkup({ client: { client: 'demo' } },
    [{ id: 3, revision: 1, text: 'Hello', has_media: 1, media }]);
  assert.match(html, /1 draft waiting/);
  assert.equal(html.match(/<img /g).length, 3);
  assert.match(html, /<img alt="a\.png"[^>]*api\/draft-media\?sha=a{64}/);
  assert.match(html, new RegExp('data-media="' + media.map(m => m.sha256).join(',') + '"'));
  assert.equal(html.match(/data-act="approve">Send</g).length, 1);
  assert.match(html, /<textarea class="ccs-body"[^>]*>Hello<\/textarea>/);
  assert.match(html, /data-act="edit">Save edit</);
  assert.match(html, /data-act="reject">Reject</);
});

test('an image with no words shows an empty optional caption, never stand-in text', () => {
  const html = load()._draftMarkup({ client: { client: 'demo' } }, [{ id: 4, revision: 1, text: '', has_media: 1,
    media: [{ sha256: 'd'.repeat(64), name: 'slide-2.png', mediaType: 'image/png' }] }]);
  assert.match(html, /placeholder="Caption \(optional\)"><\/textarea>/);
  assert.doesNotMatch(html, /attachment only/);
});

test('drafts render no hints, labels, scores or links out, whatever state the backend reports', () => {
  const html = load()._draftMarkup({ client: { client: 'demo' } }, [
    { id: 1, revision: 1, text: 'One', review: 'failed', note: 'Could not combine drafts. Originals are saved. Review separately.',
      goal: 'Becky started this message', goal_score: null, concern_score: null, merged: 1, merge_target: 9,
      ticket: 'DEMO-1, DEMO-2', auto_send: 1, has_media: 1, channel: 'whatsapp', address: 'room@g.us' },
    { id: 2, revision: 1, text: 'Two', review: 'stale', note: 'The attachment no longer matches.', has_media: 1 },
  ]);
  const shown = html.replace(/<textarea[^>]*>[^<]*<\/textarea>/g, '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
  assert.equal(shown, '2 drafts waiting Send Save edit Reject Send Save edit Reject');
  assert.doesNotMatch(html, /Could not combine|no longer matches|Becky started|Goal|Concern| of 2|Includes|Combin|Check|Auto-send|DEMO-1|room@g\.us|ccs-open|href=/);
  assert.doesNotMatch(html, /disabled/);
});

test('the strip no longer groups drafts itself or links to a separate inbox', () => {
  assert.doesNotMatch(code, /groupDrafts|ATTACH_ONLY|attachment only|Details|client-inbox\/|view\/client/);
});
