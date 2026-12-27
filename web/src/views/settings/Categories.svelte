<script lang="ts">
  import DataList from '../../components/DataList.svelte';
  import Empty from '../../components/Empty.svelte';
  import Icon from '../../components/Icon.svelte';
  import Item from '../../components/Item.svelte';
  import PageHead from '../../components/PageHead.svelte';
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
<DataList
  {rows}
  label={T.name}
  name={(row) => row.name}
  columns={[
    { key: 'sites', label: T.sites },
    { key: 'tags', label: T.tags },
    { key: 'scope', label: T.appliesTo },
  ]}
  {menu}
>
  {#snippet main(row)}<Item title={row.name} icon="folder" note={row.folder} />{/snippet}
  {#snippet cell(row, key)}
    {#if key === 'sites'}
      {#each row.sites as site (site)}<span class="tag">{siteLabel(site)}</span>{' '}{:else}
        <span class="tag">{T.allSites}</span>
      {/each}
    {:else if key === 'tags'}
      {#if row.tags.length}<span class="sm mut">{row.tags.join(', ')}</span>{/if}
    {:else}<span class="tag own">{row.shared ? T.forEveryone : T.onlyMe}</span>{/if}
  {/snippet}
  {#snippet empty()}
    <Empty icon="folder" title={T.categoriesEmpty} text={T.categoriesEmptyText} />
  {/snippet}
</DataList>
{#if editing}<CategoryDialog category={editing} onclose={() => (editing = null)} />{/if}
