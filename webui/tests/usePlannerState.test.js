import assert from 'node:assert/strict'
import {afterEach, beforeEach, test} from 'node:test'
import {usePlannerState} from '../src/composables/usePlannerState.js'

let data
beforeEach(() => {
    data = new Map()
    globalThis.window = {
        localStorage: {
            getItem: (key) => (data.has(key) ? data.get(key) : null),
            setItem: (key, value) => void data.set(key, value),
            removeItem: (key) => void data.delete(key),
        },
    }
})
afterEach(() => {
    delete globalThis.window
})

test('the view defaults to month and an unknown remembered view falls back', () => {
    assert.equal(usePlannerState().view.value, 'month')
    data.set('guppi.planner.view', 'quarter')
    assert.equal(usePlannerState().view.value, 'month')
})

test('setView remembers the view', () => {
    const state = usePlannerState()
    state.setView('week')
    assert.equal(state.view.value, 'week')
    assert.equal(data.get('guppi.planner.view'), 'week')
    assert.equal(usePlannerState().view.value, 'week')
})

test('cards are open and without events by default', () => {
    const state = usePlannerState()
    assert.equal(state.isOpen({id: 1}), true)
    assert.equal(state.eventsOn({id: 1}), false)
})

test('restoreStates reads the remembered state once per plan', () => {
    data.set('guppi.plan.open.1', '0')
    data.set('guppi.plan.events.1', '1')
    const state = usePlannerState()
    state.restoreStates([{id: 1}, {id: 2}])
    assert.equal(state.isOpen({id: 1}), false)
    assert.equal(state.eventsOn({id: 1}), true)
    assert.equal(state.isOpen({id: 2}), true)
    data.set('guppi.plan.open.1', '1')
    state.restoreStates([{id: 1}])
    assert.equal(state.isOpen({id: 1}), false)
})

test('setOpen and setEvents update the state and store it', () => {
    const state = usePlannerState()
    state.setOpen(3, false)
    state.setEvents(3, true)
    assert.equal(state.isOpen({id: 3}), false)
    assert.equal(state.eventsOn({id: 3}), true)
    assert.equal(data.get('guppi.plan.open.3'), '0')
    assert.equal(data.get('guppi.plan.events.3'), '1')
})

// Task 1844: which appointments a plan draws, by their category.
test('hidden categories are toggled per plan and remembered', () => {
    const state = usePlannerState()
    assert.deepEqual(state.hiddenCategories({id: 3}), [])
    state.toggleCategory(3, 'Arbeit')
    state.toggleCategory(3, '')
    assert.deepEqual(state.hiddenCategories({id: 3}), ['Arbeit', ''])
    state.toggleCategory(3, 'Arbeit')
    const again = usePlannerState()
    again.restoreStates([{id: 3}, {id: 4}])
    assert.deepEqual(again.hiddenCategories({id: 3}), [''])
    assert.deepEqual(again.hiddenCategories({id: 4}), [])
})

// The user, 2026-12-12: on a phone the task column left no room for the timeline — it folds away, and the
// choice is remembered.
test('the task column is shown by default and its fold is remembered', () => {
    assert.equal(usePlannerState().namesHidden.value, false)
    const state = usePlannerState()
    state.toggleNames()
    assert.equal(state.namesHidden.value, true)
    assert.equal(data.get('guppi.planner.names'), '1')
    assert.equal(usePlannerState().namesHidden.value, true)
    state.toggleNames()
    assert.equal(state.namesHidden.value, false)
})
