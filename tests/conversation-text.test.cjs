const { test } = require('node:test');
const assert = require('node:assert/strict');
require('../static/conversation-text.js');
const { createRenderer } = globalThis.CCCConversationText;

test('session links read current live state across replacements and corrections', () => {
  const sid = '00000000-0000-4000-8000-000000000001';
  let rows = [];
  const renderer = createRenderer({
    findSession: id => rows.find(row => row.id === id),
    sidebarRowDisplayTitle: value => value,
    shortSessionId: value => value.slice(0, 8),
    cleanIssuePrompt: value => value,
  });
  assert.equal(renderer.renderInline(sid), sid);
  rows = [{ id: sid, display_name: 'First title' }];
  assert.match(renderer.renderInline(sid), /First title/);
  rows[0].display_name = 'Corrected title';
  assert.match(renderer.renderInline(sid), /Corrected title/);
  rows = [];
  assert.equal(renderer.renderInline(sid), sid);
});

test('image attribution reads the currently active session on every render', () => {
  let sid = 'first-session';
  const renderer = createRenderer({ activeSessionId: () => sid });
  assert.match(renderer.pastedImageTag('/tmp/example.png'), /session_id=first-session/);
  sid = 'second-session';
  assert.match(renderer.pastedImageTag('/tmp/example.png'), /session_id=second-session/);
  sid = '';
  assert.doesNotMatch(renderer.pastedImageTag('/tmp/example.png'), /session_id=/);
});

test('renderers remain independent while sharing the same implementation', () => {
  const first = createRenderer({ activeSessionId: () => 'first' });
  const second = createRenderer({ activeSessionId: () => 'second' });
  assert.match(first.pastedImageTag('image.png'), /session_id=first/);
  assert.match(second.pastedImageTag('image.png'), /session_id=second/);
  assert.equal(first.renderMarkdown('**hello** world'), second.renderMarkdown('**hello** world'));
});

test('bare URLs after a bold list label keep their full destination and visible gap', () => {
  const renderer = createRenderer({});
  const url = 'https://example.com/presentation/d/demo/edit?mode=view&slide=1';
  const html = renderer.renderMarkdown('- **Link:** ' + url);

  assert.match(html, /<strong>Link:<\/strong><span class="md-bold-gap">&nbsp;<\/span>/);
  assert.ok(html.includes('<a href="' + url.replace('&', '&amp;') + '" target="_blank" rel="noopener">'));
});

test('a URL in an explicit link label does not create a second anchor', () => {
  const renderer = createRenderer({});
  const html = renderer.renderInline('[**Link:** https://example.com/label](https://example.com/target)');

  assert.equal((html.match(/<a\b/g) || []).length, 1);
  assert.match(html, /<a href="https:\/\/example\.com\/target"/);
});

test('inline code bare web domains and localhost ports linkify for sidebar preview without matching code identifiers', () => {
  const renderer = createRenderer({});
  assert.match(
    renderer.renderInline('home on `example.com` already'),
    /<code class="md-code"><a href="https:\/\/example\.com" target="_blank" rel="noopener" class="web-preview-link">example\.com<\/a><\/code>/
  );
  assert.match(
    renderer.renderInline('check `sub.example.ai/pricing` and `localhost:3000/app`'),
    /href="https:\/\/sub\.example\.ai\/pricing".*href="http:\/\/localhost:3000\/app"/
  );
  // Code identifiers and bare filenames must remain plain code.
  assert.equal(renderer.renderInline('`window.location`'), '<code class="md-code">window.location</code>');
  assert.equal(renderer.renderInline('`server.py`'), '<code class="md-code">server.py</code>');
  assert.equal(renderer.renderInline('`user@example.com`'), '<code class="md-code">user@example.com</code>');
});

test('files listed under an output directory link to their full paths', () => {
  const renderer = createRenderer({});
  const html = renderer.renderMarkdown([
    'Files in `output/review/`:',
    '- `report.pdf`: summary',
    '- `slide-08…10.png`: slides',
    '- `notes.md`: notes',
    '- [`custom.pdf`](another/report.pdf): explicitly linked',
    '',
    '- `other.pdf`: no directory',
  ].join('\n'));
  const targets = [...html.matchAll(/data-path="([^"]+)"/g)].map(match => match[1]);
  assert.deepEqual(targets, [
    'output/review/report.pdf',
    'output/review/slide-08.png',
    'output/review/slide-09.png',
    'output/review/slide-10.png',
    'output/review/notes.md',
    'another/report.pdf',
  ]);
});

