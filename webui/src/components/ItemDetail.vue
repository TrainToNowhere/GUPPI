<script setup>
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { store, t, closeDetail, notify, updateCounts, refreshCurrent, showItemIn } from '../store'
import { api } from '../api'
import { dateTime, dateTimeShort, hasTextSelection, isLinkClick, itemTime, markdown } from '../format'
import Icon from './Icon.vue'
import DropdownSelect from './DropdownSelect.vue'

// One tile for both: the entry shows itself, and a click into a field turns
// the very same tile into the editor — the way Jira handles an issue.
// The inputs carry no frame; only on hover does it show that the entry can
// be edited.
const props = defineProps({ item: { type: Object, required: true } })

const types = ['TASK', 'IDEA', 'GOAL', 'SHOPPING_ITEM', 'NOTE', 'APPOINTMENT']
const priorities = ['', 'LOW', 'MEDIUM', 'HIGH']
const typeIcons = { TASK: 'tasks', IDEA: 'ideas', GOAL: 'goals', SHOPPING_ITEM: 'shopping', NOTE: 'wiki', APPOINTMENT: 'appointments' }
const priorityIcons = { '': 'priorityNone', LOW: 'priorityLow', MEDIUM: 'priorityMedium', HIGH: 'priorityHigh' }
const recurrenceIcons = {
  '': 'x', daily: 'refresh', weekly: 'today', weekly2: 'today', weekly4: 'today',
  monthly_date: 'appointments', monthly_weekday: 'appointments',
}
const recurrenceOptions = [
  ['', 'item.recurrence.none'], ['daily:1', 'item.recurrence.daily'], ['weekly:1', 'item.recurrence.weekly'],
  ['weekly:2', 'item.recurrence.weekly2'], ['weekly:4', 'item.recurrence.weekly4'],
  ['monthly_date', 'item.recurrence.monthly_date'], ['monthly_weekday', 'item.recurrence.monthly_weekday'],
]

const typeOptions = computed(() => types.map((value) => ({ value, icon: typeIcons[value], label: t(`item.type.${value}`) })))
const priorityOptions = computed(() => priorities.map((value) => ({
  value,
  icon: priorityIcons[value],
  label: value ? t(`item.priority.${value}`) : t('item.priority.none'),
})))
const recurrenceOptionsList = computed(() => recurrenceOptions.map(([value, key]) => ({ value, icon: recurrenceIcons[value] || 'refresh', label: t(key) })))

const editing = ref(false)
const saving = ref(false)
const archiving = ref(false)
const keepDuration = ref(false)
const titleField = ref(null)

const form = reactive({
  type: 'TASK',
  title: '',
  notes: '',
  category: '',
  tags: '',
  due_date: '',
  due_time: '',
  end_date: '',
  end_time: '',
  priority: '',
  recurrence: '',
})

// The item as it is on the server and the item as it is being edited.
const itemIsAppointment = computed(() => props.item?.type === 'APPOINTMENT')
const formIsAppointment = computed(() => form.type === 'APPOINTMENT')
const isIdea = computed(() => props.item?.type === 'IDEA')

let originalDuration = 0

function moment(date, time) {
  return date ? `${date}T${time || '00:00'}` : null
}

function fillForm(item) {
  if (!item) return
  form.type = item.type || 'TASK'
  form.title = item.title || ''
  form.notes = item.notes || ''
  form.category = item.category || ''
  form.tags = (item.tags || []).join(', ')
  form.due_date = item.due_at ? String(item.due_at).slice(0, 10) : ''
  form.due_time = item.due_at ? String(item.due_at).slice(11, 16) : ''
  form.end_date = item.end_at ? String(item.end_at).slice(0, 10) : ''
  form.end_time = item.end_at ? String(item.end_at).slice(11, 16) : ''
  form.priority = item.priority || ''
  form.recurrence = item.recurrence || ''
  const start = item.due_at ? new Date(item.due_at) : null
  const end = item.end_at ? new Date(item.end_at) : null
  originalDuration = start && end ? end.getTime() - start.getTime() : 0
  keepDuration.value = originalDuration > 0
}

// The backend is the source of truth — the list may carry an older copy.
// Refetch on first mount and whenever the rest of the view reloads.
async function refresh() {
  if (!props.item?.id) return
  try {
    const fresh = await api(`/api/items/${props.item.id}`)
    store.detail = fresh
  } catch (_) { /* detail just shows whatever it has */ }
}

