// Opens the share page of the server in a small window. Everything else, including what is
// asked and who is signed in, happens there. That is why this extension hardly ever changes.

async function send(url, title = '') {
  if (!/^https?:/.test(url ?? '')) return;
  const { server } = await chrome.storage.local.get('server');
  // Without a server, or on the server itself, the click is about the connection.
  if (!server || new URL(url).origin === server) {
    const suggestion = new URLSearchParams({ server: new URL(url).origin });
    await chrome.tabs.create({ url: chrome.runtime.getURL(`setup.html?${suggestion}`) });
    return;
  }
  const query = new URLSearchParams({
    url,
    title,
    extension: chrome.runtime.getManifest().version,
  });
  await chrome.windows.create({
    url: `${server}/share?${query}`,
    type: 'popup',
    width: 520,
    height: 760,
  });
}

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({
    id: 'send',
    title: chrome.i18n.getMessage('send'),
    contexts: ['page', 'link'],
    documentUrlPatterns: ['http://*/*', 'https://*/*'],
  });
});

chrome.action.onClicked.addListener((tab) => send(tab.url, tab.title));
chrome.contextMenus.onClicked.addListener((info, tab) =>
  info.linkUrl ? send(info.linkUrl) : send(info.pageUrl, tab?.title),
);
