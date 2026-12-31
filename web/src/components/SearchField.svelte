<!-- A field that makes the list below it shorter. -->
<script lang="ts">
  let { label, value = $bindable() }: { label: string; value: string } = $props();
</script>

<input
  class="in"
  type="search"
  placeholder={label}
  aria-label={label}
  bind:value
  onkeydown={(event) => {
    // The first press only clears the field; it must not close the dialog.
    if (event.key !== 'Escape' || !value) return;
    event.preventDefault();
    event.stopPropagation();
    value = '';
  }}
/>
