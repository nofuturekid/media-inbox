<script lang="ts">
  import { app, userName } from '../lib/app.svelte';

  let { id }: { id: number } = $props();
  const name = $derived(userName(id));
</script>

<span class={['av', id === app.me?.user.id && 'me']} title={name}>{name.slice(0, 2)}</span>
