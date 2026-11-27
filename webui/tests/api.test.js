import assert from 'node:assert/strict'
import {afterEach, test} from 'node:test'
import {api, errorText} from '../src/api.js'

const realFetch = globalThis.fetch
afterEach(() => {
    globalThis.fetch = realFetch
})

function answer(status, body, statusText = 'Bad') {
    globalThis.fetch = async () => ({
        ok: status < 400,
        status,
        statusText,
        json: async () => {
            if (body === undefined) throw new Error('no body')
            return body
        },
    })
}

test('errorText keeps a string detail', () => {
    assert.equal(errorText('nope', 'x'), 'nope')
})

test('errorText joins the messages of a 422 detail list', () => {
    const detail = [{loc: ['body', 'a'], msg: 'field required'}, {loc: ['body', 'b'], msg: 'too short'}]
    assert.equal(errorText(detail, 'x'), 'field required; too short')
})

test('errorText falls back for unusable details', () => {
    assert.equal(errorText(undefined, 'fallback'), 'fallback')
    assert.equal(errorText([], 'fallback'), 'fallback')
    assert.equal(errorText({}, 'fallback'), 'fallback')
})

test('api throws a readable message for a 422 list', async () => {
    answer(422, {detail: [{msg: 'bad date'}]})
    await assert.rejects(api('/x'), {message: 'bad date'})
})

test('api falls back to the status text without a body', async () => {
    answer(500, undefined, 'Server Error')
    await assert.rejects(api('/x'), {message: 'Server Error'})
})

test('api returns null for 204', async () => {
    answer(204, undefined)
    assert.equal(await api('/x'), null)
})

test('api errors carry the HTTP status, so a caller can tell a conflict from a failure', async () => {
    answer(409, {detail: 'a meeting is already being recorded'})
    await assert.rejects(api('/x'), {status: 409, message: 'a meeting is already being recorded'})
})
