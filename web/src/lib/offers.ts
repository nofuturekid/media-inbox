/** What a link offers, while the server is still finding out more about it. */

import type { Kind, Offer, OfferedPreset } from './api';
import { T } from './i18n.svelte';

/** What was answered in step 1; without it, that question is still open. */
export interface What {
  kind: Kind;
  preset: OfferedPreset;
}

export const question = (what: What | null, several = false) =>
  !what ? T.shareTitle : several || what.kind === 'images' ? T.whereTitleMany : T.whereTitle;

/**
 * Take over a later answer without moving a button somebody is about to press: types keep their
 * place and their presets, new ones are added at the end, and those that are gone are only marked.
 */
export function mergeOffers<O extends Offer>(old: O[], fresh: O[]): { offers: O[]; gone: Kind[] } {
  const now = new Map(fresh.map((offer) => [offer.kind, offer]));
  const known = new Set(old.map((offer) => offer.kind));
  return {
    offers: [
      ...old.map((offer) => {
        const later = now.get(offer.kind);
        return later ? { ...later, presets: offer.presets, preset: offer.preset } : offer;
      }),
      ...fresh.filter((offer) => !known.has(offer.kind)),
    ],
    gone: old.map((offer) => offer.kind).filter((kind) => !now.has(kind)),
  };
}
