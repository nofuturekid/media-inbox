/** Finds the links in a pasted text, such as a list, a copied message or a note. */

const LINK = /https?:\/\/\S+?(?=[,;]https?:\/\/|\s|$)/gi;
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

/** The same link counts once. A line that only looks like a link is named in `broken`. */
export function findLinks(text: string): { links: string[]; broken: string[] } {
  const links = new Set<string>();
  const broken = new Set<string>();
  for (const line of text.split('\n').map((line) => line.trim())) {
    const found = line.match(LINK)?.map(trimEnd);
    // One word alone is meant as a link; several words are text around the links.
    const word = found || /\s/.test(line) ? '' : trimEnd(line);
    const candidates = found ?? (word.includes('.') ? [`https://${word}`] : []);
    for (const link of candidates) (URL.canParse(link) ? links : broken).add(link);
    if (word && !candidates.length) broken.add(line);
  }
  return { links: [...links], broken: [...broken] };
}
