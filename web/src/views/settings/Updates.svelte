<script lang="ts">
  import Icon from '../../components/Icon.svelte';
  import PageHead from '../../components/PageHead.svelte';
  import Row from '../../components/Row.svelte';
  import { api, type Package, type Settings, type YtDlp } from '../../lib/api';
  import { app } from '../../lib/app.svelte';
  import { fromServer, T } from '../../lib/i18n.svelte';
  import { overlay, type MenuItem } from '../../lib/overlay.svelte';
  import SourceDialog from '../../sheets/SourceDialog.svelte';

  let ytdlp = $state<YtDlp | null>(null);
  let packages = $state<Package[]>([]);
  let busy = $state('');
  let adding = $state(false);

  async function load() {
    [ytdlp, packages] = await Promise.all([
      api<YtDlp>('GET', '/ytdlp'),
      api<Package[]>('GET', '/packages'),
    ]);
  }
  void app.try(load);

  /** Run something that may take a while and show what is being worked on. */
  async function work(name: string, run: () => Promise<unknown>, success?: string) {
    busy = name;
    await app.try(async () => {
      try {
        await run();
      } finally {
        await load();
        await app.loadLibrary();
      }
    }, success);
    busy = '';
  }

  const save = (changes: Partial<Settings>) =>
    app.try(async () => {
      app.settings = await api<Settings>('PATCH', '/settings', changes);
      if (changes.ytdlp_channel) await work('ytdlp', () => api('POST', '/ytdlp/check'));
    });

  const check = () =>
    work('check', () =>
      Promise.all([api('POST', '/ytdlp/check'), api('POST', '/packages/reload')]),
    );

  function menu(entry: Package): MenuItem[] {
    const items: MenuItem[] = [];
    if (entry.can_roll_back) {
      const run = () =>
        work(entry.id, () => api('POST', `/packages/${entry.id}/rollback`), T.saved);
      items.push({ label: T.rollBack, icon: 'back', run });
    }
    if (!entry.local) {
      const run = () => work(entry.id, () => api('DELETE', `/packages/${entry.id}`), T.deleted);
      items.push({ label: T.remove, icon: 'trash', danger: true, run });
    }
    return items;
  }
</script>

{#snippet checking()}<span class="st run"><Icon name="retry" />{T.checking}</span>{/snippet}

<PageHead title={T.updates}>
  {#if app.isAdmin}
    <button class="b" disabled={busy !== ''} onclick={check}>
      <Icon name="retry" />{busy === 'check' ? T.checking : T.lookForUpdates}
    </button>
  {/if}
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
      {:else if app.isAdmin && ytdlp.update_available}
        <button
          class="b p"
          onclick={() => work('ytdlp', () => api('POST', '/ytdlp/update'), T.ytdlpUpdated)}
        >
          {T.updateNow}
        </button>
      {:else if app.isAdmin && ytdlp.can_roll_back}
        <button
          class="b"
          onclick={() => work('ytdlp', () => api('POST', '/ytdlp/rollback'), T.ytdlpBack)}
        >
          {T.rollBack}
        </button>
      {/if}
    </Row>
    {#if app.isAdmin && app.settings}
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

<section class="sec">
  <h2>{T.packages}</h2>
  {#each packages as entry (entry.id)}
    {const version = $derived(entry.version || entry.revision)}
    {const items = $derived(menu(entry))}
    <Row
      title={entry.name}
      text={entry.error ||
        (entry.check_error && `${T.checkFailed} ${entry.check_error}`) ||
        (entry.update_available
          ? T.versionUpdate(version)
          : [entry.local ? T.packageLocal : T.versionCurrent(version), entry.sites.join(', ')]
              .filter(Boolean)
              .join(' · '))}
    >
      {#if busy === entry.id}{@render checking()}
      {:else if app.isAdmin}
        {#if entry.update_available}
          <button
            class="b p"
            onclick={() =>
              work(entry.id, () => api('POST', `/packages/${entry.id}/update`), T.packageUpdated)}
          >
            {T.updateNow}
          </button>
        {/if}
        <input
          type="checkbox"
          class="sw"
          aria-label={T.siteActive(entry.name)}
          checked={entry.enabled}
          onchange={(event) => {
            const enabled = event.currentTarget.checked;
            void work(entry.id, () => api('PATCH', `/packages/${entry.id}`, { enabled }));
          }}
        />
        {#if items.length}
          <button
            class="b ico"
            aria-label={T.actionsFor(entry.name)}
            onclick={(event) => overlay.openMenu(event.currentTarget, items)}
          >
            <Icon name="more" />
          </button>
        {/if}
      {/if}
    </Row>
  {:else}
    <p class="mut" style="margin:6px 0">{T.packagesEmpty}</p>
  {/each}
  {#if app.isAdmin}
    <Row title={T.addSource} text={app.me?.login === 'off' ? T.addSourceNoLogin : T.addSourceHelp}>
      <button class="b" disabled={app.me?.login === 'off'} onclick={() => (adding = true)}>
        <Icon name="plus" />{T.add}
      </button>
    </Row>
  {/if}
</section>

{#if adding}
  <SourceDialog
    onclose={() => {
      adding = false;
      void app.try(async () => {
        await load();
        await app.loadLibrary();
      });
    }}
  />
{/if}
