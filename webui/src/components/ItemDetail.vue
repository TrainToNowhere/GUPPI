<script setup>
import {computed, nextTick, onMounted, onUnmounted, reactive, ref, watch} from 'vue'
import {
  addCategory,
  closeEditor,
  deleteCategory,
  loadCategories,
  notify,
  openEditor,
  refreshCurrent,
  showItemIn,
  store,
  t,
  updateCounts,
} from '../store'
import {api} from '../api'
import {dateTime, hasTextSelection, isLinkClick} from '../format'
import Icon from './Icon.vue'
import DropdownSelect from './DropdownSelect.vue'
import DateSelect from './DateSelect.vue'
import TimeSelect from './TimeSelect.vue'
import MarkdownContent from './MarkdownContent.vue'

// One tile for both: the entry shows itself, and a click into a field turns
// the very same tile into the editor — the way Jira handles an issue.
// The inputs carry no frame; only on hover does it show that the entry can
// be edited.
const props = defineProps({item: {type: Object, required: true}})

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
const recurrenceOptions = [
  ['', 'item.recurrence.none'], ['daily:1', 'item.recurrence.daily'], ['weekly:1', 'item.recurrence.weekly'],
  ['weekly:2', 'item.recurrence.weekly2'], ['weekly:4', 'item.recurrence.weekly4'],
  ['monthly_date', 'item.recurrence.monthly_date'], ['monthly_weekday', 'item.recurrence.monthly_weekday'],
]

const typeOptions = computed(() => types.map((value) => ({
  value,
  icon: typeIcons[value],
  label: t(`item.type.${value}`)
})))
const priorityOptions = computed(() => priorities.map((value) => ({
  value,
  icon: priorityIcons[value],
  label: value ? t(`item.priority.${value}`) : t('item.priority.none'),
})))
const recurrenceOptionsList = computed(() => recurrenceOptions.map(([value, key]) => ({
  value,
  icon: recurrenceIcons[value] || 'refresh',
  label: t(key)
})))

const editing = ref(false)
const notesEditing = ref(false)
const saving = ref(false)
const archiving = ref(false)
const keepDuration = ref(false)
const titleField = ref(null)
const notesField = ref(null)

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
const formIsAppointment = computed(() => form.type === 'APPOINTMENT')
// Tasks, ideas, goals and notes pick from the category list; a shopping
// item's list name and an appointment's category stay free text.
const CATEGORISED = ['TASK', 'IDEA', 'GOAL', 'NOTE']
const NEW_CATEGORY = '\u0000new'
const formIsCategorised = computed(() => CATEGORISED.includes(form.type))
const newCategory = ref('')
// Switching to a type with a free category must not carry the "new
// category" marker along into the text field.
watch(() => form.type, () => {
  if (!formIsCategorised.value && form.category === NEW_CATEGORY) form.category = ''
})
const categoryOptions = computed(() => {
  const names = [...store.categories]
  // A category from elsewhere (an Android import) stays selectable, so
  // opening the entry does not throw it away.
  const current = (props.item?.category || '').trim()
  if (current && !names.includes(current)) names.push(current)
  return [
    {value: '', label: t('taxonomy.category.none')},
    ...names.map(name => ({value: name, label: name, deletable: store.categories.includes(name)})),
    {value: NEW_CATEGORY, label: t('item.category.new')},
  ]
})

async function removeCategory(name) {
  if (!confirm(t('category.delete.confirm', {name}))) return
  try {
    await deleteCategory(name)
  } catch (error) {
    notify(error.message, 'error')
    return
  }
  if (form.category === name) form.category = ''
  notify(t('category.deleted', {name}))
}
// One date of a series, opened from the calendar with "only this date": the
// form shows that date, and saving changes it alone, not the series.
const occurrence = computed(() => store.editor?.occurrence || null)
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
  newCategory.value = ''
  form.tags = (item.tags || []).join(', ')
  form.due_date = item.due_at ? String(item.due_at).slice(0, 10) : ''
  form.due_time = item.due_at ? String(item.due_at).slice(11, 16) : ''
  form.end_date = item.end_at ? String(item.end_at).slice(0, 10) : ''
  form.end_time = item.end_at ? String(item.end_at).slice(11, 16) : ''
  form.priority = item.priority || ''
  form.recurrence = item.recurrence || ''
  const single = occurrence.value
  if (single) {
    form.due_date = single.due_at ? String(single.due_at).slice(0, 10) : ''
    form.due_time = single.due_at ? String(single.due_at).slice(11, 16) : ''
    form.end_date = single.end_at ? String(single.end_at).slice(0, 10) : ''
    form.end_time = single.end_at ? String(single.end_at).slice(11, 16) : ''
  }
  const start = form.due_date ? new Date(moment(form.due_date, form.due_time)) : null
  const end = form.end_date ? new Date(moment(form.end_date, form.end_time)) : null
  originalDuration = start && end ? end.getTime() - start.getTime() : 0
  keepDuration.value = originalDuration > 0
}

