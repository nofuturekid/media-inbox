<script lang="ts">
  import DataList from '../../components/DataList.svelte';
  import Empty from '../../components/Empty.svelte';
  import Icon from '../../components/Icon.svelte';
  import Item from '../../components/Item.svelte';
  import PageHead from '../../components/PageHead.svelte';
  import { api, type Package } from '../../lib/api';
  import { app } from '../../lib/app.svelte';
  import { host } from '../../lib/format';
  import { fromServer, T } from '../../lib/i18n.svelte';
  import type { MenuItem } from '../../lib/overlay.svelte';
  import SourceDialog from '../../sheets/SourceDialog.svelte';

  let packages = $state<Package[]>([]);
  let loaded = $state(false);
  /** The package that is being worked on, or "check" for all. */
  let busy = $state('');
  let adding = $state(false);

  const rows = $derived(packages.map((entry) => ({ id: entry.id, entry })));
  type Row = (typeof rows)[number];

  async function load() {
    packages = await api<Package[]>('GET', '/packages');
    loaded = true;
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
      }
    }, success);
    busy = '';
  }

  function menu({ entry }: Row): MenuItem[] {
    if (busy) return [];
    const path = `/packages/${entry.id}`;
    const items: MenuItem[] = [
      {
        label: entry.enabled ? T.disable : T.enable,
        icon: entry.enabled ? 'pause' : 'play',
        run: () => work(entry.id, () => api('PATCH', path, { enabled: !entry.enabled })),
      },
    ];
    if (entry.can_roll_back) {
      const run = () => work(entry.id, () => api('POST', `${path}/rollback`), T.saved);
      items.push({ label: T.rollBack, icon: 'back', run });
    }
    if (!entry.local) {
      const run = () => work(entry.id, () => api('DELETE', path), T.deleted);
      items.push({ label: T.remove, icon: 'trash', danger: true, run });
    }
    return items;
  }

  function note(entry: Package): string {
    if (entry.error) return fromServer(entry.error);
    if (entry.check_error) return `${T.checkFailed} ${fromServer(entry.check_error)}`;
    const version = entry.version || entry.revision;
    return entry.local ? T.versionLocal(version) : T.versionFrom(version, host(entry.url));
  }
</script>

<PageHead title={T.packages} text={T.packagesIntro} everyone />
{#if loaded}
  <DataList
    {rows}
    fixed
    wide
    label={T.packageColumn}
    name={(row) => row.entry.name}
    columns={[{ key: 'hosts', label: T.canRead }]}
    {menu}
  >
    {#snippet main({ entry })}<Item title={entry.name} icon="box" note={note(entry)} />{/snippet}
    {#snippet cell({ entry })}
      {#each entry.hosts as name (name)}<span class="tag">{name}</span>{' '}{/each}
    {/snippet}
    {#snippet primary({ entry })}
      {#if busy === entry.id}<span class="st run"><Icon name="retry" />{T.checking}</span>
      {:else if !entry.enabled}<span class="st cancel"><Icon name="pause" />{T.disabled}</span>
      {:else if entry.error}<span class="st error"><Icon name="warning" />{T.stateFailed}</span>
      {:else if entry.update_available}
        <button
          class="b p"
          disabled={busy !== ''}
          aria-label="{T.updateNow}: {entry.name}"
          onclick={() =>
            work(entry.id, () => api('POST', `/packages/${entry.id}/update`), T.packageUpdated)}
        >
          {T.updateNow}
        </button>
      {:else}<span class="st done"><Icon name="ok" />{T.upToDate}</span>{/if}
    {/snippet}
    {#snippet empty()}<Empty icon="box" title={T.noPackages} text={T.noPackagesText} />{/snippet}
  </DataList>
  <div class="flex" style="margin-top:18px">
    <button class="b" disabled={app.single} onclick={() => (adding = true)}>
      <Icon name="plus" />{T.addPackage}
    </button>
    {#if packages.length}
      <button
        class="b"
        disabled={busy !== ''}
        onclick={() => work('check', () => api('POST', '/packages/reload'))}
      >
        <Icon name="retry" />{busy === 'check' ? T.checking : T.lookForUpdates}
      </button>
    {/if}
    {#if app.single}<p class="mut sm">{T.addSourceNoLogin}</p>{/if}
  </div>
{/if}

{#if adding}
  <SourceDialog
    onclose={() => {
      adding = false;
      void app.try(load);
    }}
  />
{/if}
