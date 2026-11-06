<script setup>
import {store} from '../store'
import Icon from './Icon.vue'

function drag(event) {
  if (event.button !== 0 || event.target.closest('button')) return
  event.preventDefault()
  window.pywebview?.api?.start_drag(event.screenX, event.screenY)
}

function maximize() {
  window.pywebview?.api?.toggle_maximize()
}

function minimize() {
  window.pywebview?.api?.minimize()
}

function close() {
  window.pywebview?.api?.close()
}
</script>

<template>
  <div class="titlebar">
    <div class="titlebar-drag" @dblclick="maximize" @mousedown="drag">
      <div :aria-label="store.bootstrap?.brand || 'MindUnload Desktop'" :title="store.bootstrap?.brand || 'MindUnload Desktop'"
           class="brand"><span class="brand-mark"><Icon :size="26"
                                                                                                  name="wheelbarrow"/></span>
      </div>
    </div>
    <div class="titlebar-right">
      <div class="window-buttons">
        <button class="window-btn" title="Minimize" @click="minimize">—</button>
        <button class="window-btn" title="Maximize" @click="maximize">□</button>
        <button class="window-btn" title="Close" @click="close">×</button>
      </div>
    </div>
  </div>
</template>
