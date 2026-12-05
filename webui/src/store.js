import {reactive} from 'vue'
import {api} from './api'
import {lastEntriesKey} from './nav'
import {DEFAULT_SCREEN_SECONDS} from './timing'

export const store = reactive({
    bootstrap: null,
    strings: {},
    language: 'de',
    nav: [],
    counts: {},
    currentKey: 'nav.today',
    // The entries panel stands next to the planner, whose page owns
    // `currentKey`. `entriesKey` is the list it shows there — the one used last.
    entriesKey: lastEntriesKey(),
    // The status segment of the entries page (open, done, archived, all). Shared
    // by the panel on the entries page and the one beside the planner; the
    // search is the global one (the user, 2026-12-05).
    entryStatus: 'open',
    // Opened category groups per list view: {TASK: Set(['Arbeit']), ...}.
    // Every group starts folded; only the ones opened are listed here.
    openGroups: {},
    // The category list tasks, ideas, goals and notes are filed under.
    categories: [],
    // The one appointments are filed under.
    appointmentCategories: [],
    appointmentColors: {}, // category -> palette key (task 1520)
    // The chat and the search are floating windows opened by the dock; only
    // one of them is open at a time.
    chatOpen: false,
    searchOpen: false,
    // What the search takes over when it opens next (or at once, while it is
    // open): a text (a topic searches "#tag") or {category} for an area.
    searchSeed: '',
    // Entries dropped on the chat button, waiting for the chat to take them as
    // context (ChatPanel empties the queue).
    chatContext: [],
    // True while a list entry is dragged: the dock and the chat window show
    // that they take it.
    entryDrag: false,
    // The width of the entries panel next to the planner and the lists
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
    screenAuto: DEFAULT_SCREEN_SECONDS,
    autoScreenSeconds: DEFAULT_SCREEN_SECONDS,
    notices: [],
    lastEvent: 0,
    liveText: '',
    liveFound: null, // the entries the live Ask answer is read from (task 1523)
    liveCaptureId: null,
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
    store.autoScreenSeconds = store.screenAuto || DEFAULT_SCREEN_SECONDS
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

// Open the search with a text already typed in.
export function openSearchFor(text) {
    store.chatOpen = false
    store.searchSeed = text
    store.searchOpen = true
}

// Open the search narrowed to one area (category), shown as a removable chip.
export function openSearchInArea(category) {
    store.chatOpen = false
    store.searchSeed = {category}
    store.searchOpen = true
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

// Reload the open lists and the counts in place. Also called when the backend
// changed on its own — a capture lands, the worker files it, the calendar syncs.
export function refreshData() {
    store.dataTick += 1
    updateCounts()
}

// The request that sets an entry done or open again; throws when it fails.
export async function postDone(id, done) {
    await api(`/api/items/${id}/done`, {method: 'POST', body: JSON.stringify({done})})
}

// Set an entry done or open again, then let the counts and every open list
// follow. Throws when the request fails — the caller puts its checkbox back
// and reports the error.
export async function setDone(item, done) {
    await postDone(item.id, done)
    await updateCounts()
    refreshData()
}
