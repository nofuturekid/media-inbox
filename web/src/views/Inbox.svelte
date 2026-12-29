<script lang="ts">
  import DataList from '../components/DataList.svelte';
  import Empty from '../components/Empty.svelte';
  import Icon from '../components/Icon.svelte';
  import Item from '../components/Item.svelte';
  import KindTag from '../components/KindTag.svelte';
  import { api, type InboxEntry } from '../lib/api';
  import { app, siteName } from '../lib/app.svelte';
  import { ago, host } from '../lib/format';
  import { T } from '../lib/i18n.svelte';
  import { overlay } from '../lib/overlay.svelte';
  import ChooseManyDialog from '../sheets/ChooseManyDialog.svelte';

  let link = $state('');
  let choosing = $state<InboxEntry[] | null>(null);

  const rows = $derived(app.inbox.map((entry) => ({ ...entry, id: `i${entry.id}`, entry })));
  type Row = (typeof rows)[number];

  function paste(event: SubmitEvent) {
    event.preventDefault();
    const text = link.trim();
    if (!text) return;
    overlay.share = { url: /^https?:\/\//i.test(text) ? text : `https://${text}` };
    link = '';
  }

  const isDirect = (entry: InboxEntry) =>
    !entry.overview && entry.kinds.length === 1 && !entry.error;

  /** Load without questions, if there is only one way to do it. */
  async function load(row: Row) {
    if (!isDirect(row.entry)) return choose(row);
    const { url, title, thumbnail, kinds, id } = row.entry;
    const body = { url, title, thumbnail, kind: kinds[0], inbox: id, again: true };
    await app.try(() => api('POST', '/jobs', body), T.startedMany(1));
  }

  /** Several links are decided on together. */
  function loadAll(rows: Row[]) {
    if (rows.length === 1) return load(rows[0]!);
    choosing = rows.map((row) => row.entry);
  }

  const choose = (row: Row) => (overlay.share = { url: row.url, inbox: row.entry.id });

  async function remove(rows: Row[]) {
    await app.try(() => Promise.all(rows.map((row) => api('DELETE', `/inbox/${row.entry.id}`))));
  }
</script>

<div class="head">
  <h1>{T.inbox}</h1>
  <p>{T.inboxIntro}</p>
</div>
<form class="paste" onsubmit={paste}>
  <input
    class="in"
    style="flex:1 1 220px"
    type="text"
    inputmode="url"
    autocomplete="off"
    placeholder={T.pasteLink}
    aria-label={T.pasteLink}
    bind:value={link}
  />
  <button class="b p">{T.add}</button>
</form>

<DataList
  {rows}
  wide
  label={T.entry}
  name={(row) => row.title || row.url}
  columns={[{ key: 'kinds', label: T.offers }]}
  bulk={[
    { label: T.download, icon: 'down', run: loadAll },
    { label: T.remove, icon: 'trash', run: remove },
  ]}
  menu={(row) => [
    { label: T.chooseOptions, icon: 'settings', run: () => choose(row) },
    { label: T.openLink, icon: 'open', run: () => window.open(row.url, '_blank', 'noopener') },
    { label: T.copyLink, icon: 'link', run: () => app.copy(row.url) },
    { label: T.remove, icon: 'trash', run: () => remove([row]) },
  ]}
>
  {#snippet main(row)}
    <Item
      title={row.title || host(row.url)}
      thumbnail={row.thumbnail}
      icon={row.kinds[0] ?? 'link'}
      note={row.error ||
        `${siteName(row.site, row.url)} · ${row.read ? ago(row.created_at) : T.reading}`}
    />
  {/snippet}
  {#snippet cell(row)}
    {#if !row.error}
      {#if row.overview}<span class="tag"><Icon name="list" />{T.overview}</span>{/if}
      {#each row.kinds as kind (kind)}<KindTag {kind} />{' '}{/each}
    {/if}
  {/snippet}
  {#snippet primary(row)}
    {#if isDirect(row.entry)}
      {const kind = $derived(row.kinds[0]!)}
      <button class="b p" onclick={() => load(row)}>
        <Icon name={kind} />{T.kindLoad[kind]}
      </button>
    {:else}
      <button class="b p" onclick={() => choose(row)}><Icon name="list" />{T.choose}</button>
    {/if}
  {/snippet}
  {#snippet empty()}
    <Empty icon="inbox" title={T.inboxEmpty} text={T.inboxEmptyText} />
  {/snippet}
</DataList>

{#if choosing}<ChooseManyDialog entries={choosing} onclose={() => (choosing = null)} />{/if}
