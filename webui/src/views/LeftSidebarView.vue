<script setup>
import {computed} from 'vue'
import {navigate, store} from '../store.js'
import {isBacklogKey} from '../nav.js'
import Icon from '../components/Icon.vue'

// The rail shows the entries the backend marks for it, in its order; a
// divider stands where the group changes. The five lists share ONE entry
// ("nav.entries"): it opens the list used last, the page header switches
// between them.
const ENTRIES = 'nav.entries'

const items = computed(() => {
  const rail = store.nav.filter(entry => entry.rail)
  return rail.map((entry, index) => ({
    ...entry,
    active: entry.key === ENTRIES ? isBacklogKey(store.currentKey) : store.currentKey === entry.key,
    divider: index > 0 && entry.group !== rail[index - 1].group,
  }))
})

function open(item) {
  navigate(item.key === ENTRIES ? store.backlogKey : item.key)
}
</script>

<template>
  <nav class="rail on-bg">
    <div aria-hidden="true" class="rail-logo">
      <Icon :size="24" name="logo"/>
    </div>
    <template v-for="item in items" :key="item.key">
      <span v-if="item.divider" class="rail-divider"></span>
      <button :aria-current="item.active ? 'page' : null" :aria-label="item.label" :class="{ active: item.active }"
              :data-key="item.key" :data-tip="item.label" class="rail-btn tip tip--side" type="button"
              @click="open(item)">
        <Icon :name="item.icon" :size="20"/>
      </button>
    </template>
  </nav>
</template>
