<script setup>
import {navigate, store, t} from '../store.js'
import Icon from '../components/Icon.vue'
import {navIcon} from '../nav.js'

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
  // Chat and search belong to the workspace, not to one view: choosing
  // another view must not close the panel the user is working in.
  navigate(key)
}
</script>

<template>
  <aside class="sidebar sidebar-right collapsed">
    <div class="sidebar-nav">
      <div :aria-label="t('nav.chat')" :class="{ active: store.chatOpen }" :data-tip="t('nav.chat')" class="nav-item"
           @click="toggleChat">
        <span class="nav-icon"><Icon :size="24" name="chat"/></span>
      </div>
      <div :aria-label="t('search.title')" :class="{ active: store.searchOpen }" :data-tip="t('search.title')"
           class="nav-item" @click="toggleSearch">
        <span class="nav-icon"><Icon :size="24" name="search"/></span>
      </div>
      <div :aria-label="t('nav.statistics')" :class="{ active: store.currentKey === 'nav.statistics' }"
           :data-tip="t('nav.statistics')" class="nav-item rail-break" @click="openView('nav.statistics')">
        <span class="nav-icon"><Icon :name="navIcon('nav.statistics')" :size="24"/></span>
      </div>
      <div :aria-label="t('nav.settings')" :class="{ active: store.currentKey === 'nav.settings' }" :data-tip="t('nav.settings')"
           class="nav-item" @click="openView('nav.settings')">
        <span class="nav-icon"><Icon :name="navIcon('nav.settings')" :size="24"/></span>
      </div>
    </div>
  </aside>
</template>
