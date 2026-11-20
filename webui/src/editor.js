import {api} from './api'
import {notify} from './notify'
import {store} from './store'

// The entry being edited (EntryDetail) registers a guard that resolves to true
// when the entry may be left: nothing unsaved, or saved just now. A failed
// save resolves to false and keeps the entry — nothing typed is lost silently.
let editorGuard = null

export function setEditorGuard(guard) {
    editorGuard = guard
}

export function clearEditorGuard(guard) {
    if (editorGuard === guard) editorGuard = null
}

export function hasEditorGuard() {
    return editorGuard !== null
}

export async function mayLeaveEditor() {
    return editorGuard ? Boolean(await editorGuard()) : true
}

// Close the editor the way the user does (a second click on the open row):
// unsaved edits are saved first; false when that failed and the entry stays.
export async function leaveEditor() {
    if (!(await mayLeaveEditor())) return false
    closeEditor()
    return true
}

// The editor. It opens from the overview, the calendar, the planner, the chat
// and the search as a dialog over the page; on the list pages the same entry
// opens in the detail column next to the list instead. It closes with
// Escape, the backdrop, "Done" or by opening another entry. EntryDetail shows
// the entry and edits it in place.
// `occurrence` is one date of a series, edited on its own: the calendar entry
// as the week shows it (occurrence_at, due_at, end_at).
export async function openEditor(item, options = {}) {
    if (!(await mayLeaveEditor())) return
    const occurrence = options.occurrence || null
    try {
        store.editor = {open: true, item: await api(`/api/items/${item.id}`), occurrence}
    } catch (error) {
        // The entry could not be fetched (deleted, backend down): editing the
        // copy of a list row would save over whatever is there now.
        notify(error.message, 'error')
    }
}

export function closeEditor() {
    store.editor = {open: false, item: null, occurrence: null}
}

// A click on a row: open its entry, or close the editor when that entry is
// the one open already.
export async function toggleEditor(item) {
    if (store.editor?.open && store.editor.item?.id === item.id) {
        await leaveEditor()
        return
    }
    await openEditor(item)
}
