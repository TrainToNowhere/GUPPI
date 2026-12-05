<script setup>
import {computed, nextTick, ref, watch} from 'vue'
import {t} from '../../store'
import {ICON_SIZE} from '../../icons'
import Icon from './Icon.vue'

// A dropdown that replaces the native <select>, whose popup cannot show icons
// and is drawn differently by every browser. The panel hangs below the field
// (above with `up`); a transparent backdrop over the page closes it on a
// click. With more than six options, or with `search`, a search box filters — never with `noSearch`.
//
// options: [{ value, label, icon?, swatch?, deletable? }] (swatch: a CSS colour shown as a dot); a deletable option shows a
// small delete button that emits `delete` with its value and does not select
// the option.
const props = defineProps({
  options: {type: Array, required: true},
  modelValue: {type: [String, Number], default: ''},
  disabled: {type: Boolean, default: false},
  id: {type: String, default: ''},
  ariaLabel: {type: String, default: ''},
  deleteLabel: {type: String, default: ''},
  up: {type: Boolean, default: false},
  search: {type: Boolean, default: false},
  // Never a search box, however long the list (the category field, task 1638).
  noSearch: {type: Boolean, default: false},
})
const emit = defineEmits(['update:modelValue', 'change', 'delete'])

const open = ref(false)
const query = ref('')
const highlight = ref(-1)
const listEl = ref(null)
const searchEl = ref(null)

const same = (a, b) => String(a ?? '') === String(b ?? '')
const current = computed(() => props.options.find((item) => same(item.value, props.modelValue)) || null)
const currentLabel = computed(() => current.value?.label ?? String(props.modelValue ?? ''))
const searchable = computed(() => !props.noSearch && (props.search || props.options.length > 6))
const visible = computed(() => {
  const needle = query.value.trim().toLowerCase()
  if (!searchable.value || !needle) return props.options
  return props.options.filter((option) => String(option.label).toLowerCase().includes(needle))
})

function close() {
  open.value = false
}

function toggle() {
  if (props.disabled) return
  open.value = !open.value
}

function select(value) {
  close()
  if (same(value, props.modelValue)) return
  emit('update:modelValue', value)
  emit('change', value)
}

function remove(option) {
  close()
  emit('delete', option.value)
}

function scrollActive() {
  listEl.value?.querySelector('.is-active, .is-highlight')?.scrollIntoView({block: 'nearest'})
}

function onKeydown(event) {
  if (event.key === 'Escape') {
    event.preventDefault()
    close()
    return
  }
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault()
    if (!visible.value.length) return
    const step = event.key === 'ArrowDown' ? 1 : -1
    highlight.value = (highlight.value + step + visible.value.length) % visible.value.length
    nextTick(scrollActive)
    return
  }
  if (event.key === 'Enter' && highlight.value >= 0 && visible.value[highlight.value]) {
    event.preventDefault()
    select(visible.value[highlight.value].value)
  }
}

watch(open, async (value) => {
  if (!value) return
  query.value = ''
  highlight.value = props.options.findIndex((item) => same(item.value, props.modelValue))
  await nextTick()
  searchEl.value?.focus()
  scrollActive()
})
watch(query, () => {
  highlight.value = visible.value.length ? 0 : -1
})
</script>

<template>
  <div :class="{ 'is-open': open, 'dropdown--up': up }" class="dropdown" @keydown="open && onKeydown($event)">
    <button :id="id" :aria-expanded="open" :aria-label="ariaLabel || undefined"
            :disabled="disabled"
            aria-haspopup="listbox" class="field-btn" type="button" @click="toggle">
      <Icon v-if="current?.icon" :name="current.icon" :size="ICON_SIZE.control"/>
      <span v-if="current?.swatch" :style="{background: current.swatch}" aria-hidden="true" class="swatch"></span>
      <span class="field-btn-label truncate">{{ currentLabel }}</span>
      <span class="field-btn-caret"><Icon :size="ICON_SIZE.row" name="chevron"/></span>
    </button>

    <template v-if="open">
      <div class="picker-backdrop" @click="close"></div>
      <div class="picker-panel dropdown-panel" role="listbox">
        <input v-if="searchable" ref="searchEl" v-model="query" :placeholder="t('picker.search')"
               class="picker-search" type="text">
        <div ref="listEl" class="picker-list">
          <button v-for="(option, index) in visible" :key="option.value" :aria-selected="same(option.value, modelValue)"
                  :class="{ 'is-active': same(option.value, modelValue), 'is-highlight': index === highlight }"
                  class="picker-option" role="option" type="button"
                  @click="select(option.value)" @mouseenter="highlight = index">
            <Icon v-if="option.icon" :name="option.icon" :size="ICON_SIZE.control"/>
            <span v-if="option.swatch" :style="{background: option.swatch}" aria-hidden="true" class="swatch"></span>
            <span class="picker-option-label truncate">{{ option.label }}</span>
            <Icon v-if="same(option.value, modelValue)" :size="ICON_SIZE.row" class="picker-check" name="check"/>
            <span v-if="option.deletable" :aria-label="deleteLabel || undefined"
                  :class="{ tip: !!deleteLabel }" :data-tip="deleteLabel || undefined"
                  class="picker-option-delete" role="button" @click.stop.prevent="remove(option)">
              <Icon :size="ICON_SIZE.row" name="trash"/>
            </span>
          </button>
          <div v-if="!visible.length" class="picker-empty">{{ t('picker.empty') }}</div>
        </div>
      </div>
    </template>
  </div>
</template>
