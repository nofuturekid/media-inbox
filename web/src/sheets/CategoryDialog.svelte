<script lang="ts">
  import Dialog from '../components/Dialog.svelte';
  import Field from '../components/Field.svelte';
  import { api, type Category } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';

  let { category, onclose }: { category: Partial<Category>; onclose: () => void } = $props();

  // The dialog works on a copy.
  let draft = $state({
    name: category.name ?? '',
    folder: category.folder === category.name ? '' : (category.folder ?? ''),
    sites: [...(category.sites ?? [])],
    tags: (category.tags ?? []).join(', '),
    shared: category.shared ?? false,
  });
  let error = $state('');

  const toggle = (id: string) =>
    (draft.sites = draft.sites.includes(id)
      ? draft.sites.filter((site) => site !== id)
      : [...draft.sites, id]);

  async function save() {
    try {
      const body = { ...draft, tags: draft.tags.split(',') };
      if (category.id) await api('PUT', `/categories/${category.id}`, body);
      else await api('POST', '/categories', body);
      await app.loadLibrary();
      app.say(T.saved);
      onclose();
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
  }
</script>

<Dialog title={category.id ? T.editCategory : T.newCategoryTitle} {error} {onclose} onsubmit={save}>
  <Field label={T.name}><input class="in" maxlength="80" bind:value={draft.name} /></Field>
  <Field label={T.subfolder}>
    <input class="in" placeholder={draft.name || T.sameAsName} bind:value={draft.folder} />
  </Field>
  <h3 style="margin-bottom:9px">{T.offerFor}</h3>
  <div class="chips" style="margin-bottom:16px">
    <button
      type="button"
      class="chip"
      aria-pressed={!draft.sites.length}
      onclick={() => (draft.sites = [])}
    >
      {T.allSites}
    </button>
    {#each app.sites as site (site.id)}
      <button
        type="button"
        class="chip"
        aria-pressed={draft.sites.includes(site.id)}
        onclick={() => toggle(site.id)}
      >
        {site.name}
      </button>
    {/each}
  </div>
  <Field label={T.autoTags} help={T.autoTagsHelp}>
    <input class="in" placeholder={T.autoTagsExample} bind:value={draft.tags} />
  </Field>
  {#if app.isAdmin && app.several}
    <label class="chk">
      <input type="checkbox" bind:checked={draft.shared} />{T.shareWithAll}
    </label>
  {/if}
  {#snippet footer()}
    <button class="b" type="button" onclick={onclose}>{T.cancel}</button>
    <button class="b p">{T.save}</button>
  {/snippet}
</Dialog>
