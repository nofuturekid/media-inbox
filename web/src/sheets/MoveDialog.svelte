<script lang="ts">
  import Dialog from '../components/Dialog.svelte';
  import FolderPicker from '../components/FolderPicker.svelte';
  import GoesTo from '../components/GoesTo.svelte';
  import { api, type Job } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';

  let { jobs, onclose }: { jobs: Job[]; onclose: () => void } = $props();

  let chosen = $state<number | null>(null);
  let adding = $state(false);
  let busy = $state(false);
  let error = $state('');
  /** Where all of them are now, if that is one folder. */
  const current = $derived(
    jobs.every((job) => job.folder_id === jobs[0]?.folder_id) ? (jobs[0]?.folder_id ?? null) : null,
  );
  const folder = $derived(chosen ?? current);
  const target = $derived(app.folders.find((one) => one.id === folder));
  const oneType = $derived(jobs.every((job) => job.kind === jobs[0]?.kind));

  async function save() {
    busy = true;
    try {
      await api('PATCH', '/jobs/folder', { jobs: jobs.map((job) => job.id), folder });
      app.historyVersion++;
      app.say(T.saved);
      onclose();
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
    busy = false;
  }
</script>

<Dialog title={T.changeFolder} {error} {onclose}>
  {#if oneType && jobs[0]}
    <p class="mut" style="margin-bottom:14px">{T.moveHelp}</p>
    <FolderPicker
      folders={app.folders}
      kind={jobs[0].kind}
      value={folder}
      bind:adding
      onchoose={(id) => (chosen = id)}
    />
  {:else}
    <p>{T.moveOneType}</p>
  {/if}
  {#snippet footer()}
    {#if target && !adding && oneType}<GoesTo folder={target} />{/if}
    <button class="b" onclick={onclose}>{T.cancel}</button>
    <button class="b p" disabled={!oneType || folder === null || adding || busy} onclick={save}>
      {T.change}
    </button>
  {/snippet}
</Dialog>
