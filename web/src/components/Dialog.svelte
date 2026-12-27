<!-- A dialog; on a phone it slides in from below. Esc and the back gesture close it. -->
<script lang="ts">
  import type { Snippet } from 'svelte';
  import { T } from '../lib/i18n.svelte';
  import Icon from './Icon.svelte';

  let {
    title,
    onclose,
    error = '',
    wide = false,
    children,
    footer,
    onsubmit,
  }: {
    title: string;
    onclose: () => void;
    error?: string;
    wide?: boolean;
    children: Snippet;
    footer?: Snippet;
    onsubmit?: () => void;
  } = $props();
</script>

{#snippet content()}
  <div class="db">
    {#if error}<p class="form-error" role="alert">{error}</p>{/if}
    {@render children()}
  </div>
  {#if footer}<div class="df">{@render footer()}</div>{/if}
{/snippet}

<dialog
  class={['dlg', { wide }]}
  aria-label={title}
  {@attach (dialog) => dialog.showModal()}
  {onclose}
  onpointerdown={(event) => event.target === event.currentTarget && onclose()}
>
  <div class="dh">
    <h2>{title}</h2>
    <button class="b ico" type="button" aria-label={T.close} onclick={onclose}>
      <Icon name="x" />
    </button>
  </div>
  {#if onsubmit}
    <form
      onsubmit={(event) => {
        event.preventDefault();
        onsubmit();
      }}
    >
      {@render content()}
    </form>
  {:else}
    {@render content()}
  {/if}
</dialog>
