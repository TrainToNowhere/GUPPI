// Pure date math of the planner's timeline. Everything is counted in DAYS from
// the first day of the shown range; the CSS turns a day count into a length
// (--dw, rem per day). Dates are local time ("YYYY-MM-DDTHH:MM", no timezone),
// the same shape the API uses.

import {addDays, daysBetween, parseLocal, startOfDay, toIsoLocal} from './dates.js'
import {QUARTER_MINUTES} from './timing.js'

// The four views: the view is the scale, the plan is the range (task 1843). The day
// view draws every day with its 24 hours, the week view days without hours, the month
// view narrow days, the year view months and weeks. `dw` is the least width of one day
// in rem, `max` how far a short plan may stretch it: the widths of two views never
// meet, or the buttons would do nothing on a short plan.
const VIEWS = {
    day: {dw: 72, max: Infinity},
    week: {dw: 9.375, max: Infinity},
    month: {dw: 1.625, max: 6},
    year: {dw: 0.3125, max: 1},
}
export const VIEW_NAMES = Object.keys(VIEWS)

// From this day width on a day cell names its weekday and every day has a line.
export const DAY_WIDE = 6.25
// From this day width on a day cell shows its number / the week its date range.
export const DAY_NUMBER = 1.125

// A range of days: {view, start (a day), len, dw, days: [Date]}.
export function daysRange(view, start, len, dw = VIEWS[view].dw) {
    return {view, start, len, dw, days: Array.from({length: len}, (_, i) => addDays(start, i))}
}

// The range of a plan: its whole period, from its first to its last day. `room` is the
// width the timeline has (rem): a plan that needs less grows towards it.
export function planRange(view, plan, room = 0) {
    const start = startOfDay(parseLocal(plan?.start_at) || new Date())
    const end = startOfDay(parseLocal(plan?.due_at) || start)
    const len = Math.max(1, daysBetween(start, end) + 1)
    const {dw, max} = VIEWS[view]
    return daysRange(view, start, len, Math.max(dw, Math.min(max, room / len)))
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

// The day view moves and resizes in steps of QUARTER_MINUTES minutes.
export const QUARTERS_PER_DAY = 1440 / QUARTER_MINUTES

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
    return Math.max(1, Math.round((interval.end - interval.start) / (QUARTER_MINUTES * 60000)))
}

// The PATCH fields that move an item by `steps` quarter hours (the day view); {}
// for no change. Whole-day values get times: a date-only range becomes
// 00:15 to 00:15 of the day after. A lone date moves in the field it has.
export function moveQuarterFields(item, steps) {
    const interval = timedInterval(item)
    const fields = {}
    if (!interval || !steps) return fields
    const minutes = steps * QUARTER_MINUTES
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
    const end = addMinutes(interval.end, steps * QUARTER_MINUTES)
    const least = addMinutes(interval.start, QUARTER_MINUTES)
    if (steps === 0) return fields
    fields.due_at = toIsoLocal(end < least ? least : end)
    if (!item.start_at) fields.start_at = toIsoLocal(interval.start)
    return fields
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

// The PATCH fields for a step's period as the step bar's fields give it (task 1639):
// a day without a time is the whole day (00:00 to 23:59), as everywhere in the
// planner. null refuses: no end, or an end before the begin. A milestone is one
// moment, its end.
export function stepPeriodFields(item, {startDate, startTime, endDate, endTime}) {
    if (!endDate) return null
    const due = `${endDate}T${endTime || '23:59'}`
    const start = item?.is_milestone || !startDate ? null : `${startDate}T${startTime || '00:00'}`
    if (start && start > due) return null
    const fields = {}
    if (start && start !== item?.start_at) fields.start_at = start
    if (due !== item?.due_at) fields.due_at = due
    return fields
}
