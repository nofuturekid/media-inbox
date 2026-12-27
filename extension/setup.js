const form = document.querySelector('form');
const field = form.elements.server;
const output = document.querySelector('output');

for (const element of document.querySelectorAll('[data-text]')) {
  element.textContent = chrome.i18n.getMessage(element.dataset.text);
}

document.querySelector('footer').textContent = chrome.i18n.getMessage(
  'version',
  chrome.runtime.getManifest().version,
);

const suggestion = new URLSearchParams(location.search).get('server');
chrome.storage.local.get('server').then(({ server }) => {
  field.value = suggestion ?? server ?? '';
});

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const text = field.value.trim();
  try {
    // Browsers would turn spaces into something that looks like an address.
    if (/\s/.test(text)) throw new Error('spaces');
    const { protocol, origin } = new URL(/^https?:\/\//i.test(text) ? text : `http://${text}`);
    if (!/^https?:$/.test(protocol)) throw new Error(protocol);
    await chrome.storage.local.set({ server: origin });
    field.value = origin;
    output.textContent = chrome.i18n.getMessage('connected');
  } catch {
    output.textContent = chrome.i18n.getMessage('invalid');
  }
});
