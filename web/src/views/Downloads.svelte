<script lang="ts">
  import { app } from '../lib/app.svelte';
  import { T } from '../lib/i18n.svelte';
  import History from './History.svelte';
  import Queue from './Queue.svelte';
  import Statistics from './Statistics.svelte';

  const tabs = $derived([
    ['/downloads', T.active],
    ['/history', T.history],
    ['/statistics', T.statistics],
  ] as const);
</script>

<div class="head">
  <h1>{T.downloads}</h1>
  <div class="seg">
    {#each tabs as [path, label] (path)}
      <button aria-pressed={app.path === path} onclick={() => app.go(path)}>{label}</button>
    {/each}
  </div>
</div>
{#if app.path === '/history'}<History />{:else if app.path === '/statistics'}<Statistics
  />{:else}<Queue />{/if}
