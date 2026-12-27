<script lang="ts">
  import DataList from '../../components/DataList.svelte';
  import Icon from '../../components/Icon.svelte';
  import Item from '../../components/Item.svelte';
  import PageHead from '../../components/PageHead.svelte';
  import { api, type Preset } from '../../lib/api';
  import { app } from '../../lib/app.svelte';
  import { T } from '../../lib/i18n.svelte';
  import type { MenuItem } from '../../lib/overlay.svelte';
  import { describeOptions } from '../../lib/presets';
  import PresetDialog from '../../sheets/PresetDialog.svelte';

  let editing = $state<Partial<Preset> | null>(null);

  const rows = $derived(
    app.presets.map((preset) => ({ ...preset, id: String(preset.id), preset })),
  );

  const change = (method: string, path: string) =>
    app.try(async () => {
      await api(method, path);
      await app.loadLibrary();
    });

  function menu({ preset }: (typeof rows)[number]): MenuItem[] {
    const items: MenuItem[] = [];
    const mine = !preset.shared || app.isAdmin;
    if (mine) items.push({ label: T.edit, icon: 'edit', run: () => (editing = preset) });
    if (!preset.default) {
      const run = () => change('POST', `/presets/${preset.id}/default`);
      items.push({ label: T.makeDefault, icon: 'ok', run });
    }
    const { name, kind, options, subfolder } = preset;
    items.push({
      label: T.makeCopy,
      icon: 'copy',
      run: () => (editing = { name, kind, options, subfolder }),
    });
    if (mine) {
      const run = () => change('DELETE', `/presets/${preset.id}`);
      items.push({ label: T.delete, icon: 'trash', danger: true, run });
    }
    return items;
  }
</script>

<PageHead title={T.presets} text={T.presetsIntro}>
  <button class="b p" onclick={() => (editing = {})}><Icon name="plus" />{T.newPreset}</button>
</PageHead>
<DataList
  {rows}
  label={T.name}
  name={(row) => row.name}
  columns={[
    { key: 'scope', label: T.appliesTo },
    { key: 'default', label: T.default },
  ]}
  {menu}
>
  {#snippet main(row)}
    <Item
      title={row.name}
      icon={row.kind}
      note={[describeOptions(row.options), row.subfolder].filter(Boolean).join(' · ')}
    />
  {/snippet}
  {#snippet cell(row, key)}
    {#if key === 'scope'}
      <span class="tag own">{row.shared ? T.forEveryone : T.onlyMe}</span>
    {:else if row.default}
      <span class="st done"><Icon name="ok" />{T.defaultFor[row.kind]}</span>
    {/if}
  {/snippet}
</DataList>
{#if editing}<PresetDialog preset={editing} onclose={() => (editing = null)} />{/if}
