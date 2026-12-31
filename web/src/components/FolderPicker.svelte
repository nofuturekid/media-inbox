<!-- The folders of one type to choose from, with a way to create a new one on the spot. -->
<script lang="ts">
  import { tick } from 'svelte';
  import { api, type Folder, type Kind, type NewFolder } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { DEEPEST, MANY, mayChange, search, sections } from '../lib/folders';
  import { fromServer, T } from '../lib/i18n.svelte';
  import Field from './Field.svelte';
  import Icon from './Icon.svelte';
  import InsideSelect from './InsideSelect.svelte';
  import SearchField from './SearchField.svelte';

  let {
    folders = $bindable(),
    kind,
    value,
    hint,
    adding = $bindable(false),
    onchoose,
  }: {
    /** After a new folder, all of them are asked for again: it has its place in the order. */
    folders: Folder[];
    kind: Kind;
    value: number | null;
    /** Why one of them is suggested. */
    hint?: { folder: number; text: string };
    /** The form for a new folder is open. */
    adding?: boolean;
    onchoose: (folder: number) => void;
  } = $props();

  let searched = $state('');
  const all = $derived(folders.filter((folder) => folder.kind === kind));
  const shown = $derived(search(all, searched));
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

  /** Shows what is found from its beginning, wherever the list was scrolled to. */
  $effect(() => {
    if (searched) list?.scrollIntoView({ block: 'start' });
  });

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
      folders = app.folders;
      searched = '';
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

{#if all.length >= MANY}
  <div class="find"><SearchField label={T.searchFolders} bind:value={searched} /></div>
{/if}
<div class="dirs" bind:this={list} {@attach showChosen}>
  {#each sections(shown) as section (section.title)}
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
            <Icon name="folder" />
            <span>
              <span>{folder.name}</span>
              {#if hint?.text && hint.folder === folder.id}
                <small class="tag own">{hint.text}</small>
              {/if}
            </span>
          </button>
        {/each}
      </div>
    {/if}
  {/each}
  {#if !shown.length}<p class="mut" role="status">{T.nothingFound}</p>{/if}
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
{/if}
