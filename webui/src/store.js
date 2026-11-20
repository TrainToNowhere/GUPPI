import {reactive} from 'vue'
import {api} from './api'
import {isBacklogKey, lastBacklogKey, rememberBacklogKey} from './nav'

let noticeId = 0

export const store = reactive({
    bootstrap: null,
    strings: {},
    language: 'de',
    nav: [],
    counts: {},
    currentKey: 'nav.today',
    // The entries panel stands next to the planner, whose page owns
    // `currentKey`. `backlogKey` is the list it shows there — the one used last.
    backlogKey: lastBacklogKey(),
    // The status segment of the entries page (open, done, archived, all), the
    // search text (already debounced) and the number of rows it found. Shared
    // by the panel on the entries page and the one beside the planner.
    entryStatus: 'open',
    entryQuery: '',
    entryHits: 0,
    expanded: new Set(),
    // Opened category groups per list view: {TASK: Set(['Arbeit']), ...}.
    // Every group starts folded; only the ones opened are listed here.
    openGroups: {},
    // The category list tasks, ideas, goals and notes are filed under.
    categories: [],
    // The chat and the search are floating windows opened by the dock; only
    // one of them is open at a time.
    chatOpen: false,
    searchOpen: false,
    // Entries dropped on the chat button, waiting for the chat to take them as
    // context (ChatView empties the queue).
    chatContext: [],
    // True while a list entry is dragged: the dock and the chat window show
    // that they take it.
    entryDrag: false,
    // The width of the backlog panel next to the planner and the lists
    // (draggable); 0 = the default of tokens.css.
    panelWidth: 0,
    focusItemId: null,
    // The editor has its own window, like the chat and the search: the list
    // stays a list, the entry is shown next to it.
    editor: {open: false, item: null, occurrence: null},
    // A day the calendar page shows around; null means today. The grid and
    // the agenda derive their first day from it.
    calAnchor: null,
    chatMode: 'CAPTURE',
    screenAuto: 60,
    autoScreenSeconds: 60,
    notices: [],
    lastEvent: 0,
    settings: null,
    liveText: '',
    viewTick: 0,
    dataTick: 0,
})

export function t(key, vars = {}) {
    let text = store.strings[key] ?? key
    for (const [name, value] of Object.entries(vars)) {
        text = text.replaceAll(`{${name}}`, String(value))
    }
    return text
}

export async function loadBootstrap() {
    const data = await api('/api/bootstrap')
    store.bootstrap = data
    store.strings = data.strings
    store.language = data.language
    store.nav = data.nav
    store.counts = data.counts
    store.screenAuto = Number(data.screen_auto) || 0
    store.autoScreenSeconds = store.screenAuto || 60
    document.documentElement.lang = store.language
    document.title = data.title
}

// Category groups start folded, per view: opening "Arbeit" in the tasks
// leaves "Arbeit" in the ideas folded.
export function isCollapsed(kind, name) {
    return !store.openGroups[kind]?.has(name)
}

export function toggleCollapsed(kind, name) {
    if (isCollapsed(kind, name)) openGroup(kind, name)
    else store.openGroups[kind].delete(name)
}

// Open one group — an entry jumped to must not sit in a folded one.
export function openGroup(kind, name) {
    if (!store.openGroups[kind]) store.openGroups[kind] = new Set()
    store.openGroups[kind].add(name)
}

export async function loadCategories() {
    store.categories = (await api('/api/categories')).categories
}

// Put a category on the list; resolves to its spelling there (an existing
// one when only the case differs).
export async function addCategory(name) {
    const {category} = await api('/api/categories', {method: 'POST', body: JSON.stringify({name})})
    await loadCategories()
    return category
}

// Take a category off the list. Entries filed under it lose it on the
// backend, so open lists reload.
export async function deleteCategory(name) {
    await api(`/api/categories/${encodeURIComponent(name)}`, {method: 'DELETE'})
    await loadCategories()
    refreshCurrent()
}

export async function updateCounts() {
    try {
        store.counts = await api('/api/counts')
    } catch (_) { /* counts are optional */
    }
}

export function toggleChat() {
    store.searchOpen = false
    store.chatOpen = !store.chatOpen
}

export function toggleSearch() {
    store.chatOpen = false
    store.searchOpen = !store.searchOpen
}

// The modes whose messages take entries as context (the backend has the same
// list). Dropping an entry in any other mode switches to the question mode.
export const CHAT_CONTEXT_MODES = ['CAPTURE', 'ASK', 'RESEARCH']

