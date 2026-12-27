/** Readable names for the options of a preset. */

import { T } from './i18n.svelte';

export const optionLabel = (name: string) =>
  ({
    height: T.optionHeight,
    container: T.optionContainer,
    format: T.optionFormat,
    bitrate: T.optionBitrate,
  })[name] ?? name;

export function optionValue(name: string, value: string): string {
  if (name === 'bitrate') return value === 'best' ? T.bestVariable : T.fixedBitrate(value);
  if (value === 'best') return T.best;
  if (value === 'original') return T.original;
  return name === 'height' ? T.upTo(value) : value.toUpperCase();
}

export const describeOptions = (options: Record<string, string>) =>
  Object.entries(options)
    .filter(([name, value]) => name !== 'bitrate' || value !== 'best')
    .map(([name, value]) => optionValue(name, value))
    .join(', ');
