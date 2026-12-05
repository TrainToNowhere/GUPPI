import assert from 'node:assert/strict'
import {test} from 'node:test'
import {createBusyCounter} from '../src/busyCounter.js'

test('busy while any tracked task runs, idle after the last one', async () => {
    const counter = createBusyCounter()
    assert.equal(counter.busy.value, false)
    let finishFirst, finishSecond
    const first = counter.track(() => new Promise((resolve) => {
        finishFirst = resolve
    }))
    const second = counter.track(() => new Promise((resolve) => {
        finishSecond = resolve
    }))
    assert.equal(counter.busy.value, true)
    finishFirst('a')
    assert.equal(await first, 'a')
    assert.equal(counter.busy.value, true)
    finishSecond('b')
    assert.equal(await second, 'b')
    assert.equal(counter.busy.value, false)
})

test('a failing task ends the busy state and passes its error on', async () => {
    const counter = createBusyCounter()
    await assert.rejects(counter.track(async () => {
        throw new Error('no screen')
    }), /no screen/)
    assert.equal(counter.busy.value, false)
})

test('a task that throws before its first await counts down too', async () => {
    const counter = createBusyCounter()
    await assert.rejects(counter.track(() => {
        throw new Error('at once')
    }), /at once/)
    assert.equal(counter.busy.value, false)
})
