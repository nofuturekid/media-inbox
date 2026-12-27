<!-- Title of a settings page with its main action. -->
<script lang="ts">
  import type { Snippet } from 'svelte';
  import { app } from '../lib/app.svelte';
  import { T } from '../lib/i18n.svelte';
  import Icon from './Icon.svelte';

  let {
    title,
    text = '',
    everyone = false,
    children,
  }: {
    title: string;
    text?: string;
    /** Says that this page changes something for all users. */
    everyone?: boolean;
    children?: Snippet;
  } = $props();
</script>

<div class="head">
  <button class="b ico back" aria-label={T.back} onclick={() => app.go('/settings')}>
    <Icon name="back" />
  </button>
  <h1>{title}</h1>
  {@render children?.()}
  {#if text}<p>{text}</p>{/if}
</div>
{#if everyone && !app.single}
  <p class="everyone"><Icon name="people" />{T.forAllUsers}</p>
{/if}

<style>
  .everyone {
    display: flex;
    gap: 8px;
    align-items: center;
    padding: 9px 13px;
    margin-bottom: 18px;
    border-radius: 10px;
    background: var(--acsoft);
    font-weight: 600;
  }
</style>
