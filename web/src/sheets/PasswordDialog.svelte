<!-- Sensitive changes ask again who is there. -->
<script lang="ts">
  import Dialog from '../components/Dialog.svelte';
  import Field from '../components/Field.svelte';
  import Icon from '../components/Icon.svelte';
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';

  let { ondone }: { ondone: (confirmed: boolean) => void } = $props();

  let password = $state('');
  let error = $state('');

  const me = $derived(app.me!);

  async function confirm() {
    try {
      await api('POST', '/confirm', { password });
      ondone(true);
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
  }

  /** Sign in at the provider again. This leaves the page and comes back to it. */
  async function confirmAtProvider() {
    try {
      const { url } = await api<{ url: string }>('POST', '/oidc/confirm', {
        target: location.pathname,
      });
      location.assign(url);
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
  }
</script>

<Dialog title={T.confirmTitle} {error} onclose={() => ondone(false)} onsubmit={confirm}>
  {#if me.user.has_password}
    <p class="mut" style="margin-bottom:14px">{T.confirmText}</p>
    <Field label={T.password}>
      <input class="in" type="password" autocomplete="current-password" bind:value={password} />
    </Field>
  {/if}
  {#if me.oidc && me.linked}
    <button class="b w" type="button" onclick={confirmAtProvider}>
      <Icon name="key" />{T.confirmWith(me.oidc)}
    </button>
    <p class="mut sm" style="margin-top:8px">{T.confirmWithText}</p>
  {/if}
  {#snippet footer()}
    <button class="b" type="button" onclick={() => ondone(false)}>{T.cancel}</button>
    {#if me.user.has_password}<button class="b p">{T.confirm}</button>{/if}
  {/snippet}
</Dialog>
