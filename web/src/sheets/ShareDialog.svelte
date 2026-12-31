<script lang="ts">
  import Dialog from '../components/Dialog.svelte';
  import Icon from '../components/Icon.svelte';
  import { api, type Job } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { T } from '../lib/i18n.svelte';
  import type { What } from '../lib/offers';
  import { overlay } from '../lib/overlay.svelte';
  import ShareFlow from './ShareFlow.svelte';

  // Kept here, because the request is gone as soon as the dialog closes.
  const { url, inbox, ask } = overlay.share!;
  let heading = $state(T.shareTitle);
  let what = $state<What | null>(null);

  function done(text: string, job?: Job) {
    overlay.share = null;
    if (!job) return app.say(text, T.show, () => app.go('/downloads'));
    app.say(text, T.change, () => change(job));
  }

  /** Take the download back and ask what is wanted instead. */
  async function change(job: Job) {
    await app.try(async () => {
      await api('POST', `/jobs/${job.id}/cancel`);
      await api('DELETE', `/jobs/${job.id}`).catch(() => {});
      overlay.share = { url: job.url, ask: true };
    });
  }

  const keep = () => app.try(() => api('POST', '/inbox', { url }), T.keptInInbox);

  /** Closing means no. Whoever only slipped can still keep the link. */
  function close() {
    overlay.share = null;
    if (inbox === undefined) app.say(T.discarded, T.toInbox, keep);
  }

  async function later() {
    overlay.share = null;
    await keep();
  }
</script>

<Dialog title={heading} onclose={close}>
  <ShareFlow {url} {inbox} {ask} bind:heading bind:what ondone={done} />
  {#if inbox === undefined && !what}
    <button class="b w" style="margin-top:12px" onclick={later}>
      <Icon name="inbox" />{T.toInbox}
    </button>
  {/if}
</Dialog>
