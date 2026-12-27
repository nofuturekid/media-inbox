<script lang="ts">
  import Dialog from '../components/Dialog.svelte';
  import Field from '../components/Field.svelte';
  import Row from '../components/Row.svelte';
  import { api, type Site } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';

  let { site, onclose }: { site: Site; onclose: () => void } = $props();

  // The dialog works on a copy.
  let draft = $state({
    folder: site.folder,
    nfo: site.nfo,
    detailed_names: site.detailed_names,
  });
  let error = $state('');

  async function save() {
    try {
      await api('PATCH', `/sites/${site.id}`, draft);
      await app.loadLibrary();
      app.say(T.saved);
      onclose();
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
  }
</script>

<Dialog title={site.name} {error} {onclose} onsubmit={save}>
  <Field label={T.siteFolder} help={T.siteFolderHelp}>
    <input class="in" bind:value={draft.folder} />
  </Field>
  <Row title={T.siteNfo} text={T.siteNfoHelp}>
    <input type="checkbox" class="sw" aria-label={T.siteNfo} bind:checked={draft.nfo} />
  </Row>
  {#if site.kinds.includes('video')}
    <Row title={T.siteNames} text={T.siteNamesHelp}>
      <input
        type="checkbox"
        class="sw"
        aria-label={T.siteNames}
        bind:checked={draft.detailed_names}
      />
    </Row>
  {/if}
  {#snippet footer()}
    <button class="b" type="button" onclick={onclose}>{T.cancel}</button>
    <button class="b p">{T.save}</button>
  {/snippet}
</Dialog>
