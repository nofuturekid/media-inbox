<!--
  The one list of this app: a table on wide screens, cards on narrow ones.
  Rows with children are shown as one row that opens and closes.
-->
<script lang="ts" module>
  import type { IconName } from '../lib/icons';

  export interface ListRow {
    id: string;
    children?: ListRow[];
  }

  export interface Column<T> {
    key: string;
    label: string;
    /** Makes the column sortable. */
    value?: (row: T) => string | number;
  }

  export interface BulkAction<T> {
    label: string;
    icon: IconName;
    run: (rows: T[]) => void;
  }
</script>

<script lang="ts" generics="T extends ListRow">
  import type { Snippet } from 'svelte';
  import { T as text } from '../lib/i18n.svelte';
  import { overlay, type MenuItem } from '../lib/overlay.svelte';
  import Icon from './Icon.svelte';

  let {
    rows,
    columns = [],
    label,
    name,
    main,
    cell,
    primary,
    menu,
    bulk = [],
    wide = false,
    slim = false,
    opened = $bindable({}),
    openAll = false,
    ordering = false,
    fixed = false,
    onmove,
    onopen,
    empty,
  }: {
    rows: T[];
    columns?: Column<T>[];
    /** Heading of the first column. */
    label: string;
    name: (row: T) => string;
    main: Snippet<[T]>;
    cell?: Snippet<[T, string]>;
    primary?: Snippet<[T]>;
    menu?: (row: T) => MenuItem[];
    bulk?: BulkAction<T>[];
    /** Cards show the primary action over the full width. */
    wide?: boolean;
    /** One row each on narrow screens too, and groups look like all others. */
    slim?: boolean;
    opened?: Record<string, boolean>;
    openAll?: boolean;
    ordering?: boolean;
    /** The rows have an order of their own, so they cannot be sorted. */
    fixed?: boolean;
    onmove?: (row: T, before: T | null) => void;
    onopen?: (row: T) => void;
    empty?: Snippet;
  } = $props();

  let sort = $state<{ key: string; down: boolean } | null>(null);
  let chosen = $state<Record<string, boolean>>({});

  const childrenOf = (row: T) => (row.children ?? []) as T[];
  const isOpen = (row: T) => openAll || !!opened[row.id];

  const sorted = $derived.by(() => {
    const value = columns.find((column) => column.key === sort?.key)?.value;
    const by = sort?.key === '' ? name : value;
    if (!sort || !by || ordering) return rows;
    const direction = sort.down ? -1 : 1;
    return [...rows].sort((a, b) => {
      const [x, y] = [by(a), by(b)];
      if (typeof x === 'string') return x.localeCompare(String(y)) * direction;
      return (x - Number(y)) * direction;
    });
  });
  const visible = $derived(
    sorted.flatMap((row) => [
      { row, parent: null as T | null },
      ...(row.children && isOpen(row)
        ? childrenOf(row).map((child) => ({ row: child, parent: row as T | null }))
        : []),
    ]),
  );
  /** Everything that can be selected: single rows and the children of groups. */
  const leaves = $derived(rows.flatMap((row) => (row.children ? childrenOf(row) : [row])));
  const selection = $derived(leaves.filter((row) => chosen[row.id]));

  function sortBy(key: string) {
    if (sort?.key !== key) sort = { key, down: false };
    else sort = sort.down ? null : { key, down: true };
  }

  function choose(rows: T[], on: boolean) {
    for (const row of rows) chosen[row.id] = on;
  }

  function toggle(row: T) {
    opened[row.id] = !opened[row.id];
    if (opened[row.id]) onopen?.(row);
  }

  // Changing the order by dragging the handle or with the arrow keys

  let body = $state<HTMLElement>();
  let drag = $state<{ row: T; before: T | null; offset: number } | null>(null);

  const siblings = (row: T) => {
    const parent = visible.find((entry) => entry.row.id === row.id)?.parent ?? null;
    return parent ? childrenOf(parent) : sorted;
  };

  function grab(event: PointerEvent, row: T) {
    const handle = event.currentTarget as HTMLElement;
    const scroller = handle.closest('main')!;
    const [startY, startScroll] = [event.clientY, scroller.scrollTop];
    let y = startY;
    handle.setPointerCapture(event.pointerId);
    event.preventDefault();
    handle.focus();

    const update = () => {
      if (!drag && Math.abs(y - startY) < 4) return;
      const others = siblings(row).filter((other) => other.id !== row.id);
      const before = others.find((other) => {
        const box = body?.querySelector(`[data-id="${other.id}"]`)?.getBoundingClientRect();
        return box && y < box.top + box.height / 2;
      });
      drag = { row, before: before ?? null, offset: y - startY + scroller.scrollTop - startScroll };
    };
    const scroll = setInterval(() => {
      const box = scroller.getBoundingClientRect();
      const step = y < box.top + 70 ? -9 : y > box.bottom - 110 ? 9 : 0;
      if (step && drag) {
        scroller.scrollTop += step;
        update();
      }
    }, 16);
    const move = (event: PointerEvent) => {
      y = event.clientY;
      update();
    };
    const finish = (event: PointerEvent) => {
      clearInterval(scroll);
      handle.removeEventListener('pointermove', move);
      handle.removeEventListener('pointerup', finish);
      handle.removeEventListener('pointercancel', finish);
      if (drag && event.type === 'pointerup') onmove?.(drag.row, drag.before);
      drag = null;
    };
    handle.addEventListener('pointermove', move);
    handle.addEventListener('pointerup', finish);
    handle.addEventListener('pointercancel', finish);
  }

  function step(event: KeyboardEvent, row: T) {
    const direction = { ArrowUp: -1, ArrowDown: 1 }[event.key];
    if (!direction) return;
    event.preventDefault();
    const all = siblings(row);
    const index = all.findIndex((other) => other.id === row.id);
    if (!all[index + direction]) return;
    onmove?.(row, (direction < 0 ? all[index - 1] : all[index + 2]) ?? null);
  }

  const isLast = (row: T) =>
    drag !== null &&
    drag.before === null &&
    siblings(drag.row).findLast((other) => other.id !== drag?.row.id)?.id === row.id;
