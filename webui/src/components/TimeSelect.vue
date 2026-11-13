<script setup>
import {computed, nextTick, onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {t} from '../store'
import Icon from './Icon.vue'

// A time picker that belongs to the app instead of the browser: clicking the
// field opens a small panel with hours and minutes, the same way the date
// field opens a calendar. It reads and writes the same "HH:MM" string the
// native time input used.
const props = defineProps({
  modelValue: {type: String, default: ''},
  ariaLabel: {type: String, default: ''},
  placeholder: {type: String, default: '--:--'},
  minuteStep: {type: Number, default: 5},
})
const emit = defineEmits(['update:modelValue', 'change'])

const open = ref(false)
const triggerEl = ref(null)
const menuEl = ref(null)
const position = ref({top: 0, left: 0, minWidth: 0})

const hours = Array.from({length: 24}, (_, index) => String(index).padStart(2, '0'))
const selectedHour = computed(() => /^\d{2}/.test(props.modelValue || '') ? props.modelValue.slice(0, 2) : '')
const selectedMinute = computed(() => /^\d{2}:\d{2}$/.test(props.modelValue || '') ? props.modelValue.slice(3, 5) : '')
const label = computed(() => selectedHour.value ? `${selectedHour.value}:${selectedMinute.value || '00'}` : props.placeholder)

const minutes = computed(() => {
  const values = new Set()
  const step = Math.max(1, props.minuteStep)
  for (let minute = 0; minute < 60; minute += step) values.add(String(minute).padStart(2, '0'))
  if (selectedMinute.value) values.add(selectedMinute.value)
  return [...values].sort()
})

function toggle() {
  open.value = !open.value
}

async function place() {
  await nextTick()
  const trigger = triggerEl.value
  const menu = menuEl.value
  if (!trigger || !menu) return
  const rect = trigger.getBoundingClientRect()
  const width = menu.offsetWidth
  const height = menu.offsetHeight
  const spaceBelow = window.innerHeight - rect.bottom
  const openAbove = spaceBelow < height + 16 && rect.top > spaceBelow
  const top = openAbove ? rect.top - height - 8 : rect.bottom + 8
  const left = Math.min(rect.left, window.innerWidth - width - 12)
  position.value = {top: Math.max(8, top), left: Math.max(8, left), minWidth: rect.width}
}

function setValue(value) {
  emit('update:modelValue', value)
  emit('change', value)
}

function pickHour(hour) {
  setValue(`${hour}:${selectedMinute.value || '00'}`)
}

function pickMinute(minute) {
  setValue(`${selectedHour.value || '00'}:${minute}`)
  open.value = false
}

function pickNow() {
  const now = new Date()
  setValue(`${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`)
  open.value = false
}

function clear() {
  emit('update:modelValue', '')
  emit('change', '')
  open.value = false
}

function onDocumentPointerDown(event) {
  if (!open.value) return
  if (triggerEl.value?.contains(event.target) || menuEl.value?.contains(event.target)) return
  open.value = false
}

function onKeydown(event) {
  if (event.key === 'Escape' && open.value) {
    open.value = false
    return
  }
  if ((event.key === 'Enter' || event.key === ' ') && document.activeElement === triggerEl.value) {
    event.preventDefault()
    open.value = !open.value
  }
}

function onViewportChange() {
  if (open.value) place()
}

watch(open, (value) => {
  if (value) place()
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
  <span :class="{ open }" class="dropdown time-select">
    <button ref="triggerEl" :aria-expanded="open" :aria-label="ariaLabel || t('item.time')"
            :data-tip="ariaLabel || t('item.time')" aria-haspopup="dialog" class="dropdown-trigger tip" type="button"
            @click="toggle">
      <Icon :size="15" name="clock"/>
      <span class="dropdown-label">{{ label }}</span>
      <span class="dropdown-caret"><Icon :size="14" name="chevron"/></span>
    </button>

    <Teleport to="body">
      <div v-if="open" ref="menuEl"
           :style="{ top: `${position.top}px`, left: `${position.left}px`, minWidth: `${position.minWidth}px` }"
           class="dropdown-menu time-menu" role="dialog">
        <div class="time-section">
          <div class="time-section-label">{{ t('item.time.hour') }}</div>
          <div class="time-grid time-grid-hours">
            <button v-for="hour in hours" :key="hour" :class="{ active: hour === selectedHour }" class="time-option"
                    type="button" @click="pickHour(hour)">{{ hour }}
            </button>
          </div>
        </div>
        <div class="time-section">
          <div class="time-section-label">{{ t('item.time.minute') }}</div>
          <div class="time-grid time-grid-minutes">
            <button v-for="minute in minutes" :key="minute" :class="{ active: minute === selectedMinute }" class="time-option"
                    type="button" @click="pickMinute(minute)">{{ minute }}
            </button>
          </div>
        </div>
        <div class="time-menu-foot">
          <button class="btn ghost small" type="button" @click="pickNow">{{ t('item.time.now') }}</button>
          <button v-if="modelValue" class="btn ghost small" type="button" @click="clear">{{ t('item.time.clear') }}</button>
        </div>
      </div>
    </Teleport>
  </span>
</template>
