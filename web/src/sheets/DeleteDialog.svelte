<script lang="ts">
  import Dialog from '../components/Dialog.svelte';
  import { api, type Job } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';

  let { jobs, onclose }: { jobs: Job[]; onclose: () => void } = $props();

  let mode = $state<'entry' | 'files' | 'forget'>('entry');
  let error = $state('');
  const options = $derived([
    ['entry', T.deleteEntry, T.deleteEntryHelp],
    ['files', T.deleteFiles, T.deleteFilesHelp],
    ['forget', T.deleteForget, T.deleteForgetHelp],
  ] as const);

  async function remove() {
    try {
      const query = { entry: '', files: '?files=true', forget: '?forget=true' }[mode];
      for (const job of jobs) await api('DELETE', `/jobs/${job.id}${query}`);
      app.say(T.deleted);
      onclose();
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
    await app.try(() => app.loadQueue());
  }
</script>

<Dialog title={T.deleteTitle(jobs.length)} {error} {onclose}>
  {#each options as [value, title, help] (value)}
    <label class="opt">
      <input type="radio" name="mode" {value} bind:group={mode} />
      <span>{title}<small>{help}</small></span>
    </label>
  {/each}
  {#snippet footer()}
    <button class="b" onclick={onclose}>{T.cancel}</button>
    <button class="b {mode === 'files' ? 'd' : 'p'}" onclick={remove}>
      {mode === 'files' ? T.deleteFilesButton : T.delete}
    </button>
  {/snippet}
</Dialog>
