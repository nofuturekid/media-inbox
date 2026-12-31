<!-- Reads a link and asks only what the server cannot know. -->
<script lang="ts">
  import {
    api,
    type Details,
    type Entry,
    type Group,
    type Job,
    type Kind,
    type Offer,
    type ShareAnswer,
  } from '../lib/api';
  import Icon from '../components/Icon.svelte';
  import Thumb from '../components/Thumb.svelte';
  import TwoSteps from '../components/TwoSteps.svelte';
  import { app } from '../lib/app.svelte';
  import { matches } from '../lib/filter';
  import { fromServer, T } from '../lib/i18n.svelte';
  import { host, siteName } from '../lib/format';
  import { mergeOffers, question, type What } from '../lib/offers';

  /** From this size on, a list can be searched. */
  const SEARCHABLE = 16;
  /** From this size on, nothing is selected at first: hardly anybody wants all of it. */
  const LONG = 50;

  let {
    url,
    title = '',
    inbox,
    ask = false,
    heading = $bindable(T.shareTitle),
    ondone,
  }: {
    url: string;
    title?: string;
    inbox?: number;
    /** Always show the options, even if the answer is known. */
    ask?: boolean;
    /** The question that is open; the dialog or page around it shows it. */
    heading?: string;
    /** Called when the link is taken care of, with a message and a way to change it. */
    ondone: (text: string, job?: Job) => void;
  } = $props();

  let details = $state<Details | null>(null);
  let error = $state('');
  let readError = $state('');
  let busy = $state(false);

  let offers = $state.raw<Offer[]>([]);
  /** Types that were offered before the link was read, but do not exist. */
  let gone = $state.raw<Kind[]>([]);
  let what = $state<What | null>(null);
  let always = $state(false);

  let chosen = $state<Record<string, boolean>>({});
  let page = $state(1);
  let search = $state('');
  let startEmpty = false;
  /** The link that is read: the shared one, or the single item it names besides its list. */
  let address = '';
  /** Late answers that belong to an earlier link are ignored. */
  let current = 0;

  const entries = $derived(details?.entries ?? []);
  const selected = $derived(entries.filter((entry) => chosen[entry.url]));
  const shown = $derived(entries.filter((entry) => matches(entry.title || entry.url, search)));
  /** "Select all" leaves out what is already there, unless nothing else is shown. */
  const selectable = $derived.by(() => {
    const fresh = shown.filter((entry) => !entry.known.length);
    return fresh.length ? fresh : shown;
  });
  const allSelected = $derived(
    selectable.length > 0 && selectable.every((entry) => chosen[entry.url]),
  );

  $effect(() => {
    heading = question(what, selected.length > 1);
  });

  function take(answer: Details) {
    current++;
    details = answer;
    offers = answer.offers;
    gone = [];
    what = null;
    always = answer.always;
    page = 1;
    chosen = {};
    search = '';
    startEmpty = answer.entries.length >= LONG;
    preselect(answer.entries);
    if (answer.reading) void fill();
  }

  function preselect(entries: Entry[]) {
    for (const entry of entries) chosen[entry.url] = !startEmpty && !entry.known.length;
  }

  function selectShown(on: boolean) {
    for (const entry of on ? selectable : shown) chosen[entry.url] = on;
  }

  /** The choice is already there; title, picture and the rest follow. */
  async function fill() {
    const mine = current;
    api<{ title: string; thumbnail: string }>('POST', '/preview', { url: address })
      .then(({ title, thumbnail }) => {
        if (current !== mine || !details!.reading) return;
        details!.title = title || details!.title;
        details!.thumbnail = thumbnail;
      })
      // The full reading tells more, also about errors.
      .catch(() => {});
    try {
      const answer = await api<Details>('POST', '/inspect', { url: address });
      if (current !== mine) return;
      // Something that turns out to be a list has its own page to choose from.
      if (answer.entries.length) return take(answer);
      ({ offers, gone } = mergeOffers(offers, answer.offers));
      details = { ...answer, title: answer.title || details!.title };
    } catch (problem) {
      if (current !== mine) return;
      details = { ...details!, reading: false };
      readError = fromServer((problem as Error).message);
    }
  }

  async function read(link: string) {
    const asked = ask || inbox !== undefined || link !== url;
    address = link;
    error = readError = '';
    details = null;
    current++;
    try {
      if (asked) {
        take(await api<Details>('POST', '/inspect', { url: link, quick: true }));
        return;
      }
      const answer = await api<ShareAnswer>('POST', '/share', { url: link, title });
      if (answer.action === 'started') {
        const { job } = answer;
        ondone(T.startedAlways(job.title || host(link), siteName(job)), job);
      } else take(answer);
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
  }

  $effect(() => {
    void read(url);
  });

  async function nextPage() {
    const answer = await api<Details>('POST', '/inspect', { url: address, page: page + 1 });
    page++;
    // The end of some lists only shows when it is reached.
    details!.pages = answer.pages;
    details!.open_end = answer.open_end;
    const known = new Set(entries.map((entry) => entry.url));
    const fresh = answer.entries.filter((entry) => !known.has(entry.url));
    details!.entries.push(...fresh);
    preselect(fresh);
  }

  async function loadPages(all: boolean) {
    busy = true;
    await app.try(async () => {
      do await nextPage();
      while (all && page < details!.pages);
    });
    busy = false;
  }

  async function load({ kind, preset }: What, folder: number) {
    if (!details) return;
    busy = true;
    error = '';
    const common = { kind, preset: preset.id, folder, inbox };
    try {
      if (!entries.length) {
        const { url, title, thumbnail, known } = details;
        const body = { ...common, url, title, thumbnail, always, again: known.length > 0 };
        const job = await api<Job>('POST', '/jobs', body);
        ondone(T.startedTo(job.folder), job);
      } else {
        const body = {
          ...common,
          url: details.url,
          title: details.title || host(details.url),
          entries: selected.map(({ url, title, thumbnail }) => ({ url, title, thumbnail })),
          again: selected.some((entry) => entry.known.length > 0),
        };
        const result = await api<{ group: Group | null }>('POST', '/groups', body);
        ondone(result.group ? T.startedMany(result.group.total) : T.nothingNew);
      }
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
    busy = false;
  }
</script>

{#snippet list(details: Details)}
  {#if details.single_url}
    <p style="margin-top:10px">
      <button class="b" disabled={busy} onclick={() => read(details.single_url)}>
        {T.onlyThisItem}
      </button>
    </p>
  {/if}
  {#if entries.length >= SEARCHABLE}
    <input
      class="in"
      style="margin-top:10px"
      type="search"
      placeholder={T.filterEntries}
      aria-label={T.filterEntries}
      bind:value={search}
      onkeydown={(event) => {
        // The first press only clears the field; it must not close the dialog.
        if (event.key !== 'Escape' || !search) return;
        event.preventDefault();
        event.stopPropagation();
        search = '';
      }}
    />
    {#if search.trim() && page < details.pages}
      <p class="mut sm">
        {details.open_end ? T.onlyLoadedOpen : T.onlyLoaded(page, details.pages)}
      </p>
    {/if}
  {/if}
  <div class="ents all">
    <label>
      <input
        type="checkbox"
        disabled={!shown.length}
        checked={allSelected}
        indeterminate={!allSelected && shown.some((entry) => chosen[entry.url])}
        onchange={(event) => selectShown(event.currentTarget.checked)}
      />
      <div>{search.trim() ? T.selectShown(shown.length) : T.selectAll}</div>
      <span class="mut">{T.chosen(selected.length, entries.length)}</span>
    </label>
  </div>
  <div class={['ents', { long: entries.length >= SEARCHABLE }]}>
    {#each shown as entry (entry.url)}
      <label>
        <input type="checkbox" bind:checked={chosen[entry.url]} />
        <Thumb src={entry.thumbnail} icon={details.kinds[0] ?? 'video'} />
        <div>
          {entry.title || entry.url}
          {#if entry.known.length}<span class="tag">{T.knownTag}</span>{/if}
        </div>
      </label>
    {:else}
      <p class="mut">{T.nothingFound}</p>
    {/each}
  </div>
  {#if page < details.pages}
    <div class="flex" style="margin-top:12px">
      <button class="b" disabled={busy} onclick={() => loadPages(false)}>{T.loadMore}</button>
      <!-- A list without an end would never stop. -->
      {#if !details.open_end}
        <button class="b" disabled={busy} onclick={() => loadPages(true)}>
          {T.loadEverything} ({page}/{details.pages})
        </button>
      {/if}
    </div>
  {/if}
{/snippet}

{#if error}
  <p class="form-error" role="alert">{error}</p>
{/if}
{#if !details}
  {#if error}
    <button class="b" onclick={() => read(address)}><Icon name="retry" />{T.retry}</button>
  {:else}
    <div class="pv" role="status" aria-label={T.reading}>
      <span class="th sk" style="height:80px;margin:0"></span>
      <div style="flex:1">
        <!-- Phones and the extension send the title along. -->
        {#if title}<b>{title}</b>{:else}<div class="sk" style="width:60%"></div>{/if}
        <span class="mut sm">{T.reading}</span>
      </div>
    </div>
  {/if}
{:else}
  {#if entries.length}
    <b>{details.title}</b>
    {#if what}<p class="mut sm" style="margin-bottom:12px">{T.itemCount(selected.length)}</p>
    {:else}{@render list(details)}{/if}
  {:else}
    <div class="pv">
      <Thumb src={details.thumbnail} icon={what?.kind ?? details.kinds[0] ?? 'video'} />
      <div style="flex:1">
        {#if details.reading && !details.title}
          <div class="sk" style="width:80%" role="status" aria-label={T.reading}></div>
        {:else}<b>{details.title || details.url}</b>{/if}
        <span class="mut sm">{details.name}</span>
        <!-- Here, a late message does not move the buttons. -->
        {#if readError}<div class="sm" style="color:var(--bad)">{readError}</div>
        {:else if details.known.length}
          <div class="sm" style="color:var(--warn)">
            {T.knownAs(details.known.map((kind) => T[kind]).join(', '))}
          </div>
        {/if}
      </div>
    </div>
  {/if}

  {#if entries.length && !selected.length}
    <p class="mut" style="margin-top:14px">{T.chooseSomething}</p>
  {:else}
    <TwoSteps
      {offers}
      {gone}
      folders={details.folders}
      site={details.name}
      several={selected.length > 1}
      count={entries.length ? () => selected.length : undefined}
      canRemember={!entries.length}
      {busy}
      bind:what
      bind:always
      onload={load}
    />
  {/if}
{/if}
