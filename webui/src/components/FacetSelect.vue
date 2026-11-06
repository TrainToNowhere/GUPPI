<script setup>
import {computed} from 'vue'
import {t} from '../store'
import DropdownSelect from './DropdownSelect.vue'

// The list filter belongs next to the chips: a compact menu with the
// categories and tags that exist in this list. It replaces the free-text
// field that used to sit in the page header.
const props = defineProps({
  facets: {type: Object, default: () => ({categories: [], tags: []})},
  modelValue: {type: Object, default: () => ({category: '', tag: ''})},
})
const emit = defineEmits(['update:modelValue'])

const current = computed(() => {
  if (props.modelValue?.category) return `category:${props.modelValue.category}`
  if (props.modelValue?.tag) return `tag:${props.modelValue.tag}`
  return ''
})

const options = computed(() => {
  const result = [{value: '', label: t('list.filter.label'), icon: 'filter'}]
  const categories = [...(props.facets?.categories || [])]
  const tags = [...(props.facets?.tags || [])]
  // A selected facet must stay visible even when its last entry was just
  // removed from the list; otherwise the trigger would show a raw value.
  if (props.modelValue?.category && !categories.includes(props.modelValue.category)) {
    categories.push(props.modelValue.category)
  }
  if (props.modelValue?.tag && !tags.includes(props.modelValue.tag)) {
    tags.push(props.modelValue.tag)
  }
  if (categories.length) {
    result.push(...categories.map((category) => ({
      value: `category:${category}`,
      label: category,
      group: t('list.filter.categories'),
      icon: 'folder',
    })))
  }
  if (tags.length) {
    result.push(...tags.map((tag) => ({
      value: `tag:${tag}`,
      label: `#${tag}`,
      group: t('list.filter.tags'),
      icon: 'tag',
    })))
  }
  return result
})

function select(value) {
  if (!value) {
    emit('update:modelValue', {category: '', tag: ''})
    return
  }
  const [kind, ...rest] = value.split(':')
  const name = rest.join(':')
  emit('update:modelValue', kind === 'tag' ? {category: '', tag: name} : {category: name, tag: ''})
}
</script>

<template>
  <DropdownSelect
      :aria-label="t('list.filter.label')"
      :min-width="240"
      :model-value="current"
      :options="options"
      class="facet-select"
      variant="compact"
      @update:model-value="select"/>
</template>
