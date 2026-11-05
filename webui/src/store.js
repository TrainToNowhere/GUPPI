import { reactive } from 'vue'
import { api } from './api'

let noticeId = 0

export const store = reactive({
  bootstrap: null,
  strings: {},
  language: 'de',
  nav: [],
  counts: {},
  currentKey: 'nav.today',
  search: '',
  searchHandler: null,
  page: { title: '', subtitle: '', searchable: false, action: null, searchAction: null, count: null },
  filters: { TASK: 'open', IDEA: 'open', GOAL: 'open', NOTE: 'open', SHOPPING_ITEM: 'open' },
  expanded: new Set(),
  shoppingCollapsed: new Set(),
  chatOpen: false,
  chatWidth: 0,
  searchOpen: false,
  focusItemId: null,
  // The read-only detail shown in the right panel of the list views.
  // Distinct from `dialog`: the detail is a peek, the dialog is the editor.
  detail: null,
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
  } catch (_) { /* counts are optional */ }
}

export function navigate(key, keepSearch = false) {
  if (!keepSearch) store.search = ''
  store.currentKey = key
  store.focusItemId = null
  store.searchHandler = null
  store.dialog = null
  // The detail panel belongs to one view — leaving the view closes it.
  store.detail = null
  store.viewTick += 1
  updateCounts()
}

// Open the read-only detail of an entry. The list views call this when an
// entry is clicked; the editor is reached via the "Edit" button on the
// detail panel. A fresh copy is fetched so notes, tags and times match the
// backend, not whatever the list had cached.
export async function showDetail(item) {
  if (!item) { store.detail = null; return }
  try {
    store.detail = await api(`/api/items/${item.id}`)
  } catch (_) {
    store.detail = item
  }
}

export function closeDetail() {
  store.detail = null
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
  if (!key) { refreshCurrent(); return }
  navigate(key)
  store.focusItemId = id ?? null
}

export function setPage(page) {
  store.page = { title: '', subtitle: '', searchable: false, action: null, searchAction: null, count: null, ...page }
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
  pushNotice({ id: ++noticeId, message, kind, actionLabel, action })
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
  store.dialog = { item, defaultType, ...options }
}

export function closeDialog() {
  store.dialog = null
}
