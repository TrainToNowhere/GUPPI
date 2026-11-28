<script setup>
import {ref} from 'vue'
import {t} from '../../store'
import {trapTab, useDialogFocus} from '../../dialogFocus'
import {ICON_SIZE} from '../../icons'
import Icon from './Icon.vue'

// The app's modal: backdrop, close button, title, the content (default slot)
// and a footer (actions slot). Focus moves in on open and back on close, Tab
// stays inside. Escape and a press on the backdrop close it, except when an
// open dropdown or date picker took the key first (they mark it as handled).
const props = defineProps({
  title: {type: String, required: true},
  // The element of the dialog: 'form' makes the actions' submit button submit it.
  as: {type: String, default: 'div'},
  // Extra class of the dialog element.
  modalClass: {type: String, default: ''},
  // Selector of the element to focus first; default is the first focusable one
  // except the close button.
  initial: {type: String, default: null},
})
const emit = defineEmits(['close', 'submit'])

const root = ref(null)
useDialogFocus(root, {initial: props.initial})

function onKeydown(event) {
  if (event.key === 'Escape') {
    if (event.defaultPrevented) return
    event.preventDefault()
    emit('close')
    return
  }
  trapTab(event, root.value)
}
</script>

<template>
  <!-- In #modal-root like EntryDialog: a dialog opened later is later in the DOM
       and so on top, also over the editor or a floating window. -->
  <Teleport to="#modal-root">
    <div class="modal-backdrop" @keydown="onKeydown" @mousedown.self="emit('close')">
    <component :is="as" ref="root" :aria-label="title" :class="modalClass" aria-modal="true" class="modal"
               role="dialog" tabindex="-1" @submit.prevent="emit('submit')">
      <button :aria-label="t('action.close')" :data-tip="t('action.close')" class="icon-btn modal-close tip tip--right"
              type="button" @click="emit('close')">
        <Icon :size="ICON_SIZE.modal" name="x"/>
      </button>
      <h2>{{ title }}</h2>
      <slot/>
      <div v-if="$slots.actions" class="modal-actions">
        <slot name="actions"/>
      </div>
    </component>
  </div>
  </Teleport>
</template>
