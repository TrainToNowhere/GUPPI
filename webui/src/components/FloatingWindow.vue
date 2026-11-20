<script setup>
import {computed, onBeforeUnmount, onMounted, ref} from 'vue'
import {t} from '../store.js'
import {useDialogFocus} from '../dialogFocus.js'
import Icon from './Icon.vue'

// A window floating above the page, bottom right, over the dock. The left
// edge, the top edge and the top-left corner resize it (the window grows away
// from the corner it is anchored to); the size is kept per window in the local
// storage under `storageKey`.
const props = defineProps({
  title: {type: String, required: true},
  icon: {type: String, required: true},
  storageKey: {type: String, required: true},
})
const emit = defineEmits(['close'])

const DEFAULT = {w: 420, h: 560}
const MIN = {w: 340, h: 320}

const root = ref(null)
// Focus moves in when the window opens (the element marked data-autofocus, else
// the first control) and back to the opener when it closes. The window floats
// beside the page and is not modal, so Tab is not trapped; Escape closes it.
useDialogFocus(root, {initial: '[data-autofocus]'})

// An open dropdown, a date picker or the tray of the chat takes Escape first
// and marks the event as handled.
function onKeydown(event) {
  if (event.key !== 'Escape' || event.defaultPrevented) return
  event.preventDefault()
  emit('close')
}
const size = ref(readSize())
// The room the window may take: the viewport less the window's own distance
// to the right edge (its margin) and to the bottom (above the dock).
const viewport = ref({w: window.innerWidth, h: window.innerHeight})
const insets = ref({right: 0, bottom: 0})

function readSize() {
  try {
    const stored = JSON.parse(window.localStorage.getItem(props.storageKey))
    if (Number.isFinite(stored?.w) && Number.isFinite(stored?.h)) return {w: stored.w, h: stored.h}
  } catch (_) { /* no storage or no valid size: the default applies */
  }
  return {...DEFAULT}
}

function remember() {
  try {
    window.localStorage.setItem(props.storageKey, JSON.stringify(size.value))
  } catch (_) { /* the size is not kept */
  }
}

function limit(value, min, max) {
  return Math.round(Math.max(min, Math.min(max, value)))
}

const maxSize = computed(() => ({
  w: Math.max(MIN.w, viewport.value.w - 2 * insets.value.right),
  h: Math.max(MIN.h, viewport.value.h - insets.value.bottom - insets.value.right),
}))

const sizeStyle = computed(() => ({
  width: `${limit(size.value.w, MIN.w, maxSize.value.w)}px`,
  height: `${limit(size.value.h, MIN.h, maxSize.value.h)}px`,
}))

function measure() {
  viewport.value = {w: window.innerWidth, h: window.innerHeight}
  if (!root.value) return
  const style = window.getComputedStyle(root.value)
  insets.value = {right: parseFloat(style.right) || 0, bottom: parseFloat(style.bottom) || 0}
}

let drag = null

function startResize(event, edges) {
  if (event.button !== 0) return
  measure()
  const box = root.value.getBoundingClientRect()
  drag = {edges, x: event.clientX, y: event.clientY, w: box.width, h: box.height}
  event.currentTarget.setPointerCapture(event.pointerId)
  document.body.classList.add('resizing-window')
  event.preventDefault()
}

function moveResize(event) {
  if (!drag) return
  const next = {...size.value}
  // Anchored bottom right: dragging left or up makes the window larger.
  if (drag.edges.includes('left')) next.w = limit(drag.w - (event.clientX - drag.x), MIN.w, maxSize.value.w)
  if (drag.edges.includes('top')) next.h = limit(drag.h - (event.clientY - drag.y), MIN.h, maxSize.value.h)
  size.value = next
}

function endResize() {
  if (!drag) return
  drag = null
  document.body.classList.remove('resizing-window')
  remember()
}

onMounted(() => {
  measure()
  window.addEventListener('resize', measure)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', measure)
  document.body.classList.remove('resizing-window')
})
</script>

<template>
  <section ref="root" :aria-label="title" :style="sizeStyle" class="float-window" role="dialog" tabindex="-1"
           @keydown="onKeydown">
    <div class="float-resize float-resize--left" @pointercancel="endResize" @pointerdown="startResize($event, ['left'])"
         @pointermove="moveResize" @pointerup="endResize"></div>
    <div class="float-resize float-resize--top" @pointercancel="endResize" @pointerdown="startResize($event, ['top'])"
         @pointermove="moveResize" @pointerup="endResize"></div>
    <div :data-tip="t('window.resize')" class="float-resize float-resize--corner tip"
         @pointercancel="endResize" @pointerdown="startResize($event, ['left', 'top'])" @pointermove="moveResize"
         @pointerup="endResize">
      <span class="float-resize-grip"></span>
    </div>
    <header class="float-head">
      <span class="float-head-icon"><Icon :name="icon" :size="18"/></span>
      <h2 class="float-title">{{ title }}</h2>
      <div class="float-head-slot">
        <slot name="header"/>
      </div>
      <button :aria-label="t('action.close')" :data-tip="t('action.close')" class="icon-btn tip tip--right"
              type="button" @click="emit('close')">
        <Icon :size="18" name="x"/>
      </button>
    </header>
    <div class="float-body">
      <slot/>
    </div>
    <slot name="overlay"/>
  </section>
</template>
