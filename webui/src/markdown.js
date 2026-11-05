// A small markdown renderer for the whole app.
//
// The notes of an entry, the answers of the assistant and the guide are
// written in markdown — the renderer has to cover what people actually
// use: headings, paragraphs, lists, task lists, tables, code blocks,
// quotes with info boxes (callouts), highlights, emphasis, links and
// images.
//
// Everything is escaped before it is rendered, so a note can never inject
// HTML into the app.

import { t } from './store'

export function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[ch]))
}

// The info boxes of the notes: "> [!NOTE]" and friends. The title is
// translated, the type decides the colour.
const CALLOUTS = {
  NOTE: 'markdown.callout.note',
  INFO: 'markdown.callout.info',
  TIP: 'markdown.callout.tip',
  IMPORTANT: 'markdown.callout.important',
  WARNING: 'markdown.callout.warning',
  CAUTION: 'markdown.callout.caution',
}

const CALLOUT_CLASS = {
  NOTE: 'note',
  INFO: 'info',
  TIP: 'tip',
  IMPORTANT: 'important',
  WARNING: 'warning',
  CAUTION: 'caution',
}

// A link to the outside — always opened in the browser, never inside the app.
// The label is rendered as markdown, but without a second bare link: a link
// whose text is a url would call itself forever.
function anchor(label, url) {
  const safe = /^(https?:\/\/|mailto:)/i.test(url) ? url : '#'
  return `<a class="ext-link" href="${escapeHtml(safe)}" target="_blank" rel="noopener noreferrer">${renderInline(label, false)}</a>`
}

// "[label](https://…)" — the label may contain brackets, the url ends at
// the closing parenthesis.
function parseLink(text, start) {
  let depth = 0
  let i = start
  for (; i < text.length; i++) {
    const ch = text[i]
    if (ch === '\\') { i++; continue }
    if (ch === '[') depth++
    else if (ch === ']') {
      depth--
      if (depth === 0) break
    }
  }
  if (depth !== 0 || text[i] !== ']') return null
  const label = text.slice(start + 1, i)
  if (text[i + 1] !== '(') return null
  const close = text.indexOf(')', i + 2)
  if (close < 0) return null
  const target = text.slice(i + 2, close).trim()
  const url = target.split(/\s+/)[0] || ''
  return { label, url, end: close + 1 }
}

// The inline markdown of a text: code, emphasis, highlights, links and
// images. The result is HTML without a wrapper.
export function renderInline(value, allowBare = true) {
  const text = String(value ?? '')
  let out = ''
  let i = 0
  while (i < text.length) {
    const ch = text[i]
    // A backslash escapes the next character.
    if (ch === '\\' && i + 1 < text.length) {
      out += escapeHtml(text[i + 1])
      i += 2
      continue
    }
    // Code spans keep their content as it is.
    if (ch === '`') {
      const close = text.indexOf('`', i + 1)
      if (close > i) {
        out += `<code>${escapeHtml(text.slice(i + 1, close))}</code>`
        i = close + 1
        continue
      }
    }
    // Images: "![alt](src)".
    if (ch === '!' && text[i + 1] === '[') {
      const parsed = parseLink(text, i + 1)
      if (parsed) {
        out += `<img class="md-image" src="${escapeHtml(parsed.url)}" alt="${escapeHtml(parsed.label)}" loading="lazy">`
        i = parsed.end
        continue
      }
    }
    // Links: "[label](url)".
    if (ch === '[') {
      const parsed = parseLink(text, i)
      if (parsed) {
        out += anchor(parsed.label, parsed.url)
        i = parsed.end
        continue
      }
    }
    // Autolinks: "<https://…>".
    if (ch === '<') {
      const match = /^<((?:https?:\/\/|mailto:)[^\s>]+)>/.exec(text.slice(i))
      if (match) {
        out += anchor(match[1], match[1])
        i += match[0].length
        continue
      }
    }
    // Highlights: "==important==".
    if (ch === '=' && text[i + 1] === '=') {
      const close = text.indexOf('==', i + 2)
      if (close > i + 1) {
        out += `<mark>${renderInline(text.slice(i + 2, close), allowBare)}</mark>`
        i = close + 2
        continue
      }
    }
    // Strikethrough: "~~gone~~".
    if (ch === '~' && text[i + 1] === '~') {
      const close = text.indexOf('~~', i + 2)
      if (close > i + 1) {
        out += `<del>${renderInline(text.slice(i + 2, close), allowBare)}</del>`
        i = close + 2
        continue
      }
    }
    // Strong: "**bold**" and "__bold__".
    if ((ch === '*' || ch === '_') && text[i + 1] === ch) {
      const close = text.indexOf(ch + ch, i + 2)
      if (close > i + 1) {
        out += `<strong>${renderInline(text.slice(i + 2, close), allowBare)}</strong>`
        i = close + 2
        continue
      }
    }
    // Emphasis: "*italic*" and "_italic_".
    if (ch === '*' || ch === '_') {
      const close = text.indexOf(ch, i + 1)
      if (close > i + 1) {
        out += `<em>${renderInline(text.slice(i + 1, close), allowBare)}</em>`
        i = close + 1
        continue
      }
    }
    // Bare links in the text.
    if (allowBare && (ch === 'h' || ch === 'm') && /^(https?:\/\/|mailto:)/.test(text.slice(i))) {
      const match = /^(https?:\/\/[^\s<]+|mailto:[^\s<]+)/.exec(text.slice(i))
      if (match) {
        const raw = match[1]
        const trimmed = raw.replace(/[.,;:!?)\]}]+$/, '')
        out += anchor(trimmed, trimmed)
        i += trimmed.length
        continue
      }
    }
    out += escapeHtml(ch)
    i++
  }
  return out
}

