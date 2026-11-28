import assert from 'node:assert/strict'
import {test} from 'node:test'
import {sparkGeometry} from '../src/sparkline.js'

test('a series of zeros is a flat line on the baseline, not an empty space', () => {
    const g = sparkGeometry([0, 0, 0])
    assert.equal(g.drawn, true)
    assert.equal(g.path, 'M0.00 30.00 L50.00 30.00 L100.00 30.00')
})

test('a single known point is drawn as a point with its column', () => {
    const g = sparkGeometry([null, 4, null])
    assert.equal(g.drawn, true)
    assert.deepEqual(g.dots, [{index: 1, x: 50, y: 2}])
    assert.equal(g.hits.length, 3)
})

test('a gap breaks the line, isolated points stay visible as dots', () => {
    const g = sparkGeometry([1, 2, null, 2, null, 1])
    assert.equal(g.path, 'M0.00 16.00 L20.00 2.00 M60.00 2.00 M100.00 16.00')
    assert.deepEqual(g.dots.map((d) => d.index), [3, 5])
})

test('the current bucket is marked only when it has a value', () => {
    assert.deepEqual(sparkGeometry([1, 2]).last, {x: 100, y: 2})
    assert.equal(sparkGeometry([1, 2, null]).last, null)
})

test('nothing known is nothing drawn', () => {
    assert.equal(sparkGeometry([null, null]).drawn, false)
    assert.equal(sparkGeometry([]).drawn, false)
})

test('the hover columns meet halfway and cover the width', () => {
    const g = sparkGeometry([1, 2, 3])
    assert.deepEqual(g.hits.map((h) => [h.left, h.width, h.at]), [[0, 25, 0], [25, 50, 50], [75, 25, 100]])
})
