<!-- Reads a link and asks only what the server cannot know. -->
<script lang="ts">
  import {
    api,
    type Details,
    type Entry,
    type Group,
    type Job,
    type Kind,
    type ShareAnswer,
  } from '../lib/api';
  import CategoryPicker from '../components/CategoryPicker.svelte';
  import Field from '../components/Field.svelte';
  import Icon from '../components/Icon.svelte';
  import Thumb from '../components/Thumb.svelte';
  import { app } from '../lib/app.svelte';
  import { matches } from '../lib/filter';
  import { fromServer, T } from '../lib/i18n.svelte';
  import { host } from '../lib/format';

  /** From this size on, a list can be searched. */
  const SEARCHABLE = 16;
  /** From this size on, nothing is selected at first: hardly anybody wants all of it. */
  const LONG = 50;

  let {
    url,
    title = '',
    inbox,
    ask = false,
    ondone,
  }: {
    url: string;
    title?: string;
    inbox?: number;
    /** Always show the options, even if the answer is known. */
    ask?: boolean;
    /** Called when the link is taken care of, with a message and a way to change it. */
    ondone: (text: string, job?: Job) => void;
  } = $props();

  let details = $state<Details | null>(null);
  let error = $state('');
  let readError = $state('');
  let busy = $state(false);

  let category = $state<number | null>(null);
  let always = $state(false);
  let more = $state(false);
  let preset = $state<number | null>(null);
  let subfolder = $state('');

  let chosen = $state<Record<string, boolean>>({});
  let page = $state(1);
  let search = $state('');
  let startEmpty = false;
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
  const site = $derived(details ? details.name || host(details.url) : '');

  function take(answer: Details) {
    current++;
    details = answer;
    category = answer.suggested_category;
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
    const before = details!;
    api<{ title: string; thumbnail: string }>('POST', '/preview', { url })
      .then(({ title, thumbnail }) => {
        if (current !== mine || !details!.reading) return;
        details!.title = title || details!.title;
        details!.thumbnail = thumbnail;
      })
      // The full reading tells more, also about errors.
      .catch(() => {});
    try {
      const answer = await api<Details>('POST', '/inspect', { url });
      if (current !== mine) return;
      // Something that turns out to be a list has its own page to choose from.
      if (answer.entries.length) return take(answer);
      if (category === before.suggested_category) category = answer.suggested_category;
      details = { ...answer, title: answer.title || details!.title };
    } catch (problem) {
      if (current !== mine) return;
      details = { ...details!, reading: false };
      readError = fromServer((problem as Error).message);
    }
  }

  async function read() {
    error = readError = '';
    details = null;
    current++;
    try {
      if (ask || inbox !== undefined) {
        take(await api<Details>('POST', '/inspect', { url, quick: true }));
        return;
      }
      const answer = await api<ShareAnswer>('POST', '/share', { url, title });
      if (answer.action === 'started') {
        const { job } = answer;
        const name = job.title || host(url);
        const from = app.sites.find((site) => site.id === job.site_id)?.name || host(url);
        ondone(answer.always ? T.startedAlways(name, from) : T.started(name), job);
      } else if (answer.action === 'inbox') ondone(T.siteDisabled(answer.name));
      else take(answer);
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
  }

  $effect(() => {
    void url;
    void read();
  });

  async function nextPage() {
    const answer = await api<Details>('POST', '/inspect', { url, page: page + 1 });
    page++;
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

  async function load(kind: Kind, presetId: number | null = null) {
    if (!details) return;
    busy = true;
    error = '';
    // An empty field leaves the folder to the preset.
    const common = { kind, preset: presetId, category, subfolder: subfolder.trim() || null, inbox };
    try {
      if (!entries.length) {
        const again = details.known.length > 0;
        const { url: address, title, thumbnail } = details;
        const body = {
          ...common,
          url: address,
          title,
          thumbnail,
          always: always && !picked,
          again,
        };
        const job = await api<Job>('POST', '/jobs', body);
        await app.loadLibrary();
        ondone(T.started(details.title || host(url)), job);
      } else {
        const body = {
          ...common,
          url: details.url,
          title: details.title || host(url),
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

  const presets = $derived(app.presets.filter((preset) => details?.kinds.includes(preset.kind)));
  /** The default presets already are behind the large buttons. */
  const quick = $derived(presets.filter((entry) => entry.quick && !entry.default));
  /** It already says what to download, so only one way to start is left. */
  const picked = $derived(presets.find((entry) => entry.id === preset));
  const presetFor = (kind: Kind) => presets.find((entry) => entry.kind === kind && entry.default);
  /** What happens if the field for the folder stays empty. */
  const presetFolder = $derived(
    (picked ?? (details?.kinds.length === 1 ? presetFor(details.kinds[0]!) : undefined))?.subfolder,
  );
</script>

{#if error}
  <p class="form-error" role="alert">{error}</p>
{/if}
{#if !details}
  {#if error}
    <button class="b" onclick={read}><Icon name="retry" />{T.retry}</button>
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
        <p class="mut sm">{T.onlyLoaded(page, details.pages)}</p>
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
        <button class="b" disabled={busy} onclick={() => loadPages(true)}>
          {T.loadEverything} ({page}/{details.pages})
        </button>
      </div>
    {/if}
    <div style="height:18px"></div>
  {:else}
    <div class="pv">
      <Thumb src={details.thumbnail} icon={details.kinds[0] ?? 'video'} />
      <div style="flex:1">
        {#if details.reading && !details.title}
          <div class="sk" style="width:80%" role="status" aria-label={T.reading}></div>
        {:else}<b>{details.title || details.url}</b>{/if}
        <span class="mut sm">{site}</span>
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

  <CategoryPicker categories={details.categories} site={details.site} bind:value={category} />

  {#if more}
    <div style="margin-top:18px">
      <Field label={T.preset}>
        <select class="in" bind:value={preset} {@attach (select) => select.focus()}>
          <option value={null}>{T.myDefault}</option>
          {#each presets as entry (entry.id)}<option value={entry.id}>{entry.name}</option>{/each}
        </select>
      </Field>
      <Field label={T.extraFolder}>
        <input class="in" placeholder={presetFolder || T.optional} bind:value={subfolder} />
      </Field>
    </div>
  {/if}

  {#if entries.length && !selected.length}
    <p class="mut" style="margin-top:14px">{T.chooseSomething}</p>
  {:else if picked}
    <div class="kinds">
      <button class="last" disabled={busy} onclick={() => load(picked.kind, picked.id)}>
        <Icon name={picked.kind} />{T.kindLoad[picked.kind]}
        <small>{entries.length ? T.itemCount(selected.length) : picked.name}</small>
      </button>
    </div>
  {:else}
    <div class="kinds">
      {#each details.kinds as kind (kind)}
        <button
          class={{ last: kind === details.suggested_kind }}
          disabled={busy}
          onclick={() => load(kind)}
        >
          <Icon name={kind} />{T[kind]}
          <small>{entries.length ? T.itemCount(selected.length) : presetFor(kind)?.name}</small>
        </button>
      {/each}
    </div>
    {#if quick.length}
      <div class="quick">
        {#each quick as entry (entry.id)}
          <!-- Only the kind is remembered for a site, not a preset. -->
          <button class="b" disabled={busy || always} onclick={() => load(entry.kind, entry.id)}>
            <Icon name={entry.kind} />{entry.name}
          </button>
        {/each}
      </div>
    {/if}
  {/if}

  {#if !entries.length && details.kinds.length > 1}
    <!-- Only the kind is remembered for a site, not a preset. -->
    <label class="chk">
      <input
        type="checkbox"
        disabled={!!picked}
        bind:checked={() => always && !picked, (on) => (always = on)}
      />{T.alwaysFor(site)}
    </label>
  {/if}
  {#if !more}
    <button class="b w" onclick={() => (more = true)}>{T.more}</button>
  {/if}
{/if}
