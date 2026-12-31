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

  function open(dialog: HTMLDialogElement) {
    dialog.showModal();
    // Where something can be chosen from a list, that is the place to start.
    const choices = ['.dirs [aria-pressed=true]', '.dirs button'];
    const first = choices.map((one) => dialog.querySelector<HTMLElement>(one)).find(Boolean);
    if (first) return first.focus();
    // Never on the button that closes it, which is what browsers choose.
    dialog.focus();
    const fields = dialog.querySelectorAll<HTMLInputElement>('input.in, select.in, textarea.in');
    const field = [...fields].find((one) => one.matches(':enabled'));
    // On touch screens, the keyboard would cover the other fields.
    if (!field || (fields.length > 1 && matchMedia('(pointer: coarse)').matches)) return;
    field.focus();
    if (fields.length === 1 && field.matches('input')) field.select();
  }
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
  tabindex="-1"
  {@attach open}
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
