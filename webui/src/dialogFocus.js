import {onBeforeUnmount, onMounted} from 'vue'

// Keyboard handling shared by the windows that carry role="dialog": focus moves
// in when the window opens and goes back to where it was when the window
// closes; a modal one also keeps Tab inside.
const FOCUSABLE = [
    'a[href]', 'button:not([disabled])', 'input:not([disabled]):not([type="hidden"])',
    'select:not([disabled])', 'textarea:not([disabled])', '[tabindex]:not([tabindex="-1"])',
].join(',')

function focusables(root) {
    return [...root.querySelectorAll(FOCUSABLE)].filter((el) => !el.closest('[inert]') && el.getClientRects().length > 0)
}

// The close button is never the default start: Enter or Space right after the
// dialog opened would dismiss it, and its tooltip would pop up.
function firstFocusable(root) {
    return focusables(root).find((el) => !el.classList.contains('modal-close'))
}

// Tab at the last element goes to the first and Shift+Tab at the first to the
// last — the focus never leaves the dialog.
export function trapTab(event, root) {
    if (event.key !== 'Tab' || !root) return
    const list = focusables(root)
    if (!list.length) {
        event.preventDefault()
        root.focus()
        return
    }
    const first = list[0]
    const last = list[list.length - 1]
    const active = document.activeElement
    if (event.shiftKey && (active === first || !root.contains(active))) {
        event.preventDefault()
        last.focus()
    } else if (!event.shiftKey && (active === last || !root.contains(active))) {
        event.preventDefault()
        first.focus()
    }
}

// `root` is a ref to the dialog element (it needs tabindex="-1" so it can take
// the focus when it holds nothing focusable). `initial` is a selector for the
// element to focus first, or 'self' for the dialog itself; the default is the
// first focusable element except the close button (`.modal-close`). Focus already inside (an input that was focused on
// open) is left alone.
export function useDialogFocus(root, {initial = null} = {}) {
    // Taken during setup: children that focus themselves on mount come later.
    const previous = document.activeElement
    onMounted(() => {
        const el = root.value
        if (!el || el.contains(document.activeElement)) return
        const target = initial === 'self' ? el : (initial && el.querySelector(initial)) || firstFocusable(el) || el
        target.focus({preventScroll: true})
    })
    onBeforeUnmount(() => {
        if (previous && previous !== document.body && document.contains(previous)) previous.focus({preventScroll: true})
    })
}
