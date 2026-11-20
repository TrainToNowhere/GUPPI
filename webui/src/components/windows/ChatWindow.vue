<script setup>
import {ref} from 'vue'
import {openChatWith, store, t} from '../../store'
import {carriesEntry, readDroppedEntry} from '../../groupDrag'
import {ICON_SIZE} from '../../icons'
import Icon from '../ui/Icon.vue'
import FloatingWindow from '../layout/FloatingWindow.vue'
import ChatPanel from '../chat/ChatPanel.vue'

const chatPanel = ref(null)

const modes = [
  {value: 'CAPTURE', icon: 'capture'},
  {value: 'ASK', icon: 'ask'},
  {value: 'REVIEW', icon: 'review'},
  {value: 'RESEARCH', icon: 'research'},
  {value: 'MEETING', icon: 'meeting'},
]

function clear() {
  chatPanel.value?.clearChat()
}

// An entry dropped anywhere on the window is attached as context (the
// composer takes drops on its own and stops them first).
function onDragOver(event) {
  if (!carriesEntry(event)) return
  event.preventDefault()
  event.dataTransfer.dropEffect = 'copy'
}

function onDrop(event) {
  if (!carriesEntry(event)) return
  event.preventDefault()
  store.entryDrag = false
  const entry = readDroppedEntry(event)
  if (entry?.id) openChatWith({id: entry.id, type: entry.type, title: entry.title})
}
</script>

<template>
  <FloatingWindow :title="t('nav.chat')" class="chat-window" icon="chat" storage-key="guppi.window.chat"
                  @close="store.chatOpen = false" @dragover="onDragOver" @drop="onDrop">
    <template #header>
      <div :aria-label="t('chat.mode')" class="segmented" role="group">
        <button v-for="mode in modes" :key="mode.value" :aria-label="t(`chat.mode.${mode.value}`)"
                :aria-pressed="store.chatMode === mode.value" :class="{ 'is-active': store.chatMode === mode.value }"
                :data-tip="t(`chat.mode.${mode.value}`)" class="segment tip" type="button"
                @click="store.chatMode = mode.value">
          <Icon :name="mode.icon" :size="ICON_SIZE.control"/>
        </button>
      </div>
      <button :aria-label="t('chat.clear')" :data-tip="t('chat.clear')" class="icon-btn tip" type="button"
              @click="clear">
        <Icon :size="ICON_SIZE.toolbar" name="trash"/>
      </button>
    </template>
    <ChatPanel ref="chatPanel"/>
    <template #overlay>
      <div v-if="store.entryDrag" class="drop-overlay">
        <span class="drop-overlay-label">{{ t('dock.drop') }}</span>
      </div>
    </template>
  </FloatingWindow>
</template>
