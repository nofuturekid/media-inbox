<script lang="ts">
  import { api, type Stat } from '../lib/api';
  import { app, kinds, userName } from '../lib/app.svelte';
  import { bytes, number, percent, speed } from '../lib/format';
  import { T } from '../lib/i18n.svelte';

  type Period = 'days' | 'weeks' | 'months';
  let period = $state<Period>('weeks');
  let stats = $state<Stat[]>([]);
  let storage = $state<{ total: number; free: number } | null>(null);

  const text = $derived({
    days: [T.days7, T.perDay],
    weeks: [T.weeks12, T.perWeek],
    months: [T.months12, T.perMonth],
  } satisfies Record<Period, string[]>);

  const day = (date: Date) =>
    [date.getFullYear(), date.getMonth() + 1, date.getDate()]
      .map((part) => String(part).padStart(2, '0'))
      .join('-');

  /** The bars of the chart; each one starts at a day and ends where the next begins. */
  const buckets = $derived.by(() => {
    const now = new Date();
    const count = period === 'days' ? 7 : 12;
    return Array.from({ length: count }, (_, index) => {
      const back = count - 1 - index;
      if (period === 'months') {
        const start = new Date(now.getFullYear(), now.getMonth() - back, 1);
        return {
          from: day(start),
          label: start.toLocaleDateString(T.locale, { month: 'short' }).replace('.', ''),
        };
      }
      const length = period === 'days' ? 1 : 7;
      const start = new Date(now.getFullYear(), now.getMonth(), now.getDate());
      start.setDate(start.getDate() - (back + 1) * length + 1);
      const format: Intl.DateTimeFormatOptions =
        period === 'days' ? { weekday: 'short' } : { day: 'numeric', month: 'numeric' };
      return { from: day(start), label: start.toLocaleDateString(T.locale, format) };
    });
  });
  const bars = $derived(
    buckets.map(({ from, label }, index) => {
      const until = buckets[index + 1]?.from ?? '9999';
      const inside = stats.filter((stat) => stat.day >= from && stat.day < until);
      return { label, bytes: sum(inside, 'bytes') };
    }),
  );
  const most = $derived(Math.max(...bars.map((bar) => bar.bytes), 1));

  const sum = (stats: Stat[], key: 'bytes' | 'downloads' | 'failed' | 'seconds') =>
    stats.reduce((total, stat) => total + stat[key], 0);
  const total = $derived(sum(stats, 'bytes'));
  const attempts = $derived(sum(stats, 'downloads') + sum(stats, 'failed'));

  function shares(name: (stat: Stat) => string, from = stats) {
    const result = new Map<string, number>();
    for (const stat of from) {
      const key = name(stat);
      result.set(key, (result.get(key) ?? 0) + stat.bytes);
    }
    return [...result].filter(([, size]) => size).sort((a, b) => b[1] - a[1]);
  }
  const parts = $derived([
    [T.byType, shares((stat) => T[kinds.find((kind) => kind === stat.kind) ?? 'video'])],
    ...(app.several ? [[T.byPerson, shares((stat) => userName(stat.user_id))] as const] : []),
  ] as const);
  const sites = $derived(
    shares(
      (stat) => stat.site_name || T.otherSites,
      stats.filter((stat) => stat.user_id === app.me?.user.id),
    ).slice(0, 8),
  );

  $effect(() => {
    const since = buckets[0]!.from;
    void app.historyVersion;
    void app.try(async () => {
      stats = await api<Stat[]>('GET', `/stats?since=${since}`);
      storage = await api('GET', '/storage');
    });
  });
</script>

{#snippet shareRows(rows: [string, number][])}
  {#each rows as [name, size] (name)}
    <div class="hb">
      <span>{name}</span>
      <span><i style:width="{(size / rows[0]![1]) * 100}%"></i></span>
      <span>{bytes(size)}</span>
    </div>
  {/each}
{/snippet}

<div class="chips">
  {#each ['days', 'weeks', 'months'] as const as key (key)}
    <button class="chip" aria-pressed={period === key} onclick={() => (period = key)}>
      {text[key][0]}
    </button>
  {/each}
</div>
<div class="big">
  <div><b>{bytes(total)}</b>{T.downloaded}</div>
  <div><b>{number(sum(stats, 'downloads'), 0)}</b>{T.downloads}</div>
  <div><b>{speed(total / (sum(stats, 'seconds') || 1))}</b>{T.onAverage}</div>
  <div><b>{percent(sum(stats, 'failed') / (attempts || 1))}</b>{T.failedShare}</div>
</div>
<h2>{text[period][1]}</h2>
<div class="cols">
  {#each bars as bar, index (index)}
    <div class={{ now: index === bars.length - 1 }}>
      <span>
        {bar.bytes ? number(bar.bytes / 1e9, bar.bytes < 1e9 ? 2 : bar.bytes < 1e10 ? 1 : 0) : ''}
      </span>
      <i style:height="{(bar.bytes / most) * 78}%"></i>
      <span class={{ alt: bars.length > 8 && index % 2 === 0 }}>{bar.label}</span>
    </div>
  {/each}
</div>
<div class="two">
  {#each parts as [title, rows] (title)}
    {#if rows.length}
      <section>
        <h2>{title}</h2>
        {@render shareRows(rows)}
      </section>
    {/if}
  {/each}
  {#if storage}
    <section>
      <h2>{T.storage}</h2>
      <p style="margin:7px 0">{T.storageFree(bytes(storage.free), bytes(storage.total))}</p>
      <div class="bar" style="height:16px;color:var(--ac)">
        <i style:width="{(1 - storage.free / storage.total) * 100}%"></i>
      </div>
    </section>
  {/if}
  {#if sites.length}
    <!-- Folded, so that the names are not on the screen for everyone in the room. -->
    <details>
      <summary><h2>{T.yourSites}</h2></summary>
      {@render shareRows(sites)}
    </details>
  {/if}
</div>
<p class="mut sm" style="margin-top:28px">{T.statsNote} {app.several ? T.statsForAll : ''}</p>
