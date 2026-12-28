// What a page says about itself. Both functions run inside the page, so they use nothing from
// outside, and they only run after a click on the extension.

/** Title and picture that the page offers for previews. */
export function readPage() {
  const meta = (name) =>
    document.querySelector(`meta[property="${name}"], meta[name="${name}"]`)?.content?.trim() ?? '';
  // Servers before version 2.2 only have the title. Connecting then says that they are too old.
  const manifest = document.querySelector('link[rel="manifest"]')?.getAttribute('href');
  const isServer =
    meta('application-name') === 'Media Inbox' ||
    (document.title === 'Media Inbox' && manifest === '/manifest.webmanifest');
  try {
    // Sites that change pages without loading them leave the texts of an earlier page behind.
    const canonical = document.querySelector('link[rel="canonical"]')?.href || meta('og:url');
    const said = new URL(canonical || location.href, location.href);
    const path = (address) => decodeURI(address.pathname).replace(/\/$/, '');
    const query = new URLSearchParams(location.search);
    const stale =
      path(said) !== path(location) ||
      [...said.searchParams].some(([name, value]) => query.get(name) !== value);
    if (stale) return { isServer, title: '', thumbnail: '' };
    const image = meta('og:image') && new URL(meta('og:image'), location.href).href;
    return { isServer, title: meta('og:title'), thumbnail: image };
  } catch {
    return { isServer, title: '', thumbnail: '' };
  }
}

/** Text and picture of a link. Often one link holds the picture and another one the title. */
export function readLink(url) {
  const texts = [];
  let thumbnail = '';
  for (const link of document.links) {
    if (link.href !== url) continue;
    texts.push(link.title, ...link.innerText.split('\n'));
    for (const image of link.querySelectorAll('img')) {
      texts.push(image.alt);
      const sources = [image.currentSrc, image.src, image.dataset.src];
      thumbnail ||= sources.find((source) => /^https?:/.test(source ?? '')) ?? '';
    }
  }
  // The longest text is the title; the others are lengths, counts and the like.
  const title = texts.map((text) => text.trim()).sort((a, b) => b.length - a.length)[0] ?? '';
  return { title, thumbnail };
}

/** Run one of the functions in a tab. Some pages, such as the store, do not allow it. */
export async function ask(tabId, func, ...args) {
  try {
    const [answer] = await chrome.scripting.executeScript({
      target: { tabId },
      func,
      args,
    });
    return answer.result ?? {};
  } catch {
    return {};
  }
}

/** The link to send, with what the page knows about it. */
export async function describe(tab, linkUrl) {
  const found = linkUrl ? await ask(tab.id, readLink, linkUrl) : await ask(tab.id, readPage);
  return {
    url: linkUrl ?? tab.url ?? '',
    title: (found.title || (linkUrl ? '' : tab.title) || '').slice(0, 300),
    thumbnail: /^https?:/.test(found.thumbnail ?? '') ? found.thumbnail.slice(0, 4000) : '',
    isServer: found.isServer ?? false,
  };
}
