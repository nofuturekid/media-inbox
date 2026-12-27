<script lang="ts">
  import AppearanceRows from '../../components/AppearanceRows.svelte';
  import PageHead from '../../components/PageHead.svelte';
  import Row from '../../components/Row.svelte';
  import { api, type Settings } from '../../lib/api';
  import { app, kinds } from '../../lib/app.svelte';
  import { T } from '../../lib/i18n.svelte';

  const settings = $derived(app.settings);

  const save = (changes: Partial<Settings>) =>
    app.try(async () => {
      try {
        app.settings = await api<Settings>('PATCH', '/settings', changes);
      } finally {
        // Show the stored value again if the new one was refused.
        app.settings = { ...app.settings! };
      }
    });
</script>

<PageHead title={T.general} everyone />
<!-- Without sign-in there is only one person, and no page for their own settings. -->
{#if app.single}<AppearanceRows />{/if}
{#if settings}
  {#each ['parallel', 'conversions'] as const as name (name)}
    <Row title={T[name]} text={name === 'conversions' ? T.conversionsHelp : undefined}>
      <select
        class="in"
        aria-label={T[name]}
        value={String(settings[name])}
        onchange={(event) => save({ [name]: Number(event.currentTarget.value) })}
      >
        {#each { length: 10 } as _, index (index)}<option value={String(index + 1)}>
            {index + 1}
          </option>{/each}
      </select>
    </Row>
  {/each}
  {#each kinds as kind (kind)}
    <Row title={T.folderFor[kind]}>
      <div style="flex:0 1 220px">
        <input
          class="in"
          aria-label={T.folderFor[kind]}
          value={settings[`folder_${kind}`]}
          onchange={(event) => save({ [`folder_${kind}`]: event.currentTarget.value })}
        />
      </div>
    </Row>
  {/each}
  <Row title={T.keepHistory} text={T.keepHistoryHelp}>
    <select
      class="in"
      aria-label={T.keepHistory}
      value={String(settings.history_days)}
      onchange={(event) => save({ history_days: Number(event.currentTarget.value) })}
    >
      {#each [30, 90, 365] as days (days)}
        <option value={String(days)}>{T.daysCount(days)}</option>
      {/each}
      <option value="0">{T.forever}</option>
    </select>
  </Row>
  {#if app.several}
    <Row title={T.visibility}>
      <select
        class="in"
        aria-label={T.visibility}
        value={settings.visibility}
        onchange={(event) =>
          save({ visibility: event.currentTarget.value as Settings['visibility'] })}
      >
        <option value="all">{T.seeAll}</option>
        <option value="own">{T.seeOwn}</option>
      </select>
    </Row>
  {/if}
{/if}
