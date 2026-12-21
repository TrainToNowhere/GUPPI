// Click and link helpers for rows that open on click. No imports: they work on
// plain DOM events.

// True when the user has marked text with the mouse — clicks on rows must
// not open the editor then, otherwise the selection would be lost at once.
// The selection has to lie inside the clicked element, an old one somewhere
// else must not block the row.
export function hasTextSelection(event) {
    const selection = window.getSelection?.()
    if (!selection || selection.isCollapsed) return false
    if (!selection.toString().trim()) return false
    const node = selection.anchorNode
    const host = event?.currentTarget
    if (node && host && typeof host.contains === 'function') return host.contains(node)
    return true
}

// True when the click landed on a link inside the row.
export function isLinkClick(event) {
    return Boolean(event?.target?.closest?.('a'))
}

// True when the click landed on something that has a meaning of its own (a
// link, a button, a field, a code block) - the row around it must not open.
export function isInteractiveTarget(event) {
    return Boolean(event?.target?.closest?.('a, button, input, textarea, select, summary, pre, code'))
}

// Links inside the app open in a new tab - in this tab they would replace the
// app itself.
export function openLink(url) {
    if (url) window.open(url, '_blank', 'noopener')
}

// Space and Enter on an element that acts like a button (role="button") run
// what a click does; keys pressed inside it (on a child) are left alone.
export function activateOnKey(event, action) {
    if (event.target !== event.currentTarget) return
    if (event.key !== 'Enter' && event.key !== ' ') return
    event.preventDefault()
    action()
}

// A textarea that grows with its text: its height to fit the content, never
// below `min`. Measuring means collapsing it to 'auto' for a moment, and in that
// moment every scrolling box around it got shorter and clamped its scroll
// position — so each typed character moved the line being edited down to the
// bottom edge (task 1722). The boxes keep their scroll position across the
// measurement.
export function fitTextarea(field, min = 0) {
    const boxes = []
    for (let node = field.parentElement; node; node = node.parentElement) {
        if (node.scrollTop) boxes.push([node, node.scrollTop])
    }
    const page = document.scrollingElement
    const pageTop = page ? page.scrollTop : 0
    field.style.height = 'auto'
    field.style.height = `${Math.max(field.scrollHeight, min)}px`
    for (const [node, top] of boxes) node.scrollTop = top
    if (page && page.scrollTop !== pageTop) page.scrollTop = pageTop
}
