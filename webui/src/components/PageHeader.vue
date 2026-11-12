<script setup>
import {computed, onBeforeUnmount, ref, watch} from 'vue'
import {navigate, store, t} from '../store'
import Icon from './Icon.vue'
import {BACKLOG_KEYS, isBacklogKey, navColor, navIcon} from '../nav'

const pageIcon = computed(() => navIcon(store.currentKey, store.nav.find(entry => entry.key === store.currentKey)?.icon || 'today'))
// Every page keeps its own color, the five lists included — they share the
// rail entry, not the color.
const pageColor = computed(() => navColor(store.currentKey))
// A count in the header makes the views distinguishable at a glance — the
// subtitle says what they are, the badge says how full they are.
const count = computed(() => store.page.count)

// The five lists switch among each other here; the left rail has one entry.
const isBacklog = computed(() => isBacklogKey(store.currentKey))
const switchOpen = ref(false)
const switcher = ref(null)

function label(key) {
  return store.nav.find(entry => entry.key === key)?.label || t(key)
}

function go(key) {
  switchOpen.value = false
  if (key !== store.currentKey) navigate(key)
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
watch(() => store.currentKey, () => {
  switchOpen.value = false
})
onBeforeUnmount(() => {
  document.removeEventListener('keydown', onKey)
  document.removeEventListener('pointerdown', onPointer)
})
</script>

<template>
  <div class="page-header">
    <div v-if="isBacklog" ref="switcher" class="page-switch">
      <button :aria-expanded="switchOpen" :aria-label="t('nav.backlog.switch')" :class="{ open: switchOpen }"
              :title="t('nav.backlog.switch')" class="icon-btn page-switch-toggle" type="button"
              @click="switchOpen = !switchOpen">
        <Icon :size="18" name="chevronRight"/>
      </button>
      <div :class="{ open: switchOpen }" :inert="!switchOpen" class="page-switch-panel">
        <button v-for="key in BACKLOG_KEYS" :key="key" :aria-current="key === store.currentKey ? 'page' : null"
                :aria-label="label(key)" :class="{ active: key === store.currentKey }" :title="label(key)"
                class="icon-btn page-switch-item" type="button" @click="go(key)">
          <Icon :name="navIcon(key)" :size="20"/>
        </button>
      </div>
    </div>
    <div class="page-title-row">
      <span :class="`icon-ring icon-ring--${pageColor}`" class="page-title-icon"><Icon :name="pageIcon"
                                                                                       :size="20"/></span>
      <h1 id="page-title" class="page-title">{{ store.page.title }}</h1>
    </div>
    <!-- A view can put its own controls here (Teleport to #page-actions). -->
    <div id="page-actions" class="page-actions"></div>
    <div id="page-subtitle" class="page-subtitle">{{ store.page.subtitle }}</div>
    <span v-if="count != null" :title="String(count)" class="count-badge page-count-badge">{{ count }}</span>
  </div>
</template>