onMounted(async () => {
  fillForm(props.item)
  refresh()
})
watch(() => store.dataTick, refresh)
watch(() => props.item?.id, async () => {
  editing.value = false
  fillForm(props.item)
  refresh()
})
// A new copy of the item (after saving) fills the fields — but never while
// the user is typing.
watch(() => props.item, (item) => { if (!editing.value) fillForm(item) }, { deep: true })

// Moving the start of an appointment carries the end along.
watch(() => [form.due_date, form.due_time], () => {
  if (!editing.value || !keepDuration.value || originalDuration <= 0 || !form.due_date) return
  const moved = new Date(moment(form.due_date, form.due_time))
  if (Number.isNaN(moved.getTime())) return
  const end = new Date(moved.getTime() + originalDuration)
  form.end_date = `${end.getFullYear()}-${String(end.getMonth() + 1).padStart(2, '0')}-${String(end.getDate()).padStart(2, '0')}`
  form.end_time = `${String(end.getHours()).padStart(2, '0')}:${String(end.getMinutes()).padStart(2, '0')}`
})

// A click into a field starts the edit mode. Escape steps back out of it —
// and out of the tile altogether when nothing is being edited.
function onKeydown(event) {
  if (event.key !== 'Escape' || !store.detail) return
  event.preventDefault()
  if (editing.value) cancel()
  else closeDetail()
}
onMounted(() => window.addEventListener('keydown', onKeydown))
onUnmounted(() => window.removeEventListener('keydown', onKeydown))

function startEdit() {
  if (editing.value) return
  fillForm(props.item)
  editing.value = true
  nextTick(() => titleField.value?.focus())
}

function cancel() {
  editing.value = false
  fillForm(props.item)
}

async function save() {
  if (saving.value) return
  if (!form.title.trim()) { notify(t('item.title.required'), 'error'); return }
  const payload = {
    type: form.type,
    title: form.title.trim(),
    notes: form.notes.trim() || null,
    category: form.category.trim() || null,
    tags: form.tags.split(',').map(tag => tag.trim()).filter(Boolean),
    due_at: moment(form.due_date, form.due_time),
    end_at: formIsAppointment.value ? moment(form.end_date, form.end_time) : null,
    priority: form.priority || null,
    recurrence: formIsAppointment.value ? (form.recurrence || null) : null,
  }
  saving.value = true
  try {
    const saved = await api(`/api/items/${props.item.id}`, { method: 'PATCH', body: JSON.stringify(payload) })
    editing.value = false
    notify(t('item.saved'), 'ok')
    await updateCounts()
    // A changed type moves the entry: it now belongs to another list.
    if (payload.type !== props.item.type) showItemIn(payload.type, saved?.id ?? props.item.id)
    else { await refresh(); refreshCurrent() }
  } catch (error) { notify(error.message, 'error') }
  finally { saving.value = false }
}

async function archive() {
  if (archiving.value) return
  archiving.value = true
  try {
    await api(`/api/items/${props.item.id}/archive`, { method: 'POST' })
    store.detail = null
    notify(t('item.archived'), 'ok')
    await updateCounts()
    refreshCurrent()
  } catch (error) { notify(error.message, 'error') }
  finally { archiving.value = false }
}

async function convert() {
  await api(`/api/items/${props.item.id}/convert`, { method: 'POST' })
  store.detail = null
  updateCounts()
}

function appointmentSpan(item) {
  if (!item.due_at) return '—'
  if (item.all_day) return `${dateTimeShort(item.due_at)} · ${t('appointments.all_day')}`
  const start = dateTimeShort(item.due_at)
  if (!item.end_at) return start
  return `${start} – ${dateTimeShort(item.end_at)}`
}

// Clicking a link inside the text opens the link, not the editor.
function startEditFromText(event) {
  if (hasTextSelection(event) || isLinkClick(event)) return
  startEdit()
}
</script>

