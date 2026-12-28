<script lang="ts">
  import Dialog from '../components/Dialog.svelte';
  import Field from '../components/Field.svelte';
  import { api, type Kind, type Preset } from '../lib/api';
  import { app, kinds } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';
  import { optionLabel, optionValue } from '../lib/presets';

  let { preset, onclose }: { preset: Partial<Preset>; onclose: () => void } = $props();

  // The dialog works on a copy.
  let draft = $state({
    name: preset.name ?? '',
    kind: preset.kind ?? ('video' as Kind),
    options: { ...preset.options } as Record<string, string>,
    subfolder: preset.subfolder ?? '',
    quick: preset.quick ?? false,
    shared: preset.shared ?? false,
  });
  let error = $state('');
  const every = $derived(app.presetOptions[draft.kind] ?? {});
  /** Without the options that make no sense with the others, such as a bitrate for flac. */
  const available = $derived(
    Object.entries(every).filter(([name]) => {
      const [other, values] = app.onlyFor[draft.kind]?.[name] ?? [];
      return !other || values!.includes(draft.options[other] ?? every[other]![0]!);
    }),
  );

  async function save() {
    const options = Object.fromEntries(
      available.map(([name, values]) => [name, draft.options[name] ?? values[0]]),
    );
    try {
      const body = { ...draft, options };
      if (preset.id) await api('PUT', `/presets/${preset.id}`, body);
      else await api('POST', '/presets', body);
      await app.loadLibrary();
      app.say(T.saved);
      onclose();
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
  }
</script>

<Dialog title={preset.id ? T.editPreset : T.newPreset} {error} {onclose} onsubmit={save}>
  <Field label={T.name}><input class="in" maxlength="80" bind:value={draft.name} /></Field>
  <Field label={T.type}>
    <select class="in" disabled={Boolean(preset.id)} bind:value={draft.kind}>
      {#each kinds as kind (kind)}<option value={kind}>{T[kind]}</option>{/each}
    </select>
  </Field>
  {#each available as [name, values] (draft.kind + name)}
    <Field label={optionLabel(name)} help={name === 'bitrate' ? T.bitrateHelp : ''}>
      <select
        class="in"
        value={draft.options[name] ?? values[0]}
        onchange={(event) => (draft.options[name] = event.currentTarget.value)}
      >
        {#each values as value (value)}<option {value}>{optionValue(name, value)}</option>{/each}
      </select>
    </Field>
  {/each}
  <Field label={T.presetFolder} help={T.presetFolderHelp}>
    <input class="in" placeholder={T.optional} bind:value={draft.subfolder} />
  </Field>
  <label class="chk"><input type="checkbox" bind:checked={draft.quick} />{T.quickPreset}</label>
  {#if app.isAdmin && !app.single}
    <label class="chk">
      <input type="checkbox" bind:checked={draft.shared} />{T.shareWithAll}
    </label>
  {/if}
  {#snippet footer()}
    <button class="b" type="button" onclick={onclose}>{T.cancel}</button>
    <button class="b p">{T.save}</button>
  {/snippet}
</Dialog>
