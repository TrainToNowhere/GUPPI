import { store, t } from './store'
import { api } from './api'

export const locale = () => store.language === 'de' ? 'de-DE' : 'en-GB'

export function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[ch]))
}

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

// The inline markdown of a text: bold, code and links. Code spans are taken
// out first (no links inside code), the bold markers stay so a link inside
// **bold** is still recognised.
export function inlineMarkdown(value) {
  const codes = []
  let text = escapeHtml(value).replace(/`([^`]+)`/g, (match, code) => {
    codes.push(code)
    return `\u0000${codes.length - 1}\u0000`
  })
  text = linkify(text)
  text = text.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
  return text.replace(/\u0000(\d+)\u0000/g, (match, index) => `<code>${codes[Number(index)]}</code>`)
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

// Links inside the app are opened in the system browser — inside the webview
// they would replace the app itself. In a normal browser a new tab is used.
export async function openLink(url) {
  if (!url) return
  if (!window.pywebview) {
    window.open(url, '_blank', 'noopener')
    return
  }
  try {
    await api('/api/open-url', { method: 'POST', body: JSON.stringify({ url }) })
  } catch (_) {
    window.open(url, '_blank', 'noopener')
  }
}

export function asDate(iso) {
  if (!iso) return null
  const text = String(iso)
  const value = new Date(/^\d{4}-\d{2}-\d{2}$/.test(text) ? `${text}T00:00` : text)
  return Number.isNaN(value.getTime()) ? null : value
}

export function dateOnly(iso) {
  const d = asDate(iso)
  return d ? new Intl.DateTimeFormat(locale(), { day: '2-digit', month: '2-digit', year: 'numeric' }).format(d) : ''
}

export function timeOnly(iso) {
  const d = asDate(iso)
  return d ? new Intl.DateTimeFormat(locale(), { hour: '2-digit', minute: '2-digit' }).format(d) : ''
}

export function dateTime(iso) {
  const d = asDate(iso)
  return d ? `${dateOnly(iso)} ${timeOnly(iso)}` : '—'
}

export function dateTimeShort(iso) {
  const d = asDate(iso)
  if (!d) return '—'
  return new Intl.DateTimeFormat(locale(), { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }).format(d)
}

export function inputValue(iso) {
  return iso ? String(iso).slice(0, 16) : ''
}

export function localIso(date) {
  const pad = (value) => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export function longDate(d = new Date()) {
  return new Intl.DateTimeFormat(locale(), { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }).format(d)
}

export function weekdayShort(d) {
  return new Intl.DateTimeFormat(locale(), { weekday: 'short' }).format(d)
}

export function weekdayLong(d) {
  return new Intl.DateTimeFormat(locale(), { weekday: 'long' }).format(d)
}

export function dueLabel(iso) {
  if (!iso) return ''
  const d = asDate(iso)
  if (!d) return ''
  const now = new Date()
  const day = new Date(d.getFullYear(), d.getMonth(), d.getDate())
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const diff = Math.round((day - today) / 86400000)
  if (diff < 0) return t('due.overdue', { date: dateOnly(iso) })
  if (diff === 0) return t('due.today')
  if (diff === 1) return t('due.tomorrow')
  return new Intl.DateTimeFormat(locale(), { weekday: 'short', day: 'numeric', month: 'long' }).format(d)
}

// The timestamp of a row — the only time that stands in its own column.
export function itemTime(item) {
  if (!item.due_at) return ''
  return dueLabel(item.due_at)
}

// The times of an entry besides the due date. Each one is a small icon with
// the timestamp next to it; the full text stays in the tooltip.
export function itemFacts(item) {
  const facts = []
  if (item.created_at) {
    const stamp = dateTime(item.created_at)
    facts.push({ icon: 'save', title: t('item.created', { date: stamp }), text: stamp })
  }
  if (item.done && item.done_at) {
    const stamp = dateTime(item.done_at)
    facts.push({ icon: 'check', title: t('item.done_at', { date: stamp }), text: stamp })
  }
  if (item.external_source) facts.push({ icon: 'refresh', title: t('sync.imported'), text: '' })
  return facts
}

// The tags of an entry as plain text — they stand next to the category badge.
export function itemTags(item) {
  return (item.tags || []).map((tag) => `#${tag}`).join(' ')
}

