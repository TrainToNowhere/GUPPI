<script setup>
import {computed, onMounted, onUnmounted} from 'vue'
import {loadBootstrap, navigate, pushNotice, refreshData, store, updateCounts} from './store'
import {api} from './api'
import {openLink} from './format'
import TitleBar from './components/TitleBar.vue'
import SidebarView from './views/LeftSidebarView.vue'
import RightSidebarView from './views/RightSidebarView.vue'
import ChatPanelView from './views/ChatPanelView.vue'
import SearchView from './views/SearchView.vue'
import EditorPanel from './components/EditorPanel.vue'
import ToastStack from './components/ToastStack.vue'
import PageHeader from './components/PageHeader.vue'
import ItemEditorView from './views/ItemEditorView.vue'
import ContextMenu from './components/ContextMenu.vue'
import OverviewView from './views/OverviewView.vue'
import ItemsView from './views/ItemsView.vue'
import ShoppingView from './views/ShoppingView.vue'
import SettingsView from './views/SettingsView.vue'
import StatsView from './views/StatsView.vue'

const viewByName = {
  'nav.today': {component: OverviewView, props: {}},
  'nav.tasks': {component: ItemsView, props: {kind: 'TASK'}},
  'nav.ideas': {component: ItemsView, props: {kind: 'IDEA'}},
  'nav.goals': {component: ItemsView, props: {kind: 'GOAL'}},
  'nav.wiki': {component: ItemsView, props: {kind: 'NOTE'}},
  'nav.shopping': {component: ShoppingView, props: {}},
  'nav.statistics': {component: StatsView, props: {}},
  'nav.settings': {component: SettingsView, props: {}},
}
const current = computed(() => viewByName[store.currentKey] || viewByName['nav.today'])
// Die Listenansichten: die Liste füllt den Hauptbereich und scrollt für
// sich. Der Editor ist eine Spalte daneben — mit der Liste kommt der
// Editor, die beiden gehören zusammen.
const listViews = new Set(['nav.tasks', 'nav.ideas', 'nav.goals', 'nav.wiki', 'nav.shopping'])
const isListView = computed(() => listViews.has(store.currentKey))
// Der Arbeitsbereich zwischen den Seitenleisten: die Liste, der Editor und
// entweder der Chat oder die Suche. Mit der Liste steht der Editor — ohne
// Liste (Übersicht, Einstellungen) nur, wenn ein Eintrag geöffnet ist.
const editorOpen = computed(() => store.editor.open || isListView.value)
const workspaceClasses = computed(() => ({
  'with-list': isListView.value,
  'with-editor': editorOpen.value,
  'with-chat': store.chatOpen,
  'with-search': store.searchOpen,
}))
// Das Chatpanel ist eine Kachel des Arbeitsbereichs: es nimmt 30 % der
// Breite. Ziehen ändert die Spur, nicht das Element.
const workspaceStyle = computed(() => (
    store.chatOpen && store.chatWidth ? {'--chat-track': `${store.chatWidth}px`} : null
))
let poll = null

// Links inside entries and chats belong to the web: they open in the system
// browser and must not bubble up to a row that opens the editor. The listener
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
    <TitleBar/>
    <div class="app-body">
      <SidebarView/>
      <!-- Der Arbeitsbereich zwischen den Seitenleisten: Liste, Editor und
           entweder Chat oder Suche. -->
      <div :class="workspaceClasses"
           :style="workspaceStyle"
           class="workspace">
        <main class="tile tile--shell main">
          <PageHeader/>
          <div :class="{ 'list-scroll': isListView }" class="content-scroll">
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
    <ContextMenu/>
    <ItemEditorView v-if="store.dialog && !store.dialog.inline"/>
  </div>
  <div v-else class="loading">GUPPI…</div>
</template>
