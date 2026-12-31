<!-- My presets, or the shared ones for administrators. Without sign-in there is only one list. -->
<script lang="ts">
  import DataList from '../../components/DataList.svelte';
  import Icon from '../../components/Icon.svelte';
  import Item from '../../components/Item.svelte';
  import KindTag from '../../components/KindTag.svelte';
  import PageHead from '../../components/PageHead.svelte';
  import Row from '../../components/Row.svelte';
  import { api, type AlwaysChoice, type Preset } from '../../lib/api';
  import { app } from '../../lib/app.svelte';
  import { T } from '../../lib/i18n.svelte';
  import { describeOptions, presetName } from '../../lib/presets';
  import PresetDialog from '../../sheets/PresetDialog.svelte';

  /** Which of the two pages this is. */
  const shared = $derived(app.path === '/settings/shared-presets');

  let editing = $state<Partial<Preset> | null>(null);
  let always = $state<AlwaysChoice[]>([]);

  const rows = $derived(app.presets.map((preset) => ({ id: String(preset.id), preset })));
  type PresetRow = (typeof rows)[number];
  const listed = $derived(rows.filter(({ preset }) => app.single || preset.shared === shared));
  const others = $derived(rows.filter(({ preset }) => preset.shared));

  const nameOf = ({ preset }: PresetRow) => presetName(preset.kind, preset);

  const change = (success: string, method: string, path: string, body?: unknown) =>
    app.try(async () => {
      await api(method, path, body);
      await app.loadLibrary();
    }, success);

  const copy = ({ kind, options, name, auto }: Preset) =>
    change(T.presetCopied, 'POST', '/presets', {
      kind,
      options,
      name: auto ? '' : name,
      shared: false,
    });

  const loadAlways = async () => (always = await api<AlwaysChoice[]>('GET', '/always'));
  $effect(() => {
    if (!shared || app.single) void app.try(loadAlways);
  });

  const askAgain = ({ host }: AlwaysChoice) =>
    app.try(async () => {
      await api('DELETE', `/always/${encodeURIComponent(host)}`);
      await loadAlways();
    }, T.asksAgain(host));
</script>

{#snippet main(row: PresetRow)}
  <Item title={nameOf(row)} icon={row.preset.kind} note={describeOptions(row.preset.options)} />
{/snippet}
{#snippet cell({ preset }: PresetRow)}<KindTag kind={preset.kind} />{/snippet}

<PageHead
  title={app.single ? T.presets : shared ? T.sharedPresets : T.myPresets}
  text={shared ? T.sharedPresetsIntro : T.presetsIntro}
  everyone={shared}
>
  <button class="b p" onclick={() => (editing = { shared: shared || app.single })}>
    <Icon name="plus" />{shared ? T.newSharedPreset : T.newPreset}
  </button>
</PageHead>
<DataList
  rows={listed}
  fixed
  wide
  label={T.presetColumn}
  name={nameOf}
  columns={[{ key: 'kind', label: T.type }]}
  {main}
  {cell}
  menu={({ preset }) => [
    {
      label: T.delete,
      icon: 'trash',
      danger: true,
      run: () => change(T.deleted, 'DELETE', `/presets/${preset.id}`),
    },
  ]}
>
  {#snippet primary(row)}
    <button class="b" aria-label="{T.edit}: {nameOf(row)}" onclick={() => (editing = row.preset)}>
      {T.edit}
    </button>
  {/snippet}
  {#snippet empty()}<p class="mut">{T.noOwnPresets}</p>{/snippet}
</DataList>

{#if !shared && !app.single}
  <section class="sec" aria-label={T.sharedPresets}>
    <h2>{T.sharedPresets}</h2>
    <DataList
      rows={others}
      fixed
      wide
      label={T.presetColumn}
      name={nameOf}
      columns={[{ key: 'kind', label: T.type }]}
      {main}
      {cell}
    >
      {#snippet primary(row)}
        <button
          class="b"
          aria-label="{T.copyForMe}: {nameOf(row)}"
          onclick={() => copy(row.preset)}
        >
          <Icon name="copy" />{T.copyForMe}
        </button>
      {/snippet}
    </DataList>
  </section>
{/if}

{#if always.length}
  <section class="sec">
    <h2>{T.alwaysTitle}</h2>
    {#each always as entry (entry.host)}
      <Row
        title={entry.host}
        text="{T[entry.kind]} {presetName(entry.kind, entry.preset)} · {entry.folder.full_path}/"
      >
        <button class="b" aria-label="{entry.host}: {T.askAgain}" onclick={() => askAgain(entry)}>
          {T.askAgain}
        </button>
      </Row>
    {/each}
  </section>
{/if}
{#if editing}<PresetDialog preset={editing} onclose={() => (editing = null)} />{/if}
