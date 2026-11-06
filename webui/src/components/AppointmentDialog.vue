<script setup>
import {computed, reactive, ref, watch} from 'vue'
import {closeDialog, notify, refreshCurrent, showItemIn, store, t, updateCounts} from '../store'
import {api} from '../api'
import Icon from './Icon.vue'
import DropdownSelect from './DropdownSelect.vue'
import DateSelect from './DateSelect.vue'
import TimeSelect from './TimeSelect.vue'

defineProps({inline: Boolean})
const item = store.dialog?.item || null
const editing = Boolean(item)
const isOccurrence = Boolean(store.dialog?.occurrenceAt)
const types = ['TASK', 'IDEA', 'GOAL', 'SHOPPING_ITEM', 'NOTE', 'APPOINTMENT']
const priorities = ['', 'LOW', 'MEDIUM', 'HIGH']
const typeIcons = {
  TASK: 'tasks',
  IDEA: 'ideas',
  GOAL: 'goals',
  SHOPPING_ITEM: 'shopping',
  NOTE: 'wiki',
  APPOINTMENT: 'appointments'
}
const priorityIcons = {'': 'priorityNone', LOW: 'priorityLow', MEDIUM: 'priorityMedium', HIGH: 'priorityHigh'}
const recurrenceIcons = {
  '': 'x', daily: 'refresh', weekly: 'today', weekly2: 'today', weekly4: 'today',
  monthly_date: 'appointments', monthly_weekday: 'appointments',
}
const priorityOptions = computed(() => priorities.map((value) => ({
  value,
  icon: priorityIcons[value],
  label: value ? t(`item.priority.${value}`) : t('item.priority.none'),
})))
const typeOptions = computed(() => types.map((value) => ({
  value,
  icon: typeIcons[value],
  label: t(`item.type.${value}`)
})))
const recurrenceOptionsList = computed(() => recurrenceOptions.map(([value, key]) => ({
  value,
  icon: recurrenceIcons[value] || 'refresh',
  label: t(key)
})))
const recurrenceOptions = [
  ['', 'item.recurrence.none'], ['daily:1', 'item.recurrence.daily'], ['weekly:1', 'item.recurrence.weekly'],
  ['weekly:2', 'item.recurrence.weekly2'], ['weekly:4', 'item.recurrence.weekly4'],
  ['monthly_date', 'item.recurrence.monthly_date'], ['monthly_weekday', 'item.recurrence.monthly_weekday'],
]
const form = reactive({
  type: item?.type || 'APPOINTMENT',
  title: item?.title || '',
  notes: item?.notes || '',
  category: item?.category || '',
  tags: (item?.tags || []).join(', '),
  due_date: item?.due_at ? String(item.due_at).slice(0, 10) : '',
  due_time: item?.due_at ? String(item.due_at).slice(11, 16) : '',
  end_date: item?.end_at ? String(item.end_at).slice(0, 10) : '',
  end_time: item?.end_at ? String(item.end_at).slice(11, 16) : '',
  priority: item?.priority || '',
  recurrence: isOccurrence ? '' : (item?.recurrence || ''),
})
const originalStart = item?.due_at ? new Date(item.due_at) : null
const originalEnd = item?.end_at ? new Date(item.end_at) : null
const originalDuration = originalStart && originalEnd ? originalEnd.getTime() - originalStart.getTime() : 0
const keepDuration = ref(Boolean(editing && originalDuration > 0))
const saving = ref(false)
const archiving = ref(false)
const undoing = ref(false)
const undoMessageId = computed(() => store.dialog?.undoMessageId || null)

watch(() => [form.due_date, form.due_time], () => {
  if (!keepDuration.value || !originalStart || originalDuration <= 0 || !form.due_date) return
  const moved = new Date(moment(form.due_date, form.due_time))
  if (Number.isNaN(moved.getTime())) return
  const end = new Date(moved.getTime() + originalDuration)
  form.end_date = `${end.getFullYear()}-${String(end.getMonth() + 1).padStart(2, '0')}-${String(end.getDate()).padStart(2, '0')}`
  form.end_time = `${String(end.getHours()).padStart(2, '0')}:${String(end.getMinutes()).padStart(2, '0')}`
})

function moment(date, time) {
  return date ? `${date}T${time || '00:00'}` : null
}

function clearEnd() {
  form.end_date = ''
  form.end_time = ''
}

