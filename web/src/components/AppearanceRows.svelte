<!-- Language and colors; each user chooses their own. -->
<script lang="ts">
  import type { User } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { T } from '../lib/i18n.svelte';
  import Row from './Row.svelte';

  const me = $derived(app.me!);
  const saveMe = (changes: Partial<User>) => app.try(() => app.changeMe(changes));
</script>

<Row title={T.language}>
  <select
    class="in"
    aria-label={T.language}
    value={me.user.language}
    onchange={(event) => saveMe({ language: event.currentTarget.value as User['language'] })}
  >
    <option value="auto">{T.likeDevice}</option>
    <option value="de">Deutsch</option>
    <option value="en">English</option>
  </select>
</Row>
<Row title={T.appearance}>
  <select
    class="in"
    aria-label={T.appearance}
    value={me.user.theme}
    onchange={(event) => saveMe({ theme: event.currentTarget.value as User['theme'] })}
  >
    <option value="auto">{T.likeDevice}</option>
    <option value="light">{T.light}</option>
    <option value="dark">{T.dark}</option>
  </select>
</Row>
