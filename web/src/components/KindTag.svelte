<script lang="ts">
  import type { Kind } from '../lib/api';
  import { T } from '../lib/i18n.svelte';
  import Icon from './Icon.svelte';

  let { kind, text }: { kind: Kind; text?: string } = $props();
</script>

<span class="tag"><Icon name={kind} />{text ?? T[kind]}</span>
