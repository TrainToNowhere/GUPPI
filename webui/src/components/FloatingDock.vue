<script setup>
import {onBeforeUnmount, onMounted} from 'vue'
import {openChatWith, store, t, toggleChat, toggleSearch} from '../store.js'
import {ENTRY_MIME} from '../groupDrag.js'
import Icon from './Icon.vue'

// The two round buttons bottom right: search (left) and chat (right). Each
// opens its floating window and closes the other. A list entry dragged onto
// the chat button opens the chat with the entry attached as context.

function isEntryDrag(event) {
  return [...(event.dataTransfer?.types || [])].includes(ENTRY_MIME)
}

// The dock and the chat window show that they take an entry as long as one is
// being dragged — wherever the drag started.
function onDragStart(event) {
  if (isEntryDrag(event)) store.entryDrag = true
}

function onDragEnd() {
  store.entryDrag = false
}

function onDragOver(event) {
  if (!isEntryDrag(event)) return
  event.preventDefault()
  event.dataTransfer.dropEffect = 'copy'
}

function onDrop(event) {
  if (!isEntryDrag(event)) return
  event.preventDefault()
  store.entryDrag = false
  try {
    const entry = JSON.parse(event.dataTransfer.getData(ENTRY_MIME))
    if (entry?.id) openChatWith({id: entry.id, type: entry.type, title: entry.title})
  } catch (_) { /* not an entry of ours */
  }
}

onMounted(() => {
  document.addEventListener('dragstart', onDragStart)
  document.addEventListener('dragend', onDragEnd)
  document.addEventListener('drop', onDragEnd, true)
})

onBeforeUnmount(() => {
  document.removeEventListener('dragstart', onDragStart)
  document.removeEventListener('dragend', onDragEnd)
  document.removeEventListener('drop', onDragEnd, true)
})
</script>

<template>
  <div class="float-dock">
    <button :aria-label="t('dock.search')" :aria-pressed="store.searchOpen" :data-tip="t('dock.search')"
            class="dock-btn dock-btn--search tip tip--up tip--right" type="button" @click="toggleSearch">
      <Icon :size="22" name="search"/>
    </button>
    <button :aria-label="store.chatOpen ? t('chat.panel.close') : t('dock.chat')" :aria-pressed="store.chatOpen"
            :class="{ 'is-drop-ready': store.entryDrag }"
            :data-tip="store.chatOpen ? t('chat.panel.close') : t('dock.chat')"
            class="dock-btn dock-btn--chat tip tip--up tip--right" type="button" @click="toggleChat"
            @dragover="onDragOver" @drop="onDrop">
      <Icon :name="store.chatOpen ? 'x' : 'chat'" :size="22"/>
    </button>
  </div>
</template>
