const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const puppeteer = require('../require-puppeteer.js');
const { findChromePath } = require('../puppeteer-browser-config.js');

const chromeJs = fs.readFileSync(require.resolve('../static/conversation-chrome.js'), 'utf8');
const appKit = fs.readFileSync(require.resolve('../static/app-kit.js'), 'utf8');
const css = fs.readFileSync(require.resolve('../static/app.css'), 'utf8');
const indexHtml = fs.readFileSync(require.resolve('../static/index.html'), 'utf8');
const addressForm = indexHtml.match(/<form[^>]*id="fileViewerAddressForm"[\s\S]*?<\/form>/)[0];
const sampleSvg = 'data:image/svg+xml,' + encodeURIComponent(
  '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="800"><rect width="1200" height="800" fill="#1f6feb"/><text x="40" y="100" fill="#fff" font-size="48">Artifact preview</text></svg>'
);

test('Artifacts open in the RHS status rail on desktop and fall back to lightbox on mobile', async () => {
  const browser = await puppeteer.launch({ executablePath: findChromePath(), args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1440, height: 900 });
    await page.setRequestInterception(true);
    page.on('request', (req) => {
      if (req.url() === 'http://ccc-artifact.test/') {
        req.respond({
          status: 200,
          contentType: 'text/html',
          body: `<!doctype html>
            <style>${css}
              body { margin: 0; display: flex; height: 100vh; }
              #sessionLeft { flex: 1; min-width: 260px; padding: 16px; }
              #statusRail { width: var(--status-rail-width, 280px); display: flex; flex-direction: column; border-left: 1px solid #30363d; }
            </style>
            <body class="status-pos-right">
              <main id="sessionLeft">Active session</main>
              <aside id="statusRail" class="status-rail">
                <div id="statusRailResizer"></div>
                <div id="statusRailShell">Rail tabs</div>
                <div class="status-rail-file-viewer" id="statusRailFileViewer" style="display: none;">
                  <div class="file-viewer-header">
                    <div class="file-viewer-title-group">
                      <span class="file-viewer-title" id="fileViewerTitle">File Preview</span>
                      <span class="file-viewer-filename" id="fileViewerFilename"></span>
                    </div>
                    <button id="fileViewerRefreshBtn" class="file-viewer-refresh" type="button">R</button>
                    <a id="fileViewerDownloadBtn" class="file-viewer-action" download hidden>D</a>
                    <button id="fileViewerFullscreenBtn" class="file-viewer-action" type="button" hidden>F</button>
                    <button id="fileViewerOpenExternalBtn" class="file-viewer-open-external" type="button">Open</button>
                    <button id="fileViewerCloseBtn" class="file-viewer-close" type="button">&times;</button>
                  </div>
                  ${addressForm}
                  <div class="file-viewer-body markdown-body assistant-text" id="fileViewerBody"></div>
                </div>
              </aside>
            </body>`,
        });
      } else if (req.url().startsWith('http://ccc-artifact.test/view/demo?tab=')) {
        req.respond({
          status: 200,
          contentType: 'text/html',
          body: '<!doctype html><main><h1>Demo report</h1><input aria-label="Filter report"></main>'
            + '<script src="/static/app-kit.js" data-app="demo" defer></script>',
        });
      } else if (req.url() === 'http://ccc-artifact.test/static/app-kit.js') {
        req.respond({ status: 200, contentType: 'application/javascript', body: appKit });
      } else if (req.url().includes('/api/browser/github-pdf?') && req.url().includes('&probe=1')) {
        req.respond({ status: 200, contentType: 'application/json', body: '{"available":true}' });
      } else if (req.url().endsWith('/api/browser/open')) {
        req.respond({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ ok: true, preview_id: 'fixture', url: 'https://remote.example.test/landing' }),
        });
      } else if (req.url().endsWith('/api/browser/status')) {
        req.respond({ status: 200, contentType: 'application/json', body: '{"url":"https://remote.example.test/back"}' });
      } else if (req.url().includes('/api/browser/frame?')) {
        req.respond({ status: 503 });
      } else if (req.url().startsWith('http://ccc-artifact.test/api/')) {
        req.respond({ status: 200, contentType: 'application/json', body: '{"ok":true,"routines":[]}' });
      } else if (req.url() === 'https://example.com/about') {
        req.respond({ status: 200, contentType: 'text/html', body: '<title>External preview</title>' });
      } else {
        req.continue();
      }
    });

    await page.goto('http://ccc-artifact.test/');
    await page.addScriptTag({ content: chromeJs });
    await page.addScriptTag({
      content: `
        window._mockMobile = false;
        window._expandedCalls = 0;
        window._cccExpandStatusRailForFileViewer = () => {
          window._expandedCalls++;
          document.documentElement.style.setProperty('--status-rail-width', '640px');
        };
        const state = {
          _imgLightbox: null,
          _lightboxZoom: 0,
          _lightboxHistoryPushed: false,
          sessionIdByConv: {},
          currentConversation: '',
          currentSession: null,
          escapeAttr: (s) => String(s || '').replace(/"/g, '&quot;'),
          isMobile: () => window._mockMobile,
        };
        window.ctrl = window.CCCConversationChrome.createController({ state });
        window.previewState = state;
      `,
    });

    // 1. Image opens in RHS bar, not in lightbox modal.
    await page.evaluate((src) => {
      window.ctrl.openArtifactViewer(src, { kind: 'image', title: 'diagram.png', filePath: '/tmp/diagram.png' });
    }, sampleSvg);
    await page.waitForFunction(() => Boolean(document.querySelector('#fileViewerBody img')?.dataset.scale));

    const imgCheck = await page.evaluate(() => {
      const rail = document.getElementById('statusRail');
      const left = document.getElementById('sessionLeft').getBoundingClientRect();
      const right = rail.getBoundingClientRect();
      const lb = document.querySelector('.img-lightbox');
      return {
        railActive: rail.classList.contains('file-viewer-active'),
        lightboxOpen: Boolean(lb && lb.classList.contains('open')),
        title: document.getElementById('fileViewerTitle').textContent,
        filename: document.getElementById('fileViewerFilename').textContent,
        dlHidden: document.getElementById('fileViewerDownloadBtn').hidden,
        fsHidden: document.getElementById('fileViewerFullscreenBtn').hidden,
        extHidden: document.getElementById('fileViewerOpenExternalBtn').hidden,
        sideBySide: left.width >= 260 && right.width >= 600 && left.right <= right.left + 1,
        expandedCalls: window._expandedCalls,
      };
    });
    assert.equal(imgCheck.railActive, true, 'RHS file viewer should be active');
    assert.equal(imgCheck.lightboxOpen, false, 'Lightbox modal should NOT open on desktop');
    assert.equal(imgCheck.title, 'Image Preview');
    assert.equal(imgCheck.filename, 'diagram.png');
    assert.equal(imgCheck.dlHidden, false);
    assert.equal(imgCheck.fsHidden, false);
    assert.equal(imgCheck.extHidden, false);
    assert.equal(imgCheck.sideBySide, true, 'Session stays on the left while artifact shows on the right');
    assert.equal(imgCheck.expandedCalls, 1);

    // 2. HTML / PDF frame opens in RHS bar with iframe.
    await page.evaluate(() => {
      window.ctrl.openArtifactViewer('about:blank', { kind: 'frame', title: 'report.pdf', filePath: '/tmp/report.pdf' });
    });
    const frameCheck = await page.evaluate(() => ({
      hasIframe: Boolean(document.querySelector('#fileViewerBody iframe.file-viewer-frame')),
      title: document.getElementById('fileViewerTitle').textContent,
      filename: document.getElementById('fileViewerFilename').textContent,
      viewerKind: document.getElementById('statusRailFileViewer').getAttribute('data-viewer-kind'),
    }));
    assert.equal(frameCheck.hasIframe, true);
    assert.equal(frameCheck.title, 'PDF Preview');
    assert.equal(frameCheck.filename, 'report.pdf');
    assert.equal(frameCheck.viewerKind, 'frame');

    // 3. Video opens in RHS bar with <video>.
    await page.evaluate(() => {
      window.ctrl.openArtifactViewer('about:blank', { kind: 'video', title: 'demo.mp4' });
    });
    const videoCheck = await page.evaluate(() => ({
      hasVideo: Boolean(document.querySelector('#fileViewerBody video.file-viewer-video')),
      title: document.getElementById('fileViewerTitle').textContent,
      extHidden: document.getElementById('fileViewerOpenExternalBtn').hidden,
    }));
    assert.equal(videoCheck.hasVideo, true);
    assert.equal(videoCheck.title, 'Video Preview');
    assert.equal(videoCheck.extHidden, true, 'Open external hides when no local filePath is present');

    // 3b. External web URL opens as Web Preview with Open in new tab enabled and Download hidden.
    await page.evaluate(() => {
      window.ctrl.openArtifactViewer('https://example.com/about', { kind: 'frame', title: 'example.com', externalUrl: 'https://example.com/about' });
    });
    const webCheck = await page.evaluate(() => ({
      hasIframe: Boolean(document.querySelector('#fileViewerBody iframe.file-viewer-frame')),
      title: document.getElementById('fileViewerTitle').textContent,
      filename: document.getElementById('fileViewerFilename').textContent,
      dlHidden: document.getElementById('fileViewerDownloadBtn').hidden,
      extHidden: document.getElementById('fileViewerOpenExternalBtn').hidden,
      extTitle: document.getElementById('fileViewerOpenExternalBtn').title,
      extAttr: document.getElementById('statusRailFileViewer').getAttribute('data-external-url'),
    }));
    assert.equal(webCheck.hasIframe, true);
    assert.equal(webCheck.title, 'Web Preview');
    assert.equal(webCheck.filename, 'example.com');
    assert.equal(webCheck.dlHidden, true, 'Live website preview hides file Download button');
    assert.equal(webCheck.extHidden, false, 'Live website preview shows Open in new tab button');
    assert.equal(webCheck.extTitle, 'Open in new tab');
    assert.equal(webCheck.extAttr, 'https://example.com/about');

    // A same-server app preview stays content-only across the app-kit breakpoint.
    const appUrl = 'http://127.0.0.1:8091/view/demo?tab=report#section';
    await page.evaluate((url) => {
      window.__CCC_HTTP_PORT__ = 8091;
      window.ctrl.openWebPreviewInRail(url);
    }, appUrl);
    const preview = await (await page.waitForSelector('#fileViewerBody iframe[src*="/view/demo"]')).contentFrame();
    await preview.waitForSelector('main input', { visible: true });
    assert.match(preview.url(), /\/view\/demo\?tab=report#section$/);
    assert.ok(await preview.evaluate(() => innerWidth <= 900));
    await preview.type('main input', 'kept through resize');
    await page.evaluate(() => document.documentElement.style.setProperty('--status-rail-width', '980px'));
    await preview.waitForFunction(() => innerWidth > 900);
    assert.equal(await preview.$('.ccck-shell'), null, 'web preview never boots the app agent shell');
    assert.equal(await preview.$eval('main input', (input) => input.value), 'kept through resize');
    assert.ok(await page.$eval('#sessionLeft', (node) => node.checkVisibility()));

    const address = await page.waitForSelector('#fileViewerAddressForm input', { visible: true });
    assert.equal(await address.evaluate((input) => input.value), appUrl);
    await address.click();
    await address.evaluate((input) => input.select());
    await address.type('javascript:void(0)');
    await address.press('Enter');
    assert.match(await address.evaluate((input) => input.validationMessage), /http:\/\//);
    assert.equal(await page.$eval('#fileViewerBody iframe', (frame) => frame.getAttribute('src')), '/view/demo?tab=report#section');

    const nextAppUrl = 'http://127.0.0.1:8091/view/demo?tab=details#next';
    await address.evaluate((input) => input.select());
    await address.type(nextAppUrl);
    await address.press('Enter');
    const nextPreview = await (await page.waitForSelector('#fileViewerBody iframe[src="/view/demo?tab=details#next"]')).contentFrame();
    await nextPreview.waitForSelector('main input', { visible: true });
    assert.equal(await address.evaluate((input) => input.value), nextAppUrl);
    assert.equal(await page.$eval('#statusRailFileViewer', (viewer) => viewer.dataset.externalUrl), nextAppUrl);
    assert.equal(await nextPreview.$('.ccck-shell'), null);

    const restored = await page.evaluate(url => {
      const id = 'remembered-session';
      window.previewState.currentConversation = id;
      localStorage.setItem('ccc-session-preview-v1', JSON.stringify({
        [id]: { type: 'artifact', src: url, opts: { kind: 'frame' } },
      }));
      const expansions = window._expandedCalls;
      window._cccRestoreSessionPreview(id, true);
      return {
        src: document.querySelector('#fileViewerBody iframe')?.getAttribute('src'),
        expansions: window._expandedCalls - expansions,
      };
    }, '/view/demo?tab=remembered');
    assert.deepEqual(restored, { src: '/view/demo?tab=remembered', expansions: 0 });

    // A configured frameable host (CCC_FRAMEABLE_HOSTS) opens as a plain
    // iframe, not the remote-rendered browser.
    const shareUrl = 'https://share.example.test/abc-report?k=1';
    const shareSrc = await page.evaluate((url) => {
      window.__CCC_FRAMEABLE_HOSTS__ = ['share.example.test'];
      window.ctrl.openWebPreviewInRail(url);
      return document.querySelector('#fileViewerBody iframe.file-viewer-frame')?.getAttribute('src');
    }, shareUrl);
    assert.equal(shareSrc, shareUrl);
    await page.evaluate(() => { window.__CCC_FRAMEABLE_HOSTS__ = []; });

    await page.evaluate(() => window.ctrl.openWebPreviewInRail('https://remote.example.test/start'));
    await page.waitForSelector('#fileViewerBody .file-viewer-browser');
    assert.equal(await address.evaluate(input => input.value), 'https://remote.example.test/landing');
    await page.click('[data-fvb="back"]');
    await page.waitForFunction(() => document.querySelector('#fileViewerAddressForm input').value === 'https://remote.example.test/back');

    const pdfUrl = 'https://github.com/example/slides/blob/main/first%20draft.pdf';
    await page.evaluate(url => window.ctrl.openWebPreviewInRail(url), pdfUrl + '?raw=true');
    await page.waitForSelector('#fileViewerBody iframe[src*="github-pdf"]');
    const pdfSrc = await page.$eval('#fileViewerBody iframe', frame => frame.src);
    assert.equal(new URL(pdfSrc).searchParams.get('url'), pdfUrl);
    assert.equal(await page.$eval('#fileViewerTitle', el => el.textContent), 'PDF Preview');
    assert.equal(await page.$eval('#fileViewerAddressForm', el => el.hidden), true);

    // 4. Mobile falls back to lightbox modal.
    await page.evaluate((src) => {
      window._mockMobile = true;
      window.ctrl.openArtifactViewer(src, { kind: 'image', title: 'mobile.png' });
    }, sampleSvg);
    const mobileCheck = await page.evaluate(() => ({
      lightboxOpen: Boolean(document.querySelector('.img-lightbox')?.classList.contains('open')),
    }));
    assert.equal(mobileCheck.lightboxOpen, true, 'Mobile should fall back to lightbox modal');

    await page.evaluate((url) => window.ctrl.openWebPreviewInRail(url), appUrl);
    const lightboxFrame = await (await page.waitForSelector('.img-lightbox.open iframe')).contentFrame();
    await lightboxFrame.waitForSelector('main input', { visible: true });
    assert.equal(await lightboxFrame.$('.ccck-shell'), null, 'lightbox preview is also content-only');

    await page.goto('http://ccc-artifact.test/view/demo?tab=report');
    await page.waitForSelector('.ccck-side', { visible: true });
  } finally {
    await browser.close();
  }
});

