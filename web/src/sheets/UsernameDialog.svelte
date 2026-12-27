<script lang="ts">
  import Dialog from '../components/Dialog.svelte';
  import Field from '../components/Field.svelte';
  import { api, type Me } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';

  let { onclose }: { onclose: () => void } = $props();

  let username = $state(app.me!.user.username);
  let error = $state('');

  async function save() {
    try {
      await api('PUT', '/me/username', { username });
      app.setMe(await api<Me>('GET', '/me'));
      await app.loadLibrary();
      app.say(T.saved);
      onclose();
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
  }
</script>

<Dialog title={T.changeUsername} {error} {onclose} onsubmit={save}>
  <Field
    label={T.username}
    help={app.isTaken(username, app.me!.user.id) ? T.usernameTaken : T.usernameHelp}
  >
    <input class="in" autocomplete="username" autocapitalize="none" bind:value={username} />
  </Field>
  {#snippet footer()}
    <button class="b" type="button" onclick={onclose}>{T.cancel}</button>
    <button class="b p">{T.save}</button>
  {/snippet}
</Dialog>
