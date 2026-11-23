// Shared markdown-it configuration. It is used in two places:
//
//   * at build time by unplugin-vue-markdown for static .md files
//   * at runtime by src/markdown/index.js for notes, chat answers and the FAQ
//
// Keeping both on the same configuration means a table, a task list or a
// mermaid block looks the same no matter where it comes from.

import mark from 'markdown-it-mark'
import taskLists from 'markdown-it-task-lists'

const CALLOUT_KEYS = {
    NOTE: 'markdown.callout.note',
    INFO: 'markdown.callout.info',
    TIP: 'markdown.callout.tip',
    IMPORTANT: 'markdown.callout.important',
    WARNING: 'markdown.callout.warning',
    CAUTION: 'markdown.callout.caution',
}

// English titles by i18n key, used when no translate function is given.
const CALLOUT_FALLBACK = {
    [CALLOUT_KEYS.NOTE]: 'Note',
    [CALLOUT_KEYS.INFO]: 'Info',
    [CALLOUT_KEYS.TIP]: 'Tip',
    [CALLOUT_KEYS.IMPORTANT]: 'Important',
    [CALLOUT_KEYS.WARNING]: 'Warning',
    [CALLOUT_KEYS.CAUTION]: 'Caution',
}

function calloutRule(md, translate) {
    md.core.ruler.after('inline', 'app_callouts', (state) => {
        const tokens = state.tokens
        const stack = []
        for (let index = 0; index < tokens.length; index++) {
            const token = tokens[index]
            if (token.type === 'blockquote_open') {
                stack.push({open: token, type: calloutType(tokens, index)})
            } else if (token.type === 'blockquote_close') {
                const entry = stack.pop()
                if (!entry?.type) continue
                entry.open.meta = {...(entry.open.meta || {}), callout: entry.type}
                token.meta = {...(token.meta || {}), callout: entry.type}
            }
        }
    })

    md.renderer.rules.blockquote_open = (tokens, index) => {
        const type = tokens[index].meta?.callout
        if (!type) return '<blockquote class="md-quote">\n'
        const title = md.utils.escapeHtml(translate(CALLOUT_KEYS[type]))
        return `<div class="md-callout md-callout-${type.toLowerCase()}">` +
            `<div class="md-callout-title">${title}</div><div class="md-callout-body">\n`
    }
    md.renderer.rules.blockquote_close = (tokens, index) =>
        tokens[index].meta?.callout ? '</div></div>\n' : '</blockquote>\n'
}

function calloutType(tokens, openIndex) {
    for (let index = openIndex + 1; index < tokens.length; index++) {
        const token = tokens[index]
        if (token.type === 'blockquote_close') return null
        if (token.type !== 'inline') continue
        const first = token.children?.[0]
        if (first?.type !== 'text') return null
        const match = first.content.match(/^\[!(NOTE|INFO|TIP|IMPORTANT|WARNING|CAUTION)\]\s*/i)
        if (!match) return null
        first.content = first.content.slice(match[0].length)
        if (!first.content) token.children.shift()
        return match[1].toUpperCase()
    }
    return null
}

// A bare link to an image file is shown as the image: a captured note keeps an
// image URL as plain text, and the address alone tells nobody what it shows.
// Only bare links (linkify, <autolink>) — a written [text](url) stays a link.
const IMAGE_PATH = /\.(png|jpe?g|gif|webp|svg)$/i

function isImageUrl(href) {
    try {
        return IMAGE_PATH.test(new URL(href).pathname)
    } catch (_) {
        return false
    }
}

function imageLinkRule(md) {
    md.core.ruler.push('app_image_links', (state) => {
        for (const block of state.tokens) {
            const children = block.type === 'inline' ? block.children : null
            if (!children) continue
            for (let index = 0; index + 2 < children.length; index++) {
                const open = children[index]
                if (open.type !== 'link_open' || !['linkify', 'autolink'].includes(open.markup)) continue
                if (children[index + 2].type !== 'link_close') continue
                const href = open.attrGet('href')
                if (!isImageUrl(href)) continue
                const image = new state.Token('image', 'img', 0)
                image.attrs = [['src', href], ['alt', '']]
                image.children = []
                image.content = ''
                children.splice(index, 3, image)
            }
        }
    })
}

export function configureMarkdown(md, options = {}) {
    const translate = options.translate || ((key) => CALLOUT_FALLBACK[key] || key)

    // A "---" line is always a separator. With setext headings on, a "---"
    // right under a line of text would turn that line into a heading and the
    // separator would vanish; headings are written with "#".
    md.disable('lheading')

    md.use(mark)
    md.use(taskLists, {enabled: true, label: false, labelAfter: true})
    calloutRule(md, translate)
    imageLinkRule(md)

    // Fences: normal code gets the app's code block wrapper; a mermaid fence
    // stays a text block until MarkdownContent.vue hands it to mermaid.
    md.renderer.rules.fence = (tokens, index) => {
        const token = tokens[index]
        const info = token.info.trim().split(/\s+/)[0] || ''
        const content = md.utils.escapeHtml(token.content)
        if (info.toLowerCase() === 'mermaid') {
            return `<pre class="mermaid">${content}</pre>\n`
        }
        const language = info ? ` class="language-${md.utils.escapeHtml(info)}"` : ''
        return `<pre class="md-code"><code${language}>${content}</code></pre>\n`
    }

    // Tables keep the app's wrapper so wide tables scroll inside the card and
    // never push the page sideways.
    md.renderer.rules.table_open = () => '<div class="md-table-wrap"><table class="md-table">\n'
    md.renderer.rules.table_close = () => '</table></div>\n'

    const image = md.renderer.rules.image
    md.renderer.rules.image = (tokens, index, opts, env, self) => {
        tokens[index].attrSet('class', 'md-image')
        tokens[index].attrSet('loading', 'lazy')
        // Remote images must not tell their host which page (or note) asked.
        tokens[index].attrSet('referrerpolicy', 'no-referrer')
        return image(tokens, index, opts, env, self)
    }

    const linkOpen = md.renderer.rules.link_open ||
        ((tokens, index, opts, env, self) => self.renderToken(tokens, index, opts))
    md.renderer.rules.link_open = (tokens, index, opts, env, self) => {
        tokens[index].attrSet('class', 'ext-link')
        tokens[index].attrSet('target', '_blank')
        tokens[index].attrSet('rel', 'noopener noreferrer')
        return linkOpen(tokens, index, opts, env, self)
    }
}
