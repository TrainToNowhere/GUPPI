// The geometry of a plan card's rows: where a bar, a diamond or an appointment
// sits on the shared time range, what a running drag looks like, and the PATCH
// fields a drag or an arrow key produces. Pure functions; the language comes in
// as `loc` (a locale tag) so node tests load this module without the store.
import {
    dayPos,
    moveFields,
    moveQuarterFields,
    quarterLength,
    QUARTERS_PER_DAY,
    resizeFields,
    resizeQuarterFields,
    spanDays,
    spanOf,
    timedInterval,
} from './gantt.js'
import {addDays, asDate, daysBetween, parseLocal, startOfDay} from './dates.js'
import {QUARTER_MINUTES} from './timing.js'

export const shortDate = (date, loc) => new Intl.DateTimeFormat(loc, {day: '2-digit', month: '2-digit'}).format(date)
export const clock = (date, loc) => new Intl.DateTimeFormat(loc, {hour: '2-digit', minute: '2-digit'}).format(date)
const timeOf = (iso, loc) => {
    const date = asDate(iso)
    return date ? clock(date, loc) : ''
}
const shiftMinutes = (date, by) => new Date(date.getFullYear(), date.getMonth(), date.getDate(), date.getHours(), date.getMinutes() + by)

// "03.11.–14.11." for two days, one date for one.
export function dayRange(first, last, loc) {
    return daysBetween(first, last) > 0 ? `${shortDate(first, loc)}–${shortDate(last, loc)}` : shortDate(first, loc)
}

// The line under a step: its days, and its times when it has any (task 1639) —
// "12.12. 10:00–15:00", "12.12. 10:00 – 13.12. 11:30", "12.12.–13.12.".
export function stepLabel(item, loc) {
    const start = asDate(item?.start_at)
    const due = asDate(item?.due_at)
    if (!start && !due) return ''
    const timed = date => date && !wholeDay(date)
    if (!timed(start) && !timed(due)) {
        return dayRange(start ? startOfDay(start) : startOfDay(due), startOfDay(due || start), loc)
    }
    const point = date => (timed(date) ? `${shortDate(date, loc)} ${clock(date, loc)}` : shortDate(date, loc))
    if (!start || !due) return point(start || due)
    if (startOfDay(start).getTime() === startOfDay(due).getTime()) {
        return `${point(start)}${timed(due) ? `–${clock(due, loc)}` : ''}`
    }
    return `${point(start)} – ${point(due)}`
}

const wholeDay = date => {
    const minutes = date.getHours() * 60 + date.getMinutes()
    return minutes === 0 || minutes === 1439
}

// The preview of a step: what its running drag (`drag`) or its last drag until
// the reload brings the saved dates (`held`) shows; null for neither.
export function previewOf(id, drag, held) {
    const state = drag?.id === id ? drag : held?.id === id ? held : null
    return state ? {mode: state.mode, steps: state.steps, dragging: drag?.id === id && drag.moved} : null
}

// The line of today: at the time of day in the day and week view, mid-day
// otherwise; null when today is outside the range.
export function todayPosition(range, now) {
    const x = daysBetween(range.start, startOfDay(now))
    if (x < 0 || x >= range.len) return null
    return ['day', 'week'].includes(range.view) ? dayPos(range, now) : x + 0.5
}

// A step in the day view, on the hour scale: a bar from its start to its end, a
// milestone as a diamond at its time (x is the day cell the diamond is centred
// in, so it sits half a day left of the time).
export function timedGeometry(item, range, preview, loc) {
    const interval = timedInterval(item)
    const milestone = Boolean(item.is_milestone)
    const minutes = preview ? preview.steps * QUARTER_MINUTES : 0
    const move = preview && (preview.mode === 'move' || milestone)
    const start = shiftMinutes(interval.start, move ? minutes : 0)
    let end = shiftMinutes(interval.end, minutes)
    if (!move && end < shiftMinutes(start, QUARTER_MINUTES)) end = shiftMinutes(start, QUARTER_MINUTES)
    const at = dayPos(range, start)
    const width = milestone ? 1 : Math.max(dayPos(range, end) - at, 1 / QUARTERS_PER_DAY)
    const x = milestone ? at - 0.5 : at
    return {
        first: startOfDay(start),
        last: startOfDay(shiftMinutes(end, -1)),
        n: width,
        x,
        milestone,
        visible: x + width > 0 && x < range.len,
        label: preview?.dragging ? (milestone ? clock(start, loc) : `${clock(start, loc)}–${clock(end, loc)}`) : '',
        dragging: Boolean(preview?.dragging),
    }
}

