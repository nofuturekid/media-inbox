<script lang="ts">
  import { overlay } from '../lib/overlay.svelte';
  import Icon from './Icon.svelte';

  const close = () => (overlay.menu = null);
</script>

{#if overlay.menu}
  {const menu = $derived(overlay.menu)}
  <dialog
    class="menu at"
    style:left="{menu.x}px"
    style:top="{menu.y}px"
    {@attach (dialog) => dialog.showModal()}
    onclose={close}
    onclick={(event) => event.target === event.currentTarget && close()}
  >
    {#each menu.items as item (item.label)}
      <button
        class={{ bad: item.danger }}
        onclick={() => {
          close();
          item.run();
        }}
      >
        <Icon name={item.icon} />{item.label}
      </button>
    {/each}
  </dialog>
{/if}
