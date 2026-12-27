<script lang="ts">
  import DataList from '../../components/DataList.svelte';
  import Empty from '../../components/Empty.svelte';
  import Icon from '../../components/Icon.svelte';
  import Item from '../../components/Item.svelte';
  import PageHead from '../../components/PageHead.svelte';
  import Row from '../../components/Row.svelte';
  import ScopedLists from '../../components/ScopedLists.svelte';
  import { api, type Category } from '../../lib/api';
  import { app } from '../../lib/app.svelte';
  import { T } from '../../lib/i18n.svelte';
  import type { MenuItem } from '../../lib/overlay.svelte';
  import CategoryDialog from '../../sheets/CategoryDialog.svelte';

  let editing = $state<Partial<Category> | null>(null);

  const rows = $derived(
    app.categories.map((category) => ({ ...category, id: String(category.id), category })),
  );
  const siteLabel = (id: string) => app.sites.find((site) => site.id === id)?.name ?? id;

  const me = $derived(app.me!);

  function menu({ category }: (typeof rows)[number]): MenuItem[] {
    const { id, shared, ...copy } = category;
    const items: MenuItem[] = [{ label: T.makeCopy, icon: 'copy', run: () => (editing = copy) }];
    if (!shared || app.isAdmin) {
      items.unshift({ label: T.edit, icon: 'edit', run: () => (editing = category) });
      items.push({
        label: T.delete,
        icon: 'trash',
        danger: true,
        run: () =>
          app.try(async () => {
            await api('DELETE', `/categories/${id}`);
            await app.loadLibrary();
          }, T.deleted),
      });
    }
    return items;
  }
</script>

<PageHead title={T.categories} text={T.categoriesIntro}>
  <button class="b p" onclick={() => (editing = {})}>
    <Icon name="plus" />{T.newCategoryTitle}
  </button>
</PageHead>
<!-- One person alone needs no folder of their own, but one that is set has to be visible. -->
{#if !app.single || me.user.folder}
  <Row title={T.ownFolder} text={T.ownFolderHelp}>
    <div style="flex:0 1 220px">
      <input
        class="in"
        aria-label={T.ownFolder}
        value={me.user.folder}
        onchange={(event) => app.try(() => app.changeMe({ folder: event.currentTarget.value }))}
      />
    </div>
  </Row>
{/if}

{#if app.single && !rows.length}
  <Empty icon="folder" title={T.categoriesEmpty} text={T.categoriesEmptyText} />
{:else}
  <ScopedLists
    {rows}
    title={T.allCategories}
    none={T.noOwnCategories}
    onadd={() => (editing = { shared: true })}
  >
    {#snippet list(rows)}
      <DataList
        {rows}
        label={T.name}
        name={(row) => row.name}
        columns={[
          { key: 'sites', label: T.sites },
          { key: 'tags', label: T.tags },
        ]}
        {menu}
      >
        {#snippet main(row)}<Item title={row.name} icon="folder" note={row.folder} />{/snippet}
        {#snippet cell(row, key)}
          {#if key === 'sites'}
            {#each row.sites as site (site)}<span class="tag">{siteLabel(site)}</span>{' '}{:else}
              <span class="tag">{T.allSites}</span>
            {/each}
          {:else if row.tags.length}<span class="sm mut">{row.tags.join(', ')}</span>{/if}
        {/snippet}
      </DataList>
    {/snippet}
  </ScopedLists>
{/if}
{#if editing}<CategoryDialog category={editing} onclose={() => (editing = null)} />{/if}
