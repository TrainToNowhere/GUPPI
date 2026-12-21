import assert from 'node:assert/strict'
import {test} from 'node:test'
import {coveredDays, MAX_COVERED_DAYS} from '../src/gantt.js'

const keys = (item) => coveredDays(item).map((d) => `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`)

test('a single-day appointment covers its day', () => {
    assert.deepEqual(keys({due_at: '2026-11-04T09:00', end_at: '2026-11-04T10:00'}), ['2026-11-4'])
})

test('an appointment without end covers its day', () => {
    assert.deepEqual(keys({due_at: '2026-11-04T09:00'}), ['2026-11-4'])
})

test('a multi-day appointment covers every day it spans', () => {
    assert.deepEqual(keys({due_at: '2026-11-04T20:00', end_at: '2026-11-06T08:00'}),
        ['2026-11-4', '2026-11-5', '2026-11-6'])
})

test('an end at midnight is exclusive', () => {
    assert.deepEqual(keys({due_at: '2026-11-04T00:00', end_at: '2026-11-06T00:00', all_day: true}),
        ['2026-11-4', '2026-11-5'])
})

test('an end before the start covers the start day only', () => {
    assert.deepEqual(keys({due_at: '2026-11-04T09:00', end_at: '2026-11-03T09:00'}), ['2026-11-4'])
})

test('no start covers nothing; a huge span is capped', () => {
    assert.deepEqual(coveredDays({end_at: '2026-11-04T09:00'}), [])
    assert.equal(coveredDays({due_at: '2020-01-01T09:00', end_at: '2030-01-01T09:00'}).length, MAX_COVERED_DAYS)
})

// Task 1843: a plan shows its whole period, whatever the view; the view is the scale.
test('the range of a plan is its period', async () => {
    const {planRange} = await import('../src/gantt.js')
    const plan = {start_at: '2026-12-07T00:00', due_at: '2026-12-24T23:59'}
    for (const view of ['day', 'week', 'month', 'year']) {
        const range = planRange(view, plan)
        assert.equal(range.view, view)
        assert.equal(range.len, 18)
        assert.equal(range.days[0].getDate(), 7)
        assert.equal(range.days.at(-1).getDate(), 24)
    }
    // a plan made during the day starts on that day
    assert.equal(planRange('day', {start_at: '2026-12-07T14:30', due_at: '2026-12-07T23:59'}).len, 1)
    // a short plan grows towards the room, a long one keeps the scale
    assert.equal(planRange('month', plan, 90).dw, 5)
    assert.equal(planRange('month', plan, 9).dw, 1.625)
    // across the end of daylight saving time
    assert.equal(planRange('month', {start_at: '2026-10-24T00:00', due_at: '2026-10-26T23:59'}).len, 3)
})

// #1639: "der genaue zeitraum eines eintrages kann nicht festgelegt werden, nur >1 tag" — begin and end with times.
test('a step period from the fields of the step bar', async () => {
    const {stepPeriodFields} = await import('../src/gantt.js')
    const item = {start_at: '2026-12-12T00:00', due_at: '2026-12-12T23:59'}
    assert.deepEqual(
        stepPeriodFields(item, {startDate: '2026-12-12', startTime: '10:00', endDate: '2026-12-12', endTime: '15:00'}),
        {start_at: '2026-12-12T10:00', due_at: '2026-12-12T15:00'})
    // no time is the whole day, as before
    assert.deepEqual(
        stepPeriodFields(item, {startDate: '2026-12-12', startTime: '', endDate: '2026-12-13', endTime: ''}),
        {due_at: '2026-12-13T23:59'})
    // an end before the begin is refused
    assert.equal(
        stepPeriodFields(item, {startDate: '2026-12-12', startTime: '16:00', endDate: '2026-12-12', endTime: '15:00'}),
        null)
    // a milestone has one moment: the end
    assert.deepEqual(
        stepPeriodFields({is_milestone: true, due_at: '2026-12-12T23:59'},
            {startDate: '', startTime: '', endDate: '2026-12-12', endTime: '18:00'}),
        {due_at: '2026-12-12T18:00'})
    // no end is refused
    assert.equal(stepPeriodFields(item, {startDate: '2026-12-12', startTime: '', endDate: '', endTime: ''}), null)
})

// The user, 2026-12-17: "die filterbuttons für tag, woche, monat, jahr haben gerade keine passende funktion" — a short
// plan filled the window in every view, so the buttons changed nothing.
test('every view is narrower than the one before it, however short the plan', async () => {
    const {planRange, VIEW_NAMES} = await import('../src/gantt.js')
    for (const last of ['07', '09', '13', '24']) {
        const plan = {start_at: '2026-12-07T00:00', due_at: `2026-12-${last}T23:59`}
        const widths = VIEW_NAMES.map(view => planRange(view, plan, 90).dw)
        // one day with or without hours may fill the window alike: the columns differ
        const [day, week, month, year] = widths
        assert.ok(day >= week && week > month && month > year, `${last}: ${widths}`)
    }
})
