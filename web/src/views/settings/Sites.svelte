<script lang="ts">
  import DataList from '../../components/DataList.svelte';
  import Icon from '../../components/Icon.svelte';
  import Item from '../../components/Item.svelte';
  import KindTag from '../../components/KindTag.svelte';
  import PageHead from '../../components/PageHead.svelte';
  import Row from '../../components/Row.svelte';
  import { api, type Always, type Kind, type Site } from '../../lib/api';
  import { app } from '../../lib/app.svelte';
  import { fromServer, T } from '../../lib/i18n.svelte';
  import SiteDialog from '../../sheets/SiteDialog.svelte';

  let editing = $state<Site | null>(null);
  let link = $state('');
  let answer = $state('');

  // Sites of packages first; they are the ones somebody chose to add.
  const rows = $derived(
    [...app.sites].sort(
      (a, b) => Number(a.package === 'builtin') - Number(b.package === 'builtin'),
    ),
  );

  async function test(event: SubmitEvent) {
    event.preventDefault();
    const url = /^https?:\/\//i.test(link) ? link.trim() : `https://${link.trim()}`;
    try {
      const found = await api<{ name: string; kinds: Kind[] }>('POST', '/match', { url });
      const kinds = found.kinds.map((kind) => T[kind]).join(', ');
      answer = T.handledBy(found.name || T.generic, kinds);
    } catch (problem) {
      answer = fromServer((problem as Error).message);
    }
  }

  const askAgain = (entry: Always) =>
    app.try(async () => {
      await api('DELETE', `/sites/always/${entry.key}`);
      await app.loadLibrary();
    }, T.asksAgain(entry.name));

  const toggle = (site: Site) =>
    app.try(async () => {
      await api('PATCH', `/sites/${site.id}`, { enabled: !site.enabled });
      await app.loadLibrary();
    });
</script>

<PageHead title={T.sites} text={T.sitesIntro} />
<form class="paste" onsubmit={test}>
  <input
    class="in"
    style="flex:1 1 200px"
    placeholder={T.testLink}
    aria-label={T.testLink}
    bind:value={link}
  />
  <button class="b">{T.check}</button>
  {#if answer}<p style="flex-basis:100%" role="status">{answer}</p>{/if}
</form>

<section style="margin-bottom:28px">
  <h2>{T.alwaysTitle}</h2>
  {#each app.always as entry (entry.key)}
    <Row title={entry.name}>
      <button
        class="chip"
        aria-pressed="true"
        aria-label="{entry.name}: {T.askAgain}"
        onclick={() => askAgain(entry)}
      >
        {T.alwaysKind[entry.kind]}<Icon name="x" />
      </button>
    </Row>
  {:else}
    <p class="mut" style="margin-top:6px">{T.alwaysEmpty}</p>
  {/each}
</section>

<DataList
  {rows}
  label={T.name}
  name={(row) => row.name}
  columns={[
    { key: 'kinds', label: T.offers },
    { key: 'folder', label: T.siteFolder },
  ]}
  menu={app.isAdmin
    ? (row) => [{ label: T.customize, icon: 'edit', run: () => (editing = row) }]
    : undefined}
>
  {#snippet main(row)}<Item title={row.name} icon="globe" note={row.urls.join(', ')} />{/snippet}
  {#snippet cell(row, key)}
    {#if key === 'kinds'}{#each row.kinds as kind (kind)}<KindTag {kind} />{' '}{/each}
    {:else if row.folder}<span class="tag"><Icon name="folder" />{row.folder}</span>{/if}
  {/snippet}
  {#snippet primary(row)}
    <input
      type="checkbox"
      class="sw"
      aria-label={T.siteActive(row.name)}
      checked={row.enabled}
      disabled={!app.isAdmin}
      onchange={() => toggle(row)}
    />
  {/snippet}
</DataList>
{#if editing}<SiteDialog site={editing} onclose={() => (editing = null)} />{/if}
