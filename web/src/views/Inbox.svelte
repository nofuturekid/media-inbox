<script lang="ts">
  import DataList from '../components/DataList.svelte';
  import Empty from '../components/Empty.svelte';
  import Icon from '../components/Icon.svelte';
  import Item from '../components/Item.svelte';
  import KindTag from '../components/KindTag.svelte';
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { ago, host, siteName } from '../lib/format';
  import { fromServer, T } from '../lib/i18n.svelte';
  import { findLinks } from '../lib/links';
  import { overlay } from '../lib/overlay.svelte';

  let text = $state('');
  /** What could not be taken over from the last paste. */
  let problems = $state<string[]>([]);

  const rows = $derived(app.inbox.map((entry) => ({ ...entry, id: `i${entry.id}`, entry })));
  type Row = (typeof rows)[number];

  async function paste(event?: SubmitEvent) {
    event?.preventDefault();
    if (!text.trim()) return;
    const { links, broken } = findLinks(text);
    problems = broken.map((line) => T.notALink(line));
    if (!links.length) {
      if (!broken.length) problems = [T.noLinkFound];
      return;
    }
    await app.try(async () => {
      if (links.length === 1) overlay.share = { url: links[0]! };
      else {
        const rejected = await app.decideTogether(links);
        problems.push(...rejected.map(({ url, reason }) => `${url}: ${fromServer(reason)}`));
      }
      text = '';
    });
  }

  /** Several links are decided on together. */
  function chooseAll(rows: Row[]) {
    if (rows.length === 1) return choose(rows[0]!);
    overlay.many = rows.map((row) => row.entry.id);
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
  <textarea
    class="in"
    style="flex:1 1 220px"
    rows="1"
    inputmode="url"
    autocomplete="off"
    placeholder={T.pasteLink}
    aria-label={T.pasteLink}
    bind:value={text}
    onkeydown={(event) => {
      // As in a field for one link; Shift+Enter starts a new line.
      if (event.key !== 'Enter' || event.shiftKey || event.isComposing) return;
      event.preventDefault();
      void paste();
    }}></textarea>
  <button class="b p">{T.add}</button>
  {#if problems.length}
    <div class="problems" role="alert">
      {#each problems as problem (problem)}<p>{problem}</p>{/each}
    </div>
  {/if}
</form>

<DataList
  {rows}
  wide
  label={T.entry}
  name={(row) => row.title || row.url}
  columns={[{ key: 'kinds', label: T.offers }]}
  bulk={[
    { label: T.choose, icon: 'list', run: chooseAll },
    { label: T.remove, icon: 'trash', run: remove },
  ]}
  menu={(row) => [
    { label: T.openLink, icon: 'open', run: () => window.open(row.url, '_blank', 'noopener') },
    { label: T.copyLink, icon: 'link', run: () => app.copy(row.url) },
    { label: T.remove, icon: 'trash', danger: true, run: () => remove([row]) },
  ]}
>
  {#snippet main(row)}
    <Item
      title={row.title || host(row.url)}
      thumbnail={row.thumbnail}
      icon={row.kinds[0] ?? 'link'}
      note={row.error || `${siteName(row)} · ${row.read ? ago(row.created_at) : T.reading}`}
    />
  {/snippet}
  {#snippet cell(row)}
    {#if !row.error}
      {#if row.overview}<span class="tag"><Icon name="list" />{T.overview}</span>{/if}
      {#each row.kinds as kind (kind)}<KindTag {kind} />{' '}{/each}
    {/if}
  {/snippet}
  {#snippet primary(row)}
    <button class="b p" onclick={() => choose(row)}><Icon name="list" />{T.choose}</button>
  {/snippet}
  {#snippet empty()}
    <Empty icon="inbox" title={T.inboxEmpty} text={T.inboxEmptyText} />
  {/snippet}
</DataList>

<style>
  .paste {
    flex-wrap: wrap;
    align-items: start;
  }
  .problems {
    flex-basis: 100%;
    color: var(--bad);
    font-weight: 600;
    overflow-wrap: anywhere;
  }
</style>
