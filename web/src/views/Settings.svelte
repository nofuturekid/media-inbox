<script lang="ts">
  import type { Component } from 'svelte';
  import Icon from '../components/Icon.svelte';
  import { app } from '../lib/app.svelte';
  import { T } from '../lib/i18n.svelte';
  import type { IconName } from '../lib/icons';
  import Appearance from './settings/Appearance.svelte';
  import Categories from './settings/Categories.svelte';
  import Devices from './settings/Devices.svelte';
  import General from './settings/General.svelte';
  import Presets from './settings/Presets.svelte';
  import Profile from './settings/Profile.svelte';
  import SignIn from './settings/SignIn.svelte';
  import Sites from './settings/Sites.svelte';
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
    const library: Page[] = [
      { key: 'presets', label: T.presets, icon: 'video', view: Presets },
      { key: 'categories', label: T.categories, icon: 'folder', view: Categories },
    ];
    const signIn: Page = { key: 'sign-in', label: T.login, icon: 'key', view: SignIn };
    const sites: Page = { key: 'sites', label: T.sites, icon: 'globe', view: Sites };
    const updates: Page = { key: 'updates', label: T.updates, icon: 'box', view: Updates };
    // Without sign-in there is one person, so there is nothing to tell apart.
    if (app.single) return [{ label: '', pages: [general, ...library, sites, signIn, updates] }];
    const mine: Page[] = [
      { key: 'profile', label: T.profile, icon: 'person', view: Profile },
      { key: 'appearance', label: T.appearance, icon: 'edit', view: Appearance },
      ...library,
      { key: 'devices', label: T.devices, icon: 'phone', view: Devices },
    ];
    const users: Page = { key: 'users', label: T.users, icon: 'people', view: Users };
    return [
      { label: T.myAccount, pages: mine },
      ...(app.isAdmin
        ? [{ label: T.administration, pages: [general, signIn, users, sites, updates] }]
        : []),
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
  <div class="pane"><page.view /></div>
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
