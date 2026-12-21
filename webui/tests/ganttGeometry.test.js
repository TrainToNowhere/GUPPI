import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {test} from 'node:test'
import {daysRange} from '../src/gantt.js'
import {toIsoLocal} from '../src/dates.js'
import {
    appointmentGeometry,
    appointmentMeta,
    changeFields,
    dayRange,
    previewOf,
    stepGeometry,
    stepLength,
    summaryBar,
    timedGeometry,
    todayPosition,
} from '../src/ganttGeometry.js'

// The golden file holds what PlanCard computed inline before its geometry moved
// into ganttGeometry.js: every function must still return exactly that. The cases
// below are the inputs it was generated from (steps, milestones, appointments,
// all four views, both languages, running and held drags).
const golden = JSON.parse(readFileSync(new URL('./fixtures/ganttGeometry.golden.json', import.meta.url), 'utf8'))

const TODAY = new Date(2026, 10, 18, 14, 30)
const ranges = {
    day: daysRange('day', new Date(2026, 10, 18), 1),
    week: daysRange('week', new Date(2026, 10, 16), 7),
    month: daysRange('month', new Date(2026, 10, 4), 56),
    year: daysRange('year', new Date(2026, 0, 1), 365),
}
const items = {
    ranged: {id: 1, start_at: '2026-11-17T00:00', due_at: '2026-11-20T23:59'},
    timed: {id: 2, start_at: '2026-11-18T09:00', due_at: '2026-11-18T11:30'},
    lone: {id: 3, due_at: '2026-11-19T00:00'},
    loneTime: {id: 4, due_at: '2026-11-18T16:45'},
    milestone: {id: 5, due_at: '2026-11-19T12:00', is_milestone: true},
    milestoneDate: {id: 6, due_at: '2026-11-21T00:00', is_milestone: true},
    outside: {id: 7, start_at: '2027-03-01T00:00', due_at: '2027-03-05T23:59'},
    undated: {id: 8},
}
const previews = {
    none: null,
    move: {mode: 'move', steps: 2, dragging: false},
    moveDrag: {mode: 'move', steps: -3, dragging: true},
    resizeDrag: {mode: 'resize', steps: 4, dragging: true},
    resizeShrink: {mode: 'resize', steps: -1, dragging: true},
}
const appointments = {
    timed: {id: 11, title: 'Dentist', start_at: '2026-11-18T10:00', end_at: '2026-11-18T11:00'},
    timedNoEnd: {id: 12, title: 'Call', start_at: '2026-11-18T08:15'},
    allDay: {id: 13, title: 'Holiday', all_day: true, start_at: '2026-11-19T00:00', end_at: '2026-11-21T00:00'},
    allDayEndTime: {id: 14, title: 'Fair', all_day: true, start_at: '2026-11-19T00:00', end_at: '2026-11-20T12:00'},
    allDayOne: {id: 15, title: 'Birthday', all_day: true, start_at: '2026-11-22T00:00'},
    outside: {id: 16, title: 'Later', start_at: '2027-02-01T10:00', end_at: '2027-02-01T11:00'},
    none: {id: 17, title: 'Nothing'},
}
const entryLists = {
    several: [items.ranged, items.timed, items.lone, items.milestone],
    one: [items.ranged],
    none: [items.undated],
    empty: [],
}
const states = {
    dragMove: {id: 1, mode: 'move', steps: 2, moved: true},
    dragResize: {id: 1, mode: 'resize', steps: 3, moved: true},
    dragIdle: {id: 1, mode: 'move', steps: 0, moved: false},
}
const held = {id: 2, mode: 'move', steps: 1}

// Dates become local ISO strings, as in the golden file.
function norm(value) {
    if (value instanceof Date) return toIsoLocal(value)
    if (Array.isArray(value)) return value.map(norm)
    if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, norm(v)]))
    return value
}

const fmtFor = loc => ({loc, daysLabel: count => `${count} d`})

