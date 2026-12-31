<!-- What to load, then where to put it. The same for one link, for a list and for several links. -->
<script lang="ts" generics="O extends Offer">
  import type { Snippet } from 'svelte';
  import type { Folder, Kind, Offer, OfferedPreset } from '../lib/api';
  import { T } from '../lib/i18n.svelte';
  import type { What } from '../lib/offers';
  import { describeOptions, presetName } from '../lib/presets';
  import FolderPicker from './FolderPicker.svelte';
  import GoesTo from './GoesTo.svelte';
  import Icon from './Icon.svelte';

  let {
    about,
    nothing = '',
    offers,
    gone = [],
    folders,
    what = $bindable(null),
    site = '',
    several = false,
    count,
    busy = false,
    more,
    always = $bindable(false),
    canRemember = false,
    onload,
  }: {
    /** What is loaded. It scrolls together with the choices. */
    about: Snippet;
    /** Why there is nothing to choose yet. */
    nothing?: string;
    offers: O[];
    /** Types that turned out not to exist; they keep their place. */
    gone?: Kind[];
    folders: Folder[];
    what?: What | null;
    /** The one site all of it comes from. */
    site?: string;
    several?: boolean;
    /** How many items one press loads. Only for more than one link. */
    count?: (offer: O) => number;
    busy?: boolean;
    /** Something else to say before loading. */
    more?: Snippet<[O]>;
    always?: boolean;
    canRemember?: boolean;
    onload: (what: What, folder: number) => void;
  } = $props();

  /** What somebody chose stays, even if a better suggestion arrives later. */
  let chosen = $state<Partial<Record<Kind, number>>>({});
  let adding = $state(false);
  /** The folders after a new one was created. */
  let latest = $state.raw<Folder[] | null>(null);
  /** The preset the keyboard returns to. */
  let last = 0;

  const offer = $derived(offers.find((one) => one.kind === what?.kind));
  const folder = $derived(offer && (chosen[offer.kind] ?? offer.folder));
  const target = $derived((latest ?? folders).find((one) => one.id === folder));
  const items = $derived(offer && count ? count(offer) : 1);
  const reason = $derived(
    offer?.reason === 'tag'
      ? several
        ? T.fitsLinks
        : T.fitsLink
      : offer?.reason === 'last'
        ? site
          ? T.lastUsedFor(site)
          : T.lastFolder
        : offer?.reason === 'recent'
          ? T.lastFolder
          : '',
  );

  /** The big button first; the others keep their order. */
  function ordered({ presets, preset }: Offer): OfferedPreset[] {
    const big = presets.filter((one) => one.id === preset);
    return [...big, ...presets.filter((one) => one.id !== preset)];
  }

  function back(preset = what?.preset.id ?? 0) {
    last = preset;
    adding = false;
    what = null;
  }

  function takeFocus(button: HTMLElement, preset: number) {
    if (last !== preset) return;
    last = 0;
    button.focus();
  }

  /** A dialog waits with the keyboard on itself until there is something to choose. */
  function start(choices: HTMLElement) {
    if (!document.activeElement?.matches('dialog')) return;
    choices.querySelector<HTMLElement>('button:enabled, [type=checkbox]:enabled')?.focus();
  }

  $effect(() => {
    if (what && (!offer || gone.includes(what.kind))) {
      back(offers.find((one) => !gone.includes(one.kind))?.preset);
    }
  });
</script>

<div class="choices" {@attach start}>
  {@render about()}
  {#if nothing}
    <p class="mut" style="margin-top:14px">{nothing}</p>
  {:else if !what || !offer}
    <div class="what">
      {#each offers as one (one.kind)}
        {const missing = $derived(gone.includes(one.kind))}
        <section aria-label={T[one.kind]}>
          {#each ordered(one) as preset, index (preset.id)}
            <button
              class={index ? 'b' : 'first'}
              title={describeOptions(preset.options)}
              disabled={busy || missing}
              onclick={() => (what = { kind: one.kind, preset })}
              {@attach (button) => takeFocus(button, preset.id)}
            >
              {#if index}{presetName(one.kind, preset)}
              {:else}
                <Icon name={one.kind} />{T[one.kind]}
                <small>
                  <!-- Said in place of the preset, so that nothing moves. -->
                  {#if missing}{T.notOffered[one.kind]}
                  {:else}
                    {presetName(one.kind, preset)}{count ? ` · ${T.itemCount(count(one))}` : ''}
                  {/if}
                </small>
              {/if}
            </button>
          {/each}
          {#if missing}<p class="unseen" role="status">{T.notOffered[one.kind]}</p>{/if}
        </section>
      {/each}
    </div>
  {:else}
    <button class="step" onclick={() => back()}>
      <Icon name="back" />{T.changeStep(T[what.kind], presetName(what.kind, what.preset))}
    </button>
    <FolderPicker
      bind:folders={() => latest ?? folders, (all) => (latest = all)}
      kind={what.kind}
      value={folder ?? null}
      hint={{ folder: offer.folder, text: reason }}
      bind:adding
      onchoose={(id) => (chosen[offer.kind] = id)}
    />
  {/if}
</div>
{#if !nothing && what && offer && !adding}
  <!-- Stays in sight, however many folders there are. -->
  <div class="foot">
    {#if target}<GoesTo folder={target} />{/if}
    {@render more?.(offer)}
    <button class="load" disabled={busy || !items} onclick={() => onload(what!, folder!)}>
      <Icon name={what.kind} />{T.kindLoad[what.kind]}
      <small>{presetName(what.kind, what.preset)}{count ? ` · ${T.itemCount(items)}` : ''}</small>
    </button>
    {#if canRemember}
      <label class="chk"><input type="checkbox" bind:checked={always} />{T.alwaysFor(site)}</label>
    {/if}
  </div>
{/if}
