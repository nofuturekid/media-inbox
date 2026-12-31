<script lang="ts">
  import Dialog from '../components/Dialog.svelte';
  import Field from '../components/Field.svelte';
  import Row from '../components/Row.svelte';
  import { api, type Folder, type FolderChange } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';

  let { folder, onclose }: { folder: Folder; onclose: () => void } = $props();

  // The dialog works on a copy.
  let draft = $state({
    name: folder.name,
    path: folder.path,
    tags: folder.tags.join(', '),
    nfo: folder.nfo,
    detailed_names: folder.detailed_names,
  });
  let error = $state('');

  const parentOf = (one: Folder) => app.folders.find((other) => other.id === one.parent);
  const parent = $derived(parentOf(folder));
  const main = $derived.by(() => {
    let one = folder;
    for (let above = parentOf(one); above; above = parentOf(one)) one = above;
    return one;
  });

  async function save() {
    try {
      const body: FolderChange = { ...draft, tags: draft.tags.split(',') };
      await api('PUT', `/folders/${folder.id}`, body);
      await app.loadFolders();
      app.say(T.saved);
      onclose();
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
  }
</script>

<Dialog title={T.editFolder} {error} {onclose} onsubmit={save}>
  <Field label={T.name}>
    <input class="in" required maxlength="80" bind:value={draft.name} />
  </Field>
  <Field label={T.folderOnDisk} help={parent ? T.below(parent.full_path) : T.belowDownloads}>
    <input class="in" autocapitalize="none" bind:value={draft.path} />
  </Field>
  <Field label={T.suggestForTags} help={T.suggestForTagsHelp}>
    <input class="in" autocapitalize="none" bind:value={draft.tags} />
  </Field>
  {#if parent}
    <p class="mut sm">{T.comesFrom(main.name, T[main.kind], main.nfo)}</p>
  {:else}
    {#if folder.kind !== 'audio'}
      <Row title={T.writeNfo} text={T.writeNfoHelp}>
        <input type="checkbox" class="sw" aria-label={T.writeNfo} bind:checked={draft.nfo} />
      </Row>
    {/if}
    {#if folder.kind === 'video'}
      <Row title={T.detailedNames} text={T.detailedNamesHelp}>
        <input
          type="checkbox"
          class="sw"
          aria-label={T.detailedNames}
          bind:checked={draft.detailed_names}
        />
      </Row>
    {/if}
  {/if}
  {#snippet footer()}
    <button class="b" type="button" onclick={onclose}>{T.cancel}</button>
    <button class="b p">{T.save}</button>
  {/snippet}
</Dialog>
