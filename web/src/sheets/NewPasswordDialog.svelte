<script lang="ts">
  import Dialog from '../components/Dialog.svelte';
  import Field from '../components/Field.svelte';
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';

  let { onclose }: { onclose: () => void } = $props();

  let current = $state('');
  let next = $state('');
  let error = $state('');

  async function save() {
    try {
      await api('POST', '/confirm', { password: current });
      await api('PUT', '/me/password', { password: current, new_password: next });
      app.say(T.saved);
      onclose();
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
  }
</script>

<Dialog title={T.changePassword} {error} {onclose} onsubmit={save}>
  <Field label={T.password}>
    <input class="in" type="password" autocomplete="current-password" bind:value={current} />
  </Field>
  <Field label={T.newPassword} help={T.passwordHelp}>
    <input class="in" type="password" autocomplete="new-password" bind:value={next} />
  </Field>
  {#snippet footer()}
    <button class="b" type="button" onclick={onclose}>{T.cancel}</button>
    <button class="b p">{T.save}</button>
  {/snippet}
</Dialog>
