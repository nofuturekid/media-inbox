<script lang="ts">
  import PageHead from '../../components/PageHead.svelte';
  import Row from '../../components/Row.svelte';
  import { api, type Me } from '../../lib/api';
  import { app } from '../../lib/app.svelte';
  import { T } from '../../lib/i18n.svelte';
  import LoginDialog from '../../sheets/LoginDialog.svelte';
  import ProviderDialog from '../../sheets/ProviderDialog.svelte';

  let turningOn = $state(false);
  let settingUp = $state(false);

  const me = $derived(app.me!);

  async function changeLogin(select: HTMLSelectElement) {
    const mode = select.value;
    select.value = me.login;
    if (mode === 'password' && me.login === 'off') turningOn = true;
    else if (mode !== me.login) {
      await app.try(async () => app.setMe(await api<Me>('PUT', '/login', { mode })));
    }
  }
</script>

<PageHead title={T.login} everyone />
<Row title={T.requirePassword} text={me.login === 'off' ? T.loginOff : T.loginPassword}>
  <select
    class="in"
    aria-label={T.requirePassword}
    value={me.login}
    onchange={(event) => changeLogin(event.currentTarget)}
  >
    <option value="off">{T.off}</option>
    <option value="password">{T.password}</option>
  </select>
</Row>
{#if !app.single}
  <Row title={T.provider} text={me.oidc ? T.providerOn(me.oidc) : T.providerOff}>
    <button class="b" onclick={() => (settingUp = true)}>
      {me.oidc ? T.change : T.setUp}
    </button>
  </Row>
{/if}

{#if turningOn}<LoginDialog onclose={() => (turningOn = false)} />{/if}
{#if settingUp}<ProviderDialog onclose={() => (settingUp = false)} />{/if}
