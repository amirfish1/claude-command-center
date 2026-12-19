// Serve shared conversation modules in browser fixtures that intercept assets.
const fs = require('node:fs');
const assets = new Map(['archive-boot.js', 'conversation-issues.js', 'conversation-details.js', 'conversation-state.js', 'conversation-text.js', 'conversation-selection.js', 'conversation-events.js', 'conversation-composer.js', 'conversation-transport.js', 'conversation-content.js', 'conversation-panes.js', 'conversation-input.js', 'conversation-core.js', 'conversation-defaults.js', 'conversation-preferences.js', 'conversation-bootstrap.js', 'conversation-annotations.js', 'conversation-chrome.js', 'conversation-controls.js', 'conversation-interactions.js', 'conversation-services.js', 'conversation-views.js', 'conversation-host.js'].map(name =>
  ['/static/' + name, fs.readFileSync(require.resolve('../static/' + name), 'utf8')]));
module.exports = function respondConversationAsset(request) {
  const body = assets.get(new URL(request.url()).pathname);
  if (body === undefined) return false;
  request.respond({ status: 200, contentType: 'application/javascript', body });
  return true;
};
// The dashboard delivers app.js inside the dashboard-app.js bundle
// (ccc_server/conversation_assets.py DASHBOARD_APP); fixtures that patch app.js
// must answer both URLs or their injected helpers never load (CCC-952).
const DASHBOARD_APP_SOURCES = ['session-artifacts.js', 'app.js'];
module.exports.respondPatchedApp = function respondPatchedApp(request, patch, appPath) {
  const pathname = new URL(request.url()).pathname;
  if (pathname !== '/static/app.js' && pathname !== '/static/dashboard-app.js') return false;
  const app = patch(fs.readFileSync(appPath || require.resolve('../static/app.js'), 'utf8'));
  const body = pathname === '/static/app.js' ? app : DASHBOARD_APP_SOURCES
    .map(name => name === 'app.js' ? app : fs.readFileSync(require.resolve('../static/' + name), 'utf8'))
    .join('\n;\n');
  request.respond({ status: 200, contentType: 'application/javascript', body });
  return true;
};
// Insert fixture code before an anchor, failing loudly if the anchor moved.
module.exports.injectBefore = function injectBefore(source, anchor, code) {
  if (!source.includes(anchor)) throw new Error('fixture anchor missing from app.js: ' + anchor);
  return source.replace(anchor, code + anchor);
};
