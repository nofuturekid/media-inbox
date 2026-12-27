<!-- Own entries and those for everyone in two sections; without sign-in there is only one list. -->
<script lang="ts" generics="R extends { shared: boolean }">
  import type { Snippet } from 'svelte';
  import { app } from '../lib/app.svelte';
  import { T } from '../lib/i18n.svelte';
  import Icon from './Icon.svelte';

  let {
    rows,
    title,
    none,
    list,
    onadd,
  }: {
    rows: R[];
    /** Heading of the single list. */
    title: string;
    /** Shown if a user has no own entries. */
    none: string;
    list: Snippet<[R[]]>;
    /** Creates an entry for everyone; only offered to administrators. */
    onadd: () => void;
  } = $props();

  const own = $derived(rows.filter((row) => !row.shared));
  const shared = $derived(rows.filter((row) => row.shared));
</script>

{#if app.single}
  <section class="sec">
    <h2>{title}</h2>
    {@render list(rows)}
  </section>
{:else}
  <section class="sec" aria-label={T.onlyMe}>
    <h2>{T.onlyMe}</h2>
    {#if own.length}{@render list(own)}{:else}<p class="mut">{none}</p>{/if}
  </section>
  <section class="sec" aria-label={T.forAll}>
    <div class="title">
      <h2>{T.forAll}</h2>
      {#if app.isAdmin}
        <button class="b" onclick={onadd}><Icon name="plus" />{T.addForAll}</button>
      {/if}
    </div>
    {#if shared.length}{@render list(shared)}{:else}<p class="mut">{T.nothingForAll}</p>{/if}
  </section>
{/if}

<style>
  .title {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 8px;
  }
</style>
