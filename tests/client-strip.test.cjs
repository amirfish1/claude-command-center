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
  const info = { client: { client: 'demo' } };
  const html = _draftMarkup(info, [
    { id: 77, revision: 1, review: 'current', text: 'Third' },
    { id: 73, revision: 2, review: 'current', text: 'First', has_media: 1 },
    { id: 74, revision: 1, review: 'current', text: 'Second' },
  ]);
  assert.match(html, /data-id="73" data-rev="2" data-all="73:2" data-act="approve">Send</);
  assert.match(html, /First/);
  assert.match(html, /Second/);
  assert.match(html, /Third/);
  assert.match(html, /3 drafts waiting/);
  assert.equal(html.match(/data-act="approve">Send</g).length, 3);
  assert.ok(html.indexOf('First') < html.indexOf('Second') && html.indexOf('Second') < html.indexOf('Third'));
  assert.match(html, /Includes a screenshot/);
});

test('an unchecked draft asks for a check before sending', () => {
  const html = load()._draftMarkup({ client: { client: 'demo' } },
    [{ id: 5, revision: 1, review: 'stale', text: 'Hi' }]);
  assert.match(html, /data-act="check">Check, then send</);
  
});

test('combined drafts show their sources and failed merges explain the separate cards', () => {
  const { _draftMarkup } = load();
  const info = { client: { client: 'demo' } };
  const ready = { id: 9, revision: 4, text: 'News', merged: 1, has_media: 1,
    review: 'current', ticket: 'DEMO-1, DEMO-2' };
  const html = _draftMarkup(info, [ready]);
  assert.match(html, /Combined draft/);
  assert.match(html, /DEMO-1, DEMO-2/);
  assert.match(html, /Includes attachments/);
  assert.equal(html.match(/>Send</g).length, 1);
  const failed = _draftMarkup(info, [{ ...ready, review: 'failed', note: 'Merge failed <retry>' }]);
  assert.match(failed, /Merge failed &lt;retry&gt;/);
  assert.doesNotMatch(failed, />Send</);
});

test('draft images show as thumbnails and the text is editable', () => {
  const html = load()._draftMarkup({ client: { client: 'demo' } }, [{ id: 3, revision: 1, review: 'current', text: 'Hi',
    has_media: 1, media: [{ sha256: 'a'.repeat(64), name: 'one.png', mediaType: 'image/png' }] }]);
  assert.match(html, /<img alt="one\.png"[^>]*api\/draft-media\?sha=a{64}/);
  assert.match(html, /<textarea class="ccs-body"/);
  assert.match(html, /data-act="edit">Save edit</);
  assert.match(html, /data-act="reject">Reject</);
  assert.doesNotMatch(html, /Edit or reject|ccs-open/);
});

test('a caption draft and its attachment-only drafts show as one send', () => {
  const { _draftMarkup } = load();
  const base = { channel: 'chat', address: 'room', review: 'current', created: 1000 };
  const html = _draftMarkup({ client: { client: 'demo' } }, [
    { ...base, id: 1, revision: 2, text: 'Hello', media: [{ sha256: 'a'.repeat(64), name: 'one.png' }] },
    { ...base, id: 2, revision: 1, text: '(attachment only: two.png)', media: [{ sha256: 'b'.repeat(64), name: 'two.png' }] },
    { ...base, id: 3, revision: 1, text: '(attachment only: three.png)', media: [{ sha256: 'c'.repeat(64), name: 'three.png' }] },
  ]);
  assert.match(html, /1 draft waiting/);
  assert.equal(html.match(/<img /g).length, 3);
  assert.equal(html.match(/data-act="approve">Send</g).length, 1);
  assert.match(html, /data-all="1:2,2:1,3:1"/);
  assert.doesNotMatch(html, /attachment only/);
});

test('attachment-only drafts whose caption is gone still show as one send', () => {
  const base = { channel: 'chat', address: 'room', review: 'current', created: 1000, revision: 1 };
  const html = load()._draftMarkup({ client: { client: 'demo' } }, [
    { ...base, id: 2, text: '(attachment only: a.png)', media: [{ sha256: 'b'.repeat(64), name: 'a.png' }] },
    { ...base, id: 3, text: '(attachment only: b.png)', media: [{ sha256: 'c'.repeat(64), name: 'b.png' }] },
  ]);
  assert.match(html, /1 draft waiting/);
  assert.equal(html.match(/<img /g).length, 2);
});
