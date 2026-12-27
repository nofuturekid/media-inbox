<script lang="ts">
  import Icon from '../components/Icon.svelte';
  import Field from '../components/Field.svelte';
  import { api, type Me } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { deviceName } from '../lib/device';
  import { fromServer, T } from '../lib/i18n.svelte';

  let name = $state('');
  let password = $state('');
  let error = $state(T.signInResult[app.signInResult] ?? '');
  app.signInResult = '';

  const login = api<{ oidc: string | null }>('GET', '/login');
  /** Come back to this page, for example to a link that was shared. */
  const target = encodeURIComponent(location.pathname + location.search);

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
  {#await login then { oidc }}
    {#if oidc}
      <p class="mut" style="text-align:center;margin:12px 0">{T.or}</p>
      <a class="b w" href="/api/oidc/start?target={target}">
        <Icon name="key" />{T.signInWith(oidc)}
      </a>
    {/if}
  {/await}
</form>