test('Opening the RHS preview auto-collapses the LHS session list and restores it on close', async () => {
  const viewsJs = fs.readFileSync(require.resolve('../static/conversation-views.js'), 'utf8');
  assert.match(viewsJs, /fileViewerPreviousConvListCollapsed = document\.body\.classList\.contains\('conv-list-collapsed'\)/);
  assert.match(viewsJs, /document\.body\.classList\.add\('conv-list-collapsed'\)/);
  assert.match(viewsJs, /document\.body\.classList\.remove\('conv-list-collapsed'\)/);
});

test('On desktop the RHS preview narrows the LHS list to its minimum width and restores it', () => {
  const viewsJs = fs.readFileSync(require.resolve('../static/conversation-views.js'), 'utf8');
  assert.match(viewsJs, /const FILE_VIEWER_SIDEBAR_NARROW_PX = 240;/);
  assert.match(viewsJs, /\$sidebar\.style\.width = fileViewerNarrowedSidebarWidth;/);
  assert.match(viewsJs, /\$sidebar\.style\.width === narrowedSidebarWidth/);
  assert.match(viewsJs, /\$sidebar\.style\.width = previousSidebarWidth \|\| '';/);
});

test('Opening the RHS preview keeps a readable conversation column beside it', () => {
  const viewsJs = fs.readFileSync(require.resolve('../static/conversation-views.js'), 'utf8');
  assert.match(viewsJs, /const FILE_VIEWER_CONV_MIN_WIDTH = 560;/);
  assert.match(viewsJs, /const roomForPreview = Math\.round\(paneWidth - FILE_VIEWER_CONV_MIN_WIDTH\);/);
  assert.match(viewsJs, /if \(target > roomForPreview\) target = Math\.max\(halfSplit, roomForPreview\);/);
});

