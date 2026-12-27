<!-- A password that can be made visible while typing. -->
<script lang="ts">
  import type { FullAutoFill } from 'svelte/elements';
  import { T } from '../lib/i18n.svelte';
  import Field from './Field.svelte';

  let {
    value = $bindable(),
    label = T.password,
    help = '',
    autocomplete = 'current-password',
    visible = $bindable(false),
  }: {
    value: string;
    label?: string;
    help?: string;
    autocomplete?: FullAutoFill;
    visible?: boolean;
  } = $props();
</script>

<Field {label} {help}>
  <span class="secret">
    <input
      class="in"
      type={visible ? 'text' : 'password'}
      {autocomplete}
      autocapitalize="none"
      spellcheck="false"
      bind:value
    />
    <button type="button" aria-pressed={visible} onclick={() => (visible = !visible)}>
      {visible ? T.hide : T.reveal}
    </button>
  </span>
</Field>

<style>
  .secret {
    display: flex;
    position: relative;
    font-weight: 400;
  }
  .in {
    padding-inline-end: 104px;
  }
  button {
    position: absolute;
    inset-inline-end: 4px;
    inset-block: 1px;
    min-width: 44px;
    padding: 0 10px;
    border-radius: 8px;
    color: var(--ac);
    font-weight: 600;
  }
</style>
