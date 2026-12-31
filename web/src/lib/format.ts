/** Numbers, sizes and times in the current language. */

import { T } from './i18n.svelte';

export const number = (value: number, digits = 1) =>
  value.toLocaleString(T.locale, { maximumFractionDigits: digits, minimumFractionDigits: 0 });

export const percent = (value: number) =>
  Math.floor(value * 100).toLocaleString(T.locale) + (T.locale === 'de' ? '\u00a0%' : '%');

export function bytes(value: number): string {
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let unit = 0;
  while (value >= 999.5 && unit < units.length - 1) {
    value /= 1000;
    unit++;
  }
  return `${number(value, value < 10 && unit > 2 ? 1 : 0)}\u00a0${units[unit]}`;
}

export const speed = (value: number) =>
  value && value < 1e5 ? `${number(value / 1e3, 0)}\u00a0KB/s` : `${number(value / 1e6)}\u00a0MB/s`;

export function remaining(seconds: number | null): string {
  if (seconds === null || !Number.isFinite(seconds)) return T.calculating;
  return seconds < 60 ? T.underMinute : T.aboutMinutes(Math.ceil(seconds / 60));
}

/** "5 minutes ago", "yesterday" and so on, or the date for older things. */
export function ago(timestamp: number): string {
  const seconds = timestamp - Date.now() / 1000;
  const format = new Intl.RelativeTimeFormat(T.locale, { numeric: 'auto' });
  if (seconds > -60) return format.format(0, 'second');
  if (seconds > -3600) return format.format(Math.ceil(seconds / 60), 'minute');
  if (seconds > -86400) return format.format(Math.ceil(seconds / 3600), 'hour');
  if (seconds > -30 * 86400) return format.format(Math.ceil(seconds / 86400), 'day');
  return new Date(timestamp * 1000).toLocaleDateString(T.locale);
}

export const host = (url: string) => {
  try {
    return new URL(url).hostname.replace(/^www\./, '');
  } catch {
    return url;
  }
};

/** What a link belongs to: the name a package gives its site, else the address. */
export const siteName = (entry: { site_name: string; url: string }) =>
  entry.site_name || host(entry.url);
