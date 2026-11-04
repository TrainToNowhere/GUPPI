<script setup>
import { store, t, navigate } from '../store'
import Icon from './Icon.vue'
import { navIcon } from '../nav'

function toggleChat() {
  if (store.chatOpen) {
    store.chatOpen = false
    return
  }
  store.searchOpen = false
  store.chatOpen = true
}

function toggleSearch() {
  if (store.searchOpen) {
    store.searchOpen = false
    return
  }
  store.chatOpen = false
  store.searchOpen = true
}

function openView(key) {
  store.chatOpen = false
  store.searchOpen = false
  navigate(key)
}
</script>

<template>
  <aside class="sidebar sidebar-right collapsed">
    <div class="sidebar-nav">
      <div class="nav-item" :class="{ active: store.chatOpen }" :data-tip="t('nav.chat')" :aria-label="t('nav.chat')" @click="toggleChat">
        <span class="nav-icon"><Icon name="chat" :size="24" /></span>
      </div>
      <div class="nav-item" :class="{ active: store.searchOpen }" :data-tip="t('search.title')" :aria-label="t('search.title')" @click="toggleSearch">
        <span class="nav-icon"><Icon name="search" :size="24" /></span>
      </div>
      <div class="nav-item rail-break" :class="{ active: store.currentKey === 'nav.inference' }" :data-tip="t('nav.inference')" :aria-label="t('nav.inference')" @click="openView('nav.inference')">
        <span class="nav-icon"><Icon :name="navIcon('nav.inference')" :size="24" /></span>
      </div>
      <div class="nav-item" :class="{ active: store.currentKey === 'nav.settings' }" :data-tip="t('nav.settings')" :aria-label="t('nav.settings')" @click="openView('nav.settings')">
        <span class="nav-icon"><Icon :name="navIcon('nav.settings')" :size="24" /></span>
      </div>
    </div>
  </aside>
</template>
