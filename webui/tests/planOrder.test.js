import assert from 'node:assert/strict'
import {test} from 'node:test'
import {appointmentCategories, visibleAppointments} from '../src/planOrder.js'

const appointments = [{id: 1, category: 'Urlaub'}, {id: 2, category: null}, {id: 3, category: 'Arbeit'}, {id: 4, category: 'Arbeit'}]

test('the categories of the appointments, the ones without last', () => {
    assert.deepEqual(appointmentCategories(appointments), ['Arbeit', 'Urlaub', ''])
    assert.deepEqual(appointmentCategories(undefined), [])
})

test('appointments of a hidden category are left out', () => {
    assert.deepEqual(visibleAppointments(appointments, ['Arbeit', '']).map(item => item.id), [1])
    assert.equal(visibleAppointments(appointments, []).length, 4)
})
