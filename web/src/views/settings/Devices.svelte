<script lang="ts">
  import DataList from '../../components/DataList.svelte';
  import Empty from '../../components/Empty.svelte';
  import Icon from '../../components/Icon.svelte';
  import Item from '../../components/Item.svelte';
  import PageHead from '../../components/PageHead.svelte';
  import { api, type Device } from '../../lib/api';
  import { app } from '../../lib/app.svelte';
  import { ago } from '../../lib/format';
  import { T } from '../../lib/i18n.svelte';
  import type { MenuItem } from '../../lib/overlay.svelte';
  import ConnectDialog from '../../sheets/ConnectDialog.svelte';
  import RenameDialog from '../../sheets/RenameDialog.svelte';
  import TokenDialog from '../../sheets/TokenDialog.svelte';

  let devices = $state<Device[]>([]);
  let connecting = $state(false);
  let creating = $state(false);
  let renaming = $state<Device | null>(null);

  const rows = $derived(devices.map((device) => ({ ...device, id: String(device.id), device })));
  const load = async () => {
    devices = await api<Device[]>('GET', '/devices');
  };
  void app.try(load);

  const change = (device: Device, changes: Partial<Device>) =>
    app.try(async () => {
      await api('PATCH', `/devices/${device.id}`, changes);
      await load();
    });

  const remove = (devices: Device[], message: string) =>
    app.try(async () => {
      for (const device of devices) await api('DELETE', `/devices/${device.id}`);
      await load();
    }, message);

  async function signOut() {
    if (await app.try(() => api('POST', '/logout'))) app.stop();
  }

  function menu({ device }: (typeof rows)[number]): MenuItem[] {
    const items: MenuItem[] = [{ label: T.rename, icon: 'edit', run: () => (renaming = device) }];
    if (device.current) items.push({ label: T.signOut, icon: 'x', run: signOut });
    else {
      items.push(
        {
          label: device.scope === 'full' ? T.accessAdd : T.accessFull,
          icon: 'link',
          run: () => change(device, { scope: device.scope === 'full' ? 'add' : 'full' }),
        },
        {
          label: device.locked ? T.unlock : T.lock,
          icon: 'key',
          run: () => change(device, { locked: !device.locked }),
        },
        {
          label: T.remove,
          icon: 'trash',
          danger: true,
          run: () => remove([device], T.deleted),
        },
      );
    }
    return items;
  }
</script>

{#if app.me?.login === 'off'}
  <PageHead title={T.devices} />
  <Empty icon="phone" title={T.loginIsOff} text={T.loginIsOffText}>
    <button class="b" onclick={() => app.go('/settings/general')}>{T.turnOnLogin}</button>
  </Empty>
{:else}
  <PageHead title={T.devices} text={T.devicesIntro}>
    <button class="b p" onclick={() => (connecting = true)}>
      <Icon name="phone" />{T.connectPhone}
    </button>
  </PageHead>
  <DataList
    {rows}
    label={T.device}
    name={(row) => row.name}
    columns={[
      { key: 'access', label: T.access },
      { key: 'state', label: T.status },
    ]}
    {menu}
  >
    {#snippet main(row)}
      <Item
        title={row.name}
        icon={{ browser: 'globe', key: 'link', token: 'key' }[row.kind] as 'globe'}
        note={row.last_used_at ? T.lastUsed(ago(row.last_used_at)) : T.neverUsed}
      />
    {/snippet}
    {#snippet cell(row, key)}
      {#if key === 'access'}
        <span class="sm">{row.scope === 'full' ? T.accessFull : T.accessAdd}</span>
      {:else if row.current}<span class="tag own">{T.thisDevice}</span>
      {:else if row.locked}<span class="tag">{T.locked}</span>{/if}
    {/snippet}
  </DataList>
  <section class="sec flex">
    <button class="b" onclick={() => (creating = true)}><Icon name="key" />{T.newToken}</button>
    {#if devices.length > 1}
      <button
        class="b"
        onclick={() =>
          remove(
            devices.filter((device) => !device.current),
            T.othersOut,
          )}
      >
        {T.signOutOthers}
      </button>
    {/if}
  </section>
{/if}

{#if connecting}
  <ConnectDialog
    onclose={() => {
      connecting = false;
      void app.try(load);
    }}
  />
{/if}
{#if creating}
  <TokenDialog
    onclose={() => {
      creating = false;
      void app.try(load);
    }}
  />
{/if}
{#if renaming}
  <RenameDialog
    name={renaming.name}
    onclose={() => (renaming = null)}
    onsave={(name) => change(renaming!, { name })}
  />
{/if}