test('Each session remembers its open preview; only an explicit close forgets it', () => {
  const chromeJs = fs.readFileSync(require.resolve('../static/conversation-chrome.js'), 'utf8');
  const coreJs = fs.readFileSync(require.resolve('../static/conversation-core.js'), 'utf8');
  const viewsJs = fs.readFileSync(require.resolve('../static/conversation-views.js'), 'utf8');
  const interactionsJs = fs.readFileSync(require.resolve('../static/conversation-interactions.js'), 'utf8');
  const selectionJs = fs.readFileSync(require.resolve('../static/conversation-selection.js'), 'utf8');
  assert.match(chromeJs, /const SESSION_PREVIEW_KEY = 'ccc-session-preview-v1';/);
  assert.match(chromeJs, /rememberSessionPreview\(\{ type: 'artifact'/);
  assert.match(chromeJs, /rememberSessionPreview\(\{ type: 'text'.*previewStartedFor\);/);
  assert.match(chromeJs, /rememberSessionPreview\(\{ type: 'markdown'.*previewStartedFor\);/);
  assert.match(coreJs, /function closeStatusRailFileViewer\(opts\) \{\n.*opts\.forget/);
  assert.match(viewsJs, /closeStatusRailFileViewer\)\(\{ forget: true \}\)/);
  assert.match(interactionsJs, /closeStatusRailFileViewer\)\(\{ forget: true \}\)/);
  assert.match(selectionJs, /closeStatusRailFileViewer\(\{ preserveLayout: true \}\)/);
  assert.match(selectionJs, /window\._cccRestoreSessionPreview\(id, !_isBootRestore\)/);
});
