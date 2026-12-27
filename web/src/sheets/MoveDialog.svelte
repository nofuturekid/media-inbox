<script lang="ts">
  import CategoryPicker from '../components/CategoryPicker.svelte';
  import Dialog from '../components/Dialog.svelte';
  import { api, type Job } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';

  let { jobs, onclose }: { jobs: Job[]; onclose: () => void } = $props();

  let category = $state<number | null>(jobs[0]?.category_id ?? null);
  let error = $state('');
  const sites = $derived(new Set(jobs.map((job) => job.site_id)));
  const offered = $derived(
    app.categories.filter(
      ({ sites: only }) => !only.length || [...sites].every((site) => only.includes(site)),
    ),
  );

  async function save() {
    try {
      await api('PATCH', '/jobs/category', { jobs: jobs.map((job) => job.id), category });
      app.historyVersion++;
      app.say(T.saved);
      onclose();
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
  }
</script>

<Dialog title={T.moveTitle} {error} {onclose}>
  <p class="mut" style="margin-bottom:14px">{T.moveHelp}</p>
  <CategoryPicker
    categories={offered}
    site={sites.size === 1 ? jobs[0]?.site_id : undefined}
    bind:value={category}
  />
  {#snippet footer()}
    <button class="b" onclick={onclose}>{T.cancel}</button>
    <button class="b p" onclick={save}>{T.change}</button>
  {/snippet}
</Dialog>
