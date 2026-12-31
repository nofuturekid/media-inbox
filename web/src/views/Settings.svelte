<script lang="ts">
  import type { Component } from 'svelte';
  import Icon from '../components/Icon.svelte';
  import { app } from '../lib/app.svelte';
  import { T } from '../lib/i18n.svelte';
  import type { IconName } from '../lib/icons';
  import Appearance from './settings/Appearance.svelte';
  import Devices from './settings/Devices.svelte';
  import Folders from './settings/Folders.svelte';
  import General from './settings/General.svelte';
  import Packages from './settings/Packages.svelte';
  import Presets from './settings/Presets.svelte';
  import Profile from './settings/Profile.svelte';
  import SignIn from './settings/SignIn.svelte';
  import Updates from './settings/Updates.svelte';
  import Users from './settings/Users.svelte';

  interface Page {
    key: string;
    label: string;
    icon: IconName;
    view: Component;
  }

  /** Personal pages and those for all users never mix. Only administrators see the latter. */
  const groups: { label: string; pages: Page[] }[] = $derived.by(() => {
    const general: Page = { key: 'general', label: T.general, icon: 'settings', view: General };
    const signIn: Page = { key: 'sign-in', label: T.login, icon: 'key', view: SignIn };
    const technique: Page[] = [
      { key: 'packages', label: T.packages, icon: 'box', view: Packages },
      { key: 'updates', label: T.updates, icon: 'retry', view: Updates },
    ];
    // Without sign-in there is one person, so there is nothing to tell apart.
    if (app.single) {
      const library: Page[] = [
        { key: 'folders', label: T.folders, icon: 'folder', view: Folders },
        { key: 'presets', label: T.presets, icon: 'video', view: Presets },
      ];
      return [{ label: '', pages: [general, ...library, signIn, ...technique] }];
    }
    const mine: Page[] = [
      { key: 'profile', label: T.profile, icon: 'person', view: Profile },
      { key: 'appearance', label: T.appearance, icon: 'edit', view: Appearance },
      { key: 'my-folders', label: T.myFolders, icon: 'folder', view: Folders },
      { key: 'my-presets', label: T.myPresets, icon: 'video', view: Presets },
      { key: 'devices', label: T.devices, icon: 'phone', view: Devices },
    ];
    const all: Page[] = [
      general,
      signIn,
      { key: 'users', label: T.users, icon: 'people', view: Users },
      {
        key: 'shared-folders',
        label: T.sharedFolders,
        icon: 'folder',
        view: Folders,
      },
      { key: 'shared-presets', label: T.sharedPresets, icon: 'video', view: Presets },
      ...technique,
    ];
    return [
      { label: T.myAccount, pages: mine },
      ...(app.isAdmin ? [{ label: T.administration, pages: all }] : []),
    ];
  });
  const pages = $derived(groups.flatMap((group) => group.pages));
  const chosen = $derived(app.path.split('/')[2] ?? '');
  /** On a phone, the settings start with the list of pages. */
  const page = $derived(pages.find((page) => page.key === chosen) ?? pages[0]!);
</script>

<div class={['set', { home: !chosen }]}>
  <div class="sub">
    <h1 class="back" style="margin-bottom:12px">{T.settings}</h1>
    {#each groups as group (group.label)}
      <section aria-label={group.label || T.settings}>
        {#if group.label}<h2>{group.label}</h2>{/if}
        {#each group.pages as { key, label, icon } (key)}
          <button
            aria-current={page.key === key ? 'page' : undefined}
            onclick={() => app.go(`/settings/${key}`)}
          >
            <Icon name={icon} />{label}<span class="go"><Icon name="next" /></span>
          </button>
        {/each}
      </section>
    {/each}
    <p class="mut sm version">{T.version(app.me!.version)}</p>
  </div>
  <div class="pane">
    {#key page.key}<page.view />{/key}
  </div>
</div>

<style>
  section {
    display: flex;
    flex-direction: column;
    gap: 2px;
  }
  section + section {
    margin-top: 18px;
  }
  section h2 {
    padding: 0 12px 4px;
    color: var(--mut);
    font-size: 14px;
  }
  /* Wide screens show it in the main navigation. */
  .version {
    display: none;
  }
  @media (max-width: 719px) {
    section h2 {
      padding-inline: 4px;
    }
    .version {
      display: block;
      padding: 18px 4px 0;
    }
  }
</style>
