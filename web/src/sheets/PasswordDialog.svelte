<!-- Sensitive changes ask for the password again. -->
<script lang="ts">
  import Dialog from '../components/Dialog.svelte';
  import Field from '../components/Field.svelte';
  import { api } from '../lib/api';
  import { fromServer, T } from '../lib/i18n.svelte';

  let { ondone }: { ondone: (confirmed: boolean) => void } = $props();

  let password = $state('');
  let error = $state('');

  async function confirm() {
    try {
      await api('POST', '/confirm', { password });
      ondone(true);
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
  }
</script>

<Dialog title={T.confirmTitle} {error} onclose={() => ondone(false)} onsubmit={confirm}>
  <p class="mut" style="margin-bottom:14px">{T.confirmText}</p>
  <Field label={T.password}>
    <input class="in" type="password" autocomplete="current-password" bind:value={password} />
  </Field>
  {#snippet footer()}
    <button class="b" type="button" onclick={() => ondone(false)}>{T.cancel}</button>
    <button class="b p">{T.confirm}</button>
  {/snippet}
</Dialog>