test('unnamed directories and placeholder files do not become artifact links', () => {
  const renderer = createRenderer({});
  assert.doesNotMatch(renderer.renderMarkdown('- `report.pdf`'), /data-path=/);
  assert.doesNotMatch(renderer.renderMarkdown('Files in `output/`:\n- `slide-01…999.png`'), /data-path=/);
  assert.doesNotMatch(renderer.renderMarkdown('Files in `output/`:\n- `report...pdf`'), /data-path=/);
});

test('a whole-message JSON object renders as structured sections with raw JSON kept', () => {
  const r = createRenderer({});
  const json = JSON.stringify({
    person: 'A client on a phone',
    goals: [{ goal: 'Join waitlist', outcome: 'done', evidence: 'F8-F19' }],
    issues: [{ title: 'Count looks wrong', severity: 'annoys', frames: ['F21', 'F57'], what_happened: 'They saw 1 left. <b>x</b>', saw: 'F57', infer: 'Spare class', fix: 'Show 0', kind: 'on-screen only' }],
  });
  const html = r.renderMarkdown(json);
  assert.match(html, /md-json-view/);
  assert.match(html, /<table class="md-table">[\s\S]*<th dir="auto">Outcome<\/th>/);
  assert.match(html, /1\. Count looks wrong/);
  assert.match(html, /severity: annoys/);
  assert.match(html, /What happened:/);
  assert.match(html, /&lt;b&gt;x&lt;\/b&gt;/);
  assert.match(html, /<summary>Raw JSON<\/summary>/);
  assert.match(r.renderMarkdown('```json\n' + json + '\n```'), /md-json-view/);
});

test('ordinary text, invalid JSON and tiny objects keep the markdown path', () => {
  const r = createRenderer({});
  assert.doesNotMatch(r.renderMarkdown('{ not json }'), /md-json-view/);
  assert.doesNotMatch(r.renderMarkdown('{"ok":true}'), /md-json-view/);
  assert.doesNotMatch(r.renderMarkdown('Result: {"a":1,"b":2}'), /md-json-view/);
  assert.doesNotMatch(r.renderMarkdown('```js\nconst a = {"a":1,"b":2}\n```'), /md-json-view/);
});

test('a json fence inside prose renders a titled record as heading, chips and bullets', () => {
  const r = createRenderer({});
  const rec = JSON.stringify({ title: 'Blob covers rows', trying_to: 'Join the waitlist for three classes in a row', frames: ['F11', 'F12'], severity: 'annoys', confidence: 0.85 });
  const html = r.renderMarkdown('Add this entry:\n\n```json\n' + rec + '\n```\n\nThanks.');
  assert.match(html, /<h4[^>]*>Blob covers rows<\/h4>/);
  assert.match(html, /confidence: 0\.85/);
  assert.match(html, /Trying to:/);
  assert.match(html, /<summary>Raw JSON<\/summary>[\s\S]*cb-copy/);
  assert.match(html, /Thanks\./);
  assert.doesNotMatch(r.renderMarkdown('```json\n[1, 2]\n```'), /md-json-view/);
});

test('section rules and labelled lines render with room (CCC-940)', () => {
  const r = createRenderer({});
  for (const rule of ['---', '***', '___', '- - -']) {
    assert.match(r.renderMarkdown('Before\n\n' + rule + '\n\nAfter'), /<hr class="md-hr">/, rule);
  }
  assert.doesNotMatch(r.renderMarkdown('- item'), /md-hr/);
  const html = r.renderMarkdown('**What happened:** it broke\n**Why blocked:** needs you\n**Score**: 0.8\nplain line');
  assert.equal((html.match(/class="md-label-line"/g) || []).length, 3);
  assert.match(html, /<div>plain line<\/div>/);
  // A whole-line bold title stays a pseudo-header, not a labelled line.
  assert.match(r.renderMarkdown('**Queue health**'), /md-h-pseudo/);
});