<template>
  <div class="item-detail" :class="{ 'item-detail-editing': editing }">
    <!-- Title: an input without a frame. Clicking into it starts the edit. -->
    <div class="item-detail-title-row">
      <input
        ref="titleField"
        class="item-detail-title-input"
        :class="{ done: item.done }"
        v-model="form.title"
        :placeholder="t('item.title')"
        @focus="startEdit"
        @click="startEdit">
      <span v-if="!editing && item.priority" class="priority" :class="item.priority"><span class="dot"></span>{{ t(`item.priority.${item.priority}`) }}</span>
    </div>

    <!-- Meta line: values to read, fields to edit. -->
    <div v-if="!editing" class="item-detail-meta item-detail-meta-view" @click="startEdit">
      <span v-if="!itemIsAppointment && itemTime(item)" class="item-detail-meta-item"><Icon name="calendar" :size="13" />{{ itemTime(item) }}</span>
      <span v-if="itemIsAppointment" class="item-detail-meta-item"><Icon name="calendar" :size="13" />{{ appointmentSpan(item) }}</span>
      <span v-if="item.created_at" class="item-detail-meta-item" :title="t('item.created', { date: dateTime(item.created_at) })"><Icon name="capture" :size="13" />{{ dateTime(item.created_at) }}</span>
      <span v-if="item.done && item.done_at" class="item-detail-meta-item"><Icon name="check" :size="13" />{{ t('item.done_at', { date: dateTime(item.done_at) }) }}</span>
      <span v-if="item.category" class="item-detail-meta-item category">{{ item.category }}</span>
      <span v-if="item.tags?.length" class="item-detail-meta-item tags">{{ item.tags.map(tag => `#${tag}`).join(' ') }}</span>
      <span v-if="item.external_source" class="item-detail-meta-item"><Icon name="refresh" :size="13" />{{ t('sync.imported') }}</span>
    </div>
    <div v-else class="editor-meta item-detail-meta-edit">
      <div class="editor-meta-field">
        <span class="editor-meta-label">{{ t('item.type') }}</span>
        <DropdownSelect v-model="form.type" :options="typeOptions" />
      </div>
      <div class="editor-meta-field">
        <span class="editor-meta-label">{{ t('item.priority') }}</span>
        <DropdownSelect v-model="form.priority" :options="priorityOptions" />
      </div>
      <div class="editor-meta-field">
        <span class="editor-meta-label">{{ t('item.due') }}</span>
        <span class="datetime-pair">
          <input v-model="form.due_date" type="date" :aria-label="t('item.date')">
          <input v-model="form.due_time" type="time" :aria-label="t('item.time')">
        </span>
      </div>
      <div v-if="formIsAppointment" class="editor-meta-field">
        <span class="editor-meta-label">{{ t('item.end') }}</span>
        <span class="datetime-pair">
          <input v-model="form.end_date" type="date" :aria-label="t('item.date')">
          <input v-model="form.end_time" type="time" :aria-label="t('item.time')">
        </span>
      </div>
      <div v-if="formIsAppointment" class="editor-meta-field">
        <span class="editor-meta-label">{{ t('item.recurrence') }}</span>
        <DropdownSelect v-model="form.recurrence" :options="recurrenceOptionsList" />
      </div>
      <div class="editor-meta-field">
        <span class="editor-meta-label">{{ t('item.category') }}</span>
        <input v-model="form.category" :aria-label="t('item.category')">
      </div>
      <div class="editor-meta-field">
        <span class="editor-meta-label">{{ t('item.tags.short') }}</span>
        <input v-model="form.tags" :placeholder="t('item.tags.hint')" :aria-label="t('item.tags')">
      </div>
      <label v-if="originalDuration > 0" class="editor-meta-field editor-meta-check">
        <input v-model="keepDuration" type="checkbox">
        <span class="editor-meta-label">{{ t('item.duration.keep') }}</span>
      </label>
    </div>

    <!-- Text: rendered to read, a plain field to write. -->
    <div v-if="!editing && item.notes" class="item-detail-notes item-detail-editable" @click="startEditFromText" v-html="markdown(item.notes)"></div>
    <div v-else-if="!editing" class="item-detail-notes item-detail-editable item-detail-empty" @click="startEditFromText">
      {{ item.type === 'NOTE' ? t('wiki.empty_note') : t('item.no_notes') }}
    </div>
    <div v-else class="editor-notes item-detail-notes-edit">
      <textarea v-model="form.notes" spellcheck="false" @keydown.esc="cancel"></textarea>
    </div>

    <!-- Actions: while editing they offer save, cancel and archive. -->
    <div v-if="editing" class="modal-actions item-detail-actions-row">
      <button class="btn ghost" :disabled="archiving || saving" @click="archive">
        <span v-if="archiving" class="spinner"></span>
        {{ t('item.archive') }}
      </button>
      <button class="btn secondary" :disabled="saving || archiving" @click="cancel">{{ t('action.cancel') }}</button>
      <button class="btn primary" :disabled="saving || archiving" @click="save">
        <span v-if="saving" class="spinner"></span>
        {{ t('action.save') }}
      </button>
    </div>
    <div v-else-if="isIdea" class="item-detail-foot">
      <button class="btn ghost small" @click="convert">→ {{ t('ideas.to_task') }}</button>
    </div>
  </div>
</template>
