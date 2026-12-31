<!-- The whole path of the folder that is chosen. -->
<script lang="ts">
  import type { Folder } from '../lib/api';
  import { T } from '../lib/i18n.svelte';
  import Icon from './Icon.svelte';

  let { folder }: { folder: Folder } = $props();
</script>

<div class="target">
  <Icon name="folder" />
  <div><span class="sm mut">{T.goesTo}</span><b>{folder.full_path}/</b></div>
</div>
