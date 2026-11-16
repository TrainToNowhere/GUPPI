<script setup>
import {ref} from 'vue'
import {store, t} from '../store.js'
import {usePanelResize} from '../panelResize.js'
import Icon from '../components/Icon.vue'
import ChatView from './ChatView.vue'

const chatView = ref(null)
// The panel can be dragged wider or narrower on its left edge. The width is
// kept in the store and in the local storage so it survives a restart.
const {onPointerDown} = usePanelResize({
  key: 'panelWidth', storage: 'guppi.panelWidth', edge: 'left', min: 340,
})

function close() {
  store.chatOpen = false
}

function clear() {
  chatView.value?.clearChat()
}
</script>

<template>
  <section class="tile tile--shell chat-tile">
    <div :data-tip="t('chat.panel.resize')" class="panel-resizer panel-resizer--left tip tip--right"
         @mousedown="onPointerDown"></div>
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