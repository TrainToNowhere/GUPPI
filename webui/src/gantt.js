// Pure date and column math of the Gantt chart. All dates are local time
// ("YYYY-MM-DDTHH:MM", no timezone), the same shape the API uses.

const pad = (n) => String(n).padStart(2, '0')
const DAY_MS = 86400000

// The unit of one column per zoom level.
export const UNIT = {day: 'hour', week: 'day', month: 'day', year: 'month'}

// Snapping while dragging: day 15 minutes, week/month 1 day, year 7 days.
export const SNAP = {
    day: {unit: 'minute', n: 15},
    week: {unit: 'day', n: 1},
    month: {unit: 'day', n: 1},
    year: {unit: 'day', n: 7},
}

// More columns than this would make the DOM crawl, the end is cut off.
export const MAX_COLUMNS = 1500

export function unitOf(zoom) {
    return UNIT[zoom] || 'day'
}

export function snapOf(zoom) {
    return SNAP[zoom] || SNAP.week
}

export function snapMs(snap) {
    return snap.n * (snap.unit === 'minute' ? 60000 : DAY_MS)
}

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

export function sameMoment(a, b) {
    if (!a || !b) return !a && !b
    return a.getTime() === b.getTime()
}

export function floorUnit(date, unit) {
    const d = new Date(date.getTime())
    if (unit === 'hour') d.setMinutes(0, 0, 0)
    else if (unit === 'day') d.setHours(0, 0, 0, 0)
    else if (unit === 'month') {
        d.setDate(1)
        d.setHours(0, 0, 0, 0)
    }
    return d
}

export function addUnits(date, unit, n) {
    const d = new Date(date.getTime())
    if (unit === 'minute') d.setMinutes(d.getMinutes() + n)
    else if (unit === 'hour') d.setHours(d.getHours() + n)
    else if (unit === 'day') d.setDate(d.getDate() + n)
    else if (unit === 'month') {
        // Keep the day when the target month is shorter (Mar 31 - 1 month = Feb 28).
        const day = d.getDate()
        d.setDate(1)
        d.setMonth(d.getMonth() + n)
        const last = new Date(d.getFullYear(), d.getMonth() + 1, 0).getDate()
        d.setDate(Math.min(day, last))
    }
    return d
}

// Moves a date by whole snap steps (DST safe, works on the calendar).
export function addSteps(date, steps, snap) {
    return addUnits(date, snap.unit, steps * snap.n)
}

// The axis of a plan: whole columns from the unit containing the plan start up
// to and including the unit containing the plan end.
//   starts: n + 1 millisecond values, the start of every column and the end
export function buildAxis(planStart, planDue, zoom, today = new Date()) {
    const unit = unitOf(zoom)
    let from = parseLocal(planStart)
    let to = parseLocal(planDue)
    if (!from && !to) {
        from = today
        to = addUnits(today, 'day', 14)
    } else if (!from) from = addUnits(to, 'day', -14)
    else if (!to) to = addUnits(from, 'day', 14)
    if (to < from) [from, to] = [to, from]

    const first = floorUnit(from, unit)
    const last = addUnits(floorUnit(to, unit), unit, 1)
    const cols = []
    for (let d = first; d < last && cols.length < MAX_COLUMNS; d = addUnits(d, unit, 1)) cols.push(d)
    const end = addUnits(cols[cols.length - 1], unit, 1)
    const starts = [...cols.map((d) => d.getTime()), end.getTime()]
    return {zoom, unit, cols, starts, start: cols[0], end}
}

// Date -> position in columns (1.5 = middle of the second column). Outside the
// range the neighbouring column length is extrapolated.
export function position(axis, date) {
    const t = date.getTime()
    const s = axis.starts
    const n = axis.cols.length
    if (t <= s[0]) return (t - s[0]) / (s[1] - s[0])
    if (t >= s[n]) return n + (t - s[n]) / (s[n] - s[n - 1])
    let lo = 0
    let hi = n - 1
    while (lo < hi) {
        const mid = (lo + hi + 1) >> 1
        if (s[mid] <= t) lo = mid
        else hi = mid - 1
    }
    return lo + (t - s[lo]) / (s[lo + 1] - s[lo])
}

// Position in columns -> Date (inverse of position).
export function dateAt(axis, pos) {
    const s = axis.starts
    const n = axis.cols.length
    if (pos <= 0) return new Date(s[0] + pos * (s[1] - s[0]))
    if (pos >= n) return new Date(s[n] + (pos - n) * (s[n] - s[n - 1]))
    const i = Math.floor(pos)
    return new Date(s[i] + (pos - i) * (s[i + 1] - s[i]))
}

export function isWeekend(date) {
    const day = date.getDay()
    return day === 0 || day === 6
}

export function isWeekStart(date) {
    return date.getDay() === 1
}

// Label factory of the header: hours "08", days "Mo 4.", months "Jan".
// Month zoom shows the day number only; the week starts are marked in CSS.
export function makeLabeler(zoom, locale) {
    const german = String(locale).startsWith('de')
    const weekday = new Intl.DateTimeFormat(locale, {weekday: 'short'})
    const month = new Intl.DateTimeFormat(locale, {month: 'short'})
    return (date) => {
        if (zoom === 'day') return pad(date.getHours())
        if (zoom === 'week') {
            const name = weekday.format(date).replace(/\.$/, '')
            return `${name} ${date.getDate()}${german ? '.' : ''}`
        }
        if (zoom === 'month') return String(date.getDate())
        return month.format(date).replace(/\.$/, '')
    }
}
