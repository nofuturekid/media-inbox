/** Finds the links in a pasted text, such as a list, a copied message or a note. */

const END = String.raw`(?=[,;]https?:\/\/|\s|$)`;
const LINK = String.raw`https?:\/\/\S+?${END}`;
/** Another kind of address, such as ftp://. */
const OTHER = String.raw`\b(?!\w*https?:)[a-z][\w+-]*:\/\/\S+`;
/** An address without https:// in the middle of a text needs a path, or every "e.g." is one. */
const BARE = String.raw`(?<![^\s,;("'«„“<*[])(?:www\.|(?:[\p{L}\p{N}-]+\.)+\p{L}{2,}(?::\d+)?\/)\S+?${END}`;
const ADDRESS = new RegExp(`${LINK}|${OTHER}|${BARE}`, 'giu');
const PAIRS: Record<string, string> = { ')': '(', ']': '[', '}': '{' };

/** Without what belongs to the sentence around it. A bracket that was opened inside stays. */
function trimEnd(link: string): string {
  for (;;) {
    const last = link.at(-1) ?? '';
    const opening = PAIRS[last];
    const closes = opening && link.split(opening).length < link.split(last).length;
    if (!closes && !/[.,;:!?'"»”’>*]/.test(last)) return link;
    link = link.slice(0, -1);
  }
}

/** The same link counts once. What only looks like a link is named in `broken`. */
export function findLinks(text: string): { links: string[]; broken: string[] } {
  const links = new Set<string>();
  const broken = new Set<string>();
  for (const line of text.split('\n').map((line) => line.trim())) {
    // One word alone is meant as a link; several words are text around the links.
    const found = line.match(ADDRESS) ?? (line && !/\s/.test(line) ? [line] : []);
    for (const word of found.map(trimEnd)) {
      const complete = /^https?:/i.test(word);
      const link = complete ? word : `https://${word}`;
      // Neither another scheme nor a mail address becomes a link by "https://" before it.
      const meant = complete || (word.includes('.') && !/^[^/]*(:\/\/|@)/.test(word));
      if (meant && URL.canParse(link)) links.add(link);
      else broken.add(word || line);
    }
  }
  return { links: [...links], broken: [...broken] };
}
