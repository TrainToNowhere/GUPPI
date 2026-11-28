<script setup>
import {ref} from 'vue'
import {t} from '../../store'
import {notify} from '../../notify'
import {createPlan} from '../../plannerApi'
import {toDateKey} from '../../dates'
import ModalDialog from '../ui/ModalDialog.vue'
import DropdownSelect from '../ui/DropdownSelect.vue'
import DateSelect from '../ui/DateSelect.vue'

// The new-plan dialog: title, kind and period. Emits `created` with the new
// plan, `close` when it is dismissed.
const emit = defineEmits(['created', 'close'])

const kindOptions = [
  {value: 'DAY', label: t('planner.kind.day')},
  {value: 'WEEK', label: t('planner.kind.week')},
  {value: 'MONTH', label: t('planner.kind.month')},
  {value: 'YEAR', label: t('planner.kind.year')},
  {value: 'PROJECT', label: t('planner.kind.project')},
]

// Start and end a plan of this kind covers today, as dates ("YYYY-MM-DD").
function periodFor(kind, now = new Date()) {
  const day = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const at = (y, m, d) => new Date(y, m, d)
  switch (kind) {
    case 'DAY':
      return [toDateKey(day), toDateKey(day)]
    case 'WEEK': {
      const monday = at(day.getFullYear(), day.getMonth(), day.getDate() - ((day.getDay() + 6) % 7))
      return [toDateKey(monday), toDateKey(at(monday.getFullYear(), monday.getMonth(), monday.getDate() + 6))]
    }
    case 'MONTH':
      return [toDateKey(at(day.getFullYear(), day.getMonth(), 1)), toDateKey(at(day.getFullYear(), day.getMonth() + 1, 0))]
    case 'YEAR':
      return [toDateKey(at(day.getFullYear(), 0, 1)), toDateKey(at(day.getFullYear(), 11, 31))]
    default:
      return [toDateKey(day), toDateKey(at(day.getFullYear(), day.getMonth(), day.getDate() + 30))]
  }
}

const form = ref({title: '', kind: 'WEEK', start: '', end: ''})
const creating = ref(false)

function applyKind(kind) {
  const [start, end] = periodFor(kind)
  form.value = {...form.value, kind, start, end}
}

applyKind('WEEK')

async function submit() {
  const title = form.value.title.trim()
  if (!title) {
    notify(t('planner.title_required'), 'error')
    return
  }
  // The dates are ISO days (YYYY-MM-DD), which compare as text.
  const {start, end} = form.value
  if (!start || !end || end < start) {
    notify(t('planner.dates.invalid'), 'error')
    return
  }
  if (creating.value) return
  creating.value = true
  try {
    const plan = await createPlan({
      title,
      plan_kind: form.value.kind,
      start_at: `${start}T00:00`,
      due_at: `${end}T23:59`,
    })
    emit('created', plan)
  } catch (error) {
    notify(error?.message || String(error), 'error')
  } finally {
    creating.value = false
  }
}
</script>

<template>
  <ModalDialog :title="t('planner.new.title')" as="form" initial="#planner-title" modal-class="plan-dialog"
               @close="emit('close')" @submit="submit">
    <div class="field plan-dialog-field">
      <label class="field-label" for="planner-title">{{ t('planner.field.title') }}</label>
      <input id="planner-title" v-model="form.title" class="field-input" maxlength="500" type="text">
    </div>
    <div class="field plan-dialog-field">
      <label class="field-label" for="planner-kind">{{ t('planner.field.kind') }}</label>
      <DropdownSelect id="planner-kind" :aria-label="t('planner.field.kind')" :model-value="form.kind"
                      :options="kindOptions" @update:model-value="applyKind"/>
    </div>
    <div class="plan-dialog-field-row">
      <div class="field plan-dialog-field">
        <span class="field-label">{{ t('planner.field.start') }}</span>
        <DateSelect v-model="form.start" :aria-label="t('planner.field.start')"/>
      </div>
      <div class="field plan-dialog-field">
        <span class="field-label">{{ t('planner.field.end') }}</span>
        <DateSelect v-model="form.end" :aria-label="t('planner.field.end')"/>
      </div>
    </div>
    <template #actions>
      <button class="btn btn--outlined btn--dialog" type="button" @click="emit('close')">{{
          t('action.cancel')
        }}
      </button>
      <button :disabled="creating" class="btn btn--primary btn--dialog" type="submit">{{ t('planner.create') }}</button>
    </template>
  </ModalDialog>
</template>
