import {reactive} from 'vue'
import {api} from './api'

let noticeId = 0

export const store = reactive({
    bootstrap: null,
    strings: {},
    language: 'de',
    nav: [],
    counts: {},
    currentKey: 'nav.today',
    facet: {category: '', tag: ''},
    page: {title: '', subtitle: '', count: null},
    filters: {TASK: 'open', IDEA: 'open', GOAL: 'open', NOTE: 'open', SHOPPING_ITEM: 'open'},
    expanded: new Set(),
    // Collapsed category groups per list view: {TASK: Set(['Arbeit']), ...}.
    collapsed: {},
    // The category list tasks, ideas, goals and notes are filed under.
    categories: [],
    chatOpen: false,
    chatWidth: 0,
    searchOpen: false,
    focusItemId: null,
    // The editor has its own window, like the chat and the search: the list
    // stays a list, the entry is shown next to it.
    editor: {open: false, item: null, occurrence: null},
    briefingOpen: false,
    planOpen: false,
    historyOpen: false,
    weekStart: null,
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

// Category groups a list view has folded away, kept per view: folding
// "Arbeit" in the tasks leaves "Arbeit" in the ideas open.
export function isCollapsed(kind, name) {
    return store.collapsed[kind]?.has(name) ?? false
}

export function toggleCollapsed(kind, name) {
    if (!store.collapsed[kind]) store.collapsed[kind] = new Set()
    const groups = store.collapsed[kind]
    if (groups.has(name)) groups.delete(name)
    else groups.add(name)
}

// Unfold every group of a view — an entry jumped to must not sit in a
// folded one.
export function expandGroups(kind) {
    store.collapsed[kind]?.clear()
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

export async function updateCounts() {
    try {
        store.counts = await api('/api/counts')
    } catch (_) { /* counts are optional */
    }
}

export function navigate(key) {
    store.facet = {category: '', tag: ''}
    store.currentKey = key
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
    APPOINTMENT: 'nav.today',
}

// Go to the place an entry lives and make it visible there: the week of an
// appointment, the unfolded group and the matching filter of a list entry,
// the opened page of a note. Used by the search and the overview alike.
export function revealItem(item) {
    if (item.type === 'APPOINTMENT' && item.due_at) {
        const due = new Date(item.due_at)
        if (!Number.isNaN(due.getTime())) {
            const monday = new Date(due.getFullYear(), due.getMonth(), due.getDate())
            monday.setDate(monday.getDate() - ((monday.getDay() + 6) % 7))
            store.weekStart = monday
        }
    } else if (item.type === 'NOTE') {
        expandGroups('NOTE')
        store.expanded.add(item.id)
    } else if (store.filters[item.type] !== undefined) {
        expandGroups(item.type)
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

