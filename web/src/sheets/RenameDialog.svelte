<script lang="ts">
  import Dialog from '../components/Dialog.svelte';
  import Field from '../components/Field.svelte';
  import { T } from '../lib/i18n.svelte';

  let {
    name,
    onsave,
    onclose,
  }: { name: string; onsave: (name: string) => Promise<unknown>; onclose: () => void } = $props();

  let draft = $state(name);
</script>

<Dialog
  title={T.rename}
  {onclose}
  onsubmit={async () => {
    await onsave(draft.trim());
    onclose();
  }}
>
  <Field label={T.deviceName}>
    <input class="in" required maxlength="60" bind:value={draft} />
  </Field>
  {#snippet footer()}
    <button class="b" type="button" onclick={onclose}>{T.cancel}</button>
    <button class="b p">{T.save}</button>
  {/snippet}
</Dialog>
