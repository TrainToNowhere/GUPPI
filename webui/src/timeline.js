// The columns of the planner's timeline, shared by the header (one for the whole
// page) and the plan cards (weekend shading and day lines): read from the range
// of gantt.js. Positions (x, n) are in days from the range start.
import {t} from './store'
import {locale} from './format'
import {DAY_NUMBER, DAY_WIDE} from './gantt'
import {addDays, daysBetween, isMonday, isoWeek, isWeekend, startOfDay} from './dates'

// One cell per column unit: {id, x, n, label, wide, weekend, line, today}. Days
// in the week and month views, the hours of the one day in the day view, the
// months in the year view.
export function timelineDays(range) {
    const {view, days: all, start, dw} = range
    if (view === 'day') {
        const clock = new Intl.DateTimeFormat(locale(), {hour: '2-digit', minute: '2-digit'})
        return Array.from({length: 24}, (_, hour) => ({
            id: hour,
            x: hour / 24,
            n: 1 / 24,
            label: clock.format(new Date(2000, 0, 1, hour)),
            wide: false,
            weekend: false,
            line: true,
            today: false,
        }))
    }
    if (view === 'year') {
        const names = new Intl.DateTimeFormat(locale(), {month: 'short'})
        return Array.from({length: 12}, (_, month) => {
            const first = new Date(start.getFullYear(), month, 1)
            const next = new Date(start.getFullYear(), month + 1, 1)
            return {
                id: month, x: daysBetween(start, first), n: daysBetween(first, next),
                label: names.format(first).replace(/\.$/, ''), wide: false, weekend: false, line: true, today: false,
            }
        })
    }
    const german = String(locale()).startsWith('de')
    const weekday = new Intl.DateTimeFormat(locale(), {weekday: 'short'})
    const label = date => {
        if (dw >= DAY_WIDE) return `${weekday.format(date).replace(/\.$/, '')} ${date.getDate()}${german ? '.' : ''}`
        return dw >= DAY_NUMBER ? String(date.getDate()) : ''
    }
    const today = startOfDay(new Date())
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

// The first header row: the day, the weeks or the year. {id, x, n, kw, range}.
export function timelineWeeks(range) {
    const {view, start, days: all, dw} = range
    if (view === 'day') {
        const full = new Intl.DateTimeFormat(locale(), {
            weekday: 'long',
            day: 'numeric',
            month: 'long',
            year: 'numeric'
        })
        return [{id: 0, x: 0, n: 1, kw: full.format(start), range: ''}]
    }
    if (view === 'year') {
        return [{id: 0, x: 0, n: range.len, kw: String(start.getFullYear()), range: ''}]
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
