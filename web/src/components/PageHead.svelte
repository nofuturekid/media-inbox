<!-- Title of a settings page with its main action. -->
<script lang="ts">
  import type { Snippet } from 'svelte';
  import { app } from '../lib/app.svelte';
  import { T } from '../lib/i18n.svelte';
  import Icon from './Icon.svelte';

  let {
    title,
    text = '',
    children,
  }: { title: string; text?: string; children?: Snippet } = $props();
</script>

<div class="head">
  <button class="b ico back" aria-label={T.back} onclick={() => app.go('/settings')}>
    <Icon name="back" />
  </button>
  <h1>{title}</h1>
  {@render children?.()}
  {#if text}<p>{text}</p>{/if}
</div>
