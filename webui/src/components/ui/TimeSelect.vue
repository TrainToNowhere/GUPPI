<script setup>
import {computed, nextTick, ref, watch} from 'vue'
import {t} from '../../store'
import {QUARTER_MINUTES} from '../../timing'
import {ICON_SIZE} from '../../icons'
import Icon from './Icon.vue'

// A time field that opens a searchable list in 15-minute steps. Any other
// time is typed into the search box and taken over with "HH:MM → apply". It
// reads and writes the same "HH:MM" string the native time input used.
const props = defineProps({
  modelValue: {type: String, default: ''},
  ariaLabel: {type: String, default: ''},
  // Opens above the field: for a field near the bottom of the window (the planner's bars).
  up: {type: Boolean, default: false},
})
const emit = defineEmits(['update:modelValue'])

const open = ref(false)
const query = ref('')
const listEl = ref(null)
const searchEl = ref(null)

const slots = Array.from({length: (24 * 60) / QUARTER_MINUTES}, (_, index) => {
  const minutes = index * QUARTER_MINUTES
  return `${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`
})
const label = computed(() => props.modelValue || '--:--')

// "9", "930", "9:30" and "09:30" are times; anything else is a search.
const typed = computed(() => {
  const match = /^(\d{1,2}):?(\d{2})?$/.exec(query.value.trim())
  if (!match) return ''
  const hours = Number(match[1])
  const minutes = Number(match[2] ?? 0)
  if (hours > 23 || minutes > 59) return ''
  return `${String(hours).padStart(2, '0')}:${String(minutes).padStart(2, '0')}`
})
const visible = computed(() => {
  const needle = query.value.trim()
  return needle ? slots.filter((slot) => slot.includes(needle) || slot.replace(':', '').startsWith(needle)) : slots
})

function setValue(value) {
  emit('update:modelValue', value)
  open.value = false
}

function onKeydown(event) {
  if (event.key === 'Escape') {
    event.preventDefault()
    open.value = false
  } else if (event.key === 'Enter' && event.target === searchEl.value) {
    event.preventDefault()
    if (typed.value) setValue(typed.value)
    else if (visible.value.length) setValue(visible.value[0])
  }
}

watch(open, async (value) => {
  if (!value) return
  query.value = ''
  await nextTick()
  searchEl.value?.focus()
  listEl.value?.querySelector('.is-active')?.scrollIntoView({block: 'center'})
})
</script>

<template>
  <span :class="{ 'is-open': open, 'dropdown--up': up }" class="dropdown time-select" @keydown="open && onKeydown($event)">
    <button :aria-expanded="open" :aria-label="ariaLabel || t('item.time')" aria-haspopup="dialog"
            class="field-btn" type="button" @click="open = !open">
      <span :class="{ 'is-placeholder': !modelValue }" class="field-btn-label truncate">{{ label }}</span>
      <span class="field-btn-icon"><Icon :size="ICON_SIZE.control" name="clock"/></span>
    </button>

    <template v-if="open">
      <div class="picker-backdrop" @click="open = false"></div>
      <div class="picker-panel time-panel" role="dialog">
        <input ref="searchEl" v-model="query" :placeholder="t('picker.search')" class="picker-search" type="text">
        <div ref="listEl" class="picker-list">
          <button v-if="typed && !slots.includes(typed)" class="picker-option" type="button"
                  @click="setValue(typed)">
            <span class="picker-option-label truncate">{{ t('picker.time.apply', {time: typed}) }}</span>
          </button>
          <button v-for="slot in visible" :key="slot" :class="{ 'is-active': slot === modelValue }"
                  class="picker-option" type="button" @click="setValue(slot)">
            <span class="picker-option-label truncate">{{ slot }}</span>
            <Icon v-if="slot === modelValue" :size="ICON_SIZE.row" class="picker-check" name="check"/>
          </button>
          <div v-if="!visible.length && !typed" class="picker-empty">{{ t('picker.empty') }}</div>
        </div>
        <div v-if="modelValue" class="picker-foot">
          <button class="btn btn--ghost btn--small" type="button" @click="setValue('')">{{
              t('picker.remove')
            }}</button>
        </div>
      </div>
    </template>
  </span>
</template>
