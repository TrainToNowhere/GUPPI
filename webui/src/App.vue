<script setup>
import {computed, onMounted, onUnmounted, ref} from 'vue'
import {loadBootstrap, navigate, pushNotice, refreshData, store, t, updateCounts} from './store'
import {api} from './api'
import {isBacklogKey} from './nav'
import {openLink} from './format'
import SidebarView from './views/LeftSidebarView.vue'
import ChatPanelView from './views/ChatPanelView.vue'
import SearchView from './views/SearchView.vue'
import FloatingDock from './components/FloatingDock.vue'
import FloatingWindow from './components/FloatingWindow.vue'
import EditorPanel from './components/EditorPanel.vue'
import EditorDialog from './components/EditorDialog.vue'
import BacklogPanel from './components/BacklogPanel.vue'
import ToastStack from './components/ToastStack.vue'
import OverviewView from './views/OverviewView.vue'
import CalendarView from './views/CalendarView.vue'
import SettingsView from './views/SettingsView.vue'
import PlannerView from './views/PlannerView.vue'
import StatsView from './views/StatsView.vue'

const viewByName = {
  'nav.today': {component: OverviewView, props: {}},
  'nav.calendar': {component: CalendarView, props: {}},
  'nav.planner': {component: PlannerView, props: {}},
  'nav.statistics': {component: StatsView, props: {}},
  'nav.settings': {component: SettingsView, props: {}},
}
const current = computed(() => viewByName[store.currentKey] || viewByName['nav.today'])
// The entries page: the list panel on the left and the detail pane on the
// right, both straight on the page background, without a page header. On every
// other page an entry opens in the editor dialog.
const isListView = computed(() => isBacklogKey(store.currentKey))
// Every page except the entries page is made of cards of its own: they sit
// straight on the workspace, without a page tile and without a page header.
// The planner works from the backlog: the panel stands left of its page, and
// entries are dragged from the one into the other.
const backlogBeside = computed(() => store.currentKey === 'nav.planner')
// The workspace right of the rail: the entries page (list and detail) or a
// page, with the list beside it on the planner. The chat and the search float
// above it.
const workspaceClasses = computed(() => ({
  'with-list': isListView.value,
  'with-backlog': backlogBeside.value,
}))
// Beside the planner the entries panel is a column of the workspace. Dragging
// its edge sets the track (a CSS variable), not the element itself; the default
// lives in tokens.css.
const workspaceStyle = computed(() => (store.panelWidth ? {'--list': `${store.panelWidth}px`} : {}))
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

onMounted(async () => {
  document.addEventListener('click', onDocumentClick, true)
  try {
    await loadBootstrap()
    navigate('nav.today')
    poll = setInterval(pollEvents, 10000)
  } catch (error) {
    startError.value = error.message || String(error)
  }
})
onUnmounted(() => {
  clearInterval(poll)
  document.removeEventListener('click', onDocumentClick, true)
})
</script>

<template>
  <div v-if="store.bootstrap" class="app-shell">
    <div class="app-body">
      <SidebarView/>
      <!-- The workspace right of the rail: entries list, page and detail pane. -->
      <div :class="workspaceClasses"
           :style="workspaceStyle"
           class="workspace">
        <BacklogPanel v-if="isListView || backlogBeside"/>
        <main v-if="!isListView" class="page-bare">
          <div class="content-scroll fill-scroll bare-scroll">
            <component :is="current.component" :key="store.currentKey + ':' + store.viewTick" v-bind="current.props"/>
          </div>
        </main>
        <EditorPanel v-if="isListView"/>
      </div>
    </div>
    <!-- Chat and search float above the page; the dock opens them. -->
    <ChatPanelView v-if="store.chatOpen"/>
    <FloatingWindow v-if="store.searchOpen" :title="t('search.title')" icon="search"
                    storage-key="guppi.window.search" @close="store.searchOpen = false">
      <SearchView/>
    </FloatingWindow>
    <EditorDialog v-if="store.editor.open && !isListView"/>
    <FloatingDock/>
    <ToastStack/>
  </div>
  <div v-else-if="startError" class="empty" role="alert">{{ startError }}</div>
  <div v-else class="loading">GUPPI…</div>
</template>
