<!-- Sets up the sign-in with an external provider. -->
<script lang="ts">
  import Dialog from '../components/Dialog.svelte';
  import Field from '../components/Field.svelte';
  import Icon from '../components/Icon.svelte';
  import { api, type Me } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';

  let { onclose }: { onclose: () => void } = $props();

  interface Provider {
    issuer: string;
    client_id: string;
    label: string;
    groups: string[];
    admin_groups: string[];
    has_secret: boolean;
    redirect_uri: string;
  }

  let provider = $state<Provider | null>(null);
  let secret = $state('');
  let groups = $state('');
  let adminGroups = $state('');
  let error = $state('');
  let busy = $state(false);

  void api<Provider>('GET', '/oidc').then(
    (found) => {
      provider = found;
      groups = found.groups.join(', ');
      adminGroups = found.admin_groups.join(', ');
    },
    (problem) => app.fail(problem),
  );

  async function change(run: () => Promise<unknown>) {
    busy = true;
    try {
      await run();
      app.setMe(await api<Me>('GET', '/me'));
      app.say(T.saved);
      onclose();
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
    busy = false;
  }

  const save = () =>
    change(() => {
      const { issuer, client_id, label } = provider!;
      const body = {
        issuer,
        client_id,
        label,
        client_secret: secret,
        groups: groups.split(','),
        admin_groups: adminGroups.split(','),
      };
      return api('PUT', '/oidc', body);
    });
</script>

{#if provider}
  <Dialog title={T.provider} {error} {onclose} onsubmit={save}>
    <div class="note">
      {T.redirectAddress}
      <div class="flex" style="flex-wrap:nowrap;margin-top:6px">
        <code style="flex:1;overflow-wrap:anywhere">{provider.redirect_uri}</code>
        <button
          class="b ico"
          type="button"
          aria-label={T.copy}
          onclick={() => app.copy(provider!.redirect_uri)}
        >
          <Icon name="copy" />
        </button>
      </div>
    </div>
    <Field label={T.providerAddress} help={T.providerAddressHelp}>
      <input
        class="in"
        required
        inputmode="url"
        placeholder="https://"
        bind:value={provider.issuer}
      />
    </Field>
    <Field label={T.clientId}>
      <input class="in" required autocomplete="off" bind:value={provider.client_id} />
    </Field>
    <Field label={T.clientSecret} help={provider.has_secret ? T.secretKept : ''}>
      <input class="in" type="password" autocomplete="off" bind:value={secret} />
    </Field>
    <Field label={T.providerLabel}>
      <input class="in" required maxlength="40" bind:value={provider.label} />
    </Field>
    <Field label={T.allowedGroups} help={T.allowedGroupsHelp}>
      <input class="in" placeholder={T.optional} bind:value={groups} />
    </Field>
    <Field label={T.adminGroups} help={T.adminGroupsHelp}>
      <input class="in" placeholder={T.optional} bind:value={adminGroups} />
    </Field>
    {#snippet footer()}
      {#if app.me?.oidc}
        <button
          class="b"
          type="button"
          disabled={busy}
          onclick={() => change(() => api('DELETE', '/oidc'))}
        >
          {T.turnOff}
        </button>
      {/if}
      <button class="b" type="button" onclick={onclose}>{T.cancel}</button>
      <button class="b p" disabled={busy}>{busy ? T.checking : T.save}</button>
    {/snippet}
  </Dialog>
{/if}
