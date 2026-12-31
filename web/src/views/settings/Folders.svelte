<!-- My folders, or the shared ones for administrators. Without sign-in there is only one list. -->
<script lang="ts">
  import DataList from '../../components/DataList.svelte';
  import Dialog from '../../components/Dialog.svelte';
  import Empty from '../../components/Empty.svelte';
  import Icon from '../../components/Icon.svelte';
  import Item from '../../components/Item.svelte';
  import PageHead from '../../components/PageHead.svelte';
  import { api, type Folder } from '../../lib/api';
  import { app } from '../../lib/app.svelte';
  import { DEEPEST, inside } from '../../lib/folders';
  import { T } from '../../lib/i18n.svelte';
  import type { MenuItem } from '../../lib/overlay.svelte';
  import FolderDialog from '../../sheets/FolderDialog.svelte';
  import NewFolderDialog from '../../sheets/NewFolderDialog.svelte';

  /** Which of the two pages this is. */
  const shared = $derived(app.path === '/settings/shared-folders');

  let editing = $state<Folder | null>(null);
  let creating = $state<{ inside?: number; shared: boolean } | null>(null);
  let deleting = $state<Folder | null>(null);

  const rows = $derived(app.folders.map((folder) => ({ id: String(folder.id), folder })));
  type Row = (typeof rows)[number];
  const listed = $derived(rows.filter(({ folder }) => app.single || folder.shared === shared));
  const others = $derived(rows.filter(({ folder }) => folder.shared));

  const change = (method: string, path: string, success: string, body?: unknown) =>
    app.try(async () => {
      await api(method, `/folders/${path}`, body);
      await app.loadFolders();
    }, success);

  async function hand(folder: Folder, shared: boolean) {
    const done = shared ? T.nowShared : T.nowMine;
    if (await change('PUT', `${folder.id}/shared`, done, { shared })) {
      app.go(`/settings/${shared ? 'shared' : 'my'}-folders`);
    }
  }

  function menu({ folder }: Row): MenuItem[] {
    const items: MenuItem[] = [];
    if (folder.depth < DEEPEST) {
      const run = () => (creating = { inside: folder.id, shared: folder.shared });
      items.push({ label: T.newFolderInside, icon: 'plus', run });
    }
    if (folder.parent === null && !folder.fixed && app.isAdmin && !app.single) {
      items.push(
        folder.shared
          ? { label: T.toMine, icon: 'person', run: () => hand(folder, false) }
          : { label: T.toShared, icon: 'people', run: () => hand(folder, true) },
      );
    }
    if (!folder.fixed) {
      const run = () => (deleting = folder);
      items.push({ label: T.delete, icon: 'trash', danger: true, run });
    }
    return items;
  }

  const copyMenu = ({ folder }: Row): MenuItem[] =>
    folder.parent === null
      ? [
          {
            label: T.copyForMe,
            icon: 'copy',
            run: () => change('POST', `${folder.id}/copy`, T.folderCopied),
          },
        ]
      : [];

  const note = (folder: Folder) =>
    [
      folder.parent === null && T[folder.kind],
      folder.tags.length && T.suggestedFor(folder.tags.join(', ')),
      folder.parent === null && folder.nfo && T.nfoFiles,
    ]
      .filter(Boolean)
      .join(' · ');
</script>

{#snippet add()}
  <button class="b p" onclick={() => (creating = { shared: shared || app.single })}>
    <Icon name="plus" />{shared ? T.newSharedFolder : T.newFolder}
  </button>
{/snippet}
{#snippet main({ folder }: Row)}
  <span class={`in${folder.depth}`}>
    <Item
      title={folder.name}
      icon={folder.parent === null ? folder.kind : 'folder'}
      note={note(folder)}
    />
  </span>
{/snippet}
{#snippet cell({ folder }: Row)}<span class="sm mut path">{folder.full_path}</span>{/snippet}
{#snippet edit({ folder }: Row)}
  <button class="b" aria-label="{T.edit}: {folder.name}" onclick={() => (editing = folder)}>
    {T.edit}
  </button>
{/snippet}

<PageHead
  title={app.single ? T.folders : shared ? T.sharedFolders : T.myFolders}
  text={app.single ? T.foldersIntro : shared ? T.sharedFoldersIntro : T.myFoldersIntro}
  everyone={shared}
>
  {#if listed.length}{@render add()}{/if}
</PageHead>
<DataList
  rows={listed}
  fixed
  wide
  label={T.folder}
  name={(row) => row.folder.name}
  columns={[{ key: 'path', label: T.onDisk }]}
  {main}
  {cell}
  primary={edit}
  {menu}
>
  {#snippet empty()}
    <Empty icon="folder" title={T.noOwnFolders} text={T.noOwnFoldersText}>{@render add()}</Empty>
  {/snippet}
</DataList>

{#if !shared && !app.single}
  <section class="sec" aria-label={T.sharedFolders}>
    <h2>{T.sharedFolders}</h2>
    <p class="mut" style="margin-bottom:6px">
      {app.isAdmin ? T.sharedForAdmins : T.sharedForUsers}
    </p>
    <DataList
      rows={others}
      fixed
      wide
      label={T.folder}
      name={(row) => row.folder.name}
      columns={[{ key: 'path', label: T.onDisk }]}
      {main}
      {cell}
      menu={copyMenu}
    />
  </section>
{/if}

{#if editing}<FolderDialog folder={editing} onclose={() => (editing = null)} />{/if}
{#if creating}<NewFolderDialog {...creating} onclose={() => (creating = null)} />{/if}
{#if deleting}
  {const folder = $derived(deleting)}
  <Dialog title={T.deleteFolder} onclose={() => (deleting = null)}>
    <p>{T.deleteFolderText(folder.name, inside(folder).length)}</p>
    {#snippet footer()}
      <button class="b" onclick={() => (deleting = null)}>{T.cancel}</button>
      <button
        class="b d"
        onclick={() => {
          void change('DELETE', String(folder.id), T.folderDeleted);
          deleting = null;
        }}
      >
        {T.delete}
      </button>
    {/snippet}
  </Dialog>
{/if}
