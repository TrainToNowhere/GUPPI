import assert from 'node:assert/strict'
import {test} from 'node:test'
import {spanFromItem, spanToPayload} from '../src/wholeDays.js'

// Stored like a calendar import: all day, the end exclusive (the morning after
// the last day). The form shows the last day itself — "04. – 08.10.", not "– 09.10.".

test('an all-day range shows its last day, without times', () => {
    const span = spanFromItem({all_day: true, due_at: '2027-10-04T00:00', end_at: '2027-10-09T00:00'})
    assert.deepEqual(span, {all_day: true, due_date: '2027-10-04', due_time: '', end_date: '2027-10-08', end_time: ''})
})

test('a single whole day shows no end', () => {
    const span = spanFromItem({all_day: true, due_at: '2026-12-24T00:00', end_at: '2026-12-25T00:00'})
    assert.equal(span.end_date, '')
})

test('a timed appointment is shown as stored', () => {
    const span = spanFromItem({all_day: false, due_at: '2026-12-24T10:00', end_at: '2026-12-24T11:30'})
    assert.deepEqual(span, {
        all_day: false,
        due_date: '2026-12-24',
        due_time: '10:00',
        end_date: '2026-12-24',
        end_time: '11:30'
    })
})

test('an all-day range is saved with the exclusive end, times ignored', () => {
    const payload = spanToPayload({
        all_day: true,
        due_date: '2027-10-04',
        due_time: '09:00',
        end_date: '2027-10-08',
        end_time: '17:00'
    }, true)
    assert.deepEqual(payload, {all_day: true, due_at: '2027-10-04T00:00', end_at: '2027-10-09T00:00'})
})

test('a single whole day ends the next morning, across a year end', () => {
    const payload = spanToPayload({
        all_day: true,
        due_date: '2026-12-31',
        due_time: '',
        end_date: '',
        end_time: ''
    }, true)
    assert.deepEqual(payload, {all_day: true, due_at: '2026-12-31T00:00', end_at: '2027-01-01T00:00'})
})

test('all day without a date is no all-day appointment', () => {
    const payload = spanToPayload({all_day: true, due_date: '', due_time: '', end_date: '', end_time: ''}, true)
    assert.deepEqual(payload, {all_day: false, due_at: null, end_at: null})
})

test('a timed appointment is saved as typed', () => {
    const payload = spanToPayload({
        all_day: false,
        due_date: '2026-12-24',
        due_time: '10:00',
        end_date: '2026-12-24',
        end_time: '11:30'
    }, true)
    assert.deepEqual(payload, {all_day: false, due_at: '2026-12-24T10:00', end_at: '2026-12-24T11:30'})
})

test('a task has neither an end nor whole days', () => {
    const payload = spanToPayload({
        all_day: true,
        due_date: '2026-12-24',
        due_time: '',
        end_date: '2026-12-28',
        end_time: ''
    }, false)
    assert.deepEqual(payload, {all_day: false, due_at: '2026-12-24T00:00', end_at: null})
})
