<script setup>
import {computed, onBeforeUnmount, ref, watch} from 'vue'
import {store, t} from '../../store'
import {navigate, setEntriesKey} from '../../navigation'
import {isEntriesKey, navIcon} from '../../nav'
import {ICON_SIZE} from '../../icons'
import Icon from '../ui/Icon.vue'

// The top of the entries panel: the type chooser and the status segments. The
// search lives in the global search window (the user, 2026-12-05); in the
// planner the type chooser only switches the panel's list instead of the page.
const props = defineProps({inPlanner: {type: Boolean, default: false}})

// The five lists, in the order of the chooser (appointments live in the
// calendar and are not entries of this page).
const TYPES = ['nav.tasks', 'nav.ideas', 'nav.goals', 'nav.shopping', 'nav.wiki']
const STATUSES = ['open', 'done', 'archived', 'all']

const key = computed(() => (props.inPlanner || !isEntriesKey(store.currentKey) ? store.entriesKey : store.currentKey))
const label = (entry) => store.nav.find(item => item.key === entry)?.label || t(entry)

const menuOpen = ref(false)

function onKey(event) {
  if (event.key !== 'Escape' || !menuOpen.value) return
  // The key is spent on the menu: it must not also close the open entry.
  event.preventDefault()
  menuOpen.value = false
}

watch(menuOpen, (open) => {
  document[open ? 'addEventListener' : 'removeEventListener']('keydown', onKey)
})
onBeforeUnmount(() => {
  document.removeEventListener('keydown', onKey)
})

function pick(next) {
  menuOpen.value = false
  if (next === key.value) return
  // On the entries page the page itself changes; inPlanner the planner only the
  // panel's list does.
  if (props.inPlanner) setEntriesKey(next)
  else navigate(next)
}
</script>

<template>
  <header class="entries-head">
    <div class="entries-bar">
      <div class="entries-types">
        <button :aria-expanded="menuOpen" :aria-label="t('entries.type.choose')" :class="{ 'is-open': menuOpen }"
                class="entries-type-btn" type="button" @click="menuOpen = !menuOpen">
          <Icon :name="navIcon(key)" :size="ICON_SIZE.control"/>
          <span class="entries-type-name">{{ label(key) }}</span>
          <Icon :size="ICON_SIZE.row" class="entries-type-chevron" name="chevron"/>
        </button>
        <template v-if="menuOpen">
          <div class="entries-menu-backdrop" @click="menuOpen = false"></div>
          <div class="entries-menu" role="menu">
            <button v-for="entry in TYPES" :key="entry" :aria-checked="entry === key"
                    :class="{ 'is-active': entry === key }"
                    class="entries-menu-item" role="menuitemradio" type="button" @click="pick(entry)">
              <Icon :name="navIcon(entry)" :size="ICON_SIZE.control"/>
              <span class="entries-menu-label">{{ label(entry) }}</span>
              <span class="entries-menu-count">{{ store.counts[entry] ?? 0 }}</span>
              <span class="entries-menu-check"><Icon v-if="entry === key" :size="ICON_SIZE.row" name="check"/></span>
            </button>
          </div>
        </template>
      </div>
      <div class="entries-segments" role="group">
        <button v-for="status in STATUSES" :key="status" :aria-pressed="store.entryStatus === status"
                :class="{ 'is-active': store.entryStatus === status }" class="entries-segment" type="button"
                @click="store.entryStatus = status">{{ t(`entries.status.${status}`) }}
        </button>
      </div>
    </div>
  </header>
</template>
