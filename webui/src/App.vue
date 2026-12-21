<script setup>
import {computed, onMounted, onUnmounted, ref} from 'vue'
import {loadBootstrap, refreshData, store, updateCounts} from './store'
import {pushNotice} from './notify'
import {navigate} from './navigation'
import {api} from './api'
import {EVENT_POLL_MS} from './timing'
import {isEntriesKey} from './nav'
import {openLink} from './dom'
import {leaveEditor} from './editor'
import {phone} from './viewport'
import NavRail from './components/layout/NavRail.vue'
import ChatWindow from './components/windows/ChatWindow.vue'
import SearchWindow from './components/windows/SearchWindow.vue'
import FloatingDock from './components/layout/FloatingDock.vue'
import EntryDetailPane from './components/entries/EntryDetailPane.vue'
import EntryDialog from './components/entries/EntryDialog.vue'
import EntriesPanel from './components/entries/EntriesPanel.vue'
import ToastStack from './components/layout/ToastStack.vue'
import ConfirmDialog from './components/ui/ConfirmDialog.vue'
import OverviewView from './views/OverviewView.vue'
import CalendarView from './views/CalendarView.vue'
import SettingsView from './views/SettingsView.vue'
import PlannerView from './views/PlannerView.vue'
import StatsView from './views/StatsView.vue'

const viewByName = {
  'nav.today': OverviewView,
  'nav.calendar': CalendarView,
  'nav.planner': PlannerView,
  'nav.statistics': StatsView,
  'nav.settings': SettingsView,
}
const current = computed(() => viewByName[store.currentKey] || viewByName['nav.today'])
// The entries page: the list panel on the left and the detail pane on the
// right, both straight on the page background, without a page header. On every
// other page — and on the phone everywhere (task 1649) — an entry opens in the
// editor dialog.
const isEntriesPage = computed(() => isEntriesKey(store.currentKey))
// The workspace right of the rail: the entries page (list and detail) or a
// page made of cards of its own, straight on the workspace. The planner puts
// the entries panel into its own page. The chat and the search float above it.
const workspaceClasses = computed(() => ({'workspace--entries': isEntriesPage.value}))
// Dragging the entries panel's edge sets the list track (a CSS variable, also
// read by the planner page), not the element itself; the default lives in
// tokens.css.
const workspaceStyle = computed(() => (store.panelWidth ? {'--entries-w': `${store.panelWidth}px`} : {}))
let poll = null
// A failed start (the bootstrap request) is shown instead of the app.
const startError = ref('')

// Links inside entries and chats belong to the web: they open in a new tab
// and must not bubble up to a row that opens the editor. The listener
// runs in the capture phase, so the link wins over every row handler.
function onDocumentClick(event) {
  const link = event.target?.closest?.('a.ext-link')
  if (!link) return
  event.preventDefault()
  event.stopPropagation()
  openLink(link.getAttribute('href'))
}

async function pollEvents() {
  try {
    const data = await api(`/api/events?since=${store.lastEvent}`)
    let changed = false
    for (const event of data.events || []) {
      store.lastEvent = Math.max(store.lastEvent, event.id)
      changed = true
      if (event.message && event.message !== 'capture done') {
        // A reminder from the backend disappears on its own too.
        pushNotice({
          id: Date.now() + Math.random(),
          message: event.message,
          kind: event.kind,
          actionLabel: '',
          action: null
        })
      }
    }
    // The backend worked on something — the lists have to follow.
    if (changed) refreshData()
    await updateCounts()
  } catch (_) { /* background tick is optional */
  }
}

// The Android back key (E169): it closes what covers the page first; true when it did, so the app does not leave.
window.guppiBack = () => {
  if (store.editor.open) {
    leaveEditor()
    return true
  }
  if (store.chatOpen || store.searchOpen) {
    store.chatOpen = false
    store.searchOpen = false
    return true
  }
  return false
}

// The Android app opens "#chat" from its widget, its quick-settings tile and the share target (E169).
function openChatFromAddress() {
  if (window.location.hash !== '#chat') return
  store.searchOpen = false
  store.chatOpen = true
  history.replaceState(null, '', window.location.pathname + window.location.search)
}

onMounted(async () => {
  document.addEventListener('click', onDocumentClick, true)
  window.addEventListener('hashchange', openChatFromAddress)
  try {
    await loadBootstrap()
    navigate('nav.today')
    openChatFromAddress()
    poll = setInterval(pollEvents, EVENT_POLL_MS)
  } catch (error) {
    startError.value = error.message || String(error)
  }
})
onUnmounted(() => {
  clearInterval(poll)
  document.removeEventListener('click', onDocumentClick, true)
  window.removeEventListener('hashchange', openChatFromAddress)
})
</script>

<template>
  <div v-if="store.bootstrap" class="app-shell">
    <div class="app-body">
      <NavRail/>
      <!-- The workspace right of the rail: entries list, page and detail pane. -->
      <div :class="workspaceClasses"
           :style="workspaceStyle"
           class="workspace">
        <EntriesPanel v-if="isEntriesPage"/>
        <main v-if="!isEntriesPage" class="page-bare">
          <div class="content-scroll content-scroll--fill content-scroll--bare">
            <component :is="current" :key="store.currentKey + ':' + store.viewTick"/>
          </div>
        </main>
        <!-- On the phone an entry opens in the same dialog as on every other page, not in a pane that took the
             screen with another look (task 1649). -->
        <EntryDetailPane v-if="isEntriesPage && !phone"/>
      </div>
    </div>
    <!-- Chat and search float above the page; the dock opens them. -->
    <ChatWindow v-if="store.chatOpen"/>
    <SearchWindow v-if="store.searchOpen"/>
    <EntryDialog v-if="store.editor.open && (!isEntriesPage || phone)"/>
    <FloatingDock/>
    <ConfirmDialog/>
    <ToastStack/>
  </div>
  <div v-else-if="startError" class="empty" role="alert">{{ startError }}</div>
  <div v-else class="loading">GUPPI…</div>
</template>
