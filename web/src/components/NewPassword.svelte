<!-- A new password, entered twice so that a typo is noticed. -->
<script lang="ts">
  import { T } from '../lib/i18n.svelte';
  import PasswordField from './PasswordField.svelte';

  let {
    value = $bindable(),
    label = T.password,
    help = T.passwordHelp,
    problem = $bindable(''),
  }: {
    value: string;
    label?: string;
    help?: string;
    /** Why the password cannot be used yet, for the dialog to show. */
    problem?: string;
  } = $props();

  let repeated = $state('');
  let visible = $state(false);
  const differs = $derived(value !== repeated);
  $effect(() => {
    problem = differs ? T.passwordsDiffer : '';
  });
</script>

<PasswordField {label} {help} autocomplete="new-password" bind:value bind:visible />
<PasswordField
  label={T.repeatPassword}
  help={repeated && differs ? T.passwordsDiffer : ''}
  autocomplete="new-password"
  bind:value={repeated}
  bind:visible
/>
