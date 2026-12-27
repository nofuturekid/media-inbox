<script lang="ts">
  import Field from '../components/Field.svelte';
  import { api, type Me } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { deviceName } from '../lib/device';
  import { fromServer, T } from '../lib/i18n.svelte';

  let name = $state('');
  let password = $state('');
  let error = $state('');

  async function signIn(event: SubmitEvent) {
    event.preventDefault();
    try {
      await api<Me>('POST', '/login', { name, password, device: deviceName() });
      await app.start();
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
  }
</script>

<form class="page" onsubmit={signIn}>
  <img class="logo" src="/icon-192.png" alt="" />
  <h1>Media Inbox</h1>
  {#if error}<p class="form-error" role="alert">{error}</p>{/if}
  <Field label={T.name}>
    <input class="in" autocomplete="username" autocapitalize="none" bind:value={name} />
  </Field>
  <Field label={T.password}>
    <input class="in" type="password" autocomplete="current-password" bind:value={password} />
  </Field>
  <button class="b p w">{T.signIn}</button>
</form>
