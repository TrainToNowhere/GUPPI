// Pure date math of the planner's timeline. Everything is counted in DAYS from
// the first day of the shown range; the CSS turns a day count into a length
// (--dw, rem per day). Dates are local time ("YYYY-MM-DDTHH:MM", no timezone),
// the same shape the API uses.

const pad = (n) => String(n).padStart(2, '0')
const DAY_MS = 86400000

// The four views: first day (days from today, null = this week's Monday, 'year' =
// 1 January of this year), number of days (null = the days of that year) and the
// width of one day in rem. The day view is one day wide enough for its hours.
export const VIEWS = {
    day: {offset: 0, len: 1, dw: 72},
    week: {offset: null, len: 7, dw: 9.375},
    month: {offset: -14, len: 56, dw: 1.625},
    year: {offset: 'year', len: null, dw: 0.25},
}
export const VIEW_NAMES = Object.keys(VIEWS)

// From this day width on a day cell names its weekday and every day has a line.
export const DAY_WIDE = 6.25
// From this day width on a day cell shows its number / the week its date range.
export const DAY_NUMBER = 1.125

// "2026-11-04T08:30" (or a plain date) -> Date, null when empty or invalid.
export function parseLocal(iso) {
    if (!iso) return null
    const m = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?/.exec(String(iso))
    if (!m) return null
    return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]), Number(m[4] || 0), Number(m[5] || 0))
}

