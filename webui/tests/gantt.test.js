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
