// Date helpers shared by the whole UI. Dates are local time ("YYYY-MM-DDTHH:MM",
// no timezone), the same shape the API uses. No imports: node tests load this
// module directly.

const pad = (n) => String(n).padStart(2, '0')

export const DAY_MS = 86400000

// "2026-11-04T08:30" (or a plain date) -> Date, null when empty or invalid.
// Only the first five fields are read; anything after the minutes is ignored.
export function parseLocal(iso) {
    if (!iso) return null
    const m = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?/.exec(String(iso))
    if (!m) return null
    return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]), Number(m[4] || 0), Number(m[5] || 0))
}

// Any value the backend sends (plain date, local datetime, datetime with
// seconds or offset) -> Date; null when empty or invalid. A plain date is
// read as 00:00 local, not as UTC.
export function asDate(iso) {
    if (!iso) return null
    const text = String(iso)
    const value = new Date(/^\d{4}-\d{2}-\d{2}$/.test(text) ? `${text}T00:00` : text)
    return Number.isNaN(value.getTime()) ? null : value
}

// Date -> "YYYY-MM-DDTHH:MM" (local); null for no date.
export function toIsoLocal(date) {
    if (!date) return null
    return `${toDateKey(date)}T${toTimeKey(date)}`
}

// "YYYY-MM-DD" of a date, the value of a DateSelect.
export function toDateKey(date) {
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

// "HH:MM" of a date, the value of a TimeSelect.
export function toTimeKey(date) {
    return `${pad(date.getHours())}:${pad(date.getMinutes())}`
}

// The date part of an API value ("YYYY-MM-DD"); '' for an empty value.
export function isoDate(iso) {
    return iso ? String(iso).slice(0, 10) : ''
}

// The time part of an API value ("HH:MM"); '' for an empty value.
export function isoTime(iso) {
    return iso ? String(iso).slice(11, 16) : ''
}

// Overdue: a timed entry once its moment has passed (09:00 is overdue at
// 09:01); one without a time (stored as 00:00) is due all of its day and
// overdue from the next. The same day rule as format.dueLabel.
export function isOverdue(iso, now) {
    const due = asDate(iso)
    if (!due) return false
    const timed = isoTime(iso) !== '' && isoTime(iso) !== '00:00'
    return timed ? due < now : due < startOfDay(now)
}

export function startOfDay(date) {
    return new Date(date.getFullYear(), date.getMonth(), date.getDate())
}

// Moves a date by whole calendar days; the time of day stays (DST safe).
export function addDays(date, n) {
    const d = new Date(date.getTime())
    d.setDate(d.getDate() + n)
    return d
}

// Whole calendar days from a to b (both read as days, the time is ignored).
export function daysBetween(a, b) {
    const from = Date.UTC(a.getFullYear(), a.getMonth(), a.getDate())
    const to = Date.UTC(b.getFullYear(), b.getMonth(), b.getDate())
    return Math.round((to - from) / DAY_MS)
}

// How a due date is spelled: weekday, day and month — and the year when it is
// not this one ("Mo., 4. Oktober 2027", not a date that reads like this October).
export function dueDateParts(date, now = new Date()) {
    const parts = {weekday: 'short', day: 'numeric', month: 'long'}
    return date.getFullYear() === now.getFullYear() ? parts : {...parts, year: 'numeric'}
}

// True for two dates on the same calendar day; false when either is missing.
export function sameDay(a, b) {
    return Boolean(a && b && a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate())
}

export function isWeekend(date) {
    const day = date.getDay()
    return day === 0 || day === 6
}

export function isMonday(date) {
    return date.getDay() === 1
}

// ISO week number (Monday based, week 1 holds the first Thursday).
export function isoWeek(date) {
    const d = new Date(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()))
    d.setUTCDate(d.getUTCDate() + 4 - (d.getUTCDay() || 7))
    const yearStart = Date.UTC(d.getUTCFullYear(), 0, 1)
    return Math.ceil(((d.getTime() - yearStart) / DAY_MS + 1) / 7)
}
