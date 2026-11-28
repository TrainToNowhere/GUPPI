import assert from 'node:assert/strict'
import {test} from 'node:test'
import {pendingConfirm, settleConfirm, useConfirm} from '../src/composables/useConfirm.js'

test('confirm resolves true and clears the pending request', async () => {
    const confirm = useConfirm()
    const answer = confirm({title: 'T', confirmLabel: 'Yes'})
    assert.equal(pendingConfirm.value.title, 'T')
    assert.equal(pendingConfirm.value.body, '')
    settleConfirm(true)
    assert.equal(await answer, true)
    assert.equal(pendingConfirm.value, null)
})

test('cancel resolves false', async () => {
    const answer = useConfirm()({title: 'T', confirmLabel: 'Yes'})
    settleConfirm(false)
    assert.equal(await answer, false)
})

test('a second request answers the stale first one with false', async () => {
    const confirm = useConfirm()
    const first = confirm({title: 'one', confirmLabel: 'a'})
    const second = confirm({title: 'two', confirmLabel: 'b'})
    assert.equal(await first, false)
    assert.equal(pendingConfirm.value.title, 'two')
    settleConfirm(true)
    assert.equal(await second, true)
})

test('settling without a request does nothing', () => {
    assert.doesNotThrow(() => settleConfirm(true))
    assert.equal(pendingConfirm.value, null)
})
