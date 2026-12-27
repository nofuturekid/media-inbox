/** Readable names for the options of a preset. */

import { T } from './i18n.svelte';

export const optionLabel = (name: string) =>
  ({ height: T.optionHeight, container: T.optionContainer, format: T.optionFormat })[name] ?? name;

export function optionValue(name: string, value: string): string {
  if (value === 'best') return T.best;
  if (value === 'original') return T.original;
  return name === 'height' ? T.upTo(value) : value.toUpperCase();
}

export const describeOptions = (options: Record<string, string>) =>
  Object.entries(options)
    .map(([name, value]) => optionValue(name, value))
    .join(', ');
