<script lang="ts">
  import { onDestroy } from 'svelte';
  import Dialog from '../components/Dialog.svelte';
  import { api, type Job } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';

  let { jobs, onclose }: { jobs: Job[]; onclose: () => void } = $props();

  let mode = $state<'entry' | 'files' | 'forget'>('entry');
  let error = $state('');
  let busy = $state(false);
  let count = $state(0);
  // Closing the dialog keeps what is not deleted yet.
  let closed = false;
  onDestroy(() => (closed = true));
  const options = $derived([
    ['entry', T.deleteEntry, T.deleteEntryHelp],
    ['files', T.deleteFiles, T.deleteFilesHelp],
    ['forget', T.deleteForget, T.deleteForgetHelp],
  ] as const);

  async function remove() {
    busy = true;
    error = '';
    count = 0;
    try {
      const query = { entry: '', files: '?files=true', forget: '?forget=true' }[mode];
      for (const job of jobs) {
        if (closed) break;
        await api('DELETE', `/jobs/${job.id}${query}`);
        count++;
      }
      if (!closed) {
        app.say(T.deleted);
        onclose();
      }
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
    busy = false;
    await app.try(() => app.loadQueue());
  }
</script>

<Dialog title={T.deleteTitle(jobs.length)} {error} {onclose}>
  {#each options as [value, title, help] (value)}
    <label class="opt">
      <input type="radio" name="mode" {value} disabled={busy} bind:group={mode} />
      <span>{title}<small>{help}</small></span>
    </label>
  {/each}
  {#snippet footer()}
    <button class="b" onclick={onclose}>{T.cancel}</button>
    <button class="b {mode === 'files' ? 'd' : 'p'}" disabled={busy} onclick={remove}>
      {#if busy}{T.deleting(count, jobs.length)}{:else}{mode === 'files'
          ? T.deleteFilesButton
          : T.delete}{/if}
    </button>
  {/snippet}
</Dialog>
