import {store, t} from './store'
import {escapeHtml, renderInline, renderMarkdown} from './markdown'

export const locale = () => store.language === 'de' ? 'de-DE' : 'en-GB'

export {escapeHtml}

// Turns links into real anchors: "[label](https://…)" and bare "https://…".
// The text is escaped before, so the href only contains safe characters.
function linkify(html) {
    const anchor = (label, url) => `<a class="ext-link" href="${url}" target="_blank" rel="noopener noreferrer">${label}</a>`
    return html
        .replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g, (match, label, url) => anchor(label, url))
        .replace(/(^|[\s(*])((?:https?:\/\/)[^\s<]+)/g, (match, lead, url) => {
            const trimmed = url.replace(/[.,;:!?)*\]}]+$/, '')
            const tail = url.slice(trimmed.length)
            if (!trimmed) return match
            return `${lead}${anchor(trimmed, trimmed)}${tail}`
        })
}

// Plain text with links turned into anchors — for chat bubbles and notes.
export function richText(value) {
    return linkify(escapeHtml(value))
}

// The inline markdown of a text: emphasis, code, highlights and links.
// The full renderer in markdown.js knows all of them.
export function inlineMarkdown(value) {
    return renderInline(value)
}

// True when the user has marked text with the mouse — clicks on rows must
// not open the editor then, otherwise the selection would be lost at once.
// The selection has to lie inside the clicked element, an old one somewhere
// else must not block the row.
export function hasTextSelection(event) {
    const selection = window.getSelection?.()
    if (!selection || selection.isCollapsed) return false
    if (!selection.toString().trim()) return false
    const node = selection.anchorNode
    const host = event?.currentTarget
    if (node && host && typeof host.contains === 'function') return host.contains(node)
    return true
}

// True when the click landed on a link inside the row.
export function isLinkClick(event) {
    return Boolean(event?.target?.closest?.('a'))
}

// Links inside the app open in a new tab — in this tab they would replace the
// app itself.
export function openLink(url) {
    if (url) window.open(url, '_blank', 'noopener')
}

export function asDate(iso) {
    if (!iso) return null
    const text = String(iso)
    const value = new Date(/^\d{4}-\d{2}-\d{2}$/.test(text) ? `${text}T00:00` : text)
    return Number.isNaN(value.getTime()) ? null : value
}

export function dateOnly(iso) {
    const d = asDate(iso)
    return d ? new Intl.DateTimeFormat(locale(), {day: '2-digit', month: '2-digit', year: 'numeric'}).format(d) : ''
}

export function timeOnly(iso) {
    const d = asDate(iso)
    return d ? new Intl.DateTimeFormat(locale(), {hour: '2-digit', minute: '2-digit'}).format(d) : ''
}

export function dateTime(iso) {
    const d = asDate(iso)
    return d ? `${dateOnly(iso)} ${timeOnly(iso)}` : '—'
}

export function dateTimeShort(iso) {
    const d = asDate(iso)
    if (!d) return '—'
    return new Intl.DateTimeFormat(locale(), {
        day: '2-digit',
        month: '2-digit',
        hour: '2-digit',
        minute: '2-digit'
    }).format(d)
}

export function inputValue(iso) {
    return iso ? String(iso).slice(0, 16) : ''
}

