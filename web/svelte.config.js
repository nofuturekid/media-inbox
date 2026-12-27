import { vitePreprocess } from '@sveltejs/vite-plugin-svelte';

export default {
  preprocess: vitePreprocess(),
  compilerOptions: {
    // Dialogs are created anew each time and deliberately start with a copy of their input.
    warningFilter: (warning) => warning.code !== 'state_referenced_locally',
  },
};