async function save() {
  if (saving.value) return
  if (!form.title.trim()) {
    notify(t('item.title.required'), 'error');
    return
  }
  const isAppointment = form.type === 'APPOINTMENT'
  const payload = {
    type: form.type,
    title: form.title.trim(),
    notes: form.notes.trim() || null,
    category: form.category.trim() || null,
    tags: form.tags.split(',').map(tag => tag.trim()).filter(Boolean),
    due_at: moment(form.due_date, form.due_time),
    end_at: isAppointment ? moment(form.end_date, form.end_time) : null,
    priority: form.priority || null,
    recurrence: isAppointment ? (form.recurrence || null) : null,
  }
  saving.value = true
  try {
    const start = payload.due_at ? new Date(payload.due_at) : null
    const end = payload.end_at ? new Date(payload.end_at) : null
    if (start && end && end <= start) {
      notify(t('item.end.invalid'), 'error');
      return
    }
    let saved = null
    if (isOccurrence) saved = await api(`/api/items/${item.id}/occurrence`, {
      method: 'POST',
      body: JSON.stringify({...payload, occurrence_at: store.dialog.occurrenceAt})
    })
    else if (editing) saved = await api(`/api/items/${item.id}`, {method: 'PATCH', body: JSON.stringify(payload)})
    else saved = await api('/api/items', {method: 'POST', body: JSON.stringify(payload)})
    closeDialog();
    notify(t('item.saved'), 'ok');
    await updateCounts()
    // A changed type moves the entry: it now belongs to another list.
    if (editing && form.type !== item.type) showItemIn(form.type, saved?.id ?? item?.id)
    else refreshCurrent()
  } catch (error) {
    notify(error.message, 'error')
  } finally {
    saving.value = false
  }
}

async function archive() {
  if (archiving.value) return
  archiving.value = true
  try {
    await api(`/api/items/${item.id}/archive`, {method: 'POST'})
    closeDialog();
    notify(t('item.archived'), 'ok');
    await updateCounts();
    refreshCurrent()
  } catch (error) {
    notify(error.message, 'error')
  } finally {
    archiving.value = false
  }
}

async function undoMeetingSave() {
  if (!undoMessageId.value || undoing.value) return
  undoing.value = true
  try {
    await api(`/api/chat/message/${undoMessageId.value}/undo`, {method: 'POST'})
    closeDialog();
    notify(t('meeting.undo.done'), 'ok');
    await updateCounts();
    refreshCurrent()
  } catch (error) {
    notify(error.message, 'error')
  } finally {
    undoing.value = false
  }
}
</script>

