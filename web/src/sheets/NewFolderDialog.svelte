<script lang="ts">
  import { untrack } from 'svelte';
  import Dialog from '../components/Dialog.svelte';
  import Field from '../components/Field.svelte';
  import InsideSelect from '../components/InsideSelect.svelte';
  import { api, type Folder, type Kind, type NewFolder } from '../lib/api';
  import { app, kinds } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';

  let {
    shared,
    inside = 0,
    oncreated,
    onclose,
  }: {
    shared: boolean;
    /** The folder it shall lie in; 0 for a main folder. */
    inside?: number;
    oncreated: (folder: Folder) => void;
    onclose: () => void;
  } = $props();

  let name = $state('');
  let parent = $state(untrack(() => inside));
  let kind = $state<Kind>('video');
  let error = $state('');

  async function create() {
    try {
      const body: NewFolder = parent ? { name, parent } : { name, parent: null, kind, shared };
      const { id } = await api<Folder>('POST', '/folders', body);
      await app.loadFolders();
      oncreated(app.folders.find((folder) => folder.id === id)!);
      app.say(T.created);
      onclose();
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
  }
</script>

<Dialog
  title={shared && !app.single ? T.newSharedFolder : T.newFolder}
  {error}
  {onclose}
  onsubmit={create}
>
  <Field label={T.name}>
    <input class="in" required maxlength="80" bind:value={name} />
  </Field>
  <InsideSelect {shared} bind:value={parent} />
  {#if !parent}
    <Field label={T.type}>
      <select class="in" bind:value={kind}>
        {#each kinds as kind (kind)}<option value={kind}>{T[kind]}</option>{/each}
      </select>
    </Field>
  {/if}
  {#snippet footer()}
    <button class="b" type="button" onclick={onclose}>{T.cancel}</button>
    <button class="b p">{T.create}</button>
  {/snippet}
</Dialog>
