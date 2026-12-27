<script lang="ts">
  import Avatar from '../components/Avatar.svelte';
  import DataList from '../components/DataList.svelte';
  import Empty from '../components/Empty.svelte';
  import Icon from '../components/Icon.svelte';
  import Item from '../components/Item.svelte';
  import KindTag from '../components/KindTag.svelte';
  import LiveSpeed from '../components/LiveSpeed.svelte';
  import StatusCell from '../components/StatusCell.svelte';
  import { api, type Job } from '../lib/api';
  import { app, siteName } from '../lib/app.svelte';
  import { groupRows, jobsOf, type DownloadRow } from '../lib/downloads';
  import { T } from '../lib/i18n.svelte';
  import type { MenuItem } from '../lib/overlay.svelte';
  import LogDialog from '../sheets/LogDialog.svelte';
  import MoveDialog from '../sheets/MoveDialog.svelte';

  let search = $state('');
  let user = $state('');
  let ordering = $state(false);
  let moving = $state<Job[] | null>(null);
  let log = $state<Job | null>(null);

  const matches = (job: Job) =>
    (!user || job.user_id === Number(user)) &&
    `${job.title} ${job.url} ${categoryName(job.category_id)}`
      .toLowerCase()
      .includes(search.trim().toLowerCase());
  const rows = $derived(groupRows(app.jobs.filter(matches), app.groups));
  const allPaused = $derived(app.jobs.every((job) => job.status === 'paused'));

  const categoryName = (id: number | null) =>
    app.categories.find((category) => category.id === id)?.name ?? '';

  const path = (row: DownloadRow) =>
    row.group ? `/groups/${row.group.id}` : `/jobs/${row.job!.id}`;
  const act = (row: DownloadRow, action: string, success?: string) =>
    app.try(() => api('POST', `${path(row)}/${action}`), success);

  async function each(rows: DownloadRow[], action: string) {
    await app.try(async () => {
      for (const job of jobsOf(rows)) {
        if (action === 'pause' && !['queued', 'running'].includes(job.status)) continue;
        await api('POST', `/jobs/${job.id}/${action}`);
      }
    });
  }

  /** The body of an order request that names a job or a group. */
  const named = (row: DownloadRow) =>
    row.group ? { groups: [row.group.id] } : { jobs: [row.job!.id] };

  async function move(row: DownloadRow, before: DownloadRow | null) {
    const target = before?.group
      ? { before_group: before.group.id }
      : { before_job: before?.job?.id ?? null };
    // Inside a playlist, the end is the place after its last entry.
    if (!before && row.job?.group_id) {
      const rest = app.jobs.filter((job) => job.id !== row.job!.id);
      const last = rest.findLastIndex((job) => job.group_id === row.job!.group_id);
      target.before_job = rest[last + 1]?.id ?? null;
    }
    await app.try(async () => {
      await api('PUT', '/queue/order', { ...named(row), ...target });
      await app.loadQueue();
    });
  }

  function menu(row: DownloadRow): MenuItem[] {
    const items: MenuItem[] = [];
    const waiting = row.job && ['queued', 'paused'].includes(row.job.status);
    if (waiting) {
      items.push({ label: T.loadNow, icon: 'bolt', run: () => act(row, 'now', T.loadingNow) });
    }
    if (waiting || row.group) {
      items.push({ label: T.loadNext, icon: 'up', run: () => act(row, 'front') });
      items.push({ label: T.toEnd, icon: 'end', run: () => move(row, null) });
    }
    if (row.group?.failed) {
      items.push({ label: T.retryFailed, icon: 'retry', run: () => act(row, 'retry') });
    }
    items.push({ label: T.changeCategory, icon: 'folder', run: () => (moving = jobsOf([row])) });
    if (row.job) items.push({ label: T.log, icon: 'log', run: () => (log = row.job!) });
    items.push(
      { label: T.copyLink, icon: 'link', run: () => app.copy(row.url) },
      {
        label: row.group ? T.cancelAll : T.cancel,
        icon: 'x',
        run: () => act(row, 'cancel', T.canceled),
      },
    );
    return items;
  }
</script>

