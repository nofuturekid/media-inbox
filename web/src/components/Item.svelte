<!-- Picture or icon with a title and a line below it. -->
<script lang="ts">
  import type { IconName } from '../lib/icons';
  import Icon from './Icon.svelte';
  import Thumb from './Thumb.svelte';

  let {
    title,
    note = '',
    icon,
    thumbnail,
  }: { title: string; note?: string; icon: IconName; thumbnail?: string } = $props();
</script>

<span class="it">
  {#if thumbnail === undefined}<Icon name={icon} />{:else}<Thumb src={thumbnail} {icon} />{/if}
  <span><span class="t">{title}</span><span class="sm mut">{note}</span></span>
</span>
