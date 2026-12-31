<script lang="ts">
  import Dialog from '../components/Dialog.svelte';
  import Field from '../components/Field.svelte';
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';

  let { onclose }: { onclose: () => void } = $props();

  let draft = $state({ url: '', ref: '', token: '' });
  let error = $state('');
  let busy = $state(false);

  async function add() {
    busy = true;
    try {
      await api('POST', '/packages', draft);
      app.say(T.saved);
      onclose();
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
    busy = false;
  }
</script>

<Dialog title={T.addPackage} {error} {onclose} onsubmit={add}>
  <div class="note">{T.sourceWarning}</div>
  <Field label={T.gitAddress}>
    <input class="in" required inputmode="url" placeholder="https://" bind:value={draft.url} />
  </Field>
  <Field label={T.branch}>
    <input class="in" placeholder={T.optional} bind:value={draft.ref} />
  </Field>
  <Field label={T.readKey}>
    <input
      class="in"
      type="password"
      autocomplete="off"
      placeholder={T.optional}
      bind:value={draft.token}
    />
  </Field>
  {#snippet footer()}
    <button class="b" type="button" onclick={onclose}>{T.cancel}</button>
    <button class="b p" disabled={busy}>{busy ? T.checking : T.add}</button>
  {/snippet}
</Dialog>
