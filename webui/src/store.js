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
    page: {title: '', subtitle: '', count: null},
    // The backlog panel has a header of its own: it stands next to the planner,
    // whose page owns `currentKey` and `page`. `backlogKey` is the list it shows
    // there — the one used last.
    backlogKey: lastBacklogKey(),
    backlogPage: {title: '', subtitle: '', count: null},
    filters: {TASK: 'open', IDEA: 'open', GOAL: 'open', NOTE: 'open', SHOPPING_ITEM: 'open'},
    expanded: new Set(),
    // Opened category groups per list view: {TASK: Set(['Arbeit']), ...}.
    // Every group starts folded; only the ones opened are listed here.
    openGroups: {},
    // The category list tasks, ideas, goals and notes are filed under.
    categories: [],
    chatOpen: false,
    searchOpen: false,
    // One width for the side panels (chat, search, backlog): dragging any of
    // them sets the same width for the others, so they never differ.
    panelWidth: 0,
    focusItemId: null,
    // The editor has its own window, like the chat and the search: the list
    // stays a list, the entry is shown next to it.
    editor: {open: false, item: null, occurrence: null},
    // The month the calendar page shows (its 1st); null means this month.
    monthStart: null,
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

export function navigate(key) {
    store.currentKey = key
    if (isBacklogKey(key)) setBacklogKey(key)
    store.focusItemId = null
    // The editor window belongs to one view as well.
    store.editor = {open: false, item: null, occurrence: null}
    store.viewTick += 1
    updateCounts()
}

// The editor window. It is opened from a list, the overview, the calendar,
// the chat or the search, and closed by clicking the same entry again, by
// Escape or by opening another one. It has no X button: it belongs to the
// list, not to the window. ItemDetail shows the entry and edits it in place.
// `occurrence` is one date of a series, edited on its own: the calendar entry
// as the week shows it (occurrence_at, due_at, end_at).
export async function openEditor(item, options = {}) {
    const occurrence = options.occurrence || null
    try {
        store.editor = {open: true, item: await api(`/api/items/${item.id}`), occurrence}
    } catch (_) {
        store.editor = {open: true, item, occurrence}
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
export function revealItem(item) {
    if (item.type === 'APPOINTMENT' && item.due_at) {
        const due = new Date(item.due_at)
        if (!Number.isNaN(due.getTime())) store.monthStart = new Date(due.getFullYear(), due.getMonth(), 1)
    } else if (item.type === 'NOTE') {
        // The list opens the group of the focused entry itself (focusItemId).
        store.expanded.add(item.id)
    } else if (store.filters[item.type] !== undefined) {
        store.filters[item.type] = item.done ? 'done' : 'open'
    }
    navigate(NAV_BY_TYPE[item.type] || 'nav.today')
    store.focusItemId = item.id
}

// Show the entry at the place its type belongs to and mark it in the list.
export function showItemIn(type, id) {
    const key = NAV_BY_TYPE[type]
    if (!key) {
        refreshCurrent();
        return
    }
    navigate(key)
    store.focusItemId = id ?? null
}

export function setPage(page) {
    store.page = {title: '', subtitle: '', count: null, ...page}
}

// The header of the backlog panel; the lists in it call this instead of setPage.
export function setBacklogPage(page) {
    store.backlogPage = {title: '', subtitle: '', count: null, ...page}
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

