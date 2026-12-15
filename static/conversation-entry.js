// A conversation entry uses the same controllers and live cells as the dashboard.
(async function () {
  'use strict';
  const readyCallbacks = [];
  const conversation = window.CCCConversationHost.createHost({
    documentReady: callback => readyCallbacks.push(callback),
  });
  window.cccConversation = conversation;
  window.__cccIsImeKey = window.isImeKey = conversation.isImeKey;
  window.__cccBackgroundApiFetch = conversation.backgroundApiFetch;
  window.cccRenderMarkdown = conversation.renderMarkdown;
  window.cccFrontSessionId = () => conversation.currentSession?.id || '';
  // Same uncover as the dashboard bridge: a covering app would hide the
  // session this opens (CCC-894).
  window.cccOpenSession = id => {
    if (!id) return;
    if (document.body && document.body.matches('.ccc-mobile-app-open, .ccc-core-app-open')) {
      try { window.__cccLeaveAppAt = performance.now(); } catch (_) {}
      if (typeof window.cccOpenApp === 'function') window.cccOpenApp('sessions');
      else if (typeof window.cccSwitchCoreApp === 'function') window.cccSwitchCoreApp('sessions', { force: true });
    }
    conversation.selectConversation(id);
  };
  window.CCCToolResultImagesCardHtml = conversation._toolResultImagesCardHtml;
  window.CCCKimiTidyToolGroups = conversation._kimiTidyToolGroups;
  window.openFolderViewer = conversation.openFolderViewer;
  // The parser has built the pane at "interactive". DOMContentLoaded also
  // waits for deferred extensions, which can load independently of the pane.
  if (document.readyState === 'loading') await new Promise(resolve => {
    document.addEventListener('readystatechange', resolve, { once: true });
  });
  conversation.bindConversationInteractions();
  conversation.bindConversationControls();
  conversation.bindConversationViews();
  for (const callback of readyCallbacks) await callback();
  conversation.wireEmbedHostMessages();
  await conversation.bootConversationPopoutDirect();
})().catch(error => {
  console.error('Conversation startup failed', error);
  const view = document.getElementById('conversationsView');
  if (view) {
    view.replaceChildren();
    const message = document.createElement('p');
    message.className = 'conv-load-error';
    message.textContent = 'Conversation could not start. Reload to try again.';
    view.appendChild(message);
  }
});
