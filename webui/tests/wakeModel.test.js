import assert from 'node:assert/strict'
import {test} from 'node:test'

// #1739: focusing the chat input wakes a sleeping colibri — at most once a minute.

const sent = []
globalThis.fetch = async (url, options) => {
    sent.push([url, options?.method])
    return {ok: true, status: 204}
}
const {wakeModel, WAKE_EVERY_MS} = await import('../src/wakeModel.js')

test('the first focus asks, the next within a minute does not, one after a minute asks again', () => {
    assert.equal(wakeModel(1_000_000), true)
    assert.equal(wakeModel(1_000_000 + 30_000), false)
    assert.equal(wakeModel(1_000_000 + WAKE_EVERY_MS), true)
    assert.deepEqual(sent.map(([url, method]) => `${method} ${url}`), [
        'POST /api/colibri/wake', 'POST /api/colibri/wake'])
})
