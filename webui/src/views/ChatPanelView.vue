<script setup>
import {ref} from 'vue'
import {openChatWith, store, t} from '../store.js'
import {ENTRY_MIME} from '../groupDrag.js'
import Icon from '../components/Icon.vue'
import FloatingWindow from '../components/FloatingWindow.vue'
import ChatView from './ChatView.vue'

const chatView = ref(null)

const modes = [
  {value: 'CAPTURE', icon: 'capture'},
  {value: 'ASK', icon: 'ask'},
  {value: 'REVIEW', icon: 'review'},
  {value: 'RESEARCH', icon: 'research'},
  {value: 'MEETING', icon: 'meeting'},
]

function clear() {
  chatView.value?.clearChat()
}

// An entry dropped anywhere on the window is attached as context (the
// composer takes drops on its own and stops them first).
function isEntryDrag(event) {
  return [...(event.dataTransfer?.types || [])].includes(ENTRY_MIME)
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
</script>

<template>
  <FloatingWindow :title="t('nav.chat')" class="chat-window" icon="chat" storage-key="guppi.window.chat"
                  @close="store.chatOpen = false" @dragover="onDragOver" @drop="onDrop">
    <template #header>
      <div :aria-label="t('chat.mode')" class="segmented" role="group">
        <button v-for="mode in modes" :key="mode.value" :aria-label="t(`chat.mode.${mode.value}`)"
                :aria-pressed="store.chatMode === mode.value" :class="{ active: store.chatMode === mode.value }"
                :data-tip="t(`chat.mode.${mode.value}`)" class="segment tip" type="button"
                @click="store.chatMode = mode.value">
          <Icon :name="mode.icon" :size="16"/>
        </button>
      </div>
      <button :aria-label="t('chat.clear')" :data-tip="t('chat.clear')" class="icon-btn tip" type="button"
              @click="clear">
        <Icon :size="18" name="trash"/>
      </button>
    </template>
    <ChatView ref="chatView" embedded/>
    <template #overlay>
      <div v-if="store.entryDrag" class="drop-overlay">
        <span class="drop-overlay-label">{{ t('dock.drop') }}</span>
      </div>
    </template>
  </FloatingWindow>
</template>
