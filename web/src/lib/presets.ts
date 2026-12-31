/** Readable names and explanations for what a preset can say. */

import type { Kind, OfferedPreset } from './api';
import { app } from './app.svelte';
import { T } from './i18n.svelte';

type Options = Record<string, string>;

export const optionLabel = (name: string) =>
  ({
    height: T.optionHeight,
    container: T.optionContainer,
    format: T.optionFormat,
    bitrate: T.optionBitrate,
  })[name] ?? name;

export function optionValue(name: string, value: string): string {
  if (name === 'bitrate') return value === 'best' ? T.variable : T.fixedBitrate(value);
  if (name === 'height') return value === 'best' ? T.bestThereIs : T.upTo(value);
  if (value === 'best') return T.asDelivered;
  return value === 'original' ? T.original : value.toUpperCase().replace('OPUS', 'Opus');
}

/** What a value is good for. Car radios only matter for MP3, because they play nothing else. */
export function optionHint(name: string, value: string, options: Options): string {
  const hint = (T.optionHints as Record<string, Options>)[name]?.[value] ?? '';
  const car = name === 'bitrate' && options.format === 'mp3' ? T.carHints[value] : undefined;
  return [hint, car].filter(Boolean).join(' ');
}

/** The options of a type with their values, without those that make no sense with the others. */
export function optionsFor(kind: Kind, options: Options): [string, string[]][] {
  const every = app.presetOptions[kind] ?? {};
  return Object.entries(every).filter(([name]) => {
    const [other, values] = app.onlyFor[kind]?.[name] ?? [];
    return !other || values!.includes(options[other] ?? every[other]![0]!);
  });
}

export const describeOptions = (options: Options) =>
  Object.entries(options)
    .map(([name, value]) => optionValue(name, value))
    .join(', ');

/** The name a preset has until somebody types one. The server has the same rule in English. */
export function automaticName(kind: Kind, options: Options): string {
  const { height, container, format, bitrate } = options;
  if (kind === 'video') {
    const name = height === 'best' ? T.best : `${height}p`;
    return container === 'mp4' ? name : `${name} (${container?.toUpperCase()})`;
  }
  const name = optionValue('format', format ?? '');
  if (!bitrate) return name;
  return `${name} (${bitrate === 'best' ? T.variableShort : `${bitrate} kbit`})`;
}

export const presetName = (kind: Kind, preset: Pick<OfferedPreset, 'name' | 'auto' | 'options'>) =>
  preset.auto ? automaticName(kind, preset.options) : preset.name;
