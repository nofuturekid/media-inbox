<script lang="ts">
  import Icon from './components/Icon.svelte';
  import Avatar from './components/Avatar.svelte';
  import Menu from './components/Menu.svelte';
  import { onAuthentication } from './lib/api';
  import { app } from './lib/app.svelte';
  import { T, setLanguage } from './lib/i18n.svelte';
  import type { IconName } from './lib/icons';
  import { overlay } from './lib/overlay.svelte';
  import PasswordDialog from './sheets/PasswordDialog.svelte';
  import ChooseManyDialog from './sheets/ChooseManyDialog.svelte';
  import ShareDialog from './sheets/ShareDialog.svelte';
  import Downloads from './views/Downloads.svelte';
  import Inbox from './views/Inbox.svelte';
  import Login from './views/Login.svelte';
  import Pair from './views/Pair.svelte';
  import Settings from './views/Settings.svelte';
  import SharePage from './views/SharePage.svelte';

  onAuthentication(
    () => overlay.confirmPassword(),
    () => app.stop(),
  );
  setLanguage('auto');
  app.readSignInResult();
  if (location.pathname !== '/pair') void app.start();

  $effect(() => {
    const timer = setInterval(() => app.measure(), 1000);
    return () => clearInterval(timer);
  });

  const section = $derived(app.path.split('/')[1]);
  const isDownloads = $derived(['downloads', 'history', 'statistics'].includes(section ?? ''));
  /** A playlist counts as one. */
  const active = $derived(new Set(app.jobs.map((job) => job.group_id ?? `j${job.id}`)).size);

  function follow(event: MouseEvent & { currentTarget: HTMLAnchorElement }) {
    // Leave opening a new tab or window to the browser.
    if (event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    app.go(event.currentTarget.pathname);
  }
</script>

<svelte:window onpopstate={() => (app.path = location.pathname)} />

{#snippet link(path: string, label: string, icon: IconName, current: boolean, count = 0)}
  <button onclick={() => app.go(path)} aria-current={current ? 'page' : undefined}>
    <Icon name={icon} />{label}
    {#if count}<span class="n">{count}</span>{/if}
  </button>
{/snippet}

{#if app.path === '/pair'}
  <Pair />
{:else if app.signedOut}
  <Login />
{:else if !app.me}
  <div class="page mut" role="status">{app.online ? T.loading : T.offline}</div>
{:else if app.path === '/share'}
  <SharePage />
{:else}
  <div class="app shell">
    <nav class="main" aria-label={T.mainNavigation}>
      <a class="home" href="/" onclick={follow}><Icon name="inbox" />Media Inbox</a>
      {@render link(
        '/',
        T.inbox,
        'inbox',
        !isDownloads && section !== 'settings',
        app.inbox.length,
      )}
      {@render link('/downloads', T.downloads, 'down', isDownloads, active)}
      {@render link('/settings', T.settings, 'settings', section === 'settings')}
      {#if !app.single}
        <a class="who" href="/settings/profile" onclick={follow}>
          <Avatar id={app.me.user.id} />{app.me.user.name}
        </a>
      {/if}
      <p class="version">{app.me.version}</p>
    </nav>
    {#key section}
      <main>
        <div class="wrap">
          {#if !app.online}<div class="note" role="status">{T.offline}</div>{/if}
          {#if isDownloads}<Downloads />{:else if section === 'settings'}<Settings />{:else}<Inbox
            />{/if}
        </div>
      </main>
    {/key}
  </div>
{/if}

{#if overlay.share}
  {#key overlay.share}<ShareDialog />{/key}
{/if}
{#if overlay.many}<ChooseManyDialog />{/if}
{#if overlay.password}<PasswordDialog ondone={overlay.password} />{/if}
<Menu />

<div class="toast" role="status">
  {#if app.toast}
    <span>{app.toast.text}</span>
    {#if app.toast.action}
      <button
        onclick={() => {
          const run = app.toast?.run;
          app.toast = null;
          run?.();
        }}
      >
        {app.toast.action}
      </button>
    {/if}
  {/if}
</div>
