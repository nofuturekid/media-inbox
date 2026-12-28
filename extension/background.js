// The entries of the context menu. Everything else happens in the popup.

import { describe } from './page.js';

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({
    id: 'send',
    title: chrome.i18n.getMessage('send'),
    contexts: ['page', 'link'],
    documentUrlPatterns: ['http://*/*', 'https://*/*'],
  });
});

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  // The popup takes it from there and removes it.
  await chrome.storage.session.set({ link: await describe(tab, info.linkUrl) });
  try {
    await chrome.action.openPopup();
  } catch {
    // Not possible in some windows, for example those without a toolbar.
    await chrome.windows.create({
      url: 'popup.html',
      type: 'popup',
      width: 400,
      height: 600,
    });
  }
});
