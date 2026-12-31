<!-- The folders of one type to choose from, with a way to create a new one on the spot. -->
<script lang="ts">
  import { tick } from 'svelte';
  import { api, type Folder, type Kind, type NewFolder } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { DEEPEST, mayChange, sections } from '../lib/folders';
  import { fromServer, T } from '../lib/i18n.svelte';
  import Field from './Field.svelte';
  import Icon from './Icon.svelte';
  import InsideSelect from './InsideSelect.svelte';

  let {
    folders,
    kind,
    value,
    hint,
    adding = $bindable(false),
    onchoose,
  }: {
    folders: Folder[];
    kind: Kind;
    value: number | null;
    /** Why one of them is suggested. */
    hint?: { folder: number; text: string };
    /** The form for a new folder is open. */
    adding?: boolean;
    onchoose: (folder: number) => void;
  } = $props();

  /** After a new folder, everything is asked for again: it has its place in the order. */
  let latest = $state<Folder[] | null>(null);
  const all = $derived((latest ?? folders).filter((folder) => folder.kind === kind));
  const chosen = $derived(all.find((folder) => folder.id === value));

  let name = $state('');
  let parent = $state(0);
  let error = $state('');
  let busy = $state(false);
  let list = $state<HTMLElement>();
  let addButton = $state<HTMLElement>();

  /** Puts the keyboard and the view where the choice is. */
  function showChosen(list: HTMLElement) {
    const button = list.querySelector<HTMLElement>('[aria-pressed=true]');
    button?.focus({ preventScroll: true });
    button?.scrollIntoView({ block: 'nearest' });
  }

  function add() {
    name = error = '';
    // Next to what is chosen, as far as this user may put something there.
    parent = chosen && mayChange(chosen) && chosen.depth < DEEPEST ? chosen.id : 0;
    adding = true;
  }

  function opened(form: HTMLElement) {
    form.lastElementChild?.scrollIntoView({ block: 'nearest' });
    form.addEventListener('keydown', (event) => {
      // The first press only closes this form; it must not close the dialog.
      if (event.key !== 'Escape') return;
      event.preventDefault();
      event.stopPropagation();
      void cancel();
    });
  }

  async function cancel() {
    adding = false;
    await tick();
    addButton?.focus();
  }

  async function create(event: SubmitEvent) {
    event.preventDefault();
    busy = true;
    error = '';
    try {
      const body: NewFolder = parent
        ? { name, parent }
        : { name, parent: null, kind, shared: app.single };
      const { id } = await api<Folder>('POST', '/folders', body);
      await app.loadFolders();
      latest = app.folders;
      onchoose(id);
      adding = false;
      await tick();
      if (list) showChosen(list);
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
    busy = false;
  }
</script>

<div class="dirs" bind:this={list} {@attach showChosen}>
  {#each sections(all) as section (section.title)}
    {#if section.folders.length}
      <div role="group" aria-label={section.title || T.folders}>
        {#if section.title}<h3>{section.title}</h3>{/if}
        {#each section.folders as folder (folder.id)}
          <button
            type="button"
            class={`in${folder.depth}`}
            aria-pressed={folder.id === value}
            onclick={() => onchoose(folder.id)}
          >
            <Icon name="folder" /><span>{folder.name}</span>
            {#if hint?.text && hint.folder === folder.id}
              <small class="tag own">{hint.text}</small>
            {/if}
          </button>
        {/each}
      </div>
    {/if}
  {/each}
</div>
{#if adding}
  <form class="new" aria-label={T.newFolder} onsubmit={create} {@attach opened}>
    <h3>{T.newFolder}</h3>
    {#if error}<p class="form-error" role="alert">{error}</p>{/if}
    <Field label={T.name}>
      <input
        class="in"
        required
        maxlength="80"
        bind:value={name}
        {@attach (input) => input.focus()}
      />
    </Field>
    <InsideSelect {kind} bind:value={parent} />
    <div class="flex" style="justify-content:flex-end">
      <button class="b" type="button" onclick={cancel}>{T.cancel}</button>
      <button class="b p" disabled={busy}>{T.create}</button>
    </div>
  </form>
{:else}
  <button class="b w" type="button" bind:this={addButton} onclick={add}>
    <Icon name="plus" />{T.newFolder}
  </button>
  {#if chosen}
    <div class="target">
      <Icon name="folder" />
      <div><span class="sm mut">{T.goesTo}</span><b>{chosen.full_path}/</b></div>
    </div>
  {/if}
{/if}
