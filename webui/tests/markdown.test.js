import assert from 'node:assert/strict'
import {test} from 'node:test'
import MarkdownIt from 'markdown-it'
import {configureMarkdown} from '../src/markdown/config.js'

function render(source) {
    const md = new MarkdownIt({html: false, linkify: true})
    configureMarkdown(md, {translate: (key) => `T:${key}`})
    return md.render(source)
}

test('a callout gets its type class and title', () => {
    const html = render('> [!WARNING]\n> careful')
    assert.match(html, /class="md-callout md-callout-warning"/)
    assert.match(html, /<div class="md-callout-title">T:markdown\.callout\.warning<\/div>/)
    assert.match(html, /careful/)
    assert.doesNotMatch(html, /\[!WARNING\]/)
})

test('a callout without a translate function falls back to the English title', () => {
    const md = new MarkdownIt({html: false, linkify: true})
    configureMarkdown(md)
    const html = md.render('> [!TIP]\n> hint')
    assert.match(html, /<div class="md-callout-title">Tip<\/div>/)
})

test('a plain quote stays a quote', () => {
    assert.match(render('> hi'), /<blockquote class="md-quote">/)
})

test('a bare image link becomes an image, a written link stays a link', () => {
    const bare = render('see https://x.com/a/pic.png now')
    assert.match(bare, /<img [^>]*src="https:\/\/x\.com\/a\/pic\.png"/)
    assert.doesNotMatch(bare, /<a /)
    const written = render('[pic](https://x.com/pic.png)')
    assert.match(written, /<a [^>]*href="https:\/\/x\.com\/pic\.png"/)
    assert.doesNotMatch(written, /<img/)
})

test('a bare link to a page stays a link', () => {
    assert.match(render('https://x.com/page'), /<a [^>]*class="ext-link"/)
})

test('every image does not leak the referrer and loads lazily', () => {
    for (const source of ['![alt](https://x.com/p.png)', 'https://x.com/p.jpg']) {
        const html = render(source)
        assert.match(html, /<img [^>]*referrerpolicy="no-referrer"/)
        assert.match(html, /<img [^>]*loading="lazy"/)
        assert.match(html, /<img [^>]*class="md-image"/)
    }
})

test('fences: code is wrapped and escaped, mermaid stays a text block', () => {
    assert.match(render('```js\na<b\n```'), /<pre class="md-code"><code class="language-js">a&lt;b\n<\/code><\/pre>/)
    assert.match(render('```mermaid\ngraph TD\n```'), /<pre class="mermaid">graph TD\n<\/pre>/)
    assert.match(render('```\nx\n```'), /<code>x/)
})

test('links open in a new tab without opener', () => {
    const html = render('[a](https://x.com)')
    assert.match(html, /target="_blank"/)
    assert.match(html, /rel="noopener noreferrer"/)
})

test('linkify turns a bare URL into a link', () => {
    assert.match(render('go to https://example.com/x'), /<a [^>]*href="https:\/\/example\.com\/x"/)
})

test('raw html is not passed through', () => {
    assert.doesNotMatch(render('<script>alert(1)</script>'), /<script>/)
})
