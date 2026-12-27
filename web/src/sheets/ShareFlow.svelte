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
  import { fromServer, T } from '../lib/i18n.svelte';
  import { host } from '../lib/format';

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
  let busy = $state(false);

  let category = $state<number | null>(null);
  let always = $state(false);
  let more = $state(false);
  let preset = $state<number | null>(null);
  let subfolder = $state('');

  let chosen = $state<Record<string, boolean>>({});
  let page = $state(1);

  const entries = $derived(details?.entries ?? []);
  const selected = $derived(entries.filter((entry) => chosen[entry.url]));
  const site = $derived(details ? details.name || host(details.url) : '');

  function take(answer: Details) {
    details = answer;
    category = answer.suggested_category;
    always = answer.always;
    page = 1;
    chosen = {};
    preselect(answer.entries);
  }

  function preselect(entries: Entry[]) {
    for (const entry of entries) chosen[entry.url] = !entry.known.length;
  }

  async function read() {
    error = '';
    details = null;
    try {
      if (ask || inbox !== undefined) {
        take(await api<Details>('POST', '/inspect', { url }));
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

  async function load(kind: Kind) {
    if (!details) return;
    busy = true;
    error = '';
    // An empty field leaves the folder to the preset.
    const common = { kind, preset, category, subfolder: subfolder.trim() || null, inbox };
    try {
      if (!entries.length) {
        const again = details.known.length > 0;
        const { url: address, title, thumbnail } = details;
        const body = { ...common, url: address, title, thumbnail, always, again };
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
  const presetFor = (kind: Kind) =>
    presets.find((entry) => entry.id === preset && entry.kind === kind) ??
    presets.find((entry) => entry.kind === kind && entry.default);
  /** What happens if the field for the folder stays empty. */
  const presetFolder = $derived(
    (
      presets.find((entry) => entry.id === preset) ??
      (details?.kinds.length === 1 ? presetFor(details.kinds[0]!) : undefined)
    )?.subfolder,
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
        <p class="mut">{T.reading}</p>
        <div class="sk" style="width:60%"></div>
      </div>
    </div>
  {/if}
{:else}
  {#if entries.length}
    <b>{details.title}</b>
    <div class="ents all">
      <label>
        <input
          type="checkbox"
          checked={selected.length === entries.length}
          indeterminate={selected.length > 0 && selected.length < entries.length}
          onchange={(event) => {
            for (const entry of entries) chosen[entry.url] = event.currentTarget.checked;
          }}
        />
        <div>{T.selectAll}</div>
        <span class="mut">{T.chosen(selected.length, entries.length)}</span>
      </label>
    </div>
    <div class="ents">
      {#each entries as entry (entry.url)}
        <label>
          <input type="checkbox" bind:checked={chosen[entry.url]} />
          <Thumb src={entry.thumbnail} icon={details.kinds[0] ?? 'video'} />
          <div>
            {entry.title || entry.url}
            {#if entry.known.length}<span class="tag">{T.knownTag}</span>{/if}
          </div>
        </label>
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
      <div><b>{details.title || details.url}</b><span class="mut sm">{site}</span></div>
    </div>
    {#if details.known.length}
      <div class="note">{T.knownAs(details.known.map((kind) => T[kind]).join(', '))}</div>
    {/if}
  {/if}

  <CategoryPicker categories={details.categories} site={details.site} bind:value={category} />

  {#if entries.length && !selected.length}
    <p class="mut" style="margin-top:14px">{T.chooseSomething}</p>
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
  {/if}

  {#if !entries.length && details.kinds.length > 1}
    <label class="chk"><input type="checkbox" bind:checked={always} />{T.alwaysFor(site)}</label>
  {/if}
  {#if more}
    <div style="margin-top:10px">
      <Field label={T.preset} help={T.presetHelp}>
        <select class="in" bind:value={preset}>
          <option value={null}>{T.myDefault}</option>
          {#each presets as entry (entry.id)}<option value={entry.id}>{entry.name}</option>{/each}
        </select>
      </Field>
      <Field label={T.extraFolder}>
        <input class="in" placeholder={presetFolder || T.optional} bind:value={subfolder} />
      </Field>
    </div>
  {:else}
    <button class="b w" onclick={() => (more = true)}>{T.more}</button>
  {/if}
{/if}
