const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const puppeteer = require('../require-puppeteer.js');
const { findChromePath } = require('../puppeteer-browser-config.js');

test('hidden session badges do not reflow the completion text or Archive button', async () => {
  const browser = await puppeteer.launch({ executablePath: findChromePath(), args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1440, height: 900 });
    await page.setContent(`<style>${fs.readFileSync('static/app.css', 'utf8')}
      body { display: block; } .sidebar { width: 440px; }
      </style><div class="sidebar"><div id="convList" class="session-workspace">
      <div data-session-section="active">
        <div class="conv-subagent-cluster"><div class="conv-item active is-ready-to-close">
          <div class="conv-title-row"><div class="conv-main-row has-inline-step">
            <span class="conv-title">Review the sample document</span>
            <div class="conv-outcome is-inline is-next-step is-ready has-close-btn">
              <span class="conv-outcome-step" data-label="✓">שמרתי על הניסוח המקורי של המסמך.</span>
              <button class="conv-archive-btn conv-ready-archive conv-ready-close" data-role="archive">Archive</button>
              <button class="conv-row-popout" aria-label="Pop out session">↗</button>
            </div>
            <span class="conv-meta-col"></span>
            <span class="conv-pct-badge">36%</span>
            <div class="conv-row-end"><button aria-label="Show session family">▸</button><span class="conv-rel">now</span></div>
          </div></div>
        </div></div>
        <div class="conv-item" id="next-row">Next session</div>
      </div></div></div>`);

    const result = await page.evaluate(() => {
      const rect = selector => document.querySelector(selector).getBoundingClientRect().toJSON();
      const snapshot = () => ({
        text: rect('.conv-outcome-step'),
        archive: rect('.conv-ready-close'),
        followingRowTop: rect('#next-row').top,
      });
      const meta = document.querySelector('.conv-meta-col');
      const initial = snapshot();
      meta.innerHTML = '<span class="conv-row-meta"><span class="conv-status-slot">'
        + '<span class="conv-signal subagents">2 lanes</span></span></span>';
      const hidden = snapshot();
      const badge = meta.querySelector('.conv-signal');
      const badgeHidden = getComputedStyle(badge).display === 'none';
      badge.className = 'conv-signal gh-in-progress';
      const visible = snapshot();
      const visibleBadge = rect('.conv-signal');
      return { initial, hidden, badgeHidden, visible, visibleBadge };
    });
    assert.equal(result.badgeHidden, true);
    assert.deepEqual(result.hidden, result.initial);
    assert.deepEqual(result.visible.text, result.initial.text);
    assert.deepEqual(result.visible.archive, result.initial.archive);
    assert.ok(result.visibleBadge.width > 0 && result.visibleBadge.height > 0);
    assert.ok(result.visibleBadge.top >= result.visible.archive.bottom);
    assert.ok(result.visibleBadge.bottom <= result.visible.followingRowTop);
  } finally {
    await browser.close();
  }
});