// How much of its first and last day a step over several days leaves free: from 06:00 to
// 06:00 is one day long, not two (task 1851). Whole days leave nothing.
function edges(item) {
    const part = date => (date.getHours() * 60 + date.getMinutes()) / 1440
    const start = asDate(item.start_at)
    const due = asDate(item.due_at)
    return {
        before: start && !wholeDay(start) ? part(start) : 0,
        after: due && !wholeDay(due) ? 1 - part(due) : 0,
    }
}

// A step on the day scale (the day view uses timedGeometry). `preview` comes
// from previewOf (null for a ghost); `fmt` is {loc, daysLabel(count)}. null for
// a step without a date.
export function stepGeometry(item, range, preview, fmt) {
    const span = spanOf(item)
    if (!span) return null
    if (range.view === 'day') return timedGeometry(item, range, preview, fmt.loc)
    const milestone = Boolean(item.is_milestone)
    const shift = preview && (preview.mode === 'move' || milestone) ? preview.steps : 0
    const first = addDays(span.first, shift)
    const length = Math.max(1, spanDays(span) + (preview && preview.mode === 'resize' && !milestone ? preview.steps : 0))
    const last = addDays(first, length - 1)
    const cut = length > 1 && spanDays(span) > 1 && !milestone ? edges(item) : {before: 0, after: 0}
    const x = daysBetween(range.start, first) + cut.before
    return {
        first,
        last,
        n: length - cut.before - cut.after,
        x,
        milestone,
        visible: x + length > 0 && x < range.len,
        label: preview?.dragging
            ? (milestone ? shortDate(first, fmt.loc) : `${dayRange(first, last, fmt.loc)} · ${fmt.daysLabel(length)}`)
            : '',
        dragging: Boolean(preview?.dragging),
    }
}

// The plan's own bar: from the first to the last day of its steps; null when
// no step has a date.
export function summaryBar(entries, range) {
    const spans = entries.map(spanOf).filter(Boolean)
    if (!spans.length) return null
    const first = spans.reduce((min, span) => span.first < min ? span.first : min, spans[0].first)
    const last = spans.reduce((max, span) => span.last > max ? span.last : max, spans[0].last)
    return {x: daysBetween(range.start, first), n: daysBetween(first, last) + 1}
}

// An appointment: at its time of day; an all-day one covers whole days (an end
// at midnight is exclusive, calendar feeds send the next day 00:00).
export function appointmentGeometry(item, range, loc) {
    const start = parseLocal(item.start_at)
    if (!start) return null
    const end = parseLocal(item.end_at)
    const timeText = item.all_day ? '' : timeOf(item.start_at, loc)
    if (item.all_day) {
        const first = startOfDay(start)
        let last = first
        if (end && end > start) {
            const endDay = startOfDay(end)
            last = endDay.getTime() === end.getTime() ? addDays(endDay, -1) : endDay
            if (last < first) last = first
        }
        const x = daysBetween(range.start, first)
        const n = daysBetween(first, last) + 1
        return {x, n, time: '', tip: item.title, visible: x + n > 0 && x < range.len}
    }
    const x = dayPos(range, start)
    const n = end && end > start ? dayPos(range, end) - x : 0
    const span = end && item.end_at ? `${timeText}–${timeOf(item.end_at, loc)}` : timeText
    return {x, n, time: timeText, tip: `${item.title} · ${span}`, visible: x + n > 0 && x < range.len}
}

// "Tue 10:00" (an all-day appointment: "Tue") under the title of an appointment row.
export function appointmentMeta(item, loc) {
    const start = parseLocal(item.start_at)
    if (!start) return ''
    const name = new Intl.DateTimeFormat(loc, {weekday: 'short'}).format(start).replace(/\.$/, '')
    return item.all_day ? name : `${name} ${timeOf(item.start_at, loc)}`
}

// The PATCH fields of a drag or an arrow key: `steps` days (quarter hours in the
// day view) of moving ('move'), or of growing the duration ('resize').
export function changeFields(item, mode, steps, dayView) {
    if (dayView) return mode === 'resize' ? resizeQuarterFields(item, steps) : moveQuarterFields(item, steps)
    return mode === 'resize' ? resizeFields(item, spanDays(spanOf(item)) + steps) : moveFields(item, steps)
}

// The length a drag measures against: whole days, in the day view quarter hours.
export function stepLength(item, dayView) {
    return dayView ? quarterLength(item) : spanDays(spanOf(item))
}
