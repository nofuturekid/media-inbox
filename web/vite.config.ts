import { svelte } from '@sveltejs/vite-plugin-svelte';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [svelte()],
  build: { outDir: '../media_inbox/web', emptyOutDir: true, assetsInlineLimit: 0 },
  server: { proxy: { '^/(api|icon-)': 'http://127.0.0.1:8787' } },
});
