<script lang="ts">
  import Dialog from '../components/Dialog.svelte';
  import { api, type Job } from '../lib/api';
  import { fromServer, T } from '../lib/i18n.svelte';

  let { job, onclose }: { job: Job; onclose: () => void } = $props();
</script>

<Dialog title={T.log} wide {onclose}>
  <p style="margin-bottom:12px"><b>{job.title || job.url}</b></p>
  {#if job.error}<p class="form-error">{fromServer(job.error)}</p>{/if}
  {#await api<{ log: string }>('GET', `/jobs/${job.id}/log`)}
    <p class="mut">{T.loading}</p>
  {:then { log }}
    {#if log}<div class="log">{log}</div>{:else}<p class="mut">{T.logEmpty}</p>{/if}
  {:catch error}
    <p class="form-error">{fromServer(error.message)}</p>
  {/await}
</Dialog>
