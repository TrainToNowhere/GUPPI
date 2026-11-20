import assert from 'node:assert/strict'
import {afterEach, test} from 'node:test'
import {readJson, readStored, removeStored, writeJson, writeStored} from '../src/storage.js'

function memoryStorage() {
    const data = new Map()
    return {
        data,
        getItem: (key) => (data.has(key) ? data.get(key) : null),
        setItem: (key, value) => void data.set(key, value),
        removeItem: (key) => void data.delete(key),
    }
}

const throwing = () => {
    throw new Error('blocked')
}
const blocked = {getItem: throwing, setItem: throwing, removeItem: throwing}

function install(localStorage) {
    globalThis.window = {localStorage}
}

afterEach(() => {
    delete globalThis.window
})

test('a stored value is read back, a missing key gives the fallback', () => {
    install(memoryStorage())
    writeStored('a', 5)
    assert.equal(readStored('a'), '5')
    assert.equal(readStored('missing', 'x'), 'x')
    assert.equal(readStored('missing'), null)
})

test('removeStored deletes the key', () => {
    const storage = memoryStorage()
    install(storage)
    writeStored('a', '1')
    removeStored('a')
    assert.equal(storage.data.has('a'), false)
})

test('json round trip, invalid json and missing key use the fallback', () => {
    install(memoryStorage())
    writeJson('j', {n: 1})
    assert.deepEqual(readJson('j'), {n: 1})
    writeStored('bad', '{oops')
    assert.deepEqual(readJson('bad', []), [])
    assert.equal(readJson('none', 7), 7)
})

test('blocked storage never throws and gives the fallback', () => {
    install(blocked)
    assert.equal(readStored('a', 'f'), 'f')
    assert.doesNotThrow(() => writeStored('a', 1))
    assert.doesNotThrow(() => removeStored('a'))
    assert.deepEqual(readJson('a', {k: 1}), {k: 1})
    assert.doesNotThrow(() => writeJson('a', {}))
})

test('a missing localStorage object is treated as blocked', () => {
    globalThis.window = {}
    assert.equal(readStored('a', 'f'), 'f')
    assert.doesNotThrow(() => writeStored('a', 1))
})
