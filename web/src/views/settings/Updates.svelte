<script lang="ts">
  import Icon from '../../components/Icon.svelte';
  import PageHead from '../../components/PageHead.svelte';
  import Row from '../../components/Row.svelte';
  import { api, type Settings, type YtDlp } from '../../lib/api';
  import { app } from '../../lib/app.svelte';
  import { fromServer, T } from '../../lib/i18n.svelte';

  let ytdlp = $state<YtDlp | null>(null);
  let busy = $state('');

  const load = async () => (ytdlp = await api<YtDlp>('GET', '/ytdlp'));
  void app.try(load);

  /** Run something that may take a while and show what is being worked on. */
  async function work(name: string, run: () => Promise<unknown>, success?: string) {
    busy = name;
    await app.try(async () => {
      try {
        await run();
      } finally {
        await load();
      }
    }, success);
    busy = '';
  }

  const save = (changes: Partial<Settings>) =>
    app.try(async () => {
      app.settings = await api<Settings>('PATCH', '/settings', changes);
      if (changes.ytdlp_channel) await work('ytdlp', () => api('POST', '/ytdlp/check'));
    });

  const check = () => work('check', () => api('POST', '/ytdlp/check'));
</script>

{#snippet checking()}<span class="st run"><Icon name="retry" />{T.checking}</span>{/snippet}

<PageHead title={T.updates} everyone>
  <button class="b" disabled={busy !== ''} onclick={check}>
    <Icon name="retry" />{busy === 'check' ? T.checking : T.lookForUpdates}
  </button>
</PageHead>
{#if ytdlp}
  <section>
    <Row
      title="yt-dlp"
      text={fromServer(ytdlp.error) ||
        (ytdlp.update_available
          ? T.versionNew(ytdlp.version, ytdlp.latest)
          : T.versionCurrent(ytdlp.version))}
    >
      {#if busy === 'ytdlp' || ytdlp.updating}{@render checking()}
      {:else if ytdlp.update_available}
        <button
          class="b p"
          onclick={() => work('ytdlp', () => api('POST', '/ytdlp/update'), T.ytdlpUpdated)}
        >
          {T.updateNow}
        </button>
      {:else if ytdlp.can_roll_back}
        <button
          class="b"
          onclick={() => work('ytdlp', () => api('POST', '/ytdlp/rollback'), T.ytdlpBack)}
        >
          {T.rollBack}
        </button>
      {/if}
    </Row>
    {#if app.settings}
      <Row title={T.autoUpdate} text={T.autoUpdateHelp}>
        <select
          class="in"
          aria-label={T.autoUpdate}
          value={app.settings.ytdlp_auto_update}
          onchange={(event) =>
            save({
              ytdlp_auto_update: event.currentTarget.value as Settings['ytdlp_auto_update'],
            })}
        >
          <option value="off">{T.never}</option>
          <option value="daily">{T.daily}</option>
          <option value="weekly">{T.weekly}</option>
        </select>
      </Row>
      <Row title={T.channel} text={T.channelHelp}>
        <select
          class="in"
          aria-label={T.channel}
          value={app.settings.ytdlp_channel}
          onchange={(event) =>
            save({ ytdlp_channel: event.currentTarget.value as Settings['ytdlp_channel'] })}
        >
          <option value="stable">{T.stable}</option>
          <option value="nightly">{T.nightly}</option>
        </select>
      </Row>
    {/if}
  </section>
{/if}