// --- blocks ---------------------------------------------------------------

function indentOf(line) {
  return line.length - line.trimStart().length
}

const LIST_ITEM = /^(\s*)([-*+]|\d{1,9}[.)])(\s+|$)(.*)$/

function matchItem(line) {
  const match = LIST_ITEM.exec(line)
  if (!match) return null
  const marker = match[2]
  return {
    indent: indentOf(line),
    marker,
    ordered: /\d/.test(marker),
    text: match[4] || '',
    // The width of the marker plus the space behind it.
    width: match[1].length + marker.length + (match[3].length || 1),
  }
}

function isRule(line) {
  return /^\s{0,3}((\*\s*){3,}|(-\s*){3,}|(_\s*){3,})$/.test(line)
}

function isFence(line) {
  return /^\s{0,3}(```+|~~~+)/.test(line)
}

function isHeading(line) {
  return /^\s{0,3}#{1,6}\s+/.test(line)
}

function isQuote(line) {
  return /^\s{0,3}>/.test(line)
}

function isTableDivider(line) {
  if (!line.includes('-')) return false
  return /^\s*\|?\s*:?-{1,}:?\s*(\|\s*:?-{1,}:?\s*)*\|?\s*$/.test(line)
}

// Does the line start a new block? Used to end a paragraph.
function isBlockStart(line) {
  return isHeading(line) || isFence(line) || isQuote(line) || isRule(line) || Boolean(matchItem(line))
}

function splitRow(line) {
  const trimmed = line.trim().replace(/^\|/, '').replace(/\|$/, '')
  const cells = []
  let current = ''
  for (let i = 0; i < trimmed.length; i++) {
    const ch = trimmed[i]
    if (ch === '\\' && trimmed[i + 1] === '|') { current += '|'; i++; continue }
    if (ch === '|') { cells.push(current.trim()); current = ''; continue }
    current += ch
  }
  cells.push(current.trim())
  return cells
}

function alignmentOf(cell) {
  const left = cell.startsWith(':')
  const right = cell.endsWith(':')
  if (left && right) return 'center'
  if (right) return 'right'
  if (left) return 'left'
  return ''
}

function renderTable(header, divider, rows) {
  const aligns = divider.map(alignmentOf)
  const cell = (tag, value, index) => {
    const align = aligns[index] ? ` md-align-${aligns[index]}` : ''
    return `<${tag} class="md-cell${align}">${renderInline(value ?? '')}</${tag}>`
  }
  const head = header.map((value, index) => cell('th', value, index)).join('')
  const body = rows.map((row) => `<tr>${header.map((_, index) => cell('td', row[index], index)).join('')}</tr>`).join('')
  return `<div class="md-table-wrap"><table class="md-table"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`
}

function renderCode(code, lang) {
  const cls = lang ? ` class="language-${escapeHtml(lang)}"` : ''
  return `<pre class="md-code"><code${cls}>${escapeHtml(code)}</code></pre>`
}

// The items of a list: the first line of the item plus everything that
// belongs to it by indentation.
function renderList(lines, start) {
  const first = matchItem(lines[start])
  const ordered = first.ordered
  const startNumber = ordered ? parseInt(first.marker, 10) : 1
  const items = []
  let i = start
  while (i < lines.length) {
    const item = matchItem(lines[i])
    if (!item || item.indent !== first.indent) break
    const content = [item.text]
    const contentIndent = item.width
    i++
    while (i < lines.length) {
      const line = lines[i]
      if (!line.trim()) {
        // A blank line only belongs to the item when more content follows.
        let next = i + 1
        while (next < lines.length && !lines[next].trim()) next++
        if (next < lines.length && indentOf(lines[next]) >= contentIndent) {
          content.push('')
          i++
          continue
        }
        break
      }
      if (indentOf(line) >= contentIndent) {
        content.push(line.slice(contentIndent))
        i++
        continue
      }
      if (matchItem(line) || isBlockStart(line)) break
      // A plain line continues the paragraph of the item.
      content.push(line.trim())
      i++
    }
    items.push(content)
  }
  const body = items.map((content) => {
    const task = /^\[([ xX])\]\s+([\s\S]*)$/.exec(content[0] || '')
    if (task) {
      const rest = [task[2], ...content.slice(1)]
      const checked = task[1].toLowerCase() === 'x' ? ' checked' : ''
      return `<li class="md-task"><input class="md-checkbox" type="checkbox" disabled${checked}>${renderBlocks(rest)}</li>`
    }
    return `<li>${renderBlocks(content)}</li>`
  }).join('')
  const tag = ordered ? 'ol' : 'ul'
  const startAttr = ordered && startNumber !== 1 ? ` start="${startNumber}"` : ''
  return { html: `<${tag} class="md-list"${startAttr}>${body}</${tag}>`, next: i }
}

function renderQuote(lines) {
  const first = lines[0] || ''
  const callout = /^\[!(\w+)\]\s*(.*)$/.exec(first)
  if (callout) {
    const type = callout[1].toUpperCase()
    const key = CALLOUTS[type]
    const title = key ? t(key) : callout[1]
    const body = [callout[2], ...lines.slice(1)].filter((line) => line !== undefined)
    return `<div class="md-callout md-callout-${CALLOUT_CLASS[type] || 'note'}">`
      + `<div class="md-callout-title">${escapeHtml(title)}</div>`
      + `<div class="md-callout-body">${renderBlocks(body)}</div></div>`
  }
  return `<blockquote class="md-quote">${renderBlocks(lines)}</blockquote>`
}

// The blocks of a text: everything from a heading to a table.
export function renderBlocks(lines) {
  const out = []
  let i = 0
  while (i < lines.length) {
    const line = lines[i]
    if (!line.trim()) { i++; continue }
    // Code block: ``` or ~~~
    const fence = /^\s{0,3}(```+|~~~+)\s*([^`\s]*)\s*$/.exec(line)
    if (fence) {
      const marker = fence[1][0]
      const body = []
      i++
      while (i < lines.length && !new RegExp(`^\\s{0,3}${marker === '`' ? '```' : '~~~'}`).test(lines[i])) {
        body.push(lines[i])
        i++
      }
      if (i < lines.length) i++
      out.push(renderCode(body.join('\n'), fence[2]))
      continue
    }
    // Heading: "# Title"
    const heading = /^\s{0,3}(#{1,6})\s+(.*)$/.exec(line)
    if (heading) {
      const level = heading[1].length
      const title = heading[2].replace(/\s+#+\s*$/, '')
      out.push(`<h${level}>${renderInline(title)}</h${level}>`)
      i++
      continue
    }
    // Horizontal line.
    if (isRule(line)) {
      out.push('<hr>')
      i++
      continue
    }
    // Quote or info box.
    if (isQuote(line)) {
      const quoted = []
      while (i < lines.length && (isQuote(lines[i]) || (quoted.length && lines[i].trim() && !isBlockStart(lines[i])))) {
        quoted.push(lines[i].replace(/^\s{0,3}>\s?/, ''))
        i++
      }
      out.push(renderQuote(quoted))
      continue
    }
    // Table: a header row followed by the dashes.
    if (line.includes('|') && i + 1 < lines.length && isTableDivider(lines[i + 1])) {
      const header = splitRow(line)
      const divider = splitRow(lines[i + 1])
      i += 2
      const rows = []
      while (i < lines.length && lines[i].trim() && lines[i].includes('|') && !isBlockStart(lines[i])) {
        rows.push(splitRow(lines[i]))
        i++
      }
      out.push(renderTable(header, divider, rows))
      continue
    }
    // List.
    if (matchItem(line)) {
      const list = renderList(lines, i)
      out.push(list.html)
      i = list.next
      continue
    }
    // Paragraph: everything until the next block.
    const paragraph = []
    while (i < lines.length && lines[i].trim() && !isBlockStart(lines[i])) {
      // The spaces at the end stay — they mark a hard line break.
      paragraph.push(lines[i].replace(/^[ \t]+/, ''))
      i++
    }
    if (paragraph.length) {
      // A line that ends with two spaces is a hard break, every other line
      // flows into the next one.
      const parts = paragraph.map((value) => ({
        html: renderInline(value.replace(/\s+$/, '')),
        hard: /\s{2,}$/.test(value),
      }))
      const text = parts.map((part, index) => {
        if (index === parts.length - 1) return part.html
        return `${part.html}${part.hard ? '<br>' : ' '}`
      }).join('')
      // An image on its own line stands between the paragraphs, not in one.
      if (parts.length === 1 && /^<img /.test(text)) out.push(text)
      else out.push(`<p>${text}</p>`)
    }
  }
  return out.join('')
}

// A text as markdown — the wrapper carries the styling.
export function renderMarkdown(source) {
  const text = String(source ?? '').replace(/\r\n?/g, '\n').replace(/\t/g, '    ')
  if (!text.trim()) return ''
  return `<div class="markdown">${renderBlocks(text.split('\n'))}</div>`
}
