<!-- Category chips with a way to create a new one on the spot. -->
<script lang="ts">
  import { api, type Category } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { T } from '../lib/i18n.svelte';
  import Icon from './Icon.svelte';

  let {
    categories,
    value = $bindable(),
    site,
  }: { categories: Category[]; value: number | null; site?: string } = $props();

  let creating = $state(false);
  let name = $state('');
  let added = $state<Category[]>([]);
  /** The caller may know the new one already, or never hear of it. */
  const all = $derived([
    ...categories,
    ...added.filter((one) => !categories.some((known) => known.id === one.id)),
  ]);

  async function create(event: SubmitEvent) {
    event.preventDefault();
    if (!name.trim()) return;
    await app.try(async () => {
      const sites = site && site !== 'generic' ? [site] : [];
      const { id } = await api<{ id: number }>('POST', '/categories', { name, sites });
      added.push({ id, name: name.trim(), folder: name.trim(), sites, tags: [], shared: false });
      app.categories = await api<Category[]>('GET', '/categories');
      value = id;
      creating = false;
      name = '';
    });
  }
</script>

<h3 style="margin-bottom:9px">{T.category}</h3>
<div class="chips">
  {#each all as category (category.id)}
    <button
      type="button"
      class="chip"
      aria-pressed={value === category.id}
      onclick={() => (value = category.id)}
    >
      {category.name}
    </button>
  {/each}
  <button type="button" class="chip" aria-pressed={value === null} onclick={() => (value = null)}>
    {T.noCategory}
  </button>
  {#if !creating}
    <button type="button" class="chip" onclick={() => (creating = true)}>
      <Icon name="plus" />{T.newCategory}
    </button>
  {/if}
</div>
{#if creating}
  <form class="flex" style="margin-top:10px;flex-wrap:nowrap" onsubmit={create}>
    <input
      class="in"
      placeholder={T.categoryName}
      aria-label={T.categoryName}
      bind:value={name}
      {@attach (input) => input.focus()}
    />
    <button class="b">{T.create}</button>
  </form>
{/if}
