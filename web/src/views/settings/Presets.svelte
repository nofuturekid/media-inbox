<script lang="ts">
  import DataList from '../../components/DataList.svelte';
  import Icon from '../../components/Icon.svelte';
  import Item from '../../components/Item.svelte';
  import PageHead from '../../components/PageHead.svelte';
  import Row from '../../components/Row.svelte';
  import ScopedLists from '../../components/ScopedLists.svelte';
  import { api, type Always, type Preset } from '../../lib/api';
  import { app, kinds } from '../../lib/app.svelte';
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

  const askAgain = (entry: Always) =>
    app.try(async () => {
      await api('DELETE', `/sites/always/${entry.key}`);
      await app.loadLibrary();
    }, T.asksAgain(entry.name));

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
<section>
  <h2>{T.myDefault}</h2>
  {#each kinds as kind (kind)}
    {const presets = $derived(app.presets.filter((preset) => preset.kind === kind))}
    {#if presets.length}
      <Row title={T.defaultFor[kind]}>
        <select
          class="in"
          aria-label={T.defaultFor[kind]}
          value={String(presets.find((preset) => preset.default)?.id)}
          onchange={(event) => change('POST', `/presets/${event.currentTarget.value}/default`)}
        >
          {#each presets as { id, name } (id)}<option value={String(id)}>{name}</option>{/each}
        </select>
      </Row>
    {/if}
  {/each}
</section>

<ScopedLists
  {rows}
  title={T.allPresets}
  none={T.noOwnPresets}
  onadd={() => (editing = { shared: true })}
>
  {#snippet list(rows)}
    <DataList {rows} label={T.name} name={(row) => row.name} {menu}>
      {#snippet main(row)}
        <Item
          title={row.name}
          icon={row.kind}
          note={[describeOptions(row.options), row.subfolder, row.preset.quick && T.ownButton]
            .filter(Boolean)
            .join(' · ')}
        />
      {/snippet}
    </DataList>
  {/snippet}
</ScopedLists>

<section class="sec">
  <h2>{T.alwaysTitle}</h2>
  {#each app.always as entry (entry.key)}
    <Row title={entry.name}>
      <button
        class="chip"
        aria-pressed="true"
        aria-label="{entry.name}: {T.askAgain}"
        onclick={() => askAgain(entry)}
      >
        {T.alwaysKind[entry.kind]}<Icon name="x" />
      </button>
    </Row>
  {:else}
    <p class="mut" style="margin-top:6px">{T.alwaysEmpty}</p>
  {/each}
</section>
{#if editing}<PresetDialog preset={editing} onclose={() => (editing = null)} />{/if}
