import {store, t} from './store'
import {escapeHtml} from './markdown'
import {linkify} from './markdown/linkify'
import {asDate, daysBetween, isoDate} from './dates'

export const locale = () => store.language === 'de' ? 'de-DE' : 'en-GB'

// Plain text with links turned into anchors — for chat bubbles and notes.
export function richText(value) {
    return linkify(escapeHtml(value))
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

export function dueLabel(iso) {
    if (!iso) return ''
    const d = asDate(iso)
    if (!d) return ''
    const diff = daysBetween(new Date(), d)
    if (diff < 0) return t('due.overdue', {date: dateOnly(iso)})
    if (diff === 0) return t('due.today')
    if (diff === 1) return t('due.tomorrow')
    return new Intl.DateTimeFormat(locale(), {weekday: 'short', day: 'numeric', month: 'long'}).format(d)
}

// Jira and Confluence are Atlassian; every other external source is the
// calendar subscription (services/atlassian_sync.py, services/ics_sync.py).
const ATLASSIAN_SOURCES = ['jira', 'confluence']

export function isAtlassian(item) {
    return ATLASSIAN_SOURCES.includes(item?.external_source)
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
    const sameDay = isoDate(item.end_at) === isoDate(item.due_at)
    return {start, end: sameDay ? timeOnly(item.end_at) : `${dateOnly(item.end_at)} ${timeOnly(item.end_at)}`}
}

// A group badge has one fixed width, so it holds at most "999+".
export function badgeCount(value) {
    const n = Number(value) || 0
    return n > 999 ? '999+' : String(n)
}
