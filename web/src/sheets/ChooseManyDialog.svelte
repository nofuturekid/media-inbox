<!-- One decision for several links of the inbox. -->
<script lang="ts">
  import { MediaQuery } from 'svelte/reactivity';
  import Dialog from '../components/Dialog.svelte';
  import TwoSteps from '../components/TwoSteps.svelte';
  import { api, type Kind, type SharedOffer, type Together } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';
  import { siteName } from '../lib/format';
  import { mergeOffers, question, type What } from '../lib/offers';
  import { overlay } from '../lib/overlay.svelte';

  // Kept here, because the request is gone as soon as the dialog closes.
  const ids = overlay.many!;

  let together = $state.raw<Together | null>(null);
  let offers = $state.raw<SharedOffer[]>([]);
  let gone = $state.raw<Kind[]>([]);
  let what = $state<What | null>(null);
  let always = $state(false);
  let again = $state(false);
  let busy = $state(false);
  let error = $state('');

  const waiting = $derived(app.inbox.filter((entry) => ids.includes(entry.id)));
  /** "Always" and "last used" name a site, so they need a single one. */
  const site = $derived(together?.hosts.length === 1 && waiting[0] ? siteName(waiting[0]) : '');
  const wanted = (offer: SharedOffer) =>
    again ? offer.ids : offer.ids.filter((id) => !offer.known.includes(id));

  const offer = $derived(offers.find((one) => one.kind === what?.kind));
  /** With little height, the notes of step 2 would leave no room for the folders. */
  const low = new MediaQuery('(max-height: 700px)');
  const scrolls = $derived(low.current && offer !== undefined);

  /** What stays: in the first step what has no choice at all, then all that is not loaded. */
  const left = $derived.by(() => {
    if (!offer) return waiting.filter((entry) => together?.left.includes(entry.id)).length;
    const chosen = wanted(offer);
    return waiting.filter((entry) => !chosen.includes(entry.id)).length;
  });

  let request = 0;

  // Links count as soon as they are read, and each of them is reported as a change of the inbox.
  $effect(() => {
    void app.inbox;
    if (busy) return;
    const mine = ++request;
    api<Together>('POST', '/inbox/offers', { ids })
      .then((answer) => {
        if (mine !== request) return;
        together = answer;
        ({ offers, gone } = mergeOffers(offers, answer.offers));
      })
      .catch((problem) => (error = fromServer((problem as Error).message)));
  });

  async function load({ kind, preset }: What, folder: number) {
    const chosen = wanted(offers.find((offer) => offer.kind === kind)!);
    busy = true;
    error = '';
    try {
      // The oldest first, as if they had been decided on one after the other.
      for (const id of chosen) {
        const entry = waiting.find((entry) => entry.id === id);
        if (!entry) continue;
        const { url, title, thumbnail } = entry;
        const body = { url, title, thumbnail, kind, preset: preset.id, folder, inbox: id, again };
        // Without a word about it, what is remembered for this site stays.
        await api('POST', '/jobs', site && always ? { ...body, always } : body);
      }
      app.say(T.startedMany(chosen.length), T.show, () => app.go('/downloads'));
      overlay.many = null;
    } catch (problem) {
      // What was queued has left the inbox, so another try only takes the rest.
      error = fromServer((problem as Error).message);
      await app.loadInbox().catch(() => {});
    }
    busy = false;
  }
</script>

{#snippet known(offer: SharedOffer)}
  {#if offer.known.length}
    <p class="sm" style="margin-top:14px;color:var(--warn)">
      {T.knownMany(offer.known.length)}
    </p>
    <label class="chk"><input type="checkbox" bind:checked={again} />{T.againToo}</label>
  {/if}
{/snippet}

{#snippet stays()}
  {#if left}<p class="mut sm" style="margin:12px 0">
      {(what ? T.leftOfType : T.leftInInbox)(left)}
    </p>{/if}
{/snippet}

{#snippet about()}
  <p class="mut" style="margin-bottom:12px">{T.itemCount(waiting.length)}</p>
  {#if scrolls && offer}
    {@render known(offer)}
    {@render stays()}
  {/if}
{/snippet}

<Dialog title={question(what, true)} {error} onclose={() => (overlay.many = null)}>
  {#if together}
    <TwoSteps
      {about}
      {offers}
      {gone}
      folders={together.folders}
      {site}
      several
      count={(offer) => (what ? wanted(offer).length : offer.ids.length)}
      canRemember={site !== ''}
      {busy}
      bind:what
      bind:always
      more={scrolls ? undefined : known}
      onload={load}
    />
  {:else}
    {@render about()}
    <p class="mut" role="status" style="margin-top:14px">{T.loading}</p>
  {/if}
  {#if !scrolls}{@render stays()}{/if}
</Dialog>
