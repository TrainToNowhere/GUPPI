<script setup>
import {computed, ref, watch} from 'vue'
import {t} from '../../store'
import {notify} from '../../notify'
import EditBar from './EditBar.vue'
import CommitInput from '../ui/CommitInput.vue'
import DateSelect from '../ui/DateSelect.vue'
import ToggleSwitch from '../ui/ToggleSwitch.vue'
import {isoDate} from '../../dates'
import {appointmentCategories} from '../../planOrder'

// The bar at the bottom of the planner while a plan is being edited: name,
// the period (start and end day; the steps stay where they are) and whether
// the appointments of the period are drawn, and which of their categories (task
// 1844). The name is saved when the field is left. Archiving is the X on the
// plan card.
const props = defineProps({
  plan: {type: Object, required: true},
  appointments: {type: Array, default: () => []},
  showEvents: {type: Boolean, default: false},
  hiddenCategories: {type: Array, default: () => []},
})
const emit = defineEmits(['close', 'rename', 'period', 'update:showEvents', 'toggleCategory'])

const categories = computed(() => appointmentCategories(props.appointments))

const start = ref(isoDate(props.plan.start_at))
const end = ref(isoDate(props.plan.due_at))

// An array of getters, compared one by one: a getter returning a new array
// fires on every reload (a new copy of the plan) and would wipe what is being
// typed.
watch([() => props.plan.start_at, () => props.plan.due_at], () => {
  start.value = isoDate(props.plan.start_at)
  end.value = isoDate(props.plan.due_at)
})

// A plan always has a whole period: an empty day or an end before the start
// is refused and the fields go back to the plan's period. The days are ISO
// dates, which compare as text.
function commitPeriod() {
  if (!start.value || !end.value || end.value < start.value) {
    notify(t('planner.dates.invalid'), 'error')
    start.value = isoDate(props.plan.start_at)
    end.value = isoDate(props.plan.due_at)
    return
  }
  const fields = {}
  if (start.value !== isoDate(props.plan.start_at)) fields.start_at = `${start.value}T00:00`
  if (end.value !== isoDate(props.plan.due_at)) fields.due_at = `${end.value}T23:59`
  if (Object.keys(fields).length) emit('period', fields)
}
</script>

<template>
  <EditBar :label="t('planner.edit')" @close="emit('close')">
    <label class="field plan-bar-field plan-bar-field--grow">
      <span class="field-label">{{ t('planner.field.name') }}</span>
      <CommitInput :value="plan.title" maxlength="500" type="text" @commit="emit('rename', $event)"/>
    </label>
    <div class="field plan-bar-field">
      <span class="field-label">{{ t('planner.field.start') }}</span>
      <DateSelect v-model="start" :aria-label="t('planner.field.start')" :clearable="false" up
                  @update:model-value="commitPeriod"/>
    </div>
    <div class="field plan-bar-field">
      <span class="field-label">{{ t('planner.field.end') }}</span>
      <DateSelect v-model="end" :aria-label="t('planner.field.end')" :clearable="false" up
                  @update:model-value="commitPeriod"/>
    </div>
    <div class="field plan-bar-field">
      <span class="field-label">{{ t('planner.show_events') }}</span>
      <ToggleSwitch :label="t('planner.show_events')" :model-value="showEvents"
                    @update:model-value="emit('update:showEvents', $event)"/>
    </div>
    <div v-if="showEvents && categories.length" class="field plan-bar-categories">
      <span class="field-label">{{ t('planner.events.categories') }}</span>
      <div :aria-label="t('planner.events.categories')" class="plan-bar-chips" role="group">
        <button v-for="name in categories" :key="name" :aria-pressed="!hiddenCategories.includes(name)"
                :class="{'is-active': !hiddenCategories.includes(name)}" class="plan-bar-chip" type="button"
                @click="emit('toggleCategory', name)">
          {{ name || t('planner.events.no_category') }}
        </button>
      </div>
    </div>
  </EditBar>
</template>
