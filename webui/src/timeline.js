// The columns of the planner's timeline, shared by the header of a plan
// card and its rows (weekend shading and day lines): read from the range
// of gantt.js. Positions (x, n) are in days from the range start.
import {t} from './store'
import {locale} from './format'
import {DAY_NUMBER, DAY_WIDE} from './gantt'
import {addDays, daysBetween, isMonday, isoWeek, isWeekend, startOfDay} from './dates'

// The least width (rem) of a week in the year view for its number / for "CW 51", and of
// a month for its name / for its year on top. A stretch cut at the plan's edge can be narrower.
const WEEK_NUMBER = 1.5
const WEEK_NAME = 3.5
const MONTH_NAME = 2.5
const MONTH_YEAR = 6

// The stretches of a range between two borders: {first, x, n}, `next` gives the border
// after a date. The first and the last one are cut to the range.
function spans({start, len}, next) {
    const cells = []
    for (let first = start, x = 0; x < len;) {
        const border = next(first)
        const n = Math.min(daysBetween(first, border), len - x)
        cells.push({first, x, n})
        first = border
        x += n
    }
    return cells
}

// One cell per column unit: {id, x, n, label, wide, weekend, line, today}. Days
// in the week and month views, the hours of the days in the day view, the
// weeks in the year view.
export function timelineDays(range) {
    const {view, days: all, dw} = range
    const today = startOfDay(new Date())
    if (view === 'day') {
        const clock = new Intl.DateTimeFormat(locale(), {hour: '2-digit', minute: '2-digit'})
        return all.flatMap((_, day) => Array.from({length: 24}, (_, hour) => ({
            id: day * 24 + hour,
            x: day + hour / 24,
            n: 1 / 24,
            label: clock.format(new Date(2000, 0, 1, hour)),
            wide: false,
            weekend: false,
            line: true,
            today: false,
        })))
    }
    if (view === 'year') {
        const label = (first, width) => {
            if (width < WEEK_NUMBER) return ''
            return width < WEEK_NAME ? String(isoWeek(first)) : t('planner.week_short', {n: isoWeek(first)})
        }
        return spans(range, date => addDays(date, 7 - (date.getDay() + 6) % 7)).map(({first, x, n}) => ({
            id: x, x, n, label: label(first, n * dw), wide: false, weekend: false, line: true, today: false,
        }))
    }
    const german = String(locale()).startsWith('de')
    const weekday = new Intl.DateTimeFormat(locale(), {weekday: 'short'})
    const label = date => {
        if (dw >= DAY_WIDE) return `${weekday.format(date).replace(/\.$/, '')} ${date.getDate()}${german ? '.' : ''}`
        return dw >= DAY_NUMBER ? String(date.getDate()) : ''
    }
    return all.map((date, index) => ({
        id: index,
        x: index,
        n: 1,
        label: label(date),
        wide: dw >= DAY_WIDE,
        weekend: isWeekend(date),
        line: dw >= DAY_WIDE || isMonday(date),
        today: daysBetween(today, date) === 0,
    }))
}

// The first header row: the days, the weeks or the months. {id, x, n, kw, range}.
export function timelineWeeks(range) {
    const {view, days: all, dw} = range
    if (view === 'day') {
        const full = new Intl.DateTimeFormat(locale(), {
            weekday: 'long',
            day: 'numeric',
            month: 'long',
            year: 'numeric'
        })
        return all.map((date, index) => ({id: index, x: index, n: 1, kw: full.format(date), range: ''}))
    }
    if (view === 'year') {
        const short = new Intl.DateTimeFormat(locale(), {month: 'short'})
        return spans(range, date => new Date(date.getFullYear(), date.getMonth() + 1, 1)).map(({first, x, n}) => ({
            id: x, x, n,
            kw: n * dw < MONTH_NAME ? '' : short.format(first).replace(/\.$/, ''),
            range: n * dw < MONTH_YEAR ? '' : String(first.getFullYear()),
        }))
    }
    const month = new Intl.DateTimeFormat(locale(), {day: 'numeric', month: 'short'})
    const text = date => month.format(date).replace(/\.$/, '')
    const cells = []
    for (let i = 0; i < all.length; i++) {
        const last = cells.at(-1)
        if (last && !isMonday(all[i])) {
            last.n += 1
            continue
        }
        const monday = addDays(all[i], -((all[i].getDay() + 6) % 7))
        cells.push({
            id: i,
            x: i,
            n: 1,
            kw: t('planner.week_short', {n: isoWeek(monday)}),
            range: dw >= DAY_NUMBER ? `${text(monday)} – ${text(addDays(monday, 6))}` : '',
        })
    }
    return cells
}
