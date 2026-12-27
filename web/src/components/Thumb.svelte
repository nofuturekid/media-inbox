<script lang="ts">
  import type { IconName } from '../lib/icons';
  import Icon from './Icon.svelte';

  let { src, icon }: { src: string; icon: IconName } = $props();
  let broken = $state('');
</script>

<span class="th">
  {#if src && broken !== src}
    <img {src} alt="" loading="lazy" referrerpolicy="no-referrer" onerror={() => (broken = src)} />
  {:else}
    <Icon name={icon} />
  {/if}
</span>
