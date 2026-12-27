<script lang="ts">
  import PageHead from '../../components/PageHead.svelte';
  import Row from '../../components/Row.svelte';
  import { api, type Me, type Settings, type User } from '../../lib/api';
  import { app, kinds } from '../../lib/app.svelte';
  import { T } from '../../lib/i18n.svelte';
  import LoginDialog from '../../sheets/LoginDialog.svelte';
  import NewPasswordDialog from '../../sheets/NewPasswordDialog.svelte';
  import ProviderDialog from '../../sheets/ProviderDialog.svelte';
  import UsernameDialog from '../../sheets/UsernameDialog.svelte';

  let turningOn = $state(false);
  let changingPassword = $state(false);
  let settingUp = $state(false);
  let changingName = $state(false);

  const me = $derived(app.me!);
  const settings = $derived(app.settings);

  const saveMe = (changes: Partial<User>) => app.try(() => app.changeMe(changes));
  const save = (changes: Partial<Settings>) =>
    app.try(async () => {
      try {
        app.settings = await api<Settings>('PATCH', '/settings', changes);
      } finally {
        // Show the stored value again if the new one was refused.
        app.settings = { ...app.settings! };
      }
    });

  const setDefault = (id: string) =>
    app.try(async () => {
      await api('POST', `/presets/${id}/default`);
      await app.loadLibrary();
    });

  const link = () =>
    app.try(async () => {
      const body = { target: '/settings/general' };
      location.assign((await api<{ url: string }>('POST', '/oidc/link', body)).url);
    });
  const unlink = () =>
    app.try(async () => {
      await api('DELETE', '/oidc/link');
      app.setMe(await api<Me>('GET', '/me'));
    }, T.saved);

  async function changeLogin(select: HTMLSelectElement) {
    const mode = select.value;
    select.value = me.login;
    if (mode === 'password' && me.login === 'off') turningOn = true;
    else if (mode !== me.login) {
      await app.try(async () => app.setMe(await api<Me>('PUT', '/login', { mode })));
    }
  }
</script>

<PageHead title={T.general} />
{#if me.oidc && me.login !== 'off' && !me.user.has_password}
  <div class="note flex">
    <span style="flex:1 1 220px">{T.noPassword(me.oidc)}</span>
    <button class="b" onclick={() => (changingPassword = true)}>{T.setPassword}</button>
  </div>
{/if}
<section>
  <h2>{T.forMe}</h2>
  {#each kinds as kind (kind)}
    {const presets = $derived(app.presets.filter((preset) => preset.kind === kind))}
    {#if presets.length}
      <Row title={T.defaultFor[kind]}>
        <select
          class="in"
          aria-label={T.defaultFor[kind]}
          value={String(presets.find((preset) => preset.default)?.id)}
          onchange={(event) => setDefault(event.currentTarget.value)}
        >
          {#each presets as { id, name } (id)}<option value={String(id)}>{name}</option>{/each}
        </select>
      </Row>
    {/if}
  {/each}
  <Row title={T.ownFolder} text={T.ownFolderHelp}>
    <div style="flex:0 1 220px">
      <input
        class="in"
        aria-label={T.ownFolder}
        value={me.user.folder}
        onchange={(event) => saveMe({ folder: event.currentTarget.value })}
      />
    </div>
  </Row>
  <Row title={T.language}>
    <select
      class="in"
      aria-label={T.language}
      value={me.user.language}
      onchange={(event) => saveMe({ language: event.currentTarget.value as User['language'] })}
    >
      <option value="auto">{T.likeDevice}</option>
      <option value="de">Deutsch</option>
      <option value="en">English</option>
    </select>
  </Row>
  <Row title={T.appearance}>
    <select
      class="in"
      aria-label={T.appearance}
      value={me.user.theme}
      onchange={(event) => saveMe({ theme: event.currentTarget.value as User['theme'] })}
    >
      <option value="auto">{T.likeDevice}</option>
      <option value="light">{T.light}</option>
      <option value="dark">{T.dark}</option>
    </select>
  </Row>
  {#if me.login !== 'off'}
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
  {/if}
</section>

{#if app.isAdmin && settings}
  <section class="sec">
    <h2>{T.forAll}</h2>
    <Row title={T.login} text={me.login === 'off' ? T.loginOff : T.loginPassword}>
      <select
        class="in"
        aria-label={T.login}
        value={me.login}
        onchange={(event) => changeLogin(event.currentTarget)}
      >
        <option value="off">{T.off}</option>
        <option value="password">{T.password}</option>
      </select>
    </Row>
    {#if me.login !== 'off'}
      <Row title={T.provider} text={me.oidc ? T.providerOn(me.oidc) : T.providerOff}>
        <button class="b" onclick={() => (settingUp = true)}>
          {me.oidc ? T.change : T.setUp}
        </button>
      </Row>
    {/if}
    <Row title={T.parallel}>
      <select
        class="in"
        aria-label={T.parallel}
        value={String(settings.parallel)}
        onchange={(event) => save({ parallel: Number(event.currentTarget.value) })}
      >
        {#each { length: 10 } as _, index (index)}<option value={String(index + 1)}>
            {index + 1}
          </option>{/each}
      </select>
    </Row>
    {#each kinds as kind (kind)}
      <Row title={T.folderFor[kind]}>
        <div style="flex:0 1 220px">
          <input
            class="in"
            aria-label={T.folderFor[kind]}
            value={settings[`folder_${kind}`]}
            onchange={(event) => save({ [`folder_${kind}`]: event.currentTarget.value })}
          />
        </div>
      </Row>
    {/each}
    <Row title={T.keepHistory} text={T.keepHistoryHelp}>
      <select
        class="in"
        aria-label={T.keepHistory}
        value={String(settings.history_days)}
        onchange={(event) => save({ history_days: Number(event.currentTarget.value) })}
      >
        {#each [30, 90, 365] as days (days)}
          <option value={String(days)}>{T.daysCount(days)}</option>
        {/each}
        <option value="0">{T.forever}</option>
      </select>
    </Row>
    {#if app.several}
      <Row title={T.visibility}>
        <select
          class="in"
          aria-label={T.visibility}
          value={settings.visibility}
          onchange={(event) =>
            save({ visibility: event.currentTarget.value as Settings['visibility'] })}
        >
          <option value="all">{T.seeAll}</option>
          <option value="own">{T.seeOwn}</option>
        </select>
      </Row>
    {/if}
  </section>
{/if}
<p class="mut sm" style="margin-top:28px">{T.version(me.version)}</p>

{#if turningOn}<LoginDialog onclose={() => (turningOn = false)} />{/if}
{#if changingPassword}<NewPasswordDialog onclose={() => (changingPassword = false)} />{/if}
{#if settingUp}<ProviderDialog onclose={() => (settingUp = false)} />{/if}
{#if changingName}<UsernameDialog onclose={() => (changingName = false)} />{/if}