// The backend is the source of truth — the list may carry an older copy.
// Refetch on first mount and whenever the rest of the view reloads.
async function refresh() {
  if (!props.item?.id) return
  try {
    const fresh = await api(`/api/items/${props.item.id}`)
    // The editor holds the entry — the fresh copy replaces the old one.
    if (store.editor?.open) store.editor.item = fresh
  } catch (_) { /* detail just shows whatever it has */
  }
}

onMounted(async () => {
  fillForm(props.item)
  refresh()
  loadCategories().catch(() => {
  })  // without the list the field still shows the entry's own category
})
watch(() => store.dataTick, refresh)
// Two sources, compared one by one: a getter returning a fresh array would
// count as changed on every new copy of the item — and refresh() delivers one,
// which ended the edit mode and refetched in an endless loop.
watch([() => props.item?.id, () => occurrence.value?.occurrence_at], async () => {
  editing.value = false
  notesEditing.value = false
  fillForm(props.item)
  refresh()
})
// A new copy of the item (after saving) fills the fields — but never while
// the user is typing.
watch(() => props.item, (item) => {
  if (!editing.value) fillForm(item)
}, {deep: true})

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
  if (event.key !== 'Escape' || !store.editor?.open) return
  event.preventDefault()
  if (editing.value) cancel()
  else closeEditor()
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onUnmounted(() => window.removeEventListener('keydown', onKeydown))

function startEdit() {
  if (editing.value) return
  fillForm(props.item)
  editing.value = true
}

function startEditFromText(event) {
  if (hasTextSelection(event) || isLinkClick(event)) return
  if (!editing.value) fillForm(props.item)
  editing.value = true
  notesEditing.value = true
  nextTick(() => notesField.value?.focus())
}

function cancel() {
  editing.value = false
  notesEditing.value = false
  fillForm(props.item)
}

async function save() {
  if (saving.value) return
  if (!form.title.trim()) {
    notify(t('item.title.required'), 'error');
    return
  }
  let category = form.category.trim() || null
  if (formIsCategorised.value && form.category === NEW_CATEGORY) {
    if (!newCategory.value.trim()) {
      notify(t('item.category.new.required'), 'error')
      return
    }
    try {
      category = await addCategory(newCategory.value)
    } catch (error) {
      notify(error.message, 'error')
      return
    }
    form.category = category
    newCategory.value = ''
  }
  const payload = {
    type: form.type,
    title: form.title.trim(),
    notes: form.notes.trim() || null,
    category,
    tags: form.tags.split(',').map(tag => tag.trim()).filter(Boolean),
    due_at: moment(form.due_date, form.due_time),
    end_at: formIsAppointment.value ? moment(form.end_date, form.end_time) : null,
    priority: form.priority || null,
    recurrence: formIsAppointment.value && !occurrence.value ? (form.recurrence || null) : null,
  }
  if (payload.due_at && payload.end_at && new Date(payload.end_at) <= new Date(payload.due_at)) {
    notify(t('item.end.invalid'), 'error');
    return
  }
  saving.value = true
  try {
    const saved = occurrence.value
        ? await api(`/api/items/${props.item.id}/occurrence`, {
          method: 'POST',
          body: JSON.stringify({...payload, occurrence_at: occurrence.value.occurrence_at})
        })
        : await api(`/api/items/${props.item.id}`, {method: 'PATCH', body: JSON.stringify(payload)})
    editing.value = false
    notesEditing.value = false
    notify(t('item.saved'), 'ok')
    await updateCounts()
    // A changed date of a series is an entry of its own from now on: the
    // editor carries on with it, not with the series.
    if (occurrence.value && saved?.id) {
      await openEditor(saved)
      refreshCurrent()
    }
    // A changed type moves the entry: it now belongs to another list.
    else if (payload.type !== props.item.type) showItemIn(payload.type, saved?.id ?? props.item.id)
    else {
      await refresh();
      refreshCurrent()
    }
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
    await api(`/api/items/${props.item.id}/archive`, {method: 'POST'})
    closeEditor()
    notify(t('item.archived'), 'ok')
    await updateCounts()
    refreshCurrent()
  } catch (error) {
    notify(error.message, 'error')
  } finally {
    archiving.value = false
  }
}

async function convert() {
  await api(`/api/items/${props.item.id}/convert`, {method: 'POST'})
  closeEditor()
  updateCounts()
}

</script>