</script>

{#snippet heading(key: string, title: string)}
  <button onclick={() => sortBy(key)}>
    {title}
    {#if sort?.key === key}<Icon name={sort.down ? 'end' : 'up'} />{/if}
  </button>
{/snippet}

{#if !rows.length}
  {@render empty?.()}
{:else}
  {#if selection.length}
    <div class="selbar">
      <b>{text.selected(selection.length)}</b>
      {#each bulk as action (action.label)}
        <button
          class="b"
          aria-label={action.label}
          onclick={() => {
            action.run(selection);
            chosen = {};
          }}
        >
          <Icon name={action.icon} /><span class="lbl">{action.label}</span>
        </button>
      {/each}
      <button class="b" aria-label={text.clearSelection} onclick={() => (chosen = {})}>
        <Icon name="x" />
      </button>
    </div>
  {/if}
  <table class={{ slim, folds: rows.some((row) => row.children) }}>
    <thead>
      <tr>
        {#if ordering}
          <th class="ck"></th>
        {:else if bulk.length}
          <th class="ck">
            <input
              type="checkbox"
              aria-label={text.selectAll}
              checked={selection.length === leaves.length}
              onchange={(event) => choose(leaves, event.currentTarget.checked)}
            />
          </th>
        {/if}
        <th aria-sort={sort?.key === '' ? (sort.down ? 'descending' : 'ascending') : undefined}>
          {#if fixed}{label}{:else}{@render heading('', label)}{/if}
        </th>
        {#each columns as column (column.key)}
          <th
            aria-sort={sort?.key === column.key
              ? sort.down
                ? 'descending'
                : 'ascending'
              : undefined}
          >
            {#if column.value}{@render heading(column.key, column.label)}{:else}{column.label}{/if}
          </th>
        {/each}
        {#if primary}<th></th>{/if}
        {#if menu}<th></th>{/if}
      </tr>
    </thead>
    <tbody bind:this={body}>
      {#each visible as { row, parent } (row.id)}
        {const children = $derived(childrenOf(row))}
        <tr
          data-id={row.id}
          data-on={(children.length ? children : [row]).every((leaf) => chosen[leaf.id]) || null}
          class={{
            grp: row.children,
            subr: parent,
            drag: drag?.row.id === row.id,
            ins: drag?.before?.id === row.id,
            insb: isLast(row),
          }}
          style:transform={drag?.row.id === row.id ? `translateY(${drag.offset}px)` : null}
        >
          {#if ordering}
            <td class="ck">
              <button
                class="b w grip"
                aria-label={text.moveItem(name(row))}
                onpointerdown={(event) => grab(event, row)}
                onkeydown={(event) => step(event, row)}
              >
                <Icon name="grip" />
              </button>
            </td>
          {:else if bulk.length}
            <td class="ck">
              <input
                type="checkbox"
                aria-label={text.selectOne(name(row))}
                checked={row.children ? children.every((leaf) => chosen[leaf.id]) : chosen[row.id]}
                onchange={(event) =>
                  choose(row.children ? children : [row], event.currentTarget.checked)}
              />
            </td>
          {/if}
          <td class="main">
            {#if row.children}
              <button class="it fold" aria-expanded={isOpen(row)} onclick={() => toggle(row)}>
                <Icon name="next" />{@render main(row)}
              </button>
            {:else}
              {@render main(row)}
            {/if}
            {#if cell}
              <div class="nar">
                {#each columns as column (column.key)}{@render cell(row, column.key)}{/each}
              </div>
            {/if}
          </td>
          {#each columns as column (column.key)}
            <td class="col">{@render cell?.(row, column.key)}</td>
          {/each}
          {#if primary}<td class={{ pri: true, wide }}>
              {#if !ordering}{@render primary(row)}{/if}
            </td>{/if}
          {#if menu}
            {const items = $derived(menu(row))}
            <td class="men">
              {#if items.length}
                <button
                  class="b ico"
                  aria-label={text.actionsFor(name(row))}
                  onclick={(event) => overlay.openMenu(event.currentTarget, items)}
                >
                  <Icon name="more" />
                </button>
              {/if}
            </td>
          {/if}
        </tr>
      {/each}
    </tbody>
  </table>
{/if}
