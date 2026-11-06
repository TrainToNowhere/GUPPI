// Runtime markdown for notes, chat answers, briefings and the guide.
//
// The renderer is markdown-it. Its configuration lives in markdown-config.js
// and is shared with unplugin-vue-markdown, so static .md files and dynamic
// strings use the same rules: tables, task lists, code fences, callouts,
// images, links and mermaid fences.

import MarkdownIt from 'markdown-it'
import {t} from './store'
import {configureMarkdown} from './markdown-config'

const md = new MarkdownIt({
    html: false,
    linkify: true,
    breaks: false,
    typographer: false,
})
configureMarkdown(md, {translate: t})

export function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, (ch) => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[ch]))
}

// Inline markdown only: no paragraph wrapper, no block elements.
export function renderInline(value) {
    return md.renderInline(String(value ?? ''))
}

// A text as markdown — the wrapper carries the styling.
export function renderMarkdown(source) {
    const text = String(source ?? '').replace(/\r\n?/g, '\n')
    if (!text.trim()) return ''
    return `<div class="markdown">${md.render(text)}</div>`
}
