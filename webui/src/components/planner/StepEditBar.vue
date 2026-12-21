<script setup>
import {computed, ref, watch} from 'vue'
import {t} from '../../store'
import {notify} from '../../notify'
import {stepPeriodFields} from '../../gantt'
import EditBar from './EditBar.vue'
import CommitInput from '../ui/CommitInput.vue'
import DropdownSelect from '../ui/DropdownSelect.vue'
import DateSelect from '../ui/DateSelect.vue'
import TimeSelect from '../ui/TimeSelect.vue'

// The bar at the bottom of the planner while a step is selected: the entry's
// title, milestone yes/no, its begin and end — each a day and, if wanted, a
// time (task 1639: "der genaue zeitraum eines eintrages kann nicht festgelegt
// werden, nur >1 tag") — "detach" and "open". A day without a time is the whole
// day. Every change is saved at once; an end before the begin is refused and
// the fields go back.
const props = defineProps({item: {type: Object, required: true}})
const emit = defineEmits(['close', 'title', 'milestone', 'period', 'detach', 'open'])

const milestoneOptions = computed(() => [
  {value: 'no', label: t('planner.no')},
  {value: 'yes', label: t('planner.yes')},
])

const datePart = iso => (iso ? iso.slice(0, 10) : '')
const timePart = iso => {
  const clock = iso ? iso.slice(11, 16) : ''
  return clock === '00:00' || clock === '23:59' ? '' : clock
}

const form = ref({})

function reset() {
  form.value = {
    startDate: datePart(props.item.start_at),
    startTime: timePart(props.item.start_at),
    endDate: datePart(props.item.due_at || props.item.start_at),
    endTime: timePart(props.item.due_at),
  }
}

reset()
// An array of getters: the reload after a save brings a new copy of the item.
watch([() => props.item.start_at, () => props.item.due_at], reset)

function commit() {
  const fields = stepPeriodFields(props.item, form.value)
  if (fields === null) {
    notify(t('planner.step.period.invalid'), 'error')
    reset()
    return
  }
  if (Object.keys(fields).length) emit('period', fields)
}

function set(key, value) {
  form.value = {...form.value, [key]: value}
  commit()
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
    <div v-if="!item.is_milestone" class="field plan-bar-field plan-bar-field--moment">
      <span class="field-label">{{ t('planner.step.begin') }}</span>
      <div class="plan-bar-moment">
        <DateSelect :aria-label="t('planner.step.begin')" :model-value="form.startDate" up
                    @change="set('startDate', $event)"/>
        <TimeSelect :aria-label="t('planner.step.begin.time')" :model-value="form.startTime" up
                    @update:model-value="set('startTime', $event)"/>
      </div>
    </div>
    <div class="field plan-bar-field plan-bar-field--moment">
      <span class="field-label">{{ item.is_milestone ? t('planner.step.moment') : t('planner.step.end') }}</span>
      <div class="plan-bar-moment">
        <DateSelect :aria-label="t('planner.step.end')" :clearable="false" :model-value="form.endDate" up
                    @change="set('endDate', $event)"/>
        <TimeSelect :aria-label="t('planner.step.end.time')" :model-value="form.endTime" up
                    @update:model-value="set('endTime', $event)"/>
      </div>
    </div>
    <template #actions>
      <button class="btn btn--outlined" type="button" @click="emit('detach')">{{ t('planner.detach') }}</button>
      <button class="btn btn--outlined" type="button" @click="emit('open')">{{ t('action.open') }}</button>
    </template>
  </EditBar>
</template>
