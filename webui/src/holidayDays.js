// Holiday periods of the API -> the visible days of the calendar. Pure: node
// tests load this module directly.
import {addDays, parseLocal, startOfDay} from './dates.js'

// days: [{start, end (inclusive), name, kind}] with "YYYY-MM-DD" dates; first:
// local start of the first visible day; length: number of visible days.
// -> Map of Date.toDateString() -> [{name, kind}], public before school, then
// by name. The dates are read as local days (parseLocal), never as UTC.
export function holidaysByDay(days, first, length) {
    const map = new Map()
    const from = startOfDay(first)
    const last = addDays(from, length - 1)
    for (const period of days || []) {
        const start = parseLocal(period.start)
        const end = parseLocal(period.end)
        if (!start || !end) continue
        // Walk only the part inside the view, so a long period stays cheap.
        for (let day = start < from ? from : start; day <= end && day <= last; day = addDays(day, 1)) {
            const key = day.toDateString()
            if (!map.has(key)) map.set(key, [])
            map.get(key).push({name: period.name, kind: period.kind})
        }
    }
    for (const list of map.values()) {
        list.sort((a, b) => (a.kind === b.kind ? 0 : a.kind === 'public' ? -1 : 1) || a.name.localeCompare(b.name))
    }
    return map
}
