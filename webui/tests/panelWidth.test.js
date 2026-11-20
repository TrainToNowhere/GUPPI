import assert from 'node:assert/strict'
import {test} from 'node:test'
import {clampStoredWidth} from '../src/panelWidth.js'

test('a stored width inside the bounds is kept', () => {
    assert.equal(clampStoredWidth(500, {min: 320, max: 1200, limit: 900}), 500)
})

test('a stored width wider than the window allows is clamped', () => {
    assert.equal(clampStoredWidth(1100, {min: 320, max: 1200, limit: 700}), 700)
})

test('a stored width above the maximum is clamped, not dropped', () => {
    assert.equal(clampStoredWidth(5000, {min: 320, max: 1200, limit: 4000}), 1200)
})

test('garbage and too small widths mean the default (0)', () => {
    assert.equal(clampStoredWidth(NaN, {min: 320, max: 1200, limit: 900}), 0)
    assert.equal(clampStoredWidth(10, {min: 320, max: 1200, limit: 900}), 0)
    assert.equal(clampStoredWidth(0, {min: 320, max: 1200, limit: 900}), 0)
})
