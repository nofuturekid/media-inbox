<!-- Turns sign-in on: the current account gets a username and a password. -->
<script lang="ts">
  import Dialog from '../components/Dialog.svelte';
  import Field from '../components/Field.svelte';
  import NewPassword from '../components/NewPassword.svelte';
  import { api, type Me } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';

  let { onclose }: { onclose: () => void } = $props();

  let username = $state(app.me!.user.username);
  let password = $state('');
  let error = $state('');
  let problem = $state('');

  async function save() {
    if (problem) return (error = problem);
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
  <Field
    label={T.username}
    help={app.isTaken(username, app.me!.user.id) ? T.usernameTaken : T.usernameHelp}
  >
    <input class="in" autocomplete="username" bind:value={username} />
  </Field>
  <NewPassword bind:value={password} bind:problem />
  {#snippet footer()}
    <button class="b" type="button" onclick={onclose}>{T.cancel}</button>
    <button class="b p">{T.turnOnLogin}</button>
  {/snippet}
</Dialog>
