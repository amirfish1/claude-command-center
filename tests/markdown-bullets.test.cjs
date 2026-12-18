const {test} = require('node:test');
const assert = require('node:assert/strict');
require('../static/conversation-text.js');
const renderer = globalThis.CCCConversationText.createRenderer({});

test('bold bullets keep their children and later siblings', () => {
  const html = renderer.renderMarkdown([
    '**Review**', '- **Issue:**', '  - first', '  - second',
    '- **Plan:**', '  - third', '  - fourth', '- **Cost:** low', '- **Rating:** high',
  ].join('\n'));
  assert.equal((html.match(/<h3 /g) || []).length, 1);
  assert.equal((html.match(/<li /g) || []).length, 8);
  assert.match(html, /second<\/li><\/ul><\/li><li [^>]*><strong>Plan:<\/strong><ul /);
  assert.match(html, /fourth<\/li><\/ul><\/li><li .*Cost:.*Rating:.*high/);
});

test('a list fragment retains every item across uneven dedents', () => {
  const html = renderer.renderMarkdown('  * start\n      * deep\n    * middle\n* end');
  assert.match(html, /start.*deep.*middle.*end/);
});
