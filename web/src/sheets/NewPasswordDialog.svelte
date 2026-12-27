<script lang="ts">
  import Dialog from '../components/Dialog.svelte';
  import NewPassword from '../components/NewPassword.svelte';
  import PasswordField from '../components/PasswordField.svelte';
  import { api, type Me } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';

  let { onclose }: { onclose: () => void } = $props();

  let current = $state('');
  let next = $state('');
  let error = $state('');
  let problem = $state('');

  async function save() {
    if (problem) return (error = problem);
    try {
      if (app.me!.user.has_password) await api('POST', '/confirm', { password: current });
      await api('PUT', '/me/password', { password: current, new_password: next });
      app.setMe(await api<Me>('GET', '/me'));
      app.say(T.saved);
      onclose();
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
  }
</script>

<Dialog
  title={app.me!.user.has_password ? T.changePassword : T.setPassword}
  {error}
  {onclose}
  onsubmit={save}
>
  {#if app.me!.user.has_password}
    <PasswordField label={T.currentPassword} bind:value={current} />
  {/if}
  <NewPassword label={T.newPassword} bind:value={next} bind:problem />
  {#snippet footer()}
    <button class="b" type="button" onclick={onclose}>{T.cancel}</button>
    <button class="b p">{T.save}</button>
  {/snippet}
</Dialog>