<template>
  <div :class="{ 'has-hint': occurrence }" class="item-detail">
    <button v-if="!occurrence" :aria-label="t('item.archive')" :data-tip="t('item.archive')"
            :disabled="archiving || saving"
            class="tip tip--right icon-pill-btn item-detail-archive" type="button" @click="archive">
      <span v-if="archiving" class="spinner"></span>
      <Icon v-else :size="18" name="archive"/>
    </button>

    <div v-if="occurrence" class="muted editor-hint">{{ t('recurrence.edit.single') }}</div>
    <div class="item-detail-title-row">
      <input
          ref="titleField"
          v-model="form.title"
          :class="{ done: item.done }"
          :placeholder="t('item.title')"
          class="item-detail-title-input"
          @click="startEdit"
          @focus="startEdit">
    </div>

    <!-- One row in both states: the controls are always there; focusing any
         of them starts the edit. Labels live in the tooltips only. -->
    <div class="editor-meta item-detail-meta" @focusin="startEdit">
      <span v-if="item.created_at" :data-tip="t('item.created', {date: dateTime(item.created_at)})"
            class="tip item-detail-meta-item item-detail-meta-created">
        <Icon :size="13" name="capture"/>{{ dateTime(item.created_at) }}
      </span>
      <div :data-tip="t('item.type')" class="tip editor-meta-field item-detail-meta-field item-detail-meta-field-type">
        <DropdownSelect v-model="form.type" :aria-label="t('item.type')" :options="typeOptions"/>
      </div>
      <div :data-tip="t('item.priority')" class="tip editor-meta-field item-detail-meta-field item-detail-meta-field-priority">
        <DropdownSelect v-model="form.priority" :aria-label="t('item.priority')" :options="priorityOptions"/>
      </div>
      <div :data-tip="t('item.due')" class="tip editor-meta-field item-detail-meta-field item-detail-meta-field-due">
        <span class="datetime-pair">
          <DateSelect v-model="form.due_date" :aria-label="t('item.date')" placeholder="—"/>
          <TimeSelect v-model="form.due_time" :aria-label="t('item.time')"/>
        </span>
      </div>
      <div v-if="formIsAppointment" :data-tip="t('item.end')"
           class="tip editor-meta-field item-detail-meta-field item-detail-meta-field-end">
        <span class="datetime-pair">
          <DateSelect v-model="form.end_date" :aria-label="t('item.date')" placeholder="—"/>
          <TimeSelect v-model="form.end_time" :aria-label="t('item.time')"/>
        </span>
      </div>
      <div v-if="formIsAppointment && !occurrence" :data-tip="t('item.recurrence')"
           class="tip editor-meta-field item-detail-meta-field item-detail-meta-field-recurrence">
        <DropdownSelect v-model="form.recurrence" :aria-label="t('item.recurrence')"
                        :options="recurrenceOptionsList"/>
      </div>
      <div :data-tip="t('item.category')"
           class="tip editor-meta-field item-detail-meta-field item-detail-meta-field-category">
        <template v-if="formIsCategorised">
          <DropdownSelect v-model="form.category" :aria-label="t('item.category')" :delete-label="t('category.delete')"
                          :options="categoryOptions" @delete="removeCategory"/>
          <input v-if="form.category === NEW_CATEGORY" v-model="newCategory" :aria-label="t('item.category.new')"
                 :placeholder="t('item.category.new.placeholder')" maxlength="200">
        </template>
        <input v-else v-model="form.category" :aria-label="t('item.category')">
      </div>
      <div :data-tip="t('item.tags.short')" class="tip editor-meta-field item-detail-meta-field item-detail-meta-field-tags">
        <input v-model="form.tags" :aria-label="t('item.tags')">
      </div>
    </div>

    <div v-if="notesEditing" class="editor-notes item-detail-notes" @focusin="startEdit">
      <textarea ref="notesField" v-model="form.notes" spellcheck="false" @keydown.esc="cancel"></textarea>
    </div>
    <div v-else class="editor-notes item-detail-notes item-detail-notes-view item-detail-editable"
         @click="startEditFromText">
      <MarkdownContent v-if="item.notes" :source="item.notes"/>
      <div v-else class="item-detail-empty-text">
        {{ item.type === 'NOTE' ? t('wiki.empty_note') : t('item.no_notes') }}
      </div>
    </div>

    <div v-if="editing" class="modal-actions item-detail-actions-row">
      <button :disabled="saving || archiving" class="btn secondary" @click="cancel">{{ t('action.cancel') }}</button>
      <button :disabled="saving || archiving" class="btn primary" @click="save">
        <span v-if="saving" class="spinner"></span>
        {{ t('action.save') }}
      </button>
    </div>
    <div v-else-if="isIdea" class="item-detail-foot">
      <button class="btn ghost small" @click="convert">
        <Icon :size="14" name="tasks"/>
        {{ t('ideas.to_task') }}
      </button>
    </div>
  </div>
</template>
