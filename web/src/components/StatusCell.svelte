<script lang="ts">
  import { type Status } from '../lib/api';
  import type { DownloadRow } from '../lib/downloads';
  import { bytes, percent, speed } from '../lib/format';
  import { fromServer, T } from '../lib/i18n.svelte';
  import type { IconName } from '../lib/icons';
  import Icon from './Icon.svelte';

  interface Props {
    row: DownloadRow;
    history?: boolean;
    /** Show the failed downloads of a group. */
    onfailed: (group: number) => void;
  }
  let { row, history = false, onfailed }: Props = $props();

  const states: Record<Status, { look: string; icon: IconName; text: string }> = $derived({
    queued: { look: 'wait', icon: 'clock', text: T.stateQueued },
    running: { look: 'run', icon: 'down', text: T.stateRunning },
    finishing: { look: 'run', icon: 'down', text: T.stateFinishing },
    paused: { look: 'pause', icon: 'pause', text: T.statePaused },
    done: { look: 'done', icon: 'ok', text: T.stateDone },
    failed: { look: 'error', icon: 'warning', text: T.stateFailed },
    canceled: { look: 'cancel', icon: 'x', text: T.stateCanceled },
  });
  const steps = $derived({
    preparing: T.statePreparing,
    waiting: T.stateWaiting,
    converting: T.stateConverting,
  });
</script>

{#snippet bar(progress: number, busy = false)}
  <div class={['bar', { busy }]}><i style:width={busy ? null : `${progress * 100}%`}></i></div>
{/snippet}

{#if row.group}
  {const group = $derived(row.group)}
  {const open = $derived(group.queued + group.running + group.finishing + group.paused)}
  {const working = $derived(group.running + group.finishing)}
  {const paused = $derived(open > 0 && group.paused === open)}
  <div class={['st', open ? (paused ? 'pause' : 'run') : 'done', !history && 'block']}>
    <span class="st">
      <Icon name={open ? (paused ? 'pause' : 'down') : 'ok'} />
      <span>{T.groupDone(group.done, group.total)}</span>
    </span>
    {#if open && !history}
      <span class="st mut">
        {paused ? T.statePaused : working ? T.groupActive(working) : T.stateQueued}
      </span>
    {/if}
    {#if group.failed}
      <button class="st error failed" onclick={() => onfailed(group.id)}>
        <Icon name="warning" />{T.groupFailed(group.failed)}
      </button>
    {/if}
    {#if !history}{@render bar(group.progress)}{/if}
  </div>
{:else if row.job}
  {const job = $derived(row.job)}
  {const state = $derived(states[job.status])}
  {const moving = $derived(['running', 'finishing', 'paused'].includes(job.status))}
  {const step = $derived(job.status === 'running' ? job.step : '')}
  <div class={['st', state.look, moving && 'block']}>
    <span class="st">
      <Icon name={state.icon} />
      <span data-pt>
        {step ? steps[step] : state.text}
        {#if step ? job.step_progress !== null : moving}
          {percent(step ? job.step_progress! : job.progress)}
        {/if}
        {#if job.speed}· {speed(job.speed)}{/if}
      </span>
    </span>
    {#if moving}{@render bar(
        step === 'converting' ? (job.step_progress ?? 1) : job.progress,
        step === 'preparing' || (step === 'converting' && job.step_progress === null),
      )}{/if}
  </div>
  {#if history && (job.error || job.size)}
    <div class="sm mut">{job.error ? fromServer(job.error) : bytes(job.size)}</div>
  {/if}
{/if}

<style>
  .block {
    display: block;
  }
  .failed {
    padding: 0;
    border: 0;
    background: none;
    text-decoration: underline;
    text-underline-offset: 3px;
    cursor: pointer;
  }
</style>
