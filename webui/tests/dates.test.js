import assert from 'node:assert/strict'
import {test} from 'node:test'
import {
    addDays,
    asDate,
    DAY_MS,
    daysBetween,
    dueDateParts,
    isMonday,
    isoDate,
    isoTime,
    isOverdue,
    isoWeek,
    isWeekend,
    parseLocal,
    sameDay,
    startOfDay,
    toDateKey,
    toIsoLocal,
    toTimeKey,
} from '../src/dates.js'

test('DAY_MS is one day in milliseconds', () => {
    assert.equal(DAY_MS, 24 * 60 * 60 * 1000)
})

test('parseLocal reads date and time as local time', () => {
    const d = parseLocal('2026-11-04T08:30')
    assert.deepEqual([d.getFullYear(), d.getMonth(), d.getDate(), d.getHours(), d.getMinutes()], [2026, 10, 4, 8, 30])
})

test('parseLocal reads a plain date as 00:00 and ignores seconds', () => {
    const d = parseLocal('2026-11-04')
    assert.deepEqual([d.getHours(), d.getMinutes()], [0, 0])
    const e = parseLocal('2026-11-04 09:15:59')
    assert.deepEqual([e.getHours(), e.getMinutes()], [9, 15])
})

test('parseLocal returns null for empty or invalid values', () => {
    assert.equal(parseLocal(''), null)
    assert.equal(parseLocal(null), null)
    assert.equal(parseLocal('tomorrow'), null)
})

test('asDate reads a plain date as 00:00 local, not UTC', () => {
    const d = asDate('2026-11-04')
    assert.deepEqual([d.getDate(), d.getHours(), d.getMinutes()], [4, 0, 0])
})

test('asDate reads a local datetime and one with seconds', () => {
    assert.equal(asDate('2026-11-04T08:30').getHours(), 8)
    assert.equal(asDate('2026-11-04T08:30:45').getSeconds(), 45)
})

test('asDate returns null for empty or invalid values', () => {
    assert.equal(asDate(''), null)
    assert.equal(asDate(undefined), null)
    assert.equal(asDate('garbage'), null)
})

test('toIsoLocal formats minutes and pads every field', () => {
    assert.equal(toIsoLocal(new Date(2026, 0, 2, 3, 4)), '2026-01-02T03:04')
})

test('toIsoLocal is null-safe and round-trips with parseLocal', () => {
    assert.equal(toIsoLocal(null), null)
    assert.equal(toIsoLocal(undefined), null)
    assert.equal(toIsoLocal(parseLocal('2026-11-04T23:59')), '2026-11-04T23:59')
})

test('toDateKey and toTimeKey pad and use local fields', () => {
    const d = new Date(2026, 2, 5, 7, 9)
    assert.equal(toDateKey(d), '2026-03-05')
    assert.equal(toTimeKey(d), '07:09')
})

test('isoDate and isoTime slice an API value and give an empty string for none', () => {
    assert.equal(isoDate('2026-11-04T08:30'), '2026-11-04')
    assert.equal(isoTime('2026-11-04T08:30'), '08:30')
    assert.equal(isoDate(null), '')
    assert.equal(isoTime(undefined), '')
    assert.equal(isoTime('2026-11-04'), '')
})

test('startOfDay drops the time of day', () => {
    const d = startOfDay(new Date(2026, 10, 4, 15, 45))
    assert.deepEqual([d.getDate(), d.getHours(), d.getMinutes()], [4, 0, 0])
})

test('addDays keeps the time of day, startOfDay then addDays drops it', () => {
    const at = new Date(2026, 10, 4, 15, 45)
    const moved = addDays(at, 3)
    assert.deepEqual([moved.getDate(), moved.getHours(), moved.getMinutes()], [7, 15, 45])
    const midnight = addDays(startOfDay(at), 3)
    assert.deepEqual([midnight.getDate(), midnight.getHours(), midnight.getMinutes()], [7, 0, 0])
})

