<script lang="ts">
  import Avatar from '../components/Avatar.svelte';
  import DataList from '../components/DataList.svelte';
  import Empty from '../components/Empty.svelte';
  import Icon from '../components/Icon.svelte';
  import Item from '../components/Item.svelte';
  import KindTag from '../components/KindTag.svelte';
  import StatusCell from '../components/StatusCell.svelte';
  import { api, type Group, type Job } from '../lib/api';
  import { app, kinds } from '../lib/app.svelte';
  import { groupRow, groupRows, jobRow, jobsOf, type DownloadRow } from '../lib/downloads';
  import { ago, siteName } from '../lib/format';
  import { T } from '../lib/i18n.svelte';
  import { overlay, type MenuItem } from '../lib/overlay.svelte';
  import DeleteDialog from '../sheets/DeleteDialog.svelte';
  import LogDialog from '../sheets/LogDialog.svelte';
  import MoveDialog from '../sheets/MoveDialog.svelte';

  const PAGE = 100;

  let search = $state('');
  const noFilters = { user: '', status: '', kind: '', folder: '', group: '' };
  const failedOf = (group: number) => ({ ...noFilters, status: 'failed', group: String(group) });
  let filters = $state(app.failedOf === null ? { ...noFilters } : failedOf(app.failedOf));
  app.failedOf = null;
  let showFilters = $state(false);

  /** Without filters: jobs without a group. With filters: everything that matches. */
  let jobs = $state<Job[]>([]);
  /** The finished parts of the groups that were opened. */
  let members = $state<Record<number, Job[]>>({});
  let complete = $state(false);
  let loaded = $state(false);

  let moving = $state<Job[] | null>(null);
  let deleting = $state<Job[] | null>(null);
  let log = $state<Job | null>(null);

  const filtered = $derived(
    search.trim() !== '' || Object.values(filters).some((value) => value !== ''),
  );
  const finished = (group: Group) => group.done + group.failed + group.canceled > 0;

  const rows = $derived.by(() => {
    if (filtered) return groupRows(jobs, app.groups);
    const oldest = complete ? 0 : (jobs.at(-1)?.finished_at ?? 0);
    const groups = app.groups
      .filter((group) => finished(group) && (group.finished_at ?? 0) >= oldest)
      .map((group) => groupRow(group, members[group.id] ?? []));
    const time = (row: DownloadRow) => row.group?.finished_at ?? row.job?.finished_at ?? 0;
    // Right after a filter is taken away, its results are still here, also those of groups.
    const single = jobs.filter((job) => job.group_id === null);
    return [...single.map(jobRow), ...groups].sort((a, b) => time(b) - time(a));
  });
  /** Exactly the failed downloads of one group; it may have more than are loaded here. */
  const failedGroup = $derived(
    JSON.stringify(filters) === JSON.stringify(failedOf(Number(filters.group))) && !search.trim()
      ? app.groups.find((group) => String(group.id) === filters.group)
      : undefined,
  );
  const failed = $derived(
    failedGroup?.failed ??
      jobs.filter((job) => job.status === 'failed').length +
        (filtered ? 0 : app.groups.reduce((sum, group) => sum + group.failed, 0)),
  );

  function query(extra: Record<string, string>): string {
    const all: Record<string, string> = { view: 'history', ...extra };
    if (filtered) Object.assign(all, filters, { search: search.trim() });
    else all.group ??= '0';
    return new URLSearchParams(Object.entries(all).filter(([, value]) => value !== '')).toString();
  }

  let request = 0;

  async function load() {
    const mine = ++request;
    // Keep the number of entries that are shown when something changes in the background.
    const wanted = Math.max(PAGE, jobs.length);
    const result: Job[] = [];
    let page: Job[];
    do {
      const before = result.at(-1)?.id;
      page = await api<Job[]>('GET', `/jobs?${query(before ? { before: String(before) } : {})}`);
      result.push(...page);
    } while (page.length === PAGE && result.length < wanted);
    if (mine !== request) return;
    jobs = result;
    complete = page.length < PAGE;
    loaded = true;
    for (const id of Object.keys(members)) void loadMembers(Number(id));
  }

  async function loadMore() {
    const page = await api<Job[]>('GET', `/jobs?${query({ before: String(jobs.at(-1)!.id) })}`);
    jobs.push(...page);
    complete = page.length < PAGE;
  }

  async function loadMembers(group: number) {
    const result: Job[] = [];
    let page: Job[];
    do {
      const before = result.length ? `&before=${result.at(-1)!.id}` : '';
      page = await api<Job[]>('GET', `/jobs?view=history&group=${group}${before}`);
      result.push(...page);
    } while (page.length === PAGE);
    members[group] = result;
  }

  // Load again when a filter changes or a download ends; typing waits for a short pause.
  $effect(() => {
    void [app.historyVersion, search, ...Object.values(filters)];
    const timer = setTimeout(() => void app.try(load), loaded ? 200 : 0);
    return () => clearTimeout(timer);
  });

  /** A closed group is not loaded yet, but actions need its jobs. */
  async function withJobs(rows: DownloadRow[], run: (jobs: Job[]) => void) {
    await app.try(async () => {
      for (const { group } of rows) {
        if (group && !filtered && !members[group.id]) await loadMembers(group.id);
      }
      run(rows.flatMap(({ group, job }) => (group ? jobsInHistory(group.id) : job ? [job] : [])));
    });
  }
  const jobsInHistory = (group: number) =>
    filtered ? jobs.filter((job) => job.group_id === group) : (members[group] ?? []);

  /** Failed and canceled downloads continue; finished ones are loaded once more. */
  async function again(jobs: Job[]) {
    const known = (job: Job) => app.folders.some((folder) => folder.id === job.folder_id);
    // Nobody can say where to load these again, so the question is asked.
    const open = jobs.filter((job) => job.status === 'done' && !known(job));
    const clear = jobs.filter((job) => !open.includes(job));
    await app.try(async () => {
      for (const job of clear) {
        if (job.status !== 'done') await api('POST', `/jobs/${job.id}/resume`);
        else {
          const { url, kind, title, thumbnail, options, folder_id: folder } = job;
          const body = { url, kind, title, thumbnail, options, folder, again: true };
          await api('POST', '/jobs', body);
        }
      }
      if (clear.length) {
        app.say(T.startedMany(clear.length), T.show, () => app.go('/downloads'));
      }
      if (open.length === 1) overlay.share = { url: open[0]!.url, ask: true };
      else if (open.length) await app.decideTogether(open.map((job) => job.url));
    });
  }

  async function retryAll() {
    await app.try(async () => {
      if (failedGroup) {
        await api('POST', `/groups/${failedGroup.id}/retry`);
        return;
      }
      for (const job of jobs.filter((job) => job.status === 'failed')) {
        await api('POST', `/jobs/${job.id}/resume`);
      }
      if (filtered) return;
      for (const group of app.groups.filter((group) => group.failed)) {
        await api('POST', `/groups/${group.id}/retry`);
      }
    });
  }

  function menu(row: DownloadRow): MenuItem[] {
    const items: MenuItem[] = [];
    if (row.job) {
      items.push({ label: T.loadAgain, icon: 'retry', run: () => again([row.job!]) });
    } else if (row.group?.failed) {
      const run = () => app.try(() => api('POST', `/groups/${row.group!.id}/retry`));
      items.push({ label: T.retryFailed, icon: 'retry', run });
    }
    items.push({
      label: T.changeFolder,
      icon: 'folder',
      run: () => withJobs([row], (jobs) => (moving = jobs)),
    });
    if (row.job) items.push({ label: T.log, icon: 'log', run: () => (log = row.job!) });
    items.push(
      { label: T.copyLink, icon: 'link', run: () => app.copy(row.url) },
      {
        label: T.deleteDots,
        icon: 'trash',
        danger: true,
        run: () => withJobs([row], (jobs) => (deleting = jobs)),
      },
    );
    return items;
  }
