<script setup>
import {computed, nextTick, ref, watch} from 'vue'
import {store, t} from '../../store'
import {ICON_SIZE} from '../../icons'
import {FILE_ACCEPT} from '../../chatUpload'
import {wakeModel} from '../../wakeModel'
import Icon from '../ui/Icon.vue'
import ContextBadge from './ContextBadge.vue'

// The input area of the chat: the attached entries, the text field and the
// buttons (the tray of less used tools, send / microphone). It only reports what
// the user did; the actions live in ChatPanel. The text is the v-model.
const props = defineProps({
  mode: {type: String, required: true},
  attachments: {type: Array, required: true},
  dropActive: {type: Boolean, default: false},
  recording: {type: Boolean, default: false},
  // A screen, file or image is still being read (E120): the tray button turns
  // into a spinner and the tray's tools wait until it is done.
  reading: {type: Boolean, default: false},
})
const emit = defineEmits([
  'send', 'toggle-recording', 'toggle-auto-screen', 'paste', 'insert-clipboard', 'insert-screen', 'file-picked',
  'open-attached', 'remove-attachment', 'context-dragover', 'context-dragleave', 'context-drop',
])
const text = defineModel({type: String, default: ''})

const inputEl = ref(null)
const fileEl = ref(null)
const trayOpen = ref(false)
// The send button replaces the microphone as soon as there is something to send.
const showSend = computed(() => !!text.value.trim() && !props.recording)

function resizeInput() {
  const el = inputEl.value
  if (!el) return
  el.style.height = 'auto'
  // The cap is the CSS max-height of the field (chat.css), in pixels.
  const max = parseFloat(getComputedStyle(el).maxHeight) || el.scrollHeight
  const height = Math.min(el.scrollHeight, max)
  el.style.height = `${height}px`
  el.style.overflowY = el.scrollHeight > max ? 'auto' : 'hidden'
}

watch(text, () => nextTick(resizeInput))
// A pasted image starts reading while the tray may be open: it closes, so its
// tools wait like the disabled button says.
watch(() => props.reading, (reading) => {
  if (reading) trayOpen.value = false
})

// Escape closes an open tray first; with the tray shut it closes the window.
function onTrayEscape(event) {
  if (!trayOpen.value) return
  trayOpen.value = false
  event.preventDefault()
}

// A tool from the tray runs and the tray closes again.
function trayAction(name) {
  trayOpen.value = false
  emit(name)
}

function onFilePicked(event) {
  trayOpen.value = false
  emit('file-picked', event)
}

defineExpose({resizeInput})
</script>

<template>
  <div :class="{ 'is-drop-active': dropActive }" class="chat-composer" @dragleave="emit('context-dragleave', $event)"
       @dragover="emit('context-dragover', $event)" @drop="emit('context-drop', $event)">
    <div v-if="attachments.length" class="context-badges">
      <ContextBadge v-for="entry in attachments" :key="entry.id" :entry="entry" removable
                    @open="emit('open-attached', $event)" @remove="emit('remove-attachment', $event)"/>
    </div>
    <textarea ref="inputEl" v-model="text" :placeholder="t('chat.input.hint')" class="chat-input" data-autofocus
              rows="1"
              @focus="wakeModel" @paste="emit('paste', $event)"
              @keydown.enter.exact.prevent="emit('send')"></textarea>
    <div class="chat-composer-actions">
      <button v-if="mode === 'MEETING'" :aria-checked="store.screenAuto > 0" :data-tip="t('chat.auto_screen.hint')"
              :class="{ 'is-on': store.screenAuto > 0 }" class="auto-screen toggle-switch tip tip--up" role="switch"
              type="button" @click="emit('toggle-auto-screen')">
        <!-- The app's on/off switch (ToggleSwitch's track and knob): the old `switch` span had no style at all, so
             the button looked the same on and off (task 1731). -->
        <span aria-hidden="true" class="toggle-track"><span class="toggle-knob"></span></span>
        {{ t('chat.auto_screen') }}
      </button>
      <div class="chat-composer-buttons">
        <!-- The tray: the less used tools sit behind the plus button and
             slide out to its left. -->
        <div :class="{ 'is-open': trayOpen }" class="composer-tray" @keydown.esc="onTrayEscape">
          <div :inert="!trayOpen" class="composer-tray-items">
            <button :aria-label="t('chat.image')" :data-tip="t('chat.image')" class="icon-btn tip tip--up"
                    type="button" @click="trayAction('insert-clipboard')">
              <Icon :size="ICON_SIZE.composer" name="image"/>
            </button>
            <button :aria-label="t('chat.screen')" :data-tip="t('chat.screen')" class="icon-btn tip tip--up"
                    type="button" @click="trayAction('insert-screen')">
              <Icon :size="ICON_SIZE.composer" name="screen"/>
            </button>
            <button :aria-label="t('chat.file')" :data-tip="t('chat.file')" class="icon-btn tip tip--up"
                    type="button" @click="fileEl.click()">
              <Icon :size="ICON_SIZE.composer" name="paperclip"/>
            </button>
            <input ref="fileEl" :accept="FILE_ACCEPT" class="composer-file" tabindex="-1" type="file"
                   @change="onFilePicked">
          </div>
          <button :aria-busy="reading" :aria-expanded="trayOpen"
                  :aria-label="reading ? t('chat.reading') : trayOpen ? t('chat.more.close') : t('chat.more')"
                  :data-tip="reading ? t('chat.reading') : trayOpen ? t('chat.more.close') : t('chat.more')"
                  :disabled="reading" class="icon-btn composer-tray-toggle tip tip--up tip--right" type="button"
                  @click="trayOpen = !trayOpen">
            <span v-if="reading" class="spinner"></span>
            <Icon v-else :size="ICON_SIZE.composer" name="plus"/>
          </button>
        </div>
        <!-- One place for the main action: the microphone while the input is
             empty (or a recording runs), the send button once there is text. -->
        <button v-if="showSend" :aria-label="t('chat.send')" :data-tip="t('chat.send')"
                class="icon-btn tip tip--up tip--right" type="button" @click="emit('send')">
          <Icon :size="ICON_SIZE.composer" name="send"/>
        </button>
        <button v-else :aria-label="recording ? t('chat.voice.stop') : t('chat.voice')"
                :aria-pressed="recording" :class="{ 'is-recording': recording }"
                :data-tip="recording ? t('chat.voice.stop') : t('chat.voice')"
                class="icon-btn tip tip--up tip--right" type="button" @click="emit('toggle-recording')">
          <Icon :size="ICON_SIZE.composer" name="mic"/>
        </button>
      </div>
    </div>
  </div>
</template>
