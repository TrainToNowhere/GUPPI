<script setup>
import {computed} from 'vue'
import {t} from '../../store'
import {spanDays, spanOf} from '../../gantt'
import {toDateKey} from '../../dates'
import EditBar from './EditBar.vue'
import CommitInput from '../ui/CommitInput.vue'
import DropdownSelect from '../ui/DropdownSelect.vue'
import DateSelect from '../ui/DateSelect.vue'

// The bar at the bottom of the planner while a step is selected: the entry's
// title, milestone yes/no, start day, duration in days, "detach" and "open".
// Title and duration are saved when the field is left or confirmed.
const props = defineProps({item: {type: Object, required: true}})
const emit = defineEmits(['close', 'title', 'milestone', 'start', 'duration', 'detach', 'open'])

const span = computed(() => spanOf(props.item))
const milestoneOptions = computed(() => [
  {value: 'no', label: t('planner.no')},
  {value: 'yes', label: t('planner.yes')},
])

// The saved duration as the field shows it; '' for a step without a date.
const durationText = computed(() => span.value ? String(spanDays(span.value)) : '')

// Whole days, at least one; null refuses (the field goes back).
function parseDuration(text) {
  const count = Math.round(Number(text))
  return Number.isFinite(count) && count >= 1 ? count : null
}
</script>

<template>
  <EditBar :label="t('planner.step.edit')" @close="emit('close')">
    <label class="field plan-bar-field plan-bar-field--grow">
      <span class="field-label">{{ t('item.title') }}</span>
      <CommitInput :value="item.title" maxlength="500" type="text" @commit="emit('title', $event)"/>
    </label>
    <div class="field plan-bar-field">
      <span class="field-label">{{ t('planner.milestone') }}</span>
      <DropdownSelect :aria-label="t('planner.milestone')" :model-value="item.is_milestone ? 'yes' : 'no'"
                      :options="milestoneOptions" up @update:model-value="emit('milestone', $event === 'yes')"/>
    </div>
    <div class="field plan-bar-field">
      <span class="field-label">{{ t('planner.field.start') }}</span>
      <DateSelect :aria-label="t('planner.field.start')" :clearable="false"
                  :model-value="span ? toDateKey(span.first) : ''" up
                  @change="emit('start', $event)"/>
    </div>
    <label class="field plan-bar-field plan-bar-field--narrow">
      <span class="field-label">{{ t('planner.step.duration') }}</span>
      <CommitInput :disabled="item.is_milestone || !span" :parse="parseDuration" :value="durationText" min="1"
                   type="number" @commit="emit('duration', $event)"/>
    </label>
    <template #actions>
      <button class="btn btn--outlined" type="button" @click="emit('detach')">{{ t('planner.detach') }}</button>
      <button class="btn btn--outlined" type="button" @click="emit('open')">{{ t('action.open') }}</button>
    </template>
  </EditBar>
</template>
