<!-- Where a new folder lies: in one that may be changed, or in none as a main folder. -->
<script lang="ts">
  import type { Kind } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { DEEPEST, mayChange, sections } from '../lib/folders';
  import { T } from '../lib/i18n.svelte';
  import Field from './Field.svelte';

  let {
    value = $bindable(),
    kind,
    shared,
  }: {
    /** 0 for none. */
    value: number;
    /** Only folders of this type. */
    kind?: Kind;
    /** Only shared folders, or only own ones. */
    shared?: boolean;
  } = $props();

  const groups = $derived(
    sections(app.folders).map(({ folders, ...rest }) => ({
      ...rest,
      folders: folders.filter(
        (one) => (!kind || one.kind === kind) && one.depth < DEEPEST && mayChange(one),
      ),
      // While loading, a new main folder is one's own.
      main: app.single || (shared === undefined ? !rest.shared : rest.shared === shared),
    })),
  );
</script>

{#snippet options(group: (typeof groups)[number])}
  {#if group.main}<option value={0}>{kind ? T.newMainFolder : T.mainFolder}</option>{/if}
  {#each group.folders as folder (folder.id)}
    <option value={folder.id}>{'\u2003'.repeat(folder.depth)}{folder.name}</option>
  {/each}
{/snippet}

<Field label={T.inside}>
  <select class="in" bind:value>
    {#each groups as group (group.title)}
      {#if app.single}{@render options(group)}
      {:else if group.main || (shared === undefined && group.folders.length)}
        <optgroup label={group.title}>{@render options(group)}</optgroup>
      {/if}
    {/each}
  </select>
</Field>
