<script setup>
import {computed} from 'vue'
import {store} from '../../store'
import {navigate} from '../../navigation'
import {isEntriesKey, navIcon} from '../../nav'
import {ICON_SIZE} from '../../icons'
import Icon from '../ui/Icon.vue'

// The rail shows the entries the backend marks for it, in its order; a
// divider stands where the group changes. The five lists share ONE entry
// ("nav.entries"): it opens the list used last, the type chooser of the
// entries panel switches between them.
const ENTRIES = 'nav.entries'
const PHONE = '(max-width: 760px)' // bp-window-narrow, css/phone.css

const items = computed(() => {
  const rail = store.nav.filter(entry => entry.rail)
  return rail.map((entry, index) => ({
    ...entry,
    active: entry.key === ENTRIES ? isEntriesKey(store.currentKey) : store.currentKey === entry.key,
    divider: index > 0 && entry.group !== rail[index - 1].group,
  }))
})

function open(item) {
  if (window.matchMedia(PHONE).matches) {
    // On a phone chat and search cover the page; the bar below them leads back to it (E169).
    store.chatOpen = false
    store.searchOpen = false
  }
  navigate(item.key === ENTRIES ? store.entriesKey : item.key)
}
</script>

<template>
  <nav class="rail on-bg">
    <div aria-hidden="true" class="rail-logo">
      <Icon :size="ICON_SIZE.logo" name="logo"/>
    </div>
    <template v-for="item in items" :key="item.key">
      <span v-if="item.divider" class="rail-divider"></span>
      <button :aria-current="item.active ? 'page' : null" :aria-label="item.label" :class="{ 'is-active': item.active }"
              :data-key="item.key" :data-tip="item.label" class="rail-btn tip tip--side" type="button"
              @click="open(item)">
        <Icon :name="navIcon(item.key, item.icon)" :size="ICON_SIZE.rail"/>
      </button>
    </template>
  </nav>
</template>
