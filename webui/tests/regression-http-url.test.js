import assert from 'node:assert/strict'
import {test} from 'node:test'
import {isHttpUrl} from '../src/markdown/linkify.js'

// The source list of a chat answer puts only isHttpUrl-approved addresses into
// an href. These are the shapes a model or a web page can hand over.
test('only absolute http and https addresses are links', () => {
    assert.equal(isHttpUrl('  https://example.org/a?b=c  '), true)
    assert.equal(isHttpUrl('http://127.0.0.1:8765'), true)
    for (const bad of ['//example.org', 'ftp://example.org', 'mailto:a@b.c', 'JavaScript:alert(1)',
        'java\nscript:alert(1)', ' javascript:alert(1)', 'vbscript:x', 'file:///etc/hosts', null, 0]) {
        assert.equal(isHttpUrl(bad), false, String(bad))
    }
})
