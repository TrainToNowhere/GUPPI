import assert from 'node:assert/strict'
import {test} from 'node:test'
import {holidaysByDay} from '../src/holidayDays.js'

const keys = (map) => Array.from(map.keys())
const names = (map, date) => (map.get(date.toDateString()) || []).map((h) => h.name)

test('an empty list gives an empty map', () => {
    assert.equal(holidaysByDay([], new Date(2027, 0, 1), 31).size, 0)
})

test('a period over a month start lands only on visible days', () => {
    const days = [{start: '2026-12-30', end: '2027-01-03', name: 'Break', kind: 'school'}]
    const map = holidaysByDay(days, new Date(2027, 0, 1), 31)
    assert.deepEqual(keys(map), [
        new Date(2027, 0, 1).toDateString(),
        new Date(2027, 0, 2).toDateString(),
        new Date(2027, 0, 3).toDateString(),
    ])
})

test('a one-day holiday stays on its local day across the DST changes', () => {
    for (const [iso, d] of [['2027-03-28', new Date(2027, 2, 28)], ['2027-10-31', new Date(2027, 9, 31)]]) {
        const map = holidaysByDay([{start: iso, end: iso, name: 'X', kind: 'public'}], addDaysLocal(d, -3), 7)
        assert.deepEqual(keys(map), [d.toDateString()])
    }
})

test('public sorts before school on a shared day, then by name', () => {
    const days = [
        {start: '2027-05-18', end: '2027-05-28', name: 'Pfingstferien', kind: 'school'},
        {start: '2027-05-27', end: '2027-05-27', name: 'Fronleichnam', kind: 'public'},
        {start: '2027-05-27', end: '2027-05-27', name: 'Aaa', kind: 'school'},
    ]
    const map = holidaysByDay(days, new Date(2027, 4, 1), 31)
    assert.deepEqual(names(map, new Date(2027, 4, 27)), ['Fronleichnam', 'Aaa', 'Pfingstferien'])
    assert.deepEqual(names(map, new Date(2027, 4, 18)), ['Pfingstferien'])
    assert.equal(map.has(new Date(2027, 4, 29).toDateString()), false)
})

function addDaysLocal(date, n) {
    return new Date(date.getFullYear(), date.getMonth(), date.getDate() + n)
}

test('a period with an unreadable date is skipped, the others stay', () => {
    const days = [
        {start: 'soon', end: '2027-05-28', name: 'Broken', kind: 'school'},
        {start: '2027-05-27', end: '2027-05-27', name: 'Fronleichnam', kind: 'public'},
    ]
    const map = holidaysByDay(days, new Date(2027, 4, 1), 31)
    assert.deepEqual(keys(map), [new Date(2027, 4, 27).toDateString()])
})
