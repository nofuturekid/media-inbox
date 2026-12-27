<script lang="ts">
  import Dialog from '../components/Dialog.svelte';
  import Field from '../components/Field.svelte';
  import NewPassword from '../components/NewPassword.svelte';
  import Row from '../components/Row.svelte';
  import { api, type User } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';

  let { user, onclose }: { user: Partial<User>; onclose: () => void } = $props();

  // The dialog works on a copy.
  let username = $state(user.username ?? '');
  let display_name = $state(user.display_name ?? '');
  let admin = $state(user.is_admin ?? false);
  let password = $state('');
  const managed = $derived(user.admin_managed ?? false);
  let error = $state('');
  let problem = $state('');

  async function save() {
    if (problem) return (error = problem);
    try {
      if (user.id) {
        const body = {
          username,
          display_name,
          is_admin: admin,
          new_password: password || undefined,
        };
        await api('PATCH', `/users/${user.id}`, body);
      } else await api('POST', '/users', { username, display_name, password, is_admin: admin });
      await app.start();
      app.say(T.saved);
      onclose();
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
  }
</script>

<Dialog title={user.id ? T.editUser : T.newUser} {error} {onclose} onsubmit={save}>
  <Field
    label={T.username}
    help={app.isTaken(username, user.id) ? T.usernameTaken : T.usernameHelp}
  >
    <input class="in" autocomplete="off" autocapitalize="none" bind:value={username} />
  </Field>
  <Field label={T.displayName} help={T.displayNameHelp}>
    <input
      class="in"
      autocomplete="off"
      maxlength="60"
      placeholder={username}
      bind:value={display_name}
    />
  </Field>
  <NewPassword help={user.id ? T.leaveEmpty : T.passwordHelp} bind:value={password} bind:problem />
  <Row
    title={T.administrator}
    text={managed ? T.adminByProvider(app.me?.oidc ?? '') : T.administratorHelp}
  >
    <input
      type="checkbox"
      class="sw"
      aria-label={T.administrator}
      disabled={managed && !user.is_admin}
      bind:checked={admin}
    />
  </Row>
  {#if managed && user.is_admin && !admin}<div class="note">{T.adminComesBack}</div>{/if}
  {#snippet footer()}
    <button class="b" type="button" onclick={onclose}>{T.cancel}</button>
    <button class="b p">{T.save}</button>
  {/snippet}
</Dialog>
