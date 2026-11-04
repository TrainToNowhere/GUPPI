import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'

export default defineConfig({
  plugins: [vue()],
  base: '/vue-assets/',
  build: {
    outDir: fileURLToPath(new URL('../mindunload/web/vue_dist', import.meta.url)),
    emptyOutDir: true,
    sourcemap: false,
  },
})
