import assert from 'node:assert/strict'
import {readdirSync, readFileSync, statSync} from 'node:fs'
import {join} from 'node:path'
import {test} from 'node:test'
import {fileURLToPath} from 'node:url'

// A class that is styled but never used anywhere is a typo or a leftover (the
// results list once used `search-results` while the CSS styled `search-rows`).
// A class counts as used when its name appears as a word in any source file;
// classes built at runtime (`toast--${kind}`) are found through their prefix:
// a source word that ends in "-" ("toast--") covers every class starting with it.

const SRC = fileURLToPath(new URL('../src', import.meta.url))
const INDEX_HTML = fileURLToPath(new URL('../index.html', import.meta.url))

// Classes written by markdown-it plugins or by the libraries, not by our code.
const LIBRARY_CLASSES = new Set([
    'task-list-item', 'task-list-item-checkbox', 'task-list-item-label', 'contains-task-list',
])

function walk(dir) {
    return readdirSync(dir).flatMap((name) => {
        const path = join(dir, name)
        return statSync(path).isDirectory() ? walk(path) : [path]
    })
}

const files = walk(SRC)
const cssFiles = files.filter((file) => file.endsWith('.css'))
const sourceFiles = files.filter((file) => /\.(vue|js|md)$/.test(file))

function cssClasses(text) {
    const found = new Set()
    const stripped = text.replace(/\/\*[\s\S]*?\*\//g, '')
    for (const [, prelude] of stripped.matchAll(/([^{}]+)\{/g)) {
        if (prelude.trim().startsWith('@')) continue
        for (const [, name] of prelude.matchAll(/\.(-?[A-Za-z_][\w-]*)/g)) found.add(name)
    }
    return found
}

function words() {
    const set = new Set()
    for (const file of [...sourceFiles, INDEX_HTML]) {
        for (const [word] of readFileSync(file, 'utf8').matchAll(/[A-Za-z_][\w-]*/g)) set.add(word)
    }
    return set
}

test('every class styled in src/css is used somewhere', () => {
    const used = words()
    const prefixes = [...used].filter((word) => word.endsWith('-'))
    const unused = []
    for (const file of cssFiles) {
        for (const name of cssClasses(readFileSync(file, 'utf8'))) {
            if (used.has(name) || LIBRARY_CLASSES.has(name)) continue
            if (prefixes.some((prefix) => name.startsWith(prefix))) continue
            unused.push(`${file.slice(SRC.length + 1)}: .${name}`)
        }
    }
    assert.deepEqual(unused, [], `CSS classes with no use:\n${unused.join('\n')}`)
})