test('addDays does not change its argument and crosses month ends and negative steps', () => {
    const at = new Date(2026, 0, 31, 10, 0)
    const next = addDays(at, 1)
    assert.equal(at.getDate(), 31)
    assert.deepEqual([next.getMonth(), next.getDate()], [1, 1])
    assert.deepEqual([addDays(at, -31).getMonth(), addDays(at, -31).getDate()], [11, 31])
})

test('daysBetween counts calendar days and ignores the time', () => {
    assert.equal(daysBetween(new Date(2026, 10, 4, 23, 59), new Date(2026, 10, 5, 0, 1)), 1)
    assert.equal(daysBetween(new Date(2026, 10, 5, 8), new Date(2026, 10, 4, 20)), -1)
    assert.equal(daysBetween(new Date(2026, 10, 4, 1), new Date(2026, 10, 4, 23)), 0)
})

test('daysBetween is exact over a DST change and a year', () => {
    assert.equal(daysBetween(new Date(2026, 2, 28), new Date(2026, 2, 30)), 2)
    assert.equal(daysBetween(new Date(2026, 9, 24), new Date(2026, 9, 26)), 2)
    assert.equal(daysBetween(new Date(2026, 0, 1), new Date(2027, 0, 1)), 365)
})

test('sameDay compares the calendar day and is false for a missing date', () => {
    assert.equal(sameDay(new Date(2026, 10, 4, 1), new Date(2026, 10, 4, 23)), true)
    assert.equal(sameDay(new Date(2026, 10, 4), new Date(2026, 10, 5)), false)
    assert.equal(sameDay(new Date(2026, 10, 4), new Date(2025, 10, 4)), false)
    assert.equal(sameDay(null, new Date()), false)
    assert.equal(sameDay(new Date(), undefined), false)
})

test('isWeekend and isMonday read the local weekday', () => {
    assert.equal(isWeekend(new Date(2026, 10, 7)), true) // Saturday
    assert.equal(isWeekend(new Date(2026, 10, 8)), true) // Sunday
    assert.equal(isWeekend(new Date(2026, 10, 9)), false)
    assert.equal(isMonday(new Date(2026, 10, 9)), true)
    assert.equal(isMonday(new Date(2026, 10, 10)), false)
})

test('isoWeek follows the ISO rules around the year change', () => {
    assert.equal(isoWeek(new Date(2026, 0, 1)), 1)
    assert.equal(isoWeek(new Date(2024, 11, 30)), 1)
    assert.equal(isoWeek(new Date(2021, 0, 3)), 53)
    assert.equal(isoWeek(new Date(2026, 10, 4)), 45)
})

test('isOverdue: a timed entry is overdue once its moment has passed', () => {
    const now = new Date(2026, 10, 23, 9, 1)
    assert.equal(isOverdue('2026-11-23T09:00', now), true)
    assert.equal(isOverdue('2026-11-23T09:02', now), false)
    assert.equal(isOverdue('2026-11-22T21:00', now), true)
})

test('isOverdue: an entry without a time is due all day and overdue the day after', () => {
    const now = new Date(2026, 10, 23, 18, 0)
    assert.equal(isOverdue('2026-11-23T00:00', now), false)
    assert.equal(isOverdue('2026-11-23', now), false)
    assert.equal(isOverdue('2026-11-22T00:00', now), true)
    assert.equal(isOverdue('2026-11-24', now), false)
})

test('isOverdue: no or broken date is never overdue', () => {
    const now = new Date(2026, 10, 23, 12, 0)
    assert.equal(isOverdue(null, now), false)
    assert.equal(isOverdue('kaputt', now), false)
})

// "Mo., 4. Oktober" for a vacation in 2027 read like this year's October (seen in the
// chat bubble of a range, 2026-12-02): another year names its year.
test('a date in another year carries its year, this year none', () => {
    const now = new Date(2026, 11, 2)
    assert.deepEqual(dueDateParts(new Date(2027, 9, 4), now), {
        weekday: 'short',
        day: 'numeric',
        month: 'long',
        year: 'numeric'
    })
    assert.deepEqual(dueDateParts(new Date(2026, 11, 24), now), {weekday: 'short', day: 'numeric', month: 'long'})
})
