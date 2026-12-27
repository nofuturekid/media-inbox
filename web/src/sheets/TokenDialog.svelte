<script lang="ts">
  import Dialog from '../components/Dialog.svelte';
  import Field from '../components/Field.svelte';
  import Icon from '../components/Icon.svelte';
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';

  let { onclose }: { onclose: () => void } = $props();

  let name = $state('');
  let scope = $state<'add' | 'full'>('add');
  let key = $state('');
  let error = $state('');

  async function create() {
    try {
      ({ key } = await api<{ key: string }>('POST', '/devices/tokens', { name, scope }));
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
  }
</script>

{#if key}
  <Dialog title={T.newToken} {onclose}>
    <p style="margin-bottom:12px">{T.tokenOnce}</p>
    <div class="log" style="white-space:pre-wrap;overflow-wrap:anywhere">{key}</div>
    {#snippet footer()}
      <button class="b" onclick={() => app.copy(key)}><Icon name="copy" />{T.copy}</button>
      <button class="b p" onclick={onclose}>{T.done}</button>
    {/snippet}
  </Dialog>
{:else}
  <Dialog title={T.newToken} {error} {onclose} onsubmit={create}>
    <Field label={T.name}>
      <input class="in" required maxlength="60" placeholder={T.tokenExample} bind:value={name} />
    </Field>
    <Field label={T.access}>
      <select class="in" bind:value={scope}>
        <option value="add">{T.accessAdd}</option>
        <option value="full">{T.accessFull}</option>
      </select>
    </Field>
    {#snippet footer()}
      <button class="b" type="button" onclick={onclose}>{T.cancel}</button>
      <button class="b p">{T.create}</button>
    {/snippet}
  </Dialog>
{/if}
