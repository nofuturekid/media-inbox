<script lang="ts">
  import type { Snippet } from 'svelte';
  import type { IconName } from '../lib/icons';
  import Icon from './Icon.svelte';

  let {
    icon,
    title,
    text,
    children,
  }: { icon: IconName; title: string; text: string; children?: Snippet } = $props();
</script>

<div class="empty">
  <Icon name={icon} />
  <h2>{title}</h2>
  <p>{text}</p>
  {@render children?.()}
</div>
