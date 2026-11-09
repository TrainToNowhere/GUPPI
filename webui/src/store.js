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
    page: {title: '', subtitle: '', action: null, count: null},
    filters: {TASK: 'open', IDEA: 'open', GOAL: 'open', NOTE: 'open', SHOPPING_ITEM: 'open'},
    expanded: new Set(),
    shoppingCollapsed: new Set(),
    chatOpen: false,
    chatWidth: 0,
    searchOpen: false,
    focusItemId: null,
    // The editor has its own window, like the chat and the search: the list
    // stays a list, the entry is shown next to it. `editor.mode` is "detail"
    // for an entry that exists and "new" for one that is being written.
    editor: {open: false, item: null, mode: 'detail', type: 'TASK'},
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
    dialog: null,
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
    store.dialog = null
    // The editor window belongs to one view as well.
    store.editor = {open: false, item: null, mode: 'detail', type: 'TASK'}
    store.viewTick += 1
    updateCounts()
}

// The editor window. It is opened from the list (an entry) or from the
// overview (a new entry) and closed by clicking the same entry again, by
// Escape or by opening another one. It has no X button: it belongs to the
// list, not to the window.
export async function openEditor(item, options = {}) {
    if (!item) {
        // A new entry shares the same dialog data the inline editor uses, so the
        // AppointmentDialog / ItemDialog can read it unchanged. The editor tile
        // is just another place that opens that dialog in inline mode.
        store.dialog = {item: null, defaultType: options.type || 'TASK', inline: true}
        store.editor = {open: true, item: null, mode: 'new', type: options.type || 'TASK'}
        return
    }
    // An existing entry goes through ItemDetail, which reads the item from its
    // own prop — clear any leftover dialog data from a previous "new" entry.
    store.dialog = null
    try {
        store.editor = {open: true, item: await api(`/api/items/${item.id}`), mode: 'detail', type: item.type}
    } catch (_) {
        store.editor = {open: true, item, mode: 'detail', type: item.type}
    }
}

export function closeEditor() {
    store.editor = {open: false, item: null, mode: 'detail', type: 'TASK'}
    store.dialog = null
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
    store.page = {title: '', subtitle: '', action: null, count: null, ...page}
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

export function openItemDialog(item = null, defaultType = 'TASK', options = {}) {
    store.dialog = {item, defaultType, ...options}
}

export function closeDialog() {
    store.dialog = null
    // The new entry lives in the editor window — the window goes away
    // together with the dialog.
    if (store.editor?.mode === 'new') store.editor = {open: false, item: null, mode: 'detail', type: 'TASK'}
}
