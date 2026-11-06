<script setup>
import {onMounted, onUnmounted, ref} from 'vue'
import {t} from '../store'

// The native webview has no context menu, so the app brings its own: select
// text with the mouse, right-click, copy.
const visible = ref(false)
const x = ref(0)
const y = ref(0)
let selected = ''
let lastEvent = null

function selectionText() {
  const target = lastEvent?.target
  if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA')) {
    const start = target.selectionStart
    const end = target.selectionEnd
    if (start !== end) return target.value.slice(start, end)
    return ''
  }
  const selection = window.getSelection?.()
  if (!selection || selection.isCollapsed) return ''
  return selection.toString()
}

function onContextMenu(nativeEvent) {
  // In a normal browser the native menu is better; only the webview needs ours.
  if (!window.pywebview) return
  lastEvent = nativeEvent
  const text = selectionText()
  if (!text.trim()) return
  nativeEvent.preventDefault()
  selected = text
  x.value = Math.min(nativeEvent.clientX, window.innerWidth - 180)
  y.value = Math.min(nativeEvent.clientY, window.innerHeight - 50)
  visible.value = true
}

function close() {
  visible.value = false
}

async function copy() {
  const text = selected
  close()
  try {
    await navigator.clipboard.writeText(text)
  } catch (_) {
    // Fall back to the old way when the clipboard API is not available.
    const area = document.createElement('textarea')
    area.value = text
    area.style.position = 'fixed'
    area.style.opacity = '0'
    document.body.appendChild(area)
    area.select()
    document.execCommand('copy')
    document.body.removeChild(area)
  }
}

function onKeydown(event) {
  if (event.key === 'Escape') close()
}

onMounted(() => {
  document.addEventListener('contextmenu', onContextMenu)
  document.addEventListener('keydown', onKeydown)
  document.addEventListener('mousedown', close)
})
onUnmounted(() => {
  document.removeEventListener('contextmenu', onContextMenu)
  document.removeEventListener('keydown', onKeydown)
  document.removeEventListener('mousedown', close)
})
</script>

<template>
  <div v-if="visible" :style="{ left: `${x}px`, top: `${y}px` }" class="context-menu" @mousedown.stop
       @contextmenu.prevent>
    <button class="context-menu-item" type="button" @click="copy">
      <svg fill="none" height="15" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.7"
           viewBox="0 0 24 24" width="15">
        <rect height="12" rx="2" width="12" x="9" y="9"/>
        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>
      </svg>
      {{ t('action.copy') }}
    </button>
  </div>
</template>
