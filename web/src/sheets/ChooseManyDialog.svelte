<!-- One decision for several links of the inbox. -->
<script lang="ts">
  import { untrack } from 'svelte';
  import CategoryPicker from '../components/CategoryPicker.svelte';
  import Dialog from '../components/Dialog.svelte';
  import Field from '../components/Field.svelte';
  import Icon from '../components/Icon.svelte';
  import { api, type InboxEntry, type Kind } from '../lib/api';
  import { app, kinds } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';

  let { entries, onclose }: { entries: InboxEntry[]; onclose: () => void } = $props();

  let category = $state<number | null>(null);
  let more = $state(false);
  let preset = $state<number | null>(null);
  let subfolder = $state('');
  let busy = $state(false);
  let error = $state('');

  const ids = untrack(() => new Set(entries.map((entry) => entry.id)));
  /** Taken from the inbox, so that links count as soon as they are read. */
  const waiting = $derived(app.inbox.filter((entry) => ids.has(entry.id)));
  /** A collection needs a choice of its own, and only a link that was read is known to be none. */
  const ready = $derived(waiting.filter((entry) => entry.read && !entry.overview && !entry.error));
  const left = $derived(waiting.length - ready.length);
  const offering = (kind: Kind) => ready.filter((entry) => entry.kinds.includes(kind));
  const offered = $derived(kinds.filter((kind) => offering(kind).length));

  const sites = $derived(new Set(entries.map((entry) => entry.site)));
  const categories = $derived(
    app.categories.filter(
      ({ sites: only }) => !only.length || [...sites].every((site) => only.includes(site)),
    ),
  );
  const presets = $derived(app.presets.filter((entry) => offered.includes(entry.kind)));
  /** The default presets already are behind the large buttons. */
  const quick = $derived(presets.filter((entry) => entry.quick && !entry.default));
  /** It already says what to download, so only one way to start is left. */
  const picked = $derived(presets.find((entry) => entry.id === preset));

  async function load(kind: Kind, presetId: number | null = null) {
    const chosen = offering(kind);
    busy = true;
    error = '';
    try {
      // The oldest first, as if they had been decided on one after the other.
      for (const { id, url, title, thumbnail } of chosen.toReversed()) {
        await api('POST', '/jobs', {
          url,
          title,
          thumbnail,
          kind,
          preset: presetId,
          category,
          // An empty field leaves the folder to the preset.
          subfolder: subfolder.trim() || null,
          inbox: id,
          again: true,
        });
      }
      app.say(T.startedMany(chosen.length), T.show, () => app.go('/downloads'));
      onclose();
    } catch (problem) {
      // What was queued has left the inbox, so another try only takes the rest.
      error = fromServer((problem as Error).message);
      await app.loadInbox().catch(() => {});
    }
    busy = false;
  }
</script>

<Dialog title={T.shareTitle} wide {error} {onclose}>
  <CategoryPicker
    {categories}
    site={sites.size === 1 ? entries[0]?.site : undefined}
    bind:value={category}
  />
  {#if more}
    <div style="margin-top:18px">
      <Field label={T.preset}>
        <select class="in" bind:value={preset} {@attach (select) => select.focus()}>
          <option value={null}>{T.myDefault}</option>
          {#each presets as entry (entry.id)}<option value={entry.id}>{entry.name}</option>{/each}
        </select>
      </Field>
      <Field label={T.extraFolder}>
        <input class="in" placeholder={picked?.subfolder || T.optional} bind:value={subfolder} />
      </Field>
    </div>
  {/if}
  {#if picked}
    <div class="kinds">
      <button class="last" disabled={busy} onclick={() => load(picked.kind, picked.id)}>
        <Icon name={picked.kind} />{T.kindLoad[picked.kind]}
        <small>{T.itemCount(offering(picked.kind).length)}</small>
      </button>
    </div>
  {:else if offered.length}
    <div class="kinds">
      {#each offered as kind (kind)}
        <button class={{ last: offered.length === 1 }} disabled={busy} onclick={() => load(kind)}>
          <Icon name={kind} />{T[kind]}
          <small>{T.itemCount(offering(kind).length)}</small>
        </button>
      {/each}
    </div>
  {/if}
  {#if !picked && quick.length}
    <div class="quick">
      {#each quick as entry (entry.id)}
        <button class="b" disabled={busy} onclick={() => load(entry.kind, entry.id)}>
          <Icon name={entry.kind} />{entry.name}
        </button>
      {/each}
    </div>
  {/if}
  {#if left}<p class="mut sm" style="margin:12px 0">{T.leftInInbox(left)}</p>{/if}
  {#if !more && offered.length}
    <button class="b w" onclick={() => (more = true)}>{T.more}</button>
  {/if}
</Dialog>