</script>

<div class="tools">
  <input
    class="in q"
    type="search"
    placeholder={T.search}
    aria-label={T.search}
    bind:value={search}
  />
  <button class="b ftog" aria-expanded={showFilters} onclick={() => (showFilters = !showFilters)}>
    <Icon name="filter" />{T.filters}
  </button>
  <div class={['filters', { open: showFilters }]}>
    {#if app.several}
      <select class="in" aria-label={T.who} bind:value={filters.user}>
        <option value="">{T.everyone}</option>
        {#each app.users as { id, name } (id)}<option value={String(id)}>{name}</option>{/each}
      </select>
    {/if}
    <select class="in" aria-label={T.status} bind:value={filters.status}>
      <option value="">{T.anyStatus}</option>
      <option value="done">{T.stateDone}</option>
      <option value="failed">{T.stateFailed}</option>
      <option value="canceled">{T.stateCanceled}</option>
    </select>
    <select class="in" aria-label={T.type} bind:value={filters.kind}>
      <option value="">{T.anyType}</option>
      {#each kinds as kind (kind)}<option value={kind}>{T[kind]}</option>{/each}
    </select>
    <select class="in" aria-label={T.folder} bind:value={filters.folder}>
      <option value="">{T.anyFolder}</option>
      {#each app.folders as { id, full_path } (id)}
        <option value={String(id)}>{full_path}</option>
      {/each}
    </select>
  </div>
</div>
{#if filters.group}
  <p>
    <button class="b" title={T.resetFilters} onclick={() => (filters = { ...noFilters })}>
      {app.groups.find((group) => String(group.id) === filters.group)?.title}<Icon name="x" />
    </button>
  </p>
{/if}
{#if failed}
  <div class="note flex">
    <span style="flex:1">{T.failedNote(failed)}</span>
    <button class="b" onclick={retryAll}><Icon name="retry" />{T.retryAll}</button>
  </div>
{/if}

{#if loaded}
  <DataList
    {rows}
    label={T.entry}
    name={(row) => row.title}
    columns={[
      { key: 'kind', label: T.type, value: (row) => row.kind },
      { key: 'folder', label: T.folder, value: (row) => row.folder },
      { key: 'status', label: T.status, value: (row) => row.job?.status ?? '' },
      {
        key: 'when',
        label: T.when,
        value: (row) => -(row.group?.finished_at ?? row.job?.finished_at ?? 0),
      },
      ...(app.several
        ? [{ key: 'user', label: T.who, value: (row: DownloadRow) => row.user_id }]
        : []),
    ]}
    openAll={filtered}
    onopen={(row) => row.group && !filtered && app.try(() => loadMembers(row.group!.id))}
    bulk={[
      { label: T.loadAgain, icon: 'retry', run: (rows) => again(jobsOf(rows)) },
      { label: T.changeFolder, icon: 'folder', run: (rows) => (moving = jobsOf(rows)) },
      { label: T.delete, icon: 'trash', run: (rows) => (deleting = jobsOf(rows)) },
    ]}
    {menu}
  >
    {#snippet main(row)}
      <Item
        title={row.title}
        thumbnail={row.thumbnail}
        icon={row.group ? 'list' : row.kind}
        note={siteName(row) + (row.group ? ` · ${T.itemCount(row.group.total)}` : '')}
      />
    {/snippet}
    {#snippet cell(row, key)}
      {#if key === 'kind'}{#if !row.group || row.children?.length}<KindTag kind={row.kind} />{/if}
      {:else if key === 'folder'}
        {#if row.folder}
          <span class="tag path"><Icon name="folder" />{row.folder}</span>
        {/if}
      {:else if key === 'status'}<StatusCell
          {row}
          history
          onfailed={(group) => {
            search = '';
            filters = failedOf(group);
          }}
        />
      {:else if key === 'when'}
        <span class="sm">{ago(row.group?.finished_at ?? row.job?.finished_at ?? 0)}</span>
      {:else}<Avatar id={row.user_id} />{/if}
    {/snippet}
    {#snippet empty()}
      {#if filtered}
        <Empty icon="filter" title={T.nothingFound} text={T.nothingFoundText}>
          <button
            class="b"
            onclick={() => {
              search = '';
              filters = { ...noFilters };
            }}
          >
            {T.resetFilters}
          </button>
        </Empty>
      {:else}<Empty icon="clock" title={T.historyEmpty} text={T.historyEmptyText} />{/if}
    {/snippet}
  </DataList>
  {#if !complete}
    <p class="more"><button class="b" onclick={() => app.try(loadMore)}>{T.loadMore}</button></p>
  {/if}
{/if}

{#if moving}<MoveDialog jobs={moving} onclose={() => (moving = null)} />{/if}
{#if deleting}<DeleteDialog jobs={deleting} onclose={() => (deleting = null)} />{/if}
{#if log}<LogDialog job={log} onclose={() => (log = null)} />{/if}