for (const loc of ['de-DE', 'en-GB']) {
    for (const [rangeName, range] of Object.entries(ranges)) {
        const expected = golden[`${loc}|${rangeName}`]
        const prefix = `${loc} ${rangeName}`

        test(`${prefix}: stepGeometry with every preview and as a ghost`, () => {
            for (const [previewName, preview] of Object.entries(previews)) {
                for (const [itemName, item] of Object.entries(items)) {
                    // The old code read the preview of a step from the drag/held state.
                    let drag = null
                    let hold = null
                    if (preview?.dragging) drag = {id: item.id, mode: preview.mode, steps: preview.steps, moved: true}
                    else if (preview) hold = {id: item.id, mode: preview.mode, steps: preview.steps}
                    const actual = stepGeometry(item, range, previewOf(item.id, drag, hold), fmtFor(loc))
                    assert.deepEqual(norm(actual), expected.step[`${previewName}|${itemName}`], `${previewName}|${itemName}`)
                }
            }
            for (const [itemName, item] of Object.entries(items)) {
                assert.deepEqual(norm(stepGeometry(item, range, null, fmtFor(loc))), expected.ghost[itemName], itemName)
            }
        })

        test(`${prefix}: timedGeometry is what stepGeometry returns in the day view`, () => {
            if (range.view !== 'day') return
            const drag = {id: 2, mode: 'resize', steps: 4, moved: true}
            const direct = timedGeometry(items.timed, range, previewOf(2, drag, null), loc)
            assert.deepEqual(direct, stepGeometry(items.timed, range, previewOf(2, drag, null), fmtFor(loc)))
        })

        test(`${prefix}: appointmentGeometry and appointmentMeta`, () => {
            for (const [name, appointment] of Object.entries(appointments)) {
                assert.deepEqual(norm(appointmentGeometry(appointment, range, loc)), expected.appt[name], name)
                assert.equal(appointmentMeta(appointment, loc), expected.apptMeta[name], name)
            }
        })

        test(`${prefix}: summaryBar`, () => {
            for (const [name, list] of Object.entries(entryLists)) {
                assert.deepEqual(norm(summaryBar(list, range)), expected.summary[name], name)
            }
        })

        test(`${prefix}: changeFields for every mode and step count`, () => {
            const dayView = range.view === 'day'
            for (const [itemName, item] of Object.entries(items)) {
                for (const mode of ['move', 'resize']) {
                    for (const steps of [-2, 1, 3]) {
                        const key = `${itemName}|${mode}|${steps}`
                        if (!(key in expected.fields)) continue
                        assert.deepEqual(changeFields(item, mode, steps, dayView), expected.fields[key], key)
                    }
                }
            }
        })

        test(`${prefix}: previewOf picks the running drag before the held one`, () => {
            for (const [stateName, state] of Object.entries(states)) {
                for (const id of [1, 2, 9]) {
                    assert.deepEqual(previewOf(id, state, held), expected.previewOf[`${stateName}|${id}`], `${stateName}|${id}`)
                }
            }
            assert.deepEqual(previewOf(3, {...states.dragIdle, id: 3}, null), expected.previewOf['idle|3'])
        })

        test(`${prefix}: todayPosition`, () => {
            assert.equal(todayPosition(range, TODAY), expected.todayX)
            assert.equal(todayPosition(range, new Date(2031, 0, 1)), expected.todayXOut)
        })
    }
}

test('a three-day step in the week view sits on its days and shows its dates while dragged', () => {
    const range = ranges.week
    const drag = {id: 1, mode: 'resize', steps: 2, moved: true}
    const geometry = stepGeometry(items.ranged, range, previewOf(1, drag, null), fmtFor('en-GB'))
    assert.equal(geometry.x, 1)
    assert.equal(geometry.n, 6)
    assert.equal(geometry.label, '17/11–22/11 · 6 d')
    assert.equal(geometry.dragging, true)
})

test('a milestone is a diamond that moves with a move drag and shows one date', () => {
    const drag = {id: 5, mode: 'move', steps: 1, moved: true}
    const geometry = stepGeometry(items.milestone, ranges.week, previewOf(5, drag, null), fmtFor('en-GB'))
    assert.equal(geometry.milestone, true)
    assert.equal(geometry.x, 4)
    assert.equal(geometry.label, '20/11')
})

test('an undated step has no geometry and no summary', () => {
    assert.equal(stepGeometry(items.undated, ranges.month, null, fmtFor('en-GB')), null)
    assert.equal(summaryBar([items.undated], ranges.month), null)
})

test('stepLength counts days, in the day view quarter hours', () => {
    assert.equal(stepLength(items.ranged, false), 4)
    assert.equal(stepLength(items.timed, true), 10)
})

test('dayRange names one date or two', () => {
    assert.equal(dayRange(new Date(2026, 10, 3), new Date(2026, 10, 3), 'de-DE'), '03.11.')
    assert.equal(dayRange(new Date(2026, 10, 3), new Date(2026, 10, 14), 'de-DE'), '03.11.–14.11.')
})

// #1639 (the user, 2026-12-09): "der zeitraum je eintrag ist auf dem bildschirm kaum erkennbar" — the line under a
// step names its times, not only its days.
test('a step names its times', async () => {
    const {stepLabel} = await import('../src/ganttGeometry.js')
    const de = 'de-DE'
    assert.equal(stepLabel({start_at: '2026-12-12T10:00', due_at: '2026-12-12T15:00'}, de), '12.12. 10:00–15:00')
    assert.equal(stepLabel({start_at: '2026-12-12T10:00', due_at: '2026-12-13T11:30'}, de), '12.12. 10:00 – 13.12. 11:30')
    assert.equal(stepLabel({due_at: '2026-12-12T17:00'}, de), '12.12. 17:00')
    assert.equal(stepLabel({start_at: '2026-12-12T00:00', due_at: '2026-12-13T23:59'}, de), '12.12.–13.12.')
    assert.equal(stepLabel({due_at: '2026-12-12T23:59'}, de), '12.12.')
    assert.equal(stepLabel({}, de), '')
})

// Task 1851: what is dropped into a plan runs from 6 to 6 — one day long, not two whole columns.
test('a step over night is as long as its times in the day-column views', () => {
    const item = {id: 9, start_at: '2026-11-17T06:00', due_at: '2026-11-18T06:00'}
    for (const range of [ranges.week, ranges.month]) {
        const geometry = stepGeometry(item, range, null, fmtFor('de-DE'))
        assert.equal(geometry.n, 1)
        assert.equal(geometry.x % 1, 0.25)
    }
    const drag = {id: 9, mode: 'move', steps: 1, moved: true}
    assert.equal(stepGeometry(item, ranges.week, previewOf(9, drag, null), fmtFor('de-DE')).x, 2.25)
})
