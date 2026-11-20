<script setup>
import {computed, ref, watch} from 'vue'
import {t} from '../store'
import {spanDays, spanOf, toDateKey} from '../gantt'
import Icon from './Icon.vue'
import DropdownSelect from './DropdownSelect.vue'
import DateSelect from './DateSelect.vue'

// The bar at the bottom of the planner while a step is selected: the entry's
// title, milestone yes/no, start day, duration in days, "detach" and "open".
// Title and duration are saved when the field is left or confirmed.
const props = defineProps({item: {type: Object, required: true}})
const emit = defineEmits(['close', 'title', 'milestone', 'start', 'duration', 'detach', 'open'])

const span = computed(() => spanOf(props.item))
const title = ref(props.item.title)
const duration = ref('')
const milestoneOptions = computed(() => [
  {value: 'no', label: t('planner.no')},
  {value: 'yes', label: t('planner.yes')},
])

// An array of getters, compared one by one: a getter returning a new array
// fires on every reload (a new copy of the item) and would wipe what is being
// typed.
watch([() => props.item.id, () => props.item.title, () => props.item.start_at, () => props.item.due_at], () => {
  title.value = props.item.title
  duration.value = span.value ? String(spanDays(span.value)) : ''
}, {immediate: true})

function commitTitle() {
  const value = title.value.trim()
  if (!value) {
    title.value = props.item.title
    return
  }
  if (value !== props.item.title) emit('title', value)
}

function commitDuration() {
  const count = Math.round(Number(duration.value))
  if (!Number.isFinite(count) || count < 1) {
    duration.value = span.value ? String(spanDays(span.value)) : ''
    return
  }
  if (!span.value || count !== spanDays(span.value)) emit('duration', count)
}
</script>

<template>
  <section :aria-label="t('planner.step.edit')" class="edit-bar">
    <label class="field edit-field edit-field--grow">
      <span class="field-label">{{ t('item.title') }}</span>
      <input v-model="title" class="field-input" maxlength="500" type="text" @blur="commitTitle"
             @keydown.enter.prevent="$event.target.blur()">
    </label>
    <div class="field edit-field">
      <span class="field-label">{{ t('planner.milestone') }}</span>
      <DropdownSelect :aria-label="t('planner.milestone')" :model-value="item.is_milestone ? 'yes' : 'no'"
                      :options="milestoneOptions" up @update:model-value="emit('milestone', $event === 'yes')"/>
    </div>
    <div class="field edit-field">
      <span class="field-label">{{ t('planner.field.start') }}</span>
      <DateSelect :aria-label="t('planner.field.start')" :clearable="false"
                  :model-value="span ? toDateKey(span.first) : ''" up
                  @change="emit('start', $event)"/>
    </div>
    <label class="field edit-field edit-field--narrow">
      <span class="field-label">{{ t('planner.step.duration') }}</span>
      <input v-model="duration" :disabled="item.is_milestone || !span" class="field-input" min="1" type="number"
             @blur="commitDuration"
             @keydown.enter.prevent="$event.target.blur()">
    </label>
    <div class="edit-actions">
      <button class="btn outlined" type="button" @click="emit('detach')">{{ t('planner.detach') }}</button>
      <button class="btn outlined" type="button" @click="emit('open')">{{ t('action.open') }}</button>
      <button :aria-label="t('action.close')" :data-tip="t('action.close')"
              class="icon-btn icon-btn--toolbar tip tip--up" type="button" @click="emit('close')">
        <Icon :size="18" name="x"/>
      </button>
    </div>
  </section>
</template>
