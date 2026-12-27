/** Case and accents do not matter, so "ame" finds "Âme". */
const plain = (text: string) => text.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase();

/** Tell whether a text has every word of the search and none with a minus in front. */
export function matches(text: string, search: string): boolean {
  const found = plain(text);
  return plain(search)
    .split(/\s+/)
    .filter((word) => word && word !== '-')
    .every((word) =>
      word.startsWith('-') ? !found.includes(word.slice(1)) : found.includes(word),
    );
}
