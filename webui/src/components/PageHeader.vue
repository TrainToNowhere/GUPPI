<script setup>
import {computed, onBeforeUnmount, ref, watch} from 'vue'
import {navigate, setBacklogKey, store, t} from '../store'
import Icon from './Icon.vue'
import {BACKLOG_KEYS, isBacklogKey, navColor, navIcon} from '../nav'

// The header of a page, or — with `backlog` — of the backlog panel, which has
// its own title, count and list switcher and stands next to another page.
const props = defineProps({backlog: {type: Boolean, default: false}})

// On a backlog page the panel's list is the page itself.
const onBacklogPage = computed(() => isBacklogKey(store.currentKey))
const key = computed(() => (props.backlog && !onBacklogPage.value ? store.backlogKey : store.currentKey))
const page = computed(() => (props.backlog ? store.backlogPage : store.page))
const pageIcon = computed(() => navIcon(key.value, store.nav.find(entry => entry.key === key.value)?.icon || 'today'))
// Every page keeps its own color, the five lists included — they share the
// rail entry, not the color.
const pageColor = computed(() => navColor(key.value))
// A count in the header makes the views distinguishable at a glance — the
// subtitle says what they are, the badge says how full they are.
const count = computed(() => page.value.count)

// The five lists switch among each other here; the left rail has one entry.
const switchOpen = ref(false)
const switcher = ref(null)

function label(key) {
  return store.nav.find(entry => entry.key === key)?.label || t(key)
}

function go(next) {
  switchOpen.value = false
  if (next === key.value) return
  // Next to another page only the panel's list changes; the page stays.
  if (onBacklogPage.value) navigate(next)
  else setBacklogKey(next)
}

function onKey(event) {
  if (event.key === 'Escape') switchOpen.value = false
}

function onPointer(event) {
  if (switcher.value && !switcher.value.contains(event.target)) switchOpen.value = false
}

watch(switchOpen, open => {
  const action = open ? 'addEventListener' : 'removeEventListener'
  document[action]('keydown', onKey)
  document[action]('pointerdown', onPointer)
})
watch(key, () => {
  switchOpen.value = false
})
onBeforeUnmount(() => {
  document.removeEventListener('keydown', onKey)
  document.removeEventListener('pointerdown', onPointer)
})
</script>

<template>
  <div class="page-header">
    <div v-if="backlog" ref="switcher" class="page-switch">
      <button :aria-expanded="switchOpen" :aria-label="t('nav.backlog.switch')" :class="{ open: switchOpen }"
              :data-tip="t('nav.backlog.switch')" class="icon-btn page-switch-toggle tip" type="button"
              @click="switchOpen = !switchOpen">
        <Icon :size="18" name="chevronRight"/>
      </button>
      <div :class="{ open: switchOpen }" :inert="!switchOpen" class="page-switch-panel">
        <button v-for="entry in BACKLOG_KEYS" :key="entry" :aria-current="entry === key ? 'page' : null"
                :aria-label="label(entry)" :class="{ active: entry === key }" :data-tip="label(entry)"
                class="icon-btn page-switch-item tip" type="button" @click="go(entry)">
          <Icon :name="navIcon(entry)" :size="20"/>
        </button>
      </div>
    </div>
    <div class="page-title-row">
      <span :class="`icon-ring icon-ring--${pageColor}`" class="page-title-icon"><Icon :name="pageIcon"
                                                                                       :size="20"/></span>
      <h1 :id="backlog ? null : 'page-title'" class="page-title">{{ page.title }}</h1>
    </div>
    <!-- A view can put its own controls here (Teleport to #page-actions). -->
    <div :id="backlog ? null : 'page-actions'" class="page-actions"></div>
    <div :id="backlog ? null : 'page-subtitle'" class="page-subtitle">{{ page.subtitle }}</div>
    <span v-if="count != null" :data-tip="String(count)" class="count-badge page-count-badge tip tip--right">{{
        count
      }}</span>
  </div>
</template>
