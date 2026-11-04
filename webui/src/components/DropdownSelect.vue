<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import Icon from './Icon.vue'

// A dropdown that replaces the native <select>. The native one looked broken
// in the webview: the popup overlapped the field, cut labels off and had no
// icons. This one floats above everything, keeps the width of the field and
// renders groups, icons and counters.
//
// options: [{ value, label, group?, icon? }]
const props = defineProps({
  options: { type: Array, required: true },
  modelValue: { type: [String, Number], default: '' },
  counts: { type: Object, default: () => ({}) },
  disabled: { type: Boolean, default: false },
  // 'field' looks like a form field, 'compact' like the button in the chat.
  variant: { type: String, default: 'field' },
  id: { type: String, default: '' },
  ariaLabel: { type: String, default: '' },
  title: { type: String, default: '' },
  minWidth: { type: Number, default: 0 },
})
const emit = defineEmits(['update:modelValue', 'change'])

const open = ref(false)
const triggerEl = ref(null)
const menuEl = ref(null)
const highlight = ref(-1)
const position = ref({ top: 0, left: 0, width: 0, minWidth: 0 })

const same = (a, b) => String(a ?? '') === String(b ?? '')
const current = computed(() => props.options.find((item) => same(item.value, props.modelValue)) || null)
const currentLabel = computed(() => current.value?.label ?? String(props.modelValue ?? ''))

const groups = computed(() => {
  const result = []
  for (const option of props.options) {
    const key = option.group || ''
    let last = result[result.length - 1]
    if (!last || last.key !== key) {
      last = { key, group: option.group || '', options: [] }
      result.push(last)
    }
    last.options.push(option)
  }
  return result
})

function toggle() {
  if (props.disabled) return
  open.value = !open.value
}

async function place() {
  await nextTick()
  const trigger = triggerEl.value
  const menu = menuEl.value
  if (!trigger || !menu) return
  const rect = trigger.getBoundingClientRect()
  const width = Math.max(rect.width, props.minWidth)
  // The width first: a too narrow menu wraps its labels and grows taller,
  // which would decide the wrong side to open on.
  position.value = { top: 0, left: Math.max(8, rect.left), width, minWidth: props.minWidth }
  await nextTick()
  const height = menu.offsetHeight
  const spaceBelow = window.innerHeight - rect.bottom
  const openAbove = spaceBelow < height + 16 && rect.top > spaceBelow
  const top = openAbove ? rect.top - height - 8 : rect.bottom + 8
  const left = Math.min(rect.left, window.innerWidth - width - 12)
  position.value = { top: Math.max(8, top), left: Math.max(8, left), width, minWidth: props.minWidth }
}

function select(value) {
  open.value = false
  if (same(value, props.modelValue)) return
  emit('update:modelValue', value)
  emit('change', value)
}

function onDocumentPointerDown(event) {
  if (!open.value) return
  if (triggerEl.value?.contains(event.target) || menuEl.value?.contains(event.target)) return
  open.value = false
}

function onKeydown(event) {
  if (!open.value) {
    if (event.key === 'Enter' || event.key === ' ') {
      if (document.activeElement === triggerEl.value) { event.preventDefault(); open.value = true }
    }
    return
  }
  if (event.key === 'Escape') { open.value = false; return }
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault()
    const step = event.key === 'ArrowDown' ? 1 : -1
    highlight.value = (highlight.value + step + props.options.length) % props.options.length
    return
  }
  if (event.key === 'Enter' || event.key === ' ') {
    if (highlight.value < 0) return
    event.preventDefault()
    select(props.options[highlight.value].value)
  }
}

function onViewportChange() {
  if (open.value) place()
}

watch(open, (value) => {
  if (!value) return
  highlight.value = props.options.findIndex((item) => same(item.value, props.modelValue))
  place()
})

watch(() => props.modelValue, (value) => {
  if (!open.value) return
  highlight.value = props.options.findIndex((item) => same(item.value, value))
})

onMounted(() => {
  document.addEventListener('mousedown', onDocumentPointerDown)
  document.addEventListener('keydown', onKeydown)
  window.addEventListener('resize', onViewportChange)
  window.addEventListener('scroll', onViewportChange, true)
})
onBeforeUnmount(() => {
  document.removeEventListener('mousedown', onDocumentPointerDown)
  document.removeEventListener('keydown', onKeydown)
  window.removeEventListener('resize', onViewportChange)
  window.removeEventListener('scroll', onViewportChange, true)
})
</script>

<template>
  <div class="dropdown" :class="[`dropdown-${variant}`, { open }]">
    <button ref="triggerEl" :id="id" class="dropdown-trigger" type="button"
            :disabled="disabled" :title="title || ariaLabel"
            :aria-label="ariaLabel || undefined" :aria-expanded="open" aria-haspopup="listbox"
            @click="toggle">
      <Icon v-if="current?.icon" :name="current.icon" :size="15" />
      <span class="dropdown-label">{{ currentLabel }}</span>
      <span v-if="counts[modelValue]" class="dropdown-badge">{{ counts[modelValue] }}</span>
      <span class="dropdown-caret"><Icon name="chevron" :size="14" /></span>
    </button>

    <Teleport to="body">
      <div v-if="open" ref="menuEl" class="dropdown-menu" role="listbox"
           :style="{ top: `${position.top}px`, left: `${position.left}px`, width: `${position.width}px`, minWidth: `${position.minWidth}px` }">
        <template v-for="group in groups" :key="group.key">
          <div v-if="group.group" class="dropdown-group">{{ group.group }}</div>
          <button v-for="option in group.options" :key="option.value" type="button" class="dropdown-item"
                  :class="{ active: same(option.value, modelValue), highlight: option.value === props.options[highlight]?.value }"
                  role="option" :aria-selected="same(option.value, modelValue)"
                  @mouseenter="highlight = props.options.indexOf(option)" @click="select(option.value)">
            <Icon v-if="option.icon" :name="option.icon" :size="16" />
            <span class="dropdown-item-label">{{ option.label }}</span>
            <Icon v-if="same(option.value, modelValue)" name="check" :size="14" />
            <span v-if="counts[option.value]" class="dropdown-badge">{{ counts[option.value] }}</span>
          </button>
        </template>
      </div>
    </Teleport>
  </div>
</template>
