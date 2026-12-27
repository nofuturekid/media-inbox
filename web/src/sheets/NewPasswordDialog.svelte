<script lang="ts">
  import Dialog from '../components/Dialog.svelte';
  import Field from '../components/Field.svelte';
  import { api, type Me } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';

  let { onclose }: { onclose: () => void } = $props();

  let current = $state('');
  let next = $state('');
  let error = $state('');

  async function save() {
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
    <Field label={T.password}>
      <input class="in" type="password" autocomplete="current-password" bind:value={current} />
    </Field>
  {/if}
  <Field label={T.newPassword} help={T.passwordHelp}>
    <input class="in" type="password" autocomplete="new-password" bind:value={next} />
  </Field>
  {#snippet footer()}
    <button class="b" type="button" onclick={onclose}>{T.cancel}</button>
    <button class="b p">{T.save}</button>
  {/snippet}
</Dialog>
