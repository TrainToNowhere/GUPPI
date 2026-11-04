<script setup>
import { computed, onMounted, onUnmounted } from 'vue'
import { store, loadBootstrap, updateCounts, navigate, refreshData } from './store'
import { api } from './api'
import { openLink } from './format'
import TitleBar from './components/TitleBar.vue'
import Sidebar from './components/Sidebar.vue'
import RightSidebar from './components/RightSidebar.vue'
import ChatPanel from './components/ChatPanel.vue'
import SearchPanel from './components/SearchPanel.vue'
import ToastStack from './components/ToastStack.vue'
import PageHeader from './components/PageHeader.vue'
import PageAction from './components/PageAction.vue'
import ItemEditor from './components/ItemEditor.vue'
import ContextMenu from './components/ContextMenu.vue'
import OverviewView from './views/OverviewView.vue'
import ItemsView from './views/ItemsView.vue'
import ShoppingView from './views/ShoppingView.vue'
import SettingsView from './views/SettingsView.vue'
import StatsView from './views/StatsView.vue'

const viewByName = {
  'nav.today': { component: OverviewView, props: {} },
  'nav.tasks': { component: ItemsView, props: { kind: 'TASK' } },
  'nav.ideas': { component: ItemsView, props: { kind: 'IDEA' } },
  'nav.goals': { component: ItemsView, props: { kind: 'GOAL' } },
  'nav.wiki': { component: ItemsView, props: { kind: 'NOTE' } },
  'nav.shopping': { component: ShoppingView, props: {} },
  'nav.inference': { component: StatsView, props: {} },
  'nav.settings': { component: SettingsView, props: {} },
}
const current = computed(() => viewByName[store.currentKey] || viewByName['nav.today'])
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
        store.notices.push({ id: Date.now() + Math.random(), message: event.message, kind: event.kind, actionLabel: '', action: null })
        store.notices = store.notices.slice(-3)
      }
    }
    // The backend worked on something — the lists have to follow.
    if (changed) refreshData()
    await updateCounts()
  } catch (_) { /* background tick is optional */ }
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
    <TitleBar />
    <div class="workspace">
      <Sidebar />
      <main class="main">
        <PageHeader />
        <div class="content-scroll" :class="{ 'split-scroll': store.dialog?.inline }">
          <component :is="current.component" v-bind="current.props" :key="store.currentKey + ':' + store.viewTick" />
        </div>
        <PageAction />
      </main>
      <ChatPanel v-if="store.chatOpen" />
      <SearchPanel v-if="store.searchOpen" />
      <RightSidebar />
    </div>
    <ToastStack />
    <ContextMenu />
    <ItemEditor v-if="store.dialog && !store.dialog.inline" />
  </div>
  <div v-else class="loading">MindUnload…</div>
</template>