// The meta line of a row. The category is optional: where it is shown as a
// badge next to the timestamp, it must not appear here a second time.
export function itemMeta(item, options = {}) {
  const { created = true, category = true } = options
  const parts = []
  if (item.due_at) parts.push(dueLabel(item.due_at))
  if (created && item.created_at) parts.push(t('item.created', { date: dateTime(item.created_at) }))
  if (item.done && item.done_at) parts.push(t('item.done_at', { date: dateTime(item.done_at) }))
  if (category && item.category) parts.push(item.category)
  if (item.tags?.length) parts.push(item.tags.map((tag) => `#${tag}`).join(' '))
  if (item.external_source) parts.push(t('sync.imported'))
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
  if (!item?.due_at) return { start: '', end: '' }
  if (item.all_day) return { start: t('appointments.all_day'), end: '' }
  const start = timeOnly(item.due_at)
  if (!item.end_at) return { start, end: '' }
  const sameDay = String(item.end_at).slice(0, 10) === String(item.due_at).slice(0, 10)
  return { start, end: sameDay ? timeOnly(item.end_at) : `${dateOnly(item.end_at)} ${timeOnly(item.end_at)}` }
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

export function markdown(text) {
  if (!text) return ''
  const lines = String(text).replace(/\r/g, '').split('\n')
  const out = []
  let list = false
  const closeList = () => { if (list) { out.push('</ul>'); list = false } }
  const inline = (value) => inlineMarkdown(value)
  for (const raw of lines) {
    const line = raw.trimEnd()
    if (!line.trim()) { closeList(); continue }
    if (line.startsWith('### ')) { closeList(); out.push(`<h3>${inline(line.slice(4))}</h3>`); continue }
    if (line.startsWith('## ')) { closeList(); out.push(`<h2>${inline(line.slice(3))}</h2>`); continue }
    if (line.startsWith('# ')) { closeList(); out.push(`<h1>${inline(line.slice(2))}</h1>`); continue }
    if (/^[-*] /.test(line)) {
      if (!list) { out.push('<ul>'); list = true }
      out.push(`<li>${inline(line.slice(2))}</li>`)
      continue
    }
    closeList()
    out.push(`<p>${inline(line)}</p>`)
  }
  closeList()
  return `<div class="markdown">${out.join('')}</div>`
}

export function prose(text) {
  const blocks = []
  const inline = (value) => inlineMarkdown(value)
  for (const paragraph of String(text || '').split('\n\n')) {
    const lines = paragraph.split('\n').map((line) => line.trim()).filter(Boolean)
    if (!lines.length) continue
    if (lines.every((line) => line.startsWith('- '))) {
      blocks.push(`<ul>${lines.map((line) => `<li>${inline(line.slice(2))}</li>`).join('')}</ul>`)
    } else {
      blocks.push(`<p>${inline(lines.join(' '))}</p>`)
    }
  }
  return `<div class="markdown">${blocks.join('')}</div>`
}

export function formatSize(value) {
  const gb = (Number(value) || 0) / 1024 ** 3
  return `${new Intl.NumberFormat(locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(gb)} GB`
}

// Token counts get large fast: a month of use runs into the millions. A
// short form ("1.2 Mio") keeps a tile readable where the exact number would
// push the label off the card.
export function numberShort(value) {
  const n = Number(value) || 0
  if (Math.abs(n) < 10000) return `${new Intl.NumberFormat(locale()).format(n)}`
  if (Math.abs(n) < 1000000) return `${new Intl.NumberFormat(locale(), { maximumFractionDigits: 1 }).format(n / 1000)}k`
  return `${new Intl.NumberFormat(locale(), { maximumFractionDigits: 1 }).format(n / 1000000)}M`
}

export function formatMs(value) {
  if (!value) return '–'
  return value >= 1000 ? `${(value / 1000).toFixed(1)} s` : `${Math.round(value)} ms`
}

export function inferenceSeconds(ms) {
  return ms ? `${(ms / 1000).toFixed(1)} s` : '–'
}
