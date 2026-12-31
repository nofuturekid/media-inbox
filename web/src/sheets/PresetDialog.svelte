<script lang="ts">
  import Dialog from '../components/Dialog.svelte';
  import Field from '../components/Field.svelte';
  import { api, type Kind, type Preset } from '../lib/api';
  import { app, kinds } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';
  import { automaticName, optionHint, optionLabel, optionsFor, optionValue } from '../lib/presets';

  let { preset, onclose }: { preset: Partial<Preset>; onclose: () => void } = $props();

  // The dialog works on a copy.
  let kind = $state<Kind>(preset.kind ?? 'audio');
  let chosen = $state<Record<string, string>>({ ...preset.options });
  /** Written by somebody. Without it, the name follows the choice. */
  let own = $state(preset.auto ? null : (preset.name ?? null));
  let error = $state('');

  const available = $derived(optionsFor(kind, chosen));
  const options = $derived(
    Object.fromEntries(
      available.map(([name, values]) => [name, chosen[name] ?? values[0]!]),
    ) as Record<string, string>,
  );
  const automatic = $derived(automaticName(kind, options));

  async function save() {
    try {
      // The server makes the name itself if there is none.
      const name = own?.trim() === automatic ? '' : (own?.trim() ?? '');
      if (preset.id) await api('PUT', `/presets/${preset.id}`, { name, options });
      else await api('POST', '/presets', { name, kind, options, shared: preset.shared });
      await app.loadLibrary();
      app.say(T.saved);
      onclose();
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
  }
</script>

<Dialog title={preset.id ? T.editPreset : T.newPreset} {error} {onclose} onsubmit={save}>
  <Field label={T.type}>
    <select
      class="in"
      disabled={Boolean(preset.id)}
      bind:value={
        () => kind,
        (value) => {
          kind = value;
          chosen = {};
        }
      }
    >
      {#each kinds as kind (kind)}<option value={kind}>{T[kind]}</option>{/each}
    </select>
  </Field>
  {#each available as [name, values] (kind + name)}
    <Field label={optionLabel(name)} help={optionHint(name, options[name]!, options)}>
      <select
        class="in"
        value={options[name]}
        onchange={(event) => (chosen[name] = event.currentTarget.value)}
      >
        {#each values as value (value)}<option {value}>{optionValue(name, value)}</option>{/each}
      </select>
    </Field>
  {/each}
  <Field label={T.presetName} help={T.presetNameHelp}>
    <input
      class="in"
      maxlength="80"
      value={own ?? automatic}
      oninput={(event) => (own = event.currentTarget.value)}
      onblur={() => {
        if (!own?.trim()) own = null;
      }}
    />
  </Field>
  {#if kind === 'video'}<p class="mut sm">{T.bestItHas}</p>{/if}
  {#snippet footer()}
    <button class="b" type="button" onclick={onclose}>{T.cancel}</button>
    <button class="b p">{T.save}</button>
  {/snippet}
</Dialog>
