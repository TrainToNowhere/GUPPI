<script setup>
import {computed, watch} from 'vue'
import {navigate, store, t} from '../store.js'
import {isBacklogKey, lastBacklogKey, rememberBacklogKey} from '../nav.js'
import Icon from '../components/Icon.vue'

// The five lists (tasks, shopping, ideas, goals, wiki) share ONE entry in the
// rail; the page header switches between them. The backend still sends all of
// them, so the routing of the pages stays as it is.
const BACKLOG_ENTRY = 'backlog'

const navItems = computed(() => {
  const entries = []
  let placed = false
  for (const item of store.nav) {
    if (!isBacklogKey(item.key)) {
      entries.push({...item, active: store.currentKey === item.key, target: item.key})
    } else if (!placed) {
      placed = true
      // Its own group, so the lists are set off from today and the calendar.
      entries.push({
        key: BACKLOG_ENTRY,
        label: t('nav.backlog'),
        icon: 'backlog',
        group: BACKLOG_ENTRY,
        active: isBacklogKey(store.currentKey),
        target: null,
      })
    }
  }
  return entries.map((item, index) => ({...item, break: index > 0 && item.group !== entries[index - 1].group}))
})

watch(() => store.currentKey, key => {
  if (isBacklogKey(key)) rememberBacklogKey(key)
}, {immediate: true})

function open(node) {
  navigate(node.target || lastBacklogKey())
}
</script>

<template>
  <aside class="sidebar collapsed">
    <div class="sidebar-nav">
      <div v-for="node in navItems" :key="node.key" :aria-label="node.label"
           :class="{ active: node.active, 'rail-break': node.break }"
           :data-key="node.key" :data-tip="node.label" class="nav-item" @click="open(node)">
        <span class="nav-icon"><Icon :name="node.icon" :size="23"/></span>
      </div>
    </div>
  </aside>
</template>