<template>
  <!-- Der Editor in der rechten Spalte — gleicher Stil wie die Textanzeige:
       Titel oben, Meta-Zeile darunter, Text unten. -->
  <div v-if="inline" class="item-editor">
    <div class="modal item-editor-panel editor-panel">
      <div v-if="undoMessageId" class="meeting-save-banner">
        <span>{{ t('meeting.auto_saved') }}</span>
        <button :disabled="undoing || saving || archiving" class="btn ghost small" @click="undoMeetingSave">
          <span v-if="undoing" class="spinner"></span>
          {{ t('action.undo') }}
        </button>
      </div>
      <div v-if="isOccurrence" class="muted editor-hint">{{ t('recurrence.edit.single') }}</div>
      <div class="editor-title-row">
        <input v-model="form.title" :placeholder="t('item.title')" autofocus class="editor-title">
      </div>
      <div class="editor-meta">
        <div class="editor-meta-field">
          <span class="editor-meta-label">{{ t('item.type') }}</span>
          <DropdownSelect v-model="form.type" :options="typeOptions"/>
        </div>
        <div class="editor-meta-field">
          <span class="editor-meta-label">{{ t('item.priority') }}</span>
          <DropdownSelect v-model="form.priority" :options="priorityOptions"/>
        </div>
        <div class="editor-meta-field">
          <span class="editor-meta-label">{{ t('item.due') }}</span>
          <span class="datetime-pair">
            <DateSelect v-model="form.due_date" :aria-label="t('item.date')"/>
            <TimeSelect v-model="form.due_time" :aria-label="t('item.time')"/>
          </span>
        </div>
        <div class="editor-meta-field">
          <span class="editor-meta-label">{{ t('item.end') }}</span>
          <span class="datetime-pair">
            <DateSelect v-model="form.end_date" :aria-label="t('item.date')"/>
            <TimeSelect v-model="form.end_time" :aria-label="t('item.time')"/>
          </span>
        </div>
        <div v-if="!isOccurrence" class="editor-meta-field">
          <span class="editor-meta-label">{{ t('item.recurrence') }}</span>
          <DropdownSelect v-model="form.recurrence" :options="recurrenceOptionsList"/>
        </div>
        <div class="editor-meta-field">
          <span class="editor-meta-label">{{ t('item.category') }}</span>
          <input v-model="form.category" :aria-label="t('item.category')">
        </div>
        <div class="editor-meta-field">
          <span class="editor-meta-label">{{ t('item.tags.short') }}</span>
          <input v-model="form.tags" :aria-label="t('item.tags')" :placeholder="t('item.tags.hint')">
        </div>
        <label v-if="editing && originalDuration > 0" class="editor-meta-field editor-meta-check">
          <input v-model="keepDuration" type="checkbox">
          <span class="editor-meta-label">{{ t('item.duration.keep') }}</span>
        </label>
      </div>
      <div class="editor-notes">
        <div class="editor-label">{{ t('item.notes') }}</div>
        <textarea v-model="form.notes" spellcheck="false"></textarea>
      </div>
      <div class="modal-actions">
        <button v-if="editing && !isOccurrence" :disabled="archiving || saving || undoing" class="btn ghost"
                @click="archive">
          <span v-if="archiving" class="spinner"></span>
          {{ t('item.archive') }}
        </button>
        <button :disabled="saving || archiving || undoing" class="btn secondary" @click="closeDialog">
          {{ t('action.cancel') }}
        </button>
        <button :disabled="saving || archiving || undoing" class="btn primary" @click="save">
          <span v-if="saving" class="spinner"></span>
          {{ t('action.save') }}
        </button>
      </div>
    </div>
  </div>

  <!-- Der Editor als eigenes Fenster — der Kalender nutzt ihn so. -->
  <div v-else class="modal-backdrop" @click.self="closeDialog()">
    <div class="modal">
      <button :title="t('action.close')" class="icon-btn modal-close" @click="closeDialog">
        <Icon :size="20" name="x"/>
      </button>
      <h2>{{ editing ? t('item.edit') : t('item.new') }}</h2>
      <div v-if="undoMessageId" class="meeting-save-banner">
        <span>{{ t('meeting.auto_saved') }}</span>
        <button :disabled="undoing || saving || archiving" class="btn ghost small" @click="undoMeetingSave">
          <span v-if="undoing" class="spinner"></span>
          {{ t('action.undo') }}
        </button>
      </div>
      <div v-if="isOccurrence" class="muted" style="margin-bottom:16px">{{ t('recurrence.edit.single') }}</div>
      <div class="form-grid">
        <div class="editor-main">
          <div class="setting priority-field"><label>{{ t('item.priority') }}</label>
            <DropdownSelect v-model="form.priority" :options="priorityOptions"/>
          </div>
          <div class="setting type-field"><label>{{ t('item.type') }}</label>
            <DropdownSelect v-model="form.type" :options="typeOptions"/>
          </div>
          <div class="setting title-field"><label>{{ t('item.title') }}</label><input v-model="form.title" autofocus>
          </div>
          <div class="setting notes-field"><label>{{ t('item.notes') }}</label><textarea
              v-model="form.notes"></textarea></div>
        </div>
        <div class="editor-fields">
          <div class="setting category-field"><label>{{ t('item.category') }}</label><input v-model="form.category">
          </div>
          <div class="setting tags-field"><label>{{ t('item.tags') }}</label><input v-model="form.tags"></div>
          <div class="setting due-field"><label>{{ t('item.due') }}</label>
            <div class="datetime-pair">
              <DateSelect v-model="form.due_date" :aria-label="t('item.date')"/>
              <TimeSelect v-model="form.due_time" :aria-label="t('item.time')"/>
            </div>
          </div>
          <div v-if="form.type === 'APPOINTMENT'" class="setting end-field"><label>{{ t('item.end') }}</label>
            <div class="datetime-pair">
              <DateSelect v-model="form.end_date" :aria-label="t('item.date')"/>
              <TimeSelect v-model="form.end_time" :aria-label="t('item.time')"/>
              <button :disabled="!form.end_date && !form.end_time" :title="t('item.end.clear')" class="icon-btn field-clear"
                      type="button" @click="clearEnd">
                <Icon :size="15" name="x"/>
              </button>
            </div>
          </div>
          <div v-if="form.type === 'APPOINTMENT' && editing && originalDuration > 0"
               class="setting-row span keep-field">
            <input v-model="keepDuration" style="accent-color:var(--accent-strong)" type="checkbox">
            <span class="muted">{{ t('item.duration.keep') }}</span>
          </div>
          <div v-if="form.type === 'APPOINTMENT' && !isOccurrence" class="setting span recurrence-field">
            <label>{{ t('item.recurrence') }}</label>
            <DropdownSelect v-model="form.recurrence" :options="recurrenceOptionsList"/>
          </div>
        </div>
      </div>
      <div class="modal-actions">
        <button v-if="editing && !isOccurrence" :disabled="archiving || saving || undoing" class="btn ghost"
                @click="archive">
          <span v-if="archiving" class="spinner"></span>
          {{ t('item.archive') }}
        </button>
        <button :disabled="saving || archiving || undoing" class="btn secondary" @click="closeDialog">
          {{ t('action.cancel') }}
        </button>
        <button :disabled="saving || archiving || undoing" class="btn primary" @click="save">
          <span v-if="saving" class="spinner"></span>
          {{ t('action.save') }}
        </button>
      </div>
    </div>
  </div>
</template>