export function toIsoLocal(date) {
    if (!date) return null
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

// "YYYY-MM-DD" of a date, the value of a DateSelect.
export function toDateKey(date) {
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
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

// The range of a view: {view, start (a day), len, dw, days: [Date]}.
export function viewRange(view, today = new Date()) {
    const def = VIEWS[view] || VIEWS.month
    const day = startOfDay(today)
    const monday = addDays(day, -((day.getDay() + 6) % 7))
    let start
    let len = def.len
    if (def.offset === 'year') {
        start = new Date(day.getFullYear(), 0, 1)
        len = daysBetween(start, new Date(day.getFullYear() + 1, 0, 1))
    } else {
        start = def.offset === null ? monday : addDays(day, def.offset)
    }
    const days = Array.from({length: len}, (_, i) => addDays(start, i))
    return {view: VIEWS[view] ? view : 'month', start, len, dw: def.dw, days}
}

// A date -> days from the range start, fractional by the time of day.
export function dayPos(range, date) {
    return daysBetween(range.start, date) + (date.getHours() * 60 + date.getMinutes()) / 1440
}

// A date with no real time of day: a date-only value is stored as 00:00, the
// end of a day as 23:59.
function isWholeDay(date) {
    const minutes = date.getHours() * 60 + date.getMinutes()
    return minutes === 0 || minutes === 1439
}

// The day view moves and resizes in steps of QUARTER minutes.
export const QUARTER = 15
export const QUARTERS_PER_DAY = 1440 / QUARTER

const addMinutes = (date, minutes) => new Date(date.getFullYear(), date.getMonth(), date.getDate(), date.getHours(), date.getMinutes() + minutes)

// A value on the hour scale: a date-only value counts from the start of its day
// ('start'), to the end of it ('end') or as mid-day ('mid', a milestone).
function instant(date, edge) {
    if (!isWholeDay(date)) return date
    const day = startOfDay(date)
    if (edge === 'end') return addDays(day, 1)
    return edge === 'mid' ? addMinutes(day, 720) : day
}

// What an item covers on the day view's hour scale, as {start, end} (Dates, the
// end exclusive); a milestone is the point {start: at, end: at} (mid-day for a
// date-only one). A date-only value covers its whole day, a lone time covers an
// hour from that time. null for an item without a date.
export function timedInterval(item) {
    const start = parseLocal(item?.start_at)
    const due = parseLocal(item?.due_at)
    if (!start && !due) return null
    if (item.is_milestone) {
        const at = instant(due || start, 'mid')
        return {start: at, end: at}
    }
    if (start && due) return {start: instant(start, 'start'), end: instant(due, 'end')}
    const at = due || start
    const from = instant(at, 'start')
    return {start: from, end: isWholeDay(at) ? addDays(from, 1) : addMinutes(from, 60)}
}

// The length of an item in quarter hours (at least one); 0 for a milestone.
export function quarterLength(item) {
    const interval = timedInterval(item)
    if (!interval || item.is_milestone) return 0
    return Math.max(1, Math.round((interval.end - interval.start) / (QUARTER * 60000)))
}

// The PATCH fields that move an item by `steps` quarter hours (the day view); {}
// for no change. Whole-day values get times: a date-only range becomes
// 00:15 to 00:15 of the day after. A lone date moves in the field it has.
export function moveQuarterFields(item, steps) {
    const interval = timedInterval(item)
    const fields = {}
    if (!interval || !steps) return fields
    const minutes = steps * QUARTER
    const start = addMinutes(interval.start, minutes)
    if (item.is_milestone) {
        if (item.start_at) fields.start_at = toIsoLocal(start)
        if (item.due_at) fields.due_at = toIsoLocal(start)
    } else if (item.start_at && item.due_at) {
        fields.start_at = toIsoLocal(start)
        fields.due_at = toIsoLocal(addMinutes(interval.end, minutes))
    } else {
        fields[item.due_at ? 'due_at' : 'start_at'] = toIsoLocal(start)
    }
    return fields
}

// The PATCH fields that move the end of an item by `steps` quarter hours (the
// day view), at least one quarter hour long. An item without a start gets one
// where its bar begins.
export function resizeQuarterFields(item, steps) {
    const interval = timedInterval(item)
    const fields = {}
    if (!interval || item.is_milestone) return fields
    const end = addMinutes(interval.end, steps * QUARTER)
    const least = addMinutes(interval.start, QUARTER)
    if (steps === 0) return fields
    fields.due_at = toIsoLocal(end < least ? least : end)
    if (!item.start_at) fields.start_at = toIsoLocal(interval.start)
    return fields
}

// The cells of the week row: every ISO week that touches the range, clipped to
// it. {key, from (day index), days, monday (Date)}.
export function weekCells(range) {
    const cells = []
    for (let i = 0; i < range.len; i++) {
        const day = range.days[i]
        if (cells.length && !isMonday(day)) {
            cells.at(-1).days += 1
        } else {
            cells.push({key: i, from: i, days: 1, monday: addDays(day, -((day.getDay() + 6) % 7))})
        }
    }
    return cells
}

// The days an item covers on the bar: {first, last} (both days), null for an
// item without a date. A milestone and an item with one date cover one day.
export function spanOf(item) {
    const start = parseLocal(item?.start_at)
    const due = parseLocal(item?.due_at)
    if (!start && !due) return null
    if (item.is_milestone) {
        const at = startOfDay(due || start)
        return {first: at, last: at}
    }
    if (start && due) {
        const first = startOfDay(start)
        const last = startOfDay(due)
        return {first, last: last < first ? first : last}
    }
    const at = startOfDay(due || start)
    return {first: at, last: at}
}

export function spanDays(span) {
    return daysBetween(span.first, span.last) + 1
}

// The PATCH fields that move an item by `days` whole days (only the dates it
// has); {} for no change.
export function moveFields(item, days) {
    const fields = {}
    const start = parseLocal(item.start_at)
    const due = parseLocal(item.due_at)
    if (!days) return fields
    if (start) fields.start_at = toIsoLocal(addDays(start, days))
    if (due) fields.due_at = toIsoLocal(addDays(due, days))
    return fields
}

// The PATCH fields that make an item `count` days long (at least one). The end
// moves, the start stays; an item without a start gets one at the start of its
// day when it grows beyond one day, an item without a due date ends at 23:59.
export function resizeFields(item, count) {
    const span = spanOf(item)
    const fields = {}
    if (!span || item.is_milestone) return fields
    const length = Math.max(1, count)
    if (length === spanDays(span)) return fields
    const lastDay = addDays(span.first, length - 1)
    const due = parseLocal(item.due_at)
    const at = due || new Date(lastDay.getFullYear(), lastDay.getMonth(), lastDay.getDate(), 23, 59)
    fields.due_at = toIsoLocal(new Date(lastDay.getFullYear(), lastDay.getMonth(), lastDay.getDate(), at.getHours(), at.getMinutes()))
    if (!item.start_at && length > 1) fields.start_at = toIsoLocal(span.first)
    return fields
}

// The days an appointment covers, as Dates at 00:00: from the day it starts to
// the day it ends. An end at exactly 00:00 is exclusive (calendar feeds send
// the next day 00:00 for an all-day entry), so it adds no day. [] without a
// start. At most MAX_COVERED_DAYS, so a typo in the end date cannot paint years.
export const MAX_COVERED_DAYS = 366

export function coveredDays(item) {
    const start = parseLocal(item?.due_at)
    if (!start) return []
    const first = startOfDay(start)
    const end = parseLocal(item.end_at)
    let last = first
    if (end && end > start) {
        const endDay = startOfDay(end)
        last = endDay.getTime() === end.getTime() ? addDays(endDay, -1) : endDay
        if (last < first) last = first
    }
    const length = Math.min(daysBetween(first, last) + 1, MAX_COVERED_DAYS)
    return Array.from({length}, (_, index) => addDays(first, index))
}
