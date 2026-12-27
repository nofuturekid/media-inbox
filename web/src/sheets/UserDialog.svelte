<script lang="ts">
  import Dialog from '../components/Dialog.svelte';
  import Field from '../components/Field.svelte';
  import Row from '../components/Row.svelte';
  import { api, type User } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { fromServer, T } from '../lib/i18n.svelte';

  let { user, onclose }: { user: Partial<User>; onclose: () => void } = $props();

  // The dialog works on a copy.
  let name = $state(user.name ?? '');
  let admin = $state(user.is_admin ?? false);
  let password = $state('');
  let error = $state('');

  async function save() {
    try {
      if (user.id) {
        const body = { name, is_admin: admin, new_password: password || undefined };
        await api('PATCH', `/users/${user.id}`, body);
      } else await api('POST', '/users', { name, password, is_admin: admin });
      await app.start();
      app.say(T.saved);
      onclose();
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
  }
</script>

<Dialog title={user.id ? T.editUser : T.newUser} {error} {onclose} onsubmit={save}>
  <Field label={T.name}>
    <input class="in" autocomplete="off" maxlength="60" bind:value={name} />
  </Field>
  <Field label={T.password} help={user.id ? T.leaveEmpty : T.passwordHelp}>
    <input class="in" type="password" autocomplete="new-password" bind:value={password} />
  </Field>
  <Row title={T.administrator} text={T.administratorHelp}>
    <input type="checkbox" class="sw" aria-label={T.administrator} bind:checked={admin} />
  </Row>
  {#snippet footer()}
    <button class="b" type="button" onclick={onclose}>{T.cancel}</button>
    <button class="b p">{T.save}</button>
  {/snippet}
</Dialog>
