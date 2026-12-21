import {onBeforeUnmount, ref, toValue, watch} from 'vue'
import {HOLD_MS} from '../timing'
import {QUARTERS_PER_DAY} from '../gantt'
import {changeFields, previewOf as previewFor, stepLength} from '../ganttGeometry'

const DRAG_THRESHOLD = 3

// Dragging and arrow keys on the bars of a plan card. Bars drag in whole days
// (in the day view in quarter hours): the bar moves, the handle at its right
// edge changes the duration. Options:
//   range     the time range of the card (a ref or getter)
//   entries   the plan's steps (a ref or getter) — the step as it is NOW is read from them
//   resetOn   getter of what, when it changes, ends the hold on a dropped bar (the reload)
//   onSelect(id)             a click without a move
//   onSpan({id, fields})     the PATCH to send
// Returns {previewOf(id), onDown(event, row, mode), onKey(event, row)}.
export function useBarDrag({range, entries, resetOn, onSelect, onSpan}) {
    // A drag in progress, and the last drag until the reload brings the saved dates.
    const drag = ref(null)
    const held = ref(null)
    let heldTimer = null
    let keyRun = null
    let keyTimer = null

    const dayView = () => toValue(range).view === 'day'
    const previewOf = id => previewFor(id, drag.value, held.value)

    function clearHeld() {
        clearTimeout(heldTimer)
        held.value = null
    }

    watch(resetOn, clearHeld)

    // The step as it is NOW: a reload can replace the entries between pointer-down
    // and the end of the drag, and the dates in the PATCH must come from the
    // current ones.
    const currentEntry = id => toValue(entries).find(entry => entry.id === id) || null

    function onDown(event, row, mode) {
        if (event.pointerType === 'mouse' && event.button !== 0) return
        if (drag.value || row.kind !== 'entry') return
        const track = event.currentTarget.closest('.gt-time')
        if (!track) return
        clearHeld()
        drag.value = {
            id: row.id,
            mode: mode === 'resize' && !row.item.is_milestone ? 'resize' : 'move',
            x0: event.clientX,
            // Pixels per step: a day, in the day view a quarter hour.
            perStep: track.getBoundingClientRect().width / toValue(range).len / (dayView() ? QUARTERS_PER_DAY : 1),
            steps: 0,
            moved: false,
        }
        window.addEventListener('pointermove', onMove)
        window.addEventListener('pointerup', onUp)
        window.addEventListener('pointercancel', cancelDrag)
        window.addEventListener('keydown', onEscape)
    }

    function onMove(event) {
        const state = drag.value
        if (!state) return
        const dx = event.clientX - state.x0
        if (!state.moved && Math.abs(dx) < DRAG_THRESHOLD) return
        state.moved = true
        const steps = Math.round(dx / state.perStep)
        const item = currentEntry(state.id)
        if (!item) return
        const length = stepLength(item, dayView())
        state.steps = state.mode === 'resize' ? Math.max(steps, 1 - length) : steps
    }

    function endDrag() {
        window.removeEventListener('pointermove', onMove)
        window.removeEventListener('pointerup', onUp)
        window.removeEventListener('pointercancel', cancelDrag)
        window.removeEventListener('keydown', onEscape)
    }

    function onUp() {
        const state = drag.value
        if (!state) return
        endDrag()
        if (!state.moved) {
            drag.value = null
            onSelect(state.id)
            return
        }
        const item = currentEntry(state.id)
        // The step is gone (deleted or detached meanwhile): nothing to change.
        const fields = item ? changeFields(item, state.mode, state.steps, dayView()) : {}
        held.value = Object.keys(fields).length ? {id: state.id, mode: state.mode, steps: state.steps} : null
        drag.value = null
        clearTimeout(heldTimer)
        heldTimer = setTimeout(clearHeld, HOLD_MS)
        if (held.value) onSpan({id: state.id, fields})
    }

    function cancelDrag() {
        if (!drag.value) return
        endDrag()
        drag.value = null
    }

    function onEscape(event) {
        if (event.key === 'Escape') cancelDrag()
    }

    // Enter selects; the arrow keys move by a day (a quarter hour in the day
    // view), with Shift they change the duration.
    function onKey(event, row) {
        if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault()
            if (row.kind === 'entry') onSelect(row.id)
            return
        }
        if (row.kind !== 'entry' || (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight')) return
        event.preventDefault()
        const mode = event.shiftKey ? 'resize' : 'move'
        const item = currentEntry(row.id)
        if (!item) return
        // Presses in quick succession add up: the PATCH carries absolute dates, so
        // each one is computed from the step as it was at the first press (the
        // reload of the first answer may not have arrived yet).
        if (!keyRun || keyRun.id !== row.id || keyRun.mode !== mode) keyRun = {id: row.id, mode, base: item, steps: 0}
        keyRun.steps += event.key === 'ArrowLeft' ? -1 : 1
        clearTimeout(keyTimer)
        keyTimer = setTimeout(() => {
            keyRun = null
        }, HOLD_MS)
        const fields = changeFields(keyRun.base, mode, keyRun.steps, dayView())
        if (Object.keys(fields).length) onSpan({id: row.id, fields})
    }

    onBeforeUnmount(() => {
        endDrag()
        clearTimeout(heldTimer)
        clearTimeout(keyTimer)
    })

    return {previewOf, onDown, onKey}
}
