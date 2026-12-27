<script lang="ts">
  import DataList from '../../components/DataList.svelte';
  import Icon from '../../components/Icon.svelte';
  import Item from '../../components/Item.svelte';
  import PageHead from '../../components/PageHead.svelte';
  import { api, type User } from '../../lib/api';
  import { app } from '../../lib/app.svelte';
  import { T } from '../../lib/i18n.svelte';
  import type { MenuItem } from '../../lib/overlay.svelte';
  import UserDialog from '../../sheets/UserDialog.svelte';

  let editing = $state<Partial<User> | null>(null);

  const rows = $derived(app.users.map((user) => ({ ...user, id: String(user.id), user })));

  const setDisabled = (user: User, disabled: boolean) =>
    app.try(async () => {
      await api('PATCH', `/users/${user.id}`, { disabled });
      await app.loadLibrary();
    }, T.saved);

  function menu({ user }: (typeof rows)[number]): MenuItem[] {
    const items: MenuItem[] = [{ label: T.edit, icon: 'edit', run: () => (editing = user) }];
    if (user.id !== app.me?.user.id) {
      items.push({
        label: user.disabled ? T.enable : T.disable,
        icon: 'key',
        run: () => setDisabled(user, !user.disabled),
      });
    }
    return items;
  }
</script>

<PageHead title={T.users} text={T.usersIntro} everyone>
  <button class="b p" onclick={() => (editing = {})}><Icon name="plus" />{T.newUser}</button>
</PageHead>
<DataList
  {rows}
  label={T.name}
  name={(row) => row.name}
  columns={[{ key: 'role', label: T.status }]}
  {menu}
>
  {#snippet main(row)}
    <Item
      title={row.name}
      icon="person"
      note={[row.username, row.user.id === app.me?.user.id && T.me].filter(Boolean).join(' · ')}
    />
  {/snippet}
  {#snippet cell(row)}
    {#if row.is_admin}
      <span class="tag own">{T.administrator}</span>
    {/if}
    {#if row.admin_managed}<span class="sm mut">{T.managedBy(app.me?.oidc ?? '')}</span>{/if}
    {#if row.disabled}<span class="tag">{T.disabled}</span>{/if}
  {/snippet}
</DataList>
{#if editing}<UserDialog user={editing} onclose={() => (editing = null)} />{/if}
