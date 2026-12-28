/** The language of the interface. Each user has their own setting. */

import * as german from './de';
import * as english from './en';
import type { Messages } from './en';

const language = $state({ setting: 'auto' as 'auto' | 'en' | 'de' });

function active() {
  const wanted = language.setting === 'auto' ? navigator.language.slice(0, 2) : language.setting;
  return wanted === 'de'
    ? { texts: german.de, server: german.serverMessages }
    : { texts: english.en, server: english.serverMessages };
}

export function setLanguage(setting: 'auto' | 'en' | 'de'): void {
  language.setting = setting;
  document.documentElement.lang = active().texts.locale;
}

/** All texts in the current language, for example `T.save`. */
export const T = new Proxy({} as Messages, {
  get: (_, key: string) => active().texts[key as keyof Messages],
});

/** Translate a message of the server if it is a known one. */
export const fromServer = (message: string) =>
  active().server[message] ??
  message.replace(/^The link cannot be read: (.*)$/s, (_, rest: string) =>
    active().texts.locale === 'de'
      ? `Der Link kann nicht gelesen werden: ${active().server[rest] ?? rest}`
      : message,
  );
