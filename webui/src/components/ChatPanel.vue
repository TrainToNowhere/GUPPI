<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'
import { store, t } from '../store'
import Icon from './Icon.vue'
import ChatView from '../views/ChatView.vue'

const chatView = ref(null)
const chatPanel = ref(null)
function close() { store.chatOpen = false }
function clear() { chatView.value?.clearChat() }

// The panel can be dragged wider or narrower with the mouse. The width is
// kept in the store and in the local storage so it survives a restart.
const MIN_WIDTH = 380
const MAX_WIDTH = 1200
const STORAGE_KEY = 'mindunload.chatWidth'

const width = computed(() => store.chatWidth)
// The workspace is a grid: the panel fills its own column. The dragged
// width goes into the store and becomes the width of that column.

function remember(value) {
  store.chatWidth = value
  try { window.localStorage.setItem(STORAGE_KEY, String(value)) } catch (_) { /* no storage */ }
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
} catch (_) { /* no storage */ }

window.addEventListener('resize', onWindowResize)

onBeforeUnmount(() => {
  window.removeEventListener('mousemove', onPointerMove)
  window.removeEventListener('mouseup', onPointerUp)
  window.removeEventListener('resize', onWindowResize)
})
</script>

<template>
  <section ref="chatPanel" class="chat-panel">
    <div class="chat-resizer" :title="t('chat.panel.resize')" @mousedown="onPointerDown"></div>
    <div class="chat-panel-head">
      <span class="page-title-icon"><Icon name="chat" :size="22" /></span>
      <h2 class="chat-panel-title">{{ t('nav.chat') }}</h2>
      <button class="icon-btn" :title="t('chat.clear')" @click="clear">
        <Icon name="trash" :size="19" />
      </button>
      <button class="icon-btn" :title="t('chat.panel.close')" @click="close">
        <Icon name="x" :size="19" />
      </button>
    </div>
    <div class="chat-panel-body">
      <ChatView ref="chatView" embedded />
    </div>
  </section>
</template>
