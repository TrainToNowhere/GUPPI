import assert from 'node:assert/strict'
import {test} from 'node:test'
import {isHttpUrl, linkify} from '../src/markdown/linkify.js'

const count = (html, needle) => html.split(needle).length - 1

test('a bare URL becomes one anchor and keeps trailing punctuation outside', () => {
    const html = linkify('see https://x.com/a.')
    assert.equal(count(html, '<a '), 1)
    assert.match(html, /href="https:\/\/x\.com\/a"[^>]*>https:\/\/x\.com\/a<\/a>\.$/)
})

test('a markdown link becomes one anchor with its label', () => {
    const html = linkify('[docs](https://x.com)')
    assert.equal(count(html, '<a '), 1)
    assert.match(html, />docs<\/a>/)
})

test('a URL inside a link label does not nest anchors', () => {
    const html = linkify('[see https://x.com](https://x.com)')
    assert.equal(count(html, '<a '), 1)
    assert.equal(count(html, '</a>'), 1)
    assert.match(html, />see https:\/\/x\.com<\/a>/)
})

test('text without links is unchanged', () => {
    assert.equal(linkify('nothing here'), 'nothing here')
})

test('isHttpUrl lets only http and https through', () => {
    assert.equal(isHttpUrl('https://x.com/a'), true)
    assert.equal(isHttpUrl('HTTP://x.com'), true)
    assert.equal(isHttpUrl('javascript:alert(1)'), false)
    assert.equal(isHttpUrl('data:text/html,x'), false)
    assert.equal(isHttpUrl(''), false)
    assert.equal(isHttpUrl(undefined), false)
})
