<!-- One line of a settings page. -->
<script lang="ts">
  import type { Snippet } from 'svelte';

  let {
    title,
    text = '',
    children,
  }: { title: string; text?: string; children?: Snippet } = $props();
</script>

<div class="row">
  <div>
    <b>{title}</b>
    {#if text}<p>{text}</p>{/if}
  </div>
  {@render children?.()}
</div>
