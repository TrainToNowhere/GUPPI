import {defineConfig} from 'vite'
import vue from '@vitejs/plugin-vue'
import Markdown from 'unplugin-vue-markdown/vite'
import {fileURLToPath, URL} from 'node:url'
import {configureMarkdown} from './src/markdown-config.js'

export default defineConfig({
    plugins: [
        vue({include: [/\.vue$/, /\.md$/]}),
        Markdown({
            markdownItOptions: {
                html: false,
                linkify: true,
                breaks: false,
                typographer: false,
            },
            markdownItSetup(md) {
                configureMarkdown(md)
            },
        }),
    ],
    base: '/vue-assets/',
    build: {
        outDir: fileURLToPath(new URL('../mindunload/web/vue_dist', import.meta.url)),
        emptyOutDir: true,
        sourcemap: false,
    },
})
