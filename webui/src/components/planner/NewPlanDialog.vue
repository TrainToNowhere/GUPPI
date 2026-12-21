<script setup>
import {ref} from 'vue'
import {t} from '../../store'
import {notify} from '../../notify'
import {createPlan} from '../../plannerApi'
import {addDays, toDateKey} from '../../dates'
import ModalDialog from '../ui/ModalDialog.vue'
import DateSelect from '../ui/DateSelect.vue'
import ToggleSwitch from '../ui/ToggleSwitch.vue'

// The new-plan dialog: title and period, and on request an AI draft of the plan —
// the only place one is started (task 1841). The kind of a plan is not asked
// for: it changed nothing (task 1840). Emits `created` with the new plan and the
// draft to ask for ({wish, cloud}, null without one), `close` when it is dismissed.
defineProps({cloudAvailable: {type: Boolean, default: false}})
const emit = defineEmits(['created', 'close'])

// A new plan covers this week, Monday to Sunday, until the user says otherwise.
const today = new Date()
const monday = addDays(today, -((today.getDay() + 6) % 7))
const form = ref({title: '', start: toDateKey(monday), end: toDateKey(addDays(monday, 6)), wish: '', cloud: false})
const creating = ref(false)

async function submit(withDraft = false) {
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
    const plan = await createPlan({title, start_at: `${start}T00:00`, due_at: `${end}T23:59`})
    emit('created', plan, withDraft ? {wish: form.value.wish.trim(), cloud: form.value.cloud} : null)
  } catch (error) {
    notify(error?.message || String(error), 'error')
  } finally {
    creating.value = false
  }
}
</script>

<template>
  <ModalDialog :title="t('planner.new.title')" as="form" initial="#planner-title" modal-class="plan-dialog"
               @close="emit('close')" @submit="submit()">
    <div class="field plan-dialog-field">
      <label class="field-label" for="planner-title">{{ t('planner.field.title') }}</label>
      <input id="planner-title" v-model="form.title" class="field-input" maxlength="500" type="text">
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
    <div class="field plan-dialog-field">
      <label class="field-label" for="planner-wish">{{ t('planner.draft.wish') }} ({{ t('planner.draft.bar') }})</label>
      <input id="planner-wish" v-model="form.wish" :placeholder="t('planner.draft.wish.hint')" class="field-input"
             maxlength="2000" type="text" @keydown.enter.prevent="submit(true)">
    </div>
    <div v-if="cloudAvailable" class="field plan-dialog-field">
      <span class="field-label">{{ t('planner.draft.cloud') }}</span>
      <ToggleSwitch v-model="form.cloud" :label="t('planner.draft.cloud')"/>
    </div>
    <template #actions>
      <button class="btn btn--outlined btn--dialog" type="button" @click="emit('close')">{{
          t('action.cancel')
        }}
      </button>
      <button :disabled="creating" class="btn btn--outlined btn--dialog" type="button" @click="submit(true)">
        {{ t('planner.draft.create') }}
      </button>
      <button :disabled="creating" class="btn btn--primary btn--dialog" type="submit">{{ t('planner.create') }}</button>
    </template>
  </ModalDialog>
</template>
