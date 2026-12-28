<!-- Opened on the new device after scanning the code. -->
<script lang="ts">
  import Field from '../components/Field.svelte';
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { browserName, deviceName } from '../lib/device';
  import { fromServer, T } from '../lib/i18n.svelte';

  const code = location.hash.slice(1);
  let name = $state(browserName());
  void deviceName().then((better) => {
    // Unless something was typed already.
    if (name === browserName()) name = better;
  });
  let error = $state('');

  async function pair(event: SubmitEvent) {
    event.preventDefault();
    try {
      await api('POST', '/pair', { code, name, kind: 'browser' });
      history.replaceState(null, '', '/');
      app.path = '/';
      await app.start();
      app.say(T.phoneConnectedText);
    } catch (problem) {
      error = fromServer((problem as Error).message);
    }
  }
</script>

<form class="page" onsubmit={pair}>
  <img class="logo" src="/icon-192.png" alt="" />
  <h1>{T.pairTitle}</h1>
  <p class="mut" style="margin:-10px 0 20px">{T.pairText}</p>
  {#if error}<p class="form-error" role="alert">{error}</p>{/if}
  <Field label={T.deviceName}><input class="in" maxlength="60" bind:value={name} /></Field>
  <button class="b p w">{T.pairButton}</button>
</form>
