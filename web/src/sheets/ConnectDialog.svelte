<!-- Shows a QR code; the phone that scans it is signed in to the same account. -->
<script lang="ts">
  import qrcode from 'qrcode-generator';
  import Dialog from '../components/Dialog.svelte';
  import Field from '../components/Field.svelte';
  import Icon from '../components/Icon.svelte';
  import { api, type Device } from '../lib/api';
  import { fromServer, T } from '../lib/i18n.svelte';

  let { onclose }: { onclose: () => void } = $props();

  let pairing = $state<{ id: number; url: string; expires_at: number } | null>(null);
  let device = $state<Device | null>(null);
  let name = $state('');
  let error = $state('');
  let left = $state(0);

  const code = $derived.by(() => {
    if (!pairing) return '';
    const qr = qrcode(0, 'M');
    qr.addData(pairing.url);
    qr.make();
    const size = qr.getModuleCount();
    let path = '';
    for (let y = 0; y < size; y++) {
      for (let x = 0; x < size; x++) if (qr.isDark(y, x)) path += `M${x} ${y}h1v1h-1z`;
    }
    return { size, path };
  });

  async function begin() {
    pairing = await api('POST', '/pairings');
  }

  $effect(() => {
    let busy = false;
    const tick = async () => {
      if (busy || device) return;
      busy = true;
      try {
        left = pairing ? Math.max(0, Math.round(pairing.expires_at - Date.now() / 1000)) : 0;
        if (!left) await begin();
        const answer = await api<{ device: Device | null }>('GET', `/pairings/${pairing!.id}`);
        if (answer.device) {
          device = answer.device;
          name = device.name;
        }
        error = '';
      } catch (problem) {
        error = fromServer((problem as Error).message);
      }
      busy = false;
    };
    void tick();
    const timer = setInterval(tick, 1000);
    return () => clearInterval(timer);
  });

  async function finish() {
    try {
      if (name.trim() && name !== device!.name) {
        await api('PATCH', `/devices/${device!.id}`, { name });
      }
      onclose();
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
  }
</script>

{#if device}
  <Dialog title={T.phoneConnected} {error} {onclose} onsubmit={finish}>
    <p style="margin-bottom:14px"><Icon name="ok" /> {T.phoneConnectedText}</p>
    <Field label={T.deviceName}><input class="in" maxlength="60" bind:value={name} /></Field>
    {#snippet footer()}<button class="b p">{T.done}</button>{/snippet}
  </Dialog>
{:else}
  <Dialog title={T.connectPhone} {error} {onclose}>
    <div class="qr">
      <b>{T.scanCode}</b>
      {#if code}
        <div class="code">
          <svg viewBox="0 0 {code.size} {code.size}" role="img" aria-label="QR">
            <path d={code.path} fill="#000" shape-rendering="crispEdges" />
          </svg>
        </div>
        <p class="sm mut">
          {T.codeExpires(`${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`)}
        </p>
      {/if}
      <p>{T.scanHelp}</p>
    </div>
  </Dialog>
{/if}