export function localIso(date) {
    const pad = (value) => String(value).padStart(2, '0')
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export function longDate(d = new Date()) {
    return new Intl.DateTimeFormat(locale(), {
        weekday: 'long',
        day: 'numeric',
        month: 'long',
        year: 'numeric'
    }).format(d)
}

export function weekdayShort(d) {
    return new Intl.DateTimeFormat(locale(), {weekday: 'short'}).format(d)
}

export function weekdayLong(d) {
    return new Intl.DateTimeFormat(locale(), {weekday: 'long'}).format(d)
}

export function dueLabel(iso) {
    if (!iso) return ''
    const d = asDate(iso)
    if (!d) return ''
    const now = new Date()
    const day = new Date(d.getFullYear(), d.getMonth(), d.getDate())
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
    const diff = Math.round((day - today) / 86400000)
    if (diff < 0) return t('due.overdue', {date: dateOnly(iso)})
    if (diff === 0) return t('due.today')
    if (diff === 1) return t('due.tomorrow')
    return new Intl.DateTimeFormat(locale(), {weekday: 'short', day: 'numeric', month: 'long'}).format(d)
}

// The timestamp of a row — the only time that stands in its own column.
export function itemTime(item) {
    if (!item.due_at) return ''
    return dueLabel(item.due_at)
}

// Jira and Confluence are Atlassian; every other external source is the
// calendar subscription (services/atlassian_sync.py, services/ics_sync.py).
const ATLASSIAN_SOURCES = ['jira', 'confluence']

export function isAtlassian(item) {
    return ATLASSIAN_SOURCES.includes(item?.external_source)
}

// The times of an entry besides the due date. Each one is a small icon with
// the timestamp next to it; the full text stays in the tooltip.
export function itemFacts(item) {
    const facts = []
    if (item.created_at) {
        const stamp = dateTime(item.created_at)
        facts.push({icon: 'capture', title: t('item.created', {date: stamp}), text: stamp})
    }
    if (item.done && item.done_at) {
        const stamp = dateTime(item.done_at)
        facts.push({icon: 'check', title: t('item.done_at', {date: stamp}), text: stamp})
    }
    if (isAtlassian(item)) facts.push({icon: 'atlassian', title: t('sync.atlassian'), text: ''})
    else if (item.external_source) facts.push({icon: 'refresh', title: t('sync.imported'), text: ''})
    return facts
}

// The tags of an entry as plain text — they stand next to the category badge.
export function itemTags(item) {
    return (item.tags || []).map((tag) => `#${tag}`).join(' ')
}

// The meta line of a row. The category is optional: where it is shown as a
// badge next to the timestamp, it must not appear here a second time.
export function itemMeta(item, options = {}) {
    const {created = true, category = true} = options
    const parts = []
    if (item.due_at) parts.push(dueLabel(item.due_at))
    if (created && item.created_at) parts.push(t('item.created', {date: dateTime(item.created_at)}))
    if (item.done && item.done_at) parts.push(t('item.done_at', {date: dateTime(item.done_at)}))
    if (category && item.category) parts.push(item.category)
    if (item.tags?.length) parts.push(item.tags.map((tag) => `#${tag}`).join(' '))
    if (isAtlassian(item)) parts.push(t('sync.atlassian'))
    else if (item.external_source) parts.push(t('sync.imported'))
    return parts.join(' · ')
}

export function appointmentSpan(item) {
    if (!item.due_at) return '—'
    if (item.all_day) return `${dateOnly(item.due_at)} · ${t('appointments.all_day')}`
    const start = `${dateOnly(item.due_at)} ${timeOnly(item.due_at)}`
    if (!item.end_at) return start
    if (dateOnly(item.end_at) === dateOnly(item.due_at)) return `${start}–${timeOnly(item.end_at)}`
    return `${start}–${dateOnly(item.end_at)} ${timeOnly(item.end_at)}`
}

export function appointmentTimeParts(item) {
    if (!item?.due_at) return {start: '', end: ''}
    if (item.all_day) return {start: t('appointments.all_day'), end: ''}
    const start = timeOnly(item.due_at)
    if (!item.end_at) return {start, end: ''}
    const sameDay = String(item.end_at).slice(0, 10) === String(item.due_at).slice(0, 10)
    return {start, end: sameDay ? timeOnly(item.end_at) : `${dateOnly(item.end_at)} ${timeOnly(item.end_at)}`}
}

export function appointmentTimeSpan(item) {
    if (!item?.due_at) return ''
    if (item.all_day) return t('appointments.all_day')
    const start = timeOnly(item.due_at)
    if (!item.end_at) return start
    if (String(item.end_at).slice(0, 10) === String(item.due_at).slice(0, 10)) {
        return `${start}–${timeOnly(item.end_at)}`
    }
    return `${start}–${dateOnly(item.end_at)} ${timeOnly(item.end_at)}`
}

export function plainTextMarkdown(text) {
    return String(text || '').split('\n').map((line) => {
        line = line.trim()
        if (line.startsWith('#')) return line.replace(/^#+\s*/, '').replace(/:?$/, ':')
        if (/^[-*] /.test(line)) return `• ${line.slice(2)}`
        return line.replace(/\*\*(.+?)\*\*/g, '$1')
    }).filter(Boolean).join('\n')
}

// A text as markdown — headings, lists, tables, code, info boxes and all.
export function markdown(text) {
    return renderMarkdown(text)
}

export function prose(text) {
    return renderMarkdown(text)
}

export function formatSize(value) {
    const gb = (Number(value) || 0) / 1024 ** 3
    return `${new Intl.NumberFormat(locale(), {minimumFractionDigits: 1, maximumFractionDigits: 1}).format(gb)} GB`
}

// Token counts get large fast: a month of use runs into the millions. A
// short form ("1.2 Mio") keeps a tile readable where the exact number would
// push the label off the card.
export function numberShort(value) {
    const n = Number(value) || 0
    if (Math.abs(n) < 10000) return `${new Intl.NumberFormat(locale()).format(n)}`
    if (Math.abs(n) < 1000000) return `${new Intl.NumberFormat(locale(), {maximumFractionDigits: 1}).format(n / 1000)}k`
    return `${new Intl.NumberFormat(locale(), {maximumFractionDigits: 1}).format(n / 1000000)}M`
}

// A group badge has one fixed width, so it holds at most "999+".
export function badgeCount(value) {
    const n = Number(value) || 0
    return n > 999 ? '999+' : String(n)
}

export function formatMs(value) {
    if (!value) return '–'
    return value >= 1000 ? `${(value / 1000).toFixed(1)} s` : `${Math.round(value)} ms`
}

export function inferenceSeconds(ms) {
    return ms ? `${(ms / 1000).toFixed(1)} s` : '–'
}
