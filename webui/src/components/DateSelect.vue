<script setup>
import {computed, nextTick, onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {t} from '../store'
import {asDate, dateOnly, locale} from '../format'
import Icon from './Icon.vue'

// The date field opens a calendar that belongs to the app instead of the
// browser's native picker. The value stays an ISO date ("YYYY-MM-DD") so the
// editor payload is unchanged; only the display and the panel are ours.
const props = defineProps({
  modelValue: {type: String, default: ''},
  ariaLabel: {type: String, default: ''},
  placeholder: {type: String, default: ''},
})
const emit = defineEmits(['update:modelValue', 'change'])

const open = ref(false)
const triggerEl = ref(null)
const menuEl = ref(null)
const position = ref({top: 0, left: 0, minWidth: 0})

const selected = computed(() => asDate(props.modelValue))
const view = ref(monthStart(selected.value || new Date()))

watch(() => props.modelValue, (value) => {
  const date = asDate(value)
  if (date) view.value = monthStart(date)
})

const label = computed(() => selected.value ? dateOnly(props.modelValue) : (props.placeholder || t('item.date')))
const monthLabel = computed(() => new Intl.DateTimeFormat(locale(), {month: 'long', year: 'numeric'}).format(view.value))

const weekdays = computed(() => Array.from({length: 7}, (_, index) =>
    new Intl.DateTimeFormat(locale(), {weekday: 'short'}).format(new Date(2024, 0, 1 + index))))

const days = computed(() => {
  const first = new Date(view.value.getFullYear(), view.value.getMonth(), 1)
  const offset = (first.getDay() + 6) % 7
  const start = new Date(first)
  start.setDate(1 - offset)
  return Array.from({length: 42}, (_, index) => {
    const day = new Date(start)
    day.setDate(start.getDate() + index)
    return day
  })
})

function monthStart(date) {
  return new Date(date.getFullYear(), date.getMonth(), 1)
}

function sameDay(a, b) {
  return Boolean(a && b && a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate())
}

function iso(date) {
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${date.getFullYear()}-${month}-${day}`
}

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

function pick(date) {
  const value = iso(date)
  emit('update:modelValue', value)
  emit('change', value)
  open.value = false
}

function shiftMonth(step) {
  view.value = new Date(view.value.getFullYear(), view.value.getMonth() + step, 1)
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
  if (value) {
    const date = selected.value
    if (date) view.value = monthStart(date)
    place()
  }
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
  <span :class="{ open }" class="dropdown date-select">
    <button ref="triggerEl" :aria-expanded="open" :aria-label="ariaLabel || t('item.date')"
            :data-tip="ariaLabel || t('item.date')" aria-haspopup="dialog" class="dropdown-trigger tip" type="button"
            @click="toggle">
      <Icon :size="15" name="calendar"/>
      <span class="dropdown-label">{{ label }}</span>
      <span class="dropdown-caret"><Icon :size="14" name="chevron"/></span>
    </button>

    <Teleport to="body">
      <div v-if="open" ref="menuEl"
           :style="{ top: `${position.top}px`, left: `${position.left}px`, minWidth: `${position.minWidth}px` }"
           class="dropdown-menu date-menu" role="dialog">
        <div class="date-menu-head">
          <button :data-tip="t('item.date.previous')" class="icon-btn tip" type="button" @click="shiftMonth(-1)">
            <Icon :size="16" name="chevronLeft"/>
          </button>
          <div class="date-menu-title">{{ monthLabel }}</div>
          <button :data-tip="t('item.date.next')" class="icon-btn tip" type="button" @click="shiftMonth(1)">
            <Icon :size="16" name="chevronRight"/>
          </button>
        </div>
        <div class="date-menu-grid">
          <span v-for="weekday in weekdays" :key="weekday" class="date-weekday">{{ weekday }}</span>
          <button v-for="day in days" :key="day.toISOString()"
                  :class="{ outside: day.getMonth() !== view.getMonth(), today: sameDay(day, new Date()), selected: sameDay(day, selected) }"
                  class="date-day" type="button" @click="pick(day)">{{ day.getDate() }}
          </button>
        </div>
        <div class="date-menu-foot">
          <button class="btn ghost small" type="button" @click="pick(new Date())">{{ t('item.date.today') }}</button>
          <button v-if="modelValue" class="btn ghost small" type="button" @click="clear">{{ t('item.due.clear') }}</button>
        </div>
      </div>
    </Teleport>
  </span>
</template>
