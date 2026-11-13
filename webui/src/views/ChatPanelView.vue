<script setup>
import {computed, onBeforeUnmount, ref} from 'vue'
import {store, t} from '../store.js'
import Icon from '../components/Icon.vue'
import ChatView from './ChatView.vue'

const chatView = ref(null)
const chatPanel = ref(null)

function close() {
  store.chatOpen = false
}

function clear() {
  chatView.value?.clearChat()
}

// The panel can be dragged wider or narrower with the mouse. The width is
// kept in the store and in the local storage so it survives a restart.
const MIN_WIDTH = 380
const MAX_WIDTH = 1200
const STORAGE_KEY = 'guppi.chatWidth'

const width = computed(() => store.chatWidth)
// The list is a grid: the panel fills its own column. The dragged
// width goes into the store and becomes the width of that column.

function remember(value) {
  store.chatWidth = value
  try {
    window.localStorage.setItem(STORAGE_KEY, String(value))
  } catch (_) { /* no storage */
  }
}

let dragging = false
let startX = 0
let startWidth = 0

function onPointerDown(event) {
  if (event.button !== 0) return
  dragging = true
  startX = event.clientX
  startWidth = width.value || chatPanel.value?.getBoundingClientRect().width || 640
  document.body.classList.add('resizing-chat')
  window.addEventListener('mousemove', onPointerMove)
  window.addEventListener('mouseup', onPointerUp)
  event.preventDefault()
}

function onPointerMove(event) {
  if (!dragging) return
  // The panel sits on the right, so dragging to the left makes it wider.
  const next = startWidth - (event.clientX - startX)
  remember(Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, Math.round(next))))
}

function onPointerUp() {
  if (!dragging) return
  dragging = false
  document.body.classList.remove('resizing-chat')
  window.removeEventListener('mousemove', onPointerMove)
  window.removeEventListener('mouseup', onPointerUp)
}

// A window that becomes narrower must not leave the panel wider than the
// space it has.
function onWindowResize() {
  if (!store.chatWidth) return
  const limit = Math.max(MIN_WIDTH, window.innerWidth - 420)
  if (store.chatWidth > limit) remember(limit)
}

try {
  const stored = Number(window.localStorage.getItem(STORAGE_KEY))
  if (stored >= MIN_WIDTH && stored <= MAX_WIDTH) store.chatWidth = stored
} catch (_) { /* no storage */
}

window.addEventListener('resize', onWindowResize)

onBeforeUnmount(() => {
  window.removeEventListener('mousemove', onPointerMove)
  window.removeEventListener('mouseup', onPointerUp)
  window.removeEventListener('resize', onWindowResize)
})
</script>

<template>
  <section ref="chatPanel" class="tile tile--shell chat-tile">
    <div :data-tip="t('chat.panel.resize')" class="chat-resizer tip tip--right" @mousedown="onPointerDown"></div>
    <div class="tile-head chat-tile-head">
      <span class="page-title-icon icon-ring icon-ring--8"><Icon :size="20" name="chat"/></span>
      <h2 class="tile-title tile-title--flex chat-tile-title">{{ t('nav.chat') }}</h2>
      <button :aria-label="t('chat.clear')" :data-tip="t('chat.clear')" class="icon-btn tip tip--right"
              @click="clear">
        <Icon :size="19" name="trash"/>
      </button>
    </div>
    <div class="chat-tile-body">
      <ChatView ref="chatView" embedded/>
    </div>
  </section>
</template>
