import {closeEditor, hasEditorGuard, mayLeaveEditor} from './editor'
import {isEntriesKey, NAV_BY_TYPE, rememberEntriesKey} from './nav'
import {refreshData, store, updateCounts} from './store'

export function navigate(key) {
    // Without an entry being edited the page changes at once.
    if (!hasEditorGuard()) return applyNavigation(key)
    return mayLeaveEditor().then((ok) => ok && applyNavigation(key))
}

function applyNavigation(key) {
    store.currentKey = key
    if (isEntriesKey(key)) setEntriesKey(key)
    store.focusItemId = null
    // The editor window belongs to one view as well.
    closeEditor()
    store.viewTick += 1
    updateCounts()
}

// Show the entry at the place its type belongs to and mark it in the list.
export async function showItemIn(type, id) {
    const key = NAV_BY_TYPE[type]
    if (!key) {
        refreshData()
        return
    }
    if (!(await mayLeaveEditor())) return
    applyNavigation(key)
    store.focusItemId = id ?? null
}

// The list the entries panel shows, remembered for the next start.
export function setEntriesKey(key) {
    store.entriesKey = key
    rememberEntriesKey(key)
}
