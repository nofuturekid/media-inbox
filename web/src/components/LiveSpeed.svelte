<script lang="ts">
  import { app } from '../lib/app.svelte';
  import { remaining, speed } from '../lib/format';
  import { T } from '../lib/i18n.svelte';

  const total = $derived(app.jobs.reduce((sum, job) => sum + job.speed, 0));
  /** The longest running download is a fair guess; waiting ones have no known size yet. */
  const left = $derived(
    app.jobs.reduce<number | null>(
      (longest, job) => (job.eta === null ? longest : Math.max(longest ?? 0, job.eta)),
      null,
    ),
  );
  const points = $derived.by(() => {
    const most = Math.max(...app.speeds, 1) * 1.1;
    const width = 200 / (app.speeds.length - 1);
    return app.speeds.map((value, i) => `${i * width},${44 - (value / most) * 42}`).join(' ');
  });
</script>

<div class="live">
  <div><b>{speed(total)}</b>{T.total}</div>
  <div><b>{remaining(left)}</b>{T.remaining}</div>
  <svg viewBox="0 0 200 46" preserveAspectRatio="none" role="img" aria-label={T.speedHistory}>
    <polyline
      {points}
      fill="none"
      stroke="currentColor"
      stroke-width="2.5"
      vector-effect="non-scaling-stroke"
    />
  </svg>
</div>
