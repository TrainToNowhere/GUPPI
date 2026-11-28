import assert from 'node:assert/strict'
import {test} from 'node:test'
import {afterNativeStartFailed} from '../src/meetingStart.js'

// Review 2026-11-27, finding 2: only a device that will not open sends the
// page to the browser path. A conflict means a meeting already runs here.
test('a conflict means a recording already runs — the page joins it', () => {
    assert.equal(afterNativeStartFailed({status: 409}), 'running')
})

test('a device that will not open sends the page to the browser', () => {
    assert.equal(afterNativeStartFailed({status: 503}), 'browser')
})

test('a page opened elsewhere records in its browser', () => {
    assert.equal(afterNativeStartFailed({status: 403}), 'browser')
})

test('a broken connection changes nothing yet — the page asks the server again', () => {
    assert.equal(afterNativeStartFailed(new TypeError('Failed to fetch')), 'recheck')
    assert.equal(afterNativeStartFailed({status: 500}), 'recheck')
})
