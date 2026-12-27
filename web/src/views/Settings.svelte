<script lang="ts">
  import type { Component } from 'svelte';
  import Icon from '../components/Icon.svelte';
  import { app } from '../lib/app.svelte';
  import { T } from '../lib/i18n.svelte';
  import type { IconName } from '../lib/icons';
  import Categories from './settings/Categories.svelte';
  import Devices from './settings/Devices.svelte';
  import General from './settings/General.svelte';
  import Presets from './settings/Presets.svelte';
  import Sites from './settings/Sites.svelte';
  import Updates from './settings/Updates.svelte';
  import Users from './settings/Users.svelte';

  const pages: { key: string; label: string; icon: IconName; view: Component }[] = $derived([
    { key: 'general', label: T.general, icon: 'settings', view: General },
    { key: 'presets', label: T.presets, icon: 'video', view: Presets },
    { key: 'categories', label: T.categories, icon: 'folder', view: Categories },
    { key: 'sites', label: T.sites, icon: 'globe', view: Sites },
    { key: 'devices', label: T.devices, icon: 'phone', view: Devices },
    ...(app.isAdmin && app.me?.login !== 'off'
      ? [{ key: 'users', label: T.users, icon: 'people' as const, view: Users }]
      : []),
    { key: 'updates', label: T.updates, icon: 'box', view: Updates },
  ]);
  const chosen = $derived(app.path.split('/')[2] ?? '');
  /** On a phone, the settings start with the list of pages. */
  const page = $derived(pages.find((page) => page.key === chosen) ?? pages[0]!);
</script>

<div class={['set', { home: !chosen }]}>
  <div class="sub">
    <h1 class="back" style="margin-bottom:12px">{T.settings}</h1>
    {#each pages as { key, label, icon } (key)}
      <button
        aria-current={page.key === key ? 'page' : undefined}
        onclick={() => app.go(`/settings/${key}`)}
      >
        <Icon name={icon} />{label}<span class="go"><Icon name="next" /></span>
      </button>
    {/each}
  </div>
  <div class="pane"><page.view /></div>
</div>
