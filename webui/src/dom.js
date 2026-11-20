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