// Open the chat with an entry attached as context.
export function openChatWith(entry) {
    store.searchOpen = false
    store.chatOpen = true
    if (!CHAT_CONTEXT_MODES.includes(store.chatMode)) store.chatMode = 'ASK'
    store.chatContext.push(entry)
}

// The entry being edited (ItemDetail) registers a guard that resolves to true
// when the entry may be left: nothing unsaved, or saved just now. A failed
// save resolves to false and keeps the entry — nothing typed is lost silently.
let editorGuard = null

export function setEditorGuard(guard) {
    editorGuard = guard
}

export function clearEditorGuard(guard) {
    if (editorGuard === guard) editorGuard = null
}

async function mayLeaveEditor() {
    return editorGuard ? Boolean(await editorGuard()) : true
}

// Close the editor the way the user does (a second click on the open row):
// unsaved edits are saved first; false when that failed and the entry stays.
export async function leaveEditor() {
    if (!(await mayLeaveEditor())) return false
    closeEditor()
    return true
}

export function navigate(key) {
    // Without an entry being edited the page changes at once.
    if (!editorGuard) return applyNavigation(key)
    return mayLeaveEditor().then((ok) => ok && applyNavigation(key))
}

function applyNavigation(key) {
    store.currentKey = key
    if (isBacklogKey(key)) setBacklogKey(key)
    store.focusItemId = null
    // The editor window belongs to one view as well.
    store.editor = {open: false, item: null, occurrence: null}
    store.viewTick += 1
    updateCounts()
}

// The editor. It opens from the overview, the calendar, the planner, the chat
// and the search as a dialog over the page; on the list pages the same entry
// opens in the detail column next to the list instead. It closes with
// Escape, the backdrop, "Done" or by opening another entry. ItemDetail shows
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

// Where an entry of this type lives. A changed type moves the entry there.
export const NAV_BY_TYPE = {
    TASK: 'nav.tasks',
    IDEA: 'nav.ideas',
    GOAL: 'nav.goals',
    NOTE: 'nav.wiki',
    SHOPPING_ITEM: 'nav.shopping',
    APPOINTMENT: 'nav.calendar',
}

// Go to the place an entry lives and make it visible there: the month of an
// appointment, the matching filter of a list entry (its view opens the group),
// the opened page of a note. Used by the search and the overview alike.
export async function revealItem(item) {
    if (!(await mayLeaveEditor())) return
    if (item.type === 'APPOINTMENT' && item.due_at) {
        const due = new Date(item.due_at)
        if (!Number.isNaN(due.getTime())) store.calAnchor = new Date(due.getFullYear(), due.getMonth(), due.getDate())
    } else {
        // The list opens the group of the focused entry itself (focusItemId);
        // the status segment must show the entry, the search must not hide it.
        if (item.type === 'NOTE') store.expanded.add(item.id)
        store.entryStatus = item.archived_at ? 'archived' : item.done ? 'done' : 'open'
        store.entryQuery = ''
    }
    applyNavigation(NAV_BY_TYPE[item.type] || 'nav.today')
    store.focusItemId = item.id
}

// Show the entry at the place its type belongs to and mark it in the list.
export async function showItemIn(type, id) {
    const key = NAV_BY_TYPE[type]
    if (!key) {
        refreshCurrent();
        return
    }
    if (!(await mayLeaveEditor())) return
    applyNavigation(key)
    store.focusItemId = id ?? null
}

// The list the backlog panel shows, remembered for the next start.
export function setBacklogKey(key) {
    store.backlogKey = key
    rememberBacklogKey(key)
}

export function refreshCurrent() {
    store.dataTick += 1
    updateCounts()
}

// The backend can change on its own — a capture lands, the worker files it,
// the calendar syncs. The lists reload in place so the frontend follows.
export function refreshData() {
    store.dataTick += 1
    updateCounts()
}

// Every notice disappears on its own after thirty seconds — a reminder from
// the backend, a confirmation, an error. Nothing stays on the screen longer
// than a glance needs.
const NOTICE_LIFETIME = 30000

export function notify(message, kind = 'info', actionLabel = '', action = null) {
    if (!message) return
    pushNotice({id: ++noticeId, message, kind, actionLabel, action})
}

// A notice from the backend (a reminder, "mailbox synced") goes the same way
// as one the app itself raises.
export function pushNotice(entry) {
    store.notices.push(entry)
    store.notices = store.notices.slice(-3)
    setTimeout(() => dismissNotice(entry.id), NOTICE_LIFETIME)
}

export function dismissNotice(id) {
    store.notices = store.notices.filter((item) => item.id !== id)
}

