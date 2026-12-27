<!-- Turns sign-in on: the current account gets a username and a password. -->
<script lang="ts">
  import Dialog from '../components/Dialog.svelte';
  import Field from '../components/Field.svelte';
  import { api, type Me } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';

  let { onclose }: { onclose: () => void } = $props();

  let username = $state(app.me!.user.username);
  let password = $state('');
  let error = $state('');

  async function save() {
    try {
      app.setMe(await api<Me>('PUT', '/login', { mode: 'password', username, password }));
      await app.loadLibrary();
      app.say(T.saved);
      onclose();
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
  }
</script>

<Dialog title={T.turnOnLogin} {error} {onclose} onsubmit={save}>
  <p class="mut" style="margin-bottom:14px">{T.turnOnLoginText}</p>
  <Field label={T.username} help={T.usernameHelp}>
    <input class="in" autocomplete="username" bind:value={username} />
  </Field>
  <Field label={T.password} help={T.passwordHelp}>
    <input class="in" type="password" autocomplete="new-password" bind:value={password} />
  </Field>
  {#snippet footer()}
    <button class="b" type="button" onclick={onclose}>{T.cancel}</button>
    <button class="b p">{T.turnOnLogin}</button>
  {/snippet}
</Dialog>
