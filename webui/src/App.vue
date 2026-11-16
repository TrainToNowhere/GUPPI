<script setup>
import {computed, onMounted, onUnmounted} from 'vue'
import {loadBootstrap, navigate, pushNotice, refreshData, store, updateCounts} from './store'
import {api} from './api'
import {openLink} from './format'
import SidebarView from './views/LeftSidebarView.vue'
import RightSidebarView from './views/RightSidebarView.vue'
import ChatPanelView from './views/ChatPanelView.vue'
import SearchView from './views/SearchView.vue'
import EditorPanel from './components/EditorPanel.vue'
import BacklogPanel from './components/BacklogPanel.vue'
import ToastStack from './components/ToastStack.vue'
import PageHeader from './components/PageHeader.vue'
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
// The list views: the backlog panel is the page. The list fills its tile and
// scrolls on its own. The editor is a column next to it — the list comes with
// the editor, the two belong together.
const listViews = new Set(['nav.tasks', 'nav.ideas', 'nav.goals', 'nav.wiki', 'nav.shopping'])
const isListView = computed(() => listViews.has(store.currentKey))
// Overview and calendar are made of tiles of their own: they sit straight on
// the workspace, without the main tile around them. The overview's two rows
// of cards share the height.
const barePages = new Set(['nav.today', 'nav.calendar'])
const isBarePage = computed(() => barePages.has(store.currentKey))
// The planner works from the backlog: the panel stands left of its page, and
// entries are dragged from the one into the other.
const backlogBeside = computed(() => store.currentKey === 'nav.planner')
// The workspace between the sidebars: the list, the editor and
// either the chat or the search. With the list the editor stands — without
// a list (overview, settings) only when an entry is open.
const editorOpen = computed(() => store.editor.open || isListView.value)
const workspaceClasses = computed(() => ({
  'with-list': isListView.value,
  'with-backlog': backlogBeside.value,
  'with-editor': editorOpen.value,
  'with-chat': store.chatOpen,
  'with-search': store.searchOpen,
}))
// The side panels are tiles of the workspace. Dragging their edge sets the
// track (a CSS variable), not the element itself; the defaults live in
// tokens.css.
const workspaceStyle = computed(() => {
  if (!store.panelWidth) return {}
  const track = `${store.panelWidth}px`
  return {'--chat-track': track, '--search-track': track, '--list': track}
})
let poll = null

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
    document.getElementById('app').innerHTML = `<div class="empty">${error.message}</div>`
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
      <!-- The workspace between the sidebars: backlog panel, page, editor
           and either chat or search. -->
      <div :class="workspaceClasses"
           :style="workspaceStyle"
           class="workspace">
        <BacklogPanel v-if="isListView || backlogBeside"/>
        <main v-if="!isListView" :class="{ 'page-tile--bare': isBarePage }" class="tile tile--shell page-tile">
          <PageHeader/>
          <div
              :class="{ 'fill-scroll': store.currentKey === 'nav.today', 'bare-scroll': isBarePage, 'planner-host': store.currentKey === 'nav.planner' }"
              class="content-scroll">
            <component :is="current.component" :key="store.currentKey + ':' + store.viewTick" v-bind="current.props"/>
          </div>
        </main>
        <EditorPanel v-if="editorOpen"/>
        <ChatPanelView v-if="store.chatOpen"/>
        <SearchView v-if="store.searchOpen"/>
      </div>
      <RightSidebarView/>
    </div>
    <ToastStack/>
  </div>
  <div v-else class="loading">GUPPI…</div>
</template>
