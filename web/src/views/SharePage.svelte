<!-- Opened by the share menu of a phone and by the browser extension. -->
<script lang="ts">
  import Icon from '../components/Icon.svelte';
  import { api, type Job } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { T } from '../lib/i18n.svelte';
  import type { What } from '../lib/offers';
  import ShareFlow from '../sheets/ShareFlow.svelte';

  const query = new URLSearchParams(location.search);
  // Many apps put the link into the text, often together with a title.
  const shared = ['url', 'text', 'title'].map((name) => query.get(name) ?? '');
  const url = shared.map((text) => text.match(/https?:\/\/\S+/)?.[0]).find(Boolean) ?? '';
  /** What is left of a text without its link, for example "Title" of "Title: https://…". */
  const words = (text: string) =>
    text
      .replace(/https?:\/\/\S+/g, '')
      .trim()
      .split('\n')[0]!
      .replace(/[\s:|–-]+$/, '')
      .slice(0, 300);
  const title = words(query.get('title') ?? '') || words(query.get('text') ?? '');

  /** The extension says which version it is, because it cannot ask the server for its own. */
  const extension = query.get('extension')?.match(/^[\d.]{1,20}$/)?.[0];

  let message = $state('');
  let job = $state<Job>();
  let ask = $state(false);
  let heading = $state(T.shareTitle);
  let what = $state<What | null>(null);
  let closing = 0;

  function done(text: string, started?: Job) {
    message = text;
    job = started;
    // Works only in windows that were opened by a program, such as the extension.
    closing = window.setTimeout(() => window.close(), 2500);
  }

  async function change() {
    clearTimeout(closing);
    await app.try(async () => {
      await api('POST', `/jobs/${job!.id}/cancel`);
      await api('DELETE', `/jobs/${job!.id}`).catch(() => {});
    });
    ask = true;
    what = null;
    message = '';
  }

  function showQueue() {
    // Whoever wants to look at it needs the window.
    clearTimeout(closing);
    app.go('/downloads');
  }

  function cancel() {
    // Does nothing in a window the user opened; then the start page is a good place.
    window.close();
    app.go('/');
  }

  const keep = () =>
    app.try(async () => {
      await api('POST', '/inbox', { url, title });
      done(T.keptInInbox);
    });
</script>

<div class="page" style="max-width:640px">
  {#if message}
    <h1><Icon name="ok" /> {message}</h1>
    <p class="mut" style="margin-bottom:20px">{T.shareDone}</p>
    <div class="flex">
      {#if job}<button class="b" onclick={change}>{T.change}</button>{/if}
      <button class="b p" onclick={showQueue}>{T.toQueue}</button>
    </div>
  {:else if url}
    <h1>{heading}</h1>
    <ShareFlow {url} {title} {ask} bind:heading bind:what ondone={done} />
    {#if !what}
      <button class="b w" style="margin-top:12px" onclick={keep}>
        <Icon name="inbox" />{T.toInbox}
      </button>
      <button class="b w" style="margin-top:8px" onclick={cancel}>
        <Icon name="x" />{T.cancel}
      </button>
    {/if}
  {:else}
    <h1>{T.noLink}</h1>
    <button class="b p" onclick={() => app.go('/')}>{T.inbox}</button>
  {/if}
  {#if extension}
    <p class="mut sm" style="margin-top:20px;text-align:center">
      {T.extensionVersion(extension)} · {T.version(app.me!.version)}
    </p>
  {/if}
</div>
