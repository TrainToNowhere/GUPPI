import {computed, onBeforeUnmount, onMounted} from 'vue'
import {store} from './store'
import {clampStoredWidth} from './panelWidth'

// A draggable edge of a workspace panel. The backlog stands on the left, its
// handle on the right edge (drag right = wider); an `edge: 'left'` panel would
// be widened by dragging left. The width is kept in the store and in the local
// storage, so it survives a restart.
const RESERVED = 420 // room the rest of the workspace keeps when a panel grows

export function usePanelResize({key, storage, edge, min = 320, max = 1200}) {
    const width = computed(() => store[key] || 0)
    let dragging = false
    let startX = 0
    let startWidth = 0

    function remember(value) {
        store[key] = value
        try {
            window.localStorage.setItem(storage, String(value))
        } catch (_) { /* no storage */
        }
    }

    function limit() {
        return Math.max(min, window.innerWidth - RESERVED)
    }

    function onPointerDown(event) {
        if (event.button !== 0) return
        dragging = true
        startX = event.clientX
        startWidth = width.value || event.currentTarget.parentElement?.getBoundingClientRect().width || min
        document.body.classList.add('resizing-panel')
        window.addEventListener('mousemove', onPointerMove)
        window.addEventListener('mouseup', onPointerUp)
        event.preventDefault()
    }

    function onPointerMove(event) {
        if (!dragging) return
        const delta = edge === 'right' ? event.clientX - startX : startX - event.clientX
        const next = Math.round(startWidth + delta)
        remember(Math.max(min, Math.min(max, limit(), next)))
    }

    function onPointerUp() {
        if (!dragging) return
        dragging = false
        document.body.classList.remove('resizing-panel')
        window.removeEventListener('mousemove', onPointerMove)
        window.removeEventListener('mouseup', onPointerUp)
    }

    // A window that becomes narrower must not leave a panel wider than the space
    // it has.
    function onWindowResize() {
        if (!store[key]) return
        if (store[key] > limit()) remember(limit())
    }

    // Read the stored width during setup, so the panel never flashes at the
    // default width first.
    try {
        const stored = clampStoredWidth(Number(window.localStorage.getItem(storage)), {min, max, limit: limit()})
        if (stored) store[key] = stored
    } catch (_) { /* no storage */
    }

    onMounted(() => {
        window.addEventListener('resize', onWindowResize)
    })

    onBeforeUnmount(() => {
        window.removeEventListener('mousemove', onPointerMove)
        window.removeEventListener('mouseup', onPointerUp)
        window.removeEventListener('resize', onWindowResize)
        document.body.classList.remove('resizing-panel')
    })

    return {onPointerDown}
}