{#if app.jobs.some((job) => job.status === 'running')}<LiveSpeed />{/if}
{#if app.jobs.length}
  <div class="tools">
    <input
      class="in q"
      type="search"
      placeholder={T.search}
      aria-label={T.search}
      bind:value={search}
    />
    {#if app.several}
      <select class="in" aria-label={T.who} bind:value={user}>
        <option value="">{T.everyone}</option>
        {#each app.users as { id, name } (id)}<option value={String(id)}>{name}</option>{/each}
      </select>
    {/if}
    <button
      class="b"
      onclick={() => app.try(() => api('POST', `/queue/${allPaused ? 'resume' : 'pause'}`))}
    >
      <Icon name={allPaused ? 'play' : 'pause'} />{allPaused ? T.resumeAll : T.pauseAll}
    </button>
    <button class="b" aria-pressed={ordering} onclick={() => (ordering = !ordering)}>
      <Icon name={ordering ? 'ok' : 'order'} />{ordering ? T.done : T.order}
    </button>
  </div>
  {#if ordering}<p class="mut sm" style="margin:-6px 0 12px">{T.orderHelp}</p>{/if}
{/if}

<DataList
  {rows}
  label={T.entry}
  name={(row) => row.title}
  columns={[
    { key: 'kind', label: T.type, value: (row) => row.kind },
    { key: 'category', label: T.category, value: (row) => categoryName(row.category_id) },
    {
      key: 'status',
      label: T.status,
      value: (row) => -(row.group?.progress ?? row.job?.progress ?? 0),
    },
    ...(app.several
      ? [{ key: 'user', label: T.who, value: (row: DownloadRow) => row.user_id }]
      : []),
  ]}
  openAll={search.trim() !== ''}
  {ordering}
  onmove={move}
  bulk={[
    { label: T.pause, icon: 'pause', run: (rows) => each(rows, 'pause') },
    { label: T.category, icon: 'folder', run: (rows) => (moving = jobsOf(rows)) },
    { label: T.cancel, icon: 'x', run: (rows) => each(rows, 'cancel') },
  ]}
  {menu}
>
  {#snippet main(row)}
    <Item
      title={row.title}
      thumbnail={row.thumbnail}
      icon={row.kind}
      note={siteName(row.site_id, row.url) +
        (row.group ? ` · ${T.itemCount(row.group.total)}` : '')}
    />
  {/snippet}
  {#snippet cell(row, key)}
    {#if key === 'kind'}<KindTag kind={row.kind} />
    {:else if key === 'category'}
      {#if row.category_id}
        <span class="tag"><Icon name="folder" />{categoryName(row.category_id)}</span>
      {/if}
    {:else if key === 'status'}<StatusCell
        {row}
        onfailed={(group) => {
          app.failedOf = group;
          app.go('/history');
        }}
      />
    {:else}<Avatar id={row.user_id} />{/if}
  {/snippet}
  {#snippet primary(row)}
    {const jobs = $derived(jobsOf([row]))}
    {#if jobs.every((job) => job.status === 'paused')}
      <button class="b cmp" aria-label={T.resume} onclick={() => act(row, 'resume')}>
        <Icon name="play" /><span class="lb">{T.resume}</span>
      </button>
    {:else if jobs.some((job) => job.status !== 'finishing')}
      <button class="b cmp" aria-label={T.pause} onclick={() => act(row, 'pause')}>
        <Icon name="pause" /><span class="lb">{T.pause}</span>
      </button>
    {/if}
  {/snippet}
  {#snippet empty()}
    {#if app.jobs.length}
      <Empty icon="filter" title={T.nothingFound} text={T.nothingFoundText}>
        <button
          class="b"
          onclick={() => {
            search = '';
            user = '';
          }}
        >
          {T.resetFilters}
        </button>
      </Empty>
    {:else}
      <Empty icon="down" title={T.queueEmpty} text={T.queueEmptyText}>
        <button class="b" onclick={() => app.go('/history')}>{T.toHistory}</button>
      </Empty>
    {/if}
  {/snippet}
</DataList>

{#if moving}<MoveDialog jobs={moving} onclose={() => (moving = null)} />{/if}
{#if log}<LogDialog job={log} onclose={() => (log = null)} />{/if}
