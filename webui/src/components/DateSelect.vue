<script setup>
import {computed, ref, watch} from 'vue'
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
  clearable: {type: Boolean, default: true},
  // Opens the panel above the field (a field at the bottom of the page).
  up: {type: Boolean, default: false},
})
const emit = defineEmits(['update:modelValue', 'change'])

const open = ref(false)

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

function onKeydown(event) {
  if (event.key !== 'Escape') return
  event.preventDefault()
  open.value = false
}

watch(open, (value) => {
  if (!value) return
  const date = selected.value
  view.value = monthStart(date || new Date())
})
</script>

<template>
  <span :class="{ open, up }" class="dropdown date-select" @keydown="open && onKeydown($event)">
    <button :aria-expanded="open" :aria-label="ariaLabel || t('item.date')" aria-haspopup="dialog"
            class="field-btn" type="button" @click="toggle">
      <span :class="{ placeholder: !selected }" class="field-btn-label">{{ label }}</span>
      <span class="field-btn-icon"><Icon :size="15" name="calendar"/></span>
    </button>

    <template v-if="open">
      <div class="picker-backdrop" @click="open = false"></div>
      <div class="picker-panel date-panel" role="dialog">
        <div class="date-panel-head">
          <button :aria-label="t('item.date.previous')" class="icon-btn icon-btn--row" type="button"
                  @click="shiftMonth(-1)">
            <Icon :size="16" name="chevronLeft"/>
          </button>
          <div class="date-panel-title">{{ monthLabel }}</div>
          <button :aria-label="t('item.date.next')" class="icon-btn icon-btn--row" type="button"
                  @click="shiftMonth(1)">
            <Icon :size="16" name="chevronRight"/>
          </button>
        </div>
        <div class="date-panel-grid">
          <span v-for="weekday in weekdays" :key="weekday" class="date-weekday">{{ weekday }}</span>
          <button v-for="day in days" :key="day.toISOString()"
                  :class="{ outside: day.getMonth() !== view.getMonth(), today: sameDay(day, new Date()), selected: sameDay(day, selected) }"
                  class="date-day" type="button" @click="pick(day)">{{ day.getDate() }}
          </button>
        </div>
        <div class="picker-foot">
          <button class="btn ghost small" type="button" @click="pick(new Date())">{{ t('item.date.today') }}</button>
          <button v-if="clearable && modelValue" class="btn ghost small" type="button" @click="clear">
            {{ t('picker.remove') }}
          </button>
        </div>
      </div>
    </template>
  </span>
</template>
