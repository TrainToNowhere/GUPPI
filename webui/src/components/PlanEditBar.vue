<script setup>
import {ref, watch} from 'vue'
import {notify, t} from '../store'
import Icon from './Icon.vue'
import DateSelect from './DateSelect.vue'
import DropdownSelect from './DropdownSelect.vue'
import ToggleSwitch from './ToggleSwitch.vue'

// The bar at the bottom of the planner while a plan is being edited: name,
// kind (changing it keeps the period), the period (start and end day; the
// steps stay where they are) and whether the appointments of the period are
// drawn. The name is saved when the field is left. Archiving is the X on the
// plan card.
const props = defineProps({
  plan: {type: Object, required: true},
  kindOptions: {type: Array, required: true},
  showEvents: {type: Boolean, default: false},
})
const emit = defineEmits(['close', 'rename', 'kind', 'period', 'update:showEvents'])

const day = value => (value || '').slice(0, 10)
const name = ref(props.plan.title)
const start = ref(day(props.plan.start_at))
const end = ref(day(props.plan.due_at))

// An array of getters, compared one by one: a getter returning a new array
// fires on every reload (a new copy of the plan) and would wipe what is being
// typed.
watch([() => props.plan.id, () => props.plan.title], () => {
  name.value = props.plan.title
})
watch([() => props.plan.start_at, () => props.plan.due_at], () => {
  start.value = day(props.plan.start_at)
  end.value = day(props.plan.due_at)
})

function commit() {
  const title = name.value.trim()
  if (!title) {
    name.value = props.plan.title
    return
  }
  if (title !== props.plan.title) emit('rename', title)
}

// A plan always has a whole period: an empty day or an end before the start
// is refused and the fields go back to the plan's period. The days are ISO
// dates, which compare as text.
function commitPeriod() {
  if (!start.value || !end.value || end.value < start.value) {
    notify(t('planner.dates.invalid'), 'error')
    start.value = day(props.plan.start_at)
    end.value = day(props.plan.due_at)
    return
  }
  const fields = {}
  if (start.value !== day(props.plan.start_at)) fields.start_at = `${start.value}T00:00`
  if (end.value !== day(props.plan.due_at)) fields.due_at = `${end.value}T23:59`
  if (Object.keys(fields).length) emit('period', fields)
}
</script>

<template>
  <section :aria-label="t('planner.edit')" class="edit-bar">
    <label class="field edit-field edit-field--grow">
      <span class="field-label">{{ t('planner.field.name') }}</span>
      <input v-model="name" class="field-input" maxlength="500" type="text" @blur="commit"
             @keydown.enter.prevent="$event.target.blur()">
    </label>
    <div class="field edit-field">
      <span class="field-label">{{ t('planner.field.kind') }}</span>
      <DropdownSelect :aria-label="t('planner.field.kind')" :model-value="plan.plan_kind" :options="kindOptions" up
                      @update:model-value="emit('kind', $event)"/>
    </div>
    <div class="field edit-field">
      <span class="field-label">{{ t('planner.field.start') }}</span>
      <DateSelect v-model="start" :aria-label="t('planner.field.start')" :clearable="false" up
                  @update:model-value="commitPeriod"/>
    </div>
    <div class="field edit-field">
      <span class="field-label">{{ t('planner.field.end') }}</span>
      <DateSelect v-model="end" :aria-label="t('planner.field.end')" :clearable="false" up
                  @update:model-value="commitPeriod"/>
    </div>
    <div class="field edit-field">
      <span class="field-label">{{ t('planner.show_events') }}</span>
      <ToggleSwitch :label="t('planner.show_events')" :model-value="showEvents"
                    @update:model-value="emit('update:showEvents', $event)"/>
    </div>
    <div class="edit-actions">
      <button :aria-label="t('action.close')" :data-tip="t('action.close')"
              class="icon-btn icon-btn--toolbar tip tip--up" type="button" @click="emit('close')">
        <Icon :size="18" name="x"/>
      </button>
    </div>
  </section>
</template>
