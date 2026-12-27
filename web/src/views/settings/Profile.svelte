<script lang="ts">
  import PageHead from '../../components/PageHead.svelte';
  import Row from '../../components/Row.svelte';
  import { api, type Me, type User } from '../../lib/api';
  import { app } from '../../lib/app.svelte';
  import { T } from '../../lib/i18n.svelte';
  import NewPasswordDialog from '../../sheets/NewPasswordDialog.svelte';
  import UsernameDialog from '../../sheets/UsernameDialog.svelte';

  let changingPassword = $state(false);
  let changingName = $state(false);

  const me = $derived(app.me!);
  const saveMe = (changes: Partial<User>) => app.try(() => app.changeMe(changes));

  const link = () =>
    app.try(async () => {
      const body = { target: '/settings/profile' };
      location.assign((await api<{ url: string }>('POST', '/oidc/link', body)).url);
    });
  const unlink = () =>
    app.try(async () => {
      await api('DELETE', '/oidc/link');
      app.setMe(await api<Me>('GET', '/me'));
    }, T.saved);
</script>

<PageHead title={T.profile} />
{#if me.oidc && !me.user.has_password}
  <div class="note flex">
    <span style="flex:1 1 220px">{T.noPassword(me.oidc)}</span>
    <button class="b" onclick={() => (changingPassword = true)}>{T.setPassword}</button>
  </div>
{/if}
<Row title={T.displayName} text={T.displayNameHelp}>
  <div style="flex:0 1 220px">
    <input
      class="in"
      maxlength="60"
      aria-label={T.displayName}
      placeholder={me.user.username}
      value={me.user.display_name}
      onchange={(event) => saveMe({ display_name: event.currentTarget.value })}
    />
  </div>
</Row>
<Row title={T.username} text={me.user.username}>
  <button class="b" onclick={() => (changingName = true)}>{T.changeUsername}</button>
</Row>
<Row title={T.password}>
  <button class="b" onclick={() => (changingPassword = true)}>
    {me.user.has_password ? T.changePassword : T.setPassword}
  </button>
</Row>
{#if me.oidc}
  <Row title={me.oidc} text={me.linked ? T.linked : T.notLinked}>
    {#if !me.linked}<button class="b" onclick={link}>{T.linkAccount}</button>
    {:else if me.user.has_password}
      <button class="b" onclick={unlink}>{T.unlinkAccount}</button>
    {/if}
  </Row>
{/if}

{#if changingPassword}<NewPasswordDialog onclose={() => (changingPassword = false)} />{/if}
{#if changingName}<UsernameDialog onclose={() => (changingName = false)} />{/if}
