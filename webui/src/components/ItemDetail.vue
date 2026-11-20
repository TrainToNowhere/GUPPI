<script setup>
import {computed, nextTick, onMounted, onUnmounted, reactive, ref, watch} from 'vue'
import {
  addCategory,
  clearEditorGuard,
  closeEditor,
  deleteCategory,
  loadCategories,
  notify,
  openEditor,
  refreshCurrent,
  setEditorGuard,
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
// In the dialog the frame (EditorDialog) closes on Escape and offers "Done";
// in the detail pane of the entries page the tile carries its own save buttons.
const props = defineProps({
  item: {type: Object, required: true},
  dialog: {type: Boolean, default: false},
})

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
const statuses = ['open', 'done', 'archived']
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
const statusOptions = computed(() => statuses.map((value) => ({value, label: t(`item.status.${value}`)})))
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
const plans = ref([])
const statusBusy = ref(false)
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
const status = computed(() => props.item?.archived_at ? 'archived' : props.item?.done ? 'done' : 'open')
// A plan root is the project itself; every other entry may sit under one.
const isPlan = computed(() => Boolean(props.item?.plan_kind))
const projectId = computed(() => props.item?.parent_id ?? '')
const projectKnown = computed(() => !projectId.value || plans.value.some((plan) => plan.id === projectId.value))
const projectOptions = computed(() => [
  {value: '', label: t('item.project.none')},
  ...plans.value.filter((plan) => plan.id !== props.item?.id).map((plan) => ({value: plan.id, label: plan.title})),
])
const rawInput = computed(() => typeof props.item?.raw_input === 'string' ? props.item.raw_input.trim() : '')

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

async function loadPlans() {
  try {
    plans.value = (await api('/api/plans')).plans || []
  } catch (_) { /* without the list the project field stays hidden */
  }
}

// The title grows with its text: one row until it wraps.
function fitTitle() {
  nextTick(() => {
    const field = titleField.value
    if (!field) return
    field.style.height = 'auto'
    field.style.height = `${field.scrollHeight}px`
  })
}

// The backend is the source of truth — the list may carry an older copy.
// Refetch on first mount and whenever the rest of the view reloads.
let refreshSeq = 0

async function refresh() {
  const id = props.item?.id
  if (!id) return
  const seq = ++refreshSeq
  try {
    const fresh = await api(`/api/items/${id}`)
    // The editor holds the entry — the fresh copy replaces the old one, but
    // only when it still holds that same entry and no newer fetch is under way
    // (the user may have opened another entry meanwhile).
    if (seq === refreshSeq && store.editor?.open && store.editor.item?.id === id) store.editor.item = fresh
  } catch (_) { /* detail just shows whatever it has */
  }
}

// Leaving the entry (another entry, another page) saves what is pending, like
// the dialog does. A failed save keeps the entry open.
async function mayLeave() {
  return !editing.value || await save()
}

onMounted(async () => {
  setEditorGuard(mayLeave)
  fillForm(props.item)
  refresh()
  loadCategories().catch(() => {
  })  // without the list the field still shows the entry's own category
  loadPlans()
  fitTitle()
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
  fitTitle()
})
// A new copy of the item (after saving) fills the fields — but never while
// the user is typing.
watch(() => props.item, (item) => {
  if (!editing.value) fillForm(item)
  fitTitle()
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

// A click into a field starts the edit mode. Escape steps back out of it by
// saving what was typed (never by discarding it; "Cancel" is the way to
// discard) — and out of the tile altogether when nothing is being edited.
function onKeydown(event) {
  if (props.dialog || event.key !== 'Escape' || event.defaultPrevented || !store.editor?.open) return
  event.preventDefault()
  if (editing.value) save()
  else closeEditor()
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onUnmounted(() => {
  window.removeEventListener('keydown', onKeydown)
  clearEditorGuard(mayLeave)
})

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
  if (saving.value) return false
  if (!form.title.trim()) {
    notify(t('item.title.required'), 'error');
    return false
  }
  let category = form.category.trim() || null
  if (formIsCategorised.value && form.category === NEW_CATEGORY) {
    if (!newCategory.value.trim()) {
      notify(t('item.category.new.required'), 'error')
      return false
    }
    try {
      category = await addCategory(newCategory.value)
    } catch (error) {
      notify(error.message, 'error')
      return false
    }
    form.category = category
    newCategory.value = ''
  }
  const payload = {
    type: form.type,
    title: form.title.trim(),
    notes: form.notes.trim() || null,
    category,
    tags: form.tags.split(',').map(tag => tag.trim().replace(/^#+/, '').trim()).filter(Boolean),
    due_at: moment(form.due_date, form.due_time),
    end_at: formIsAppointment.value ? moment(form.end_date, form.end_time) : null,
    priority: form.priority || null,
    recurrence: formIsAppointment.value && !occurrence.value ? (form.recurrence || null) : null,
  }
  if (payload.due_at && payload.end_at && new Date(payload.end_at) <= new Date(payload.due_at)) {
    notify(t('item.end.invalid'), 'error');
    return false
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
    return true
  } catch (error) {
    notify(error.message, 'error')
    return false
  } finally {
    saving.value = false
  }
}

// "Done" in the dialog: save what is pending, then close.
async function finish() {
  if (editing.value && !(await save())) return
  closeEditor()
}

// Status, project: these act on the entry at once, like archive did before.
async function afterAction() {
  await updateCounts()
  await refresh()
  refreshCurrent()
}

async function setStatus(value) {
  if (statusBusy.value || value === status.value) return
  statusBusy.value = true
  try {
    if (value === 'archived') {
      await api(`/api/items/${props.item.id}/archive`, {method: 'POST'})
      notify(t('item.archived'), 'ok')
    } else {
      if (status.value === 'archived') await api(`/api/items/${props.item.id}/restore`, {method: 'POST'})
      await api(`/api/items/${props.item.id}/done`, {method: 'POST', body: JSON.stringify({done: value === 'done'})})
    }
    await afterAction()
  } catch (error) {
    notify(error.message, 'error')
  } finally {
    statusBusy.value = false
  }
}

// Attaching schedules the entry in the plan: the new due date lands in the form.
async function setProject(value) {
  try {
    const saved = value === ''
        ? await api(`/api/items/${props.item.id}/detach`, {method: 'POST'})
        : await api(`/api/plans/${value}/attach`, {method: 'POST', body: JSON.stringify({item_id: props.item.id})})
    form.due_date = saved?.due_at ? String(saved.due_at).slice(0, 10) : ''
    form.due_time = saved?.due_at ? String(saved.due_at).slice(11, 16) : ''
    await afterAction()
  } catch (error) {
    notify(error.message, 'error')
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

defineExpose({archive, finish})

const converting = ref(false)

async function convert() {
  if (converting.value) return
  converting.value = true
  try {
    if (!(await mayLeave())) return
    await api(`/api/items/${props.item.id}/convert`, {method: 'POST'})
    closeEditor()
    updateCounts()
  } catch (error) {
    notify(error.message, 'error')
  } finally {
    converting.value = false
  }
}

</script>

<template>
  <div :class="{ 'has-hint': occurrence, 'item-detail--dialog': dialog }" class="item-detail">
    <button v-if="!occurrence && !dialog && status !== 'archived'" :aria-label="t('item.archive')"
            :data-tip="t('item.archive')" :disabled="archiving || saving"
            class="tip tip--right icon-btn icon-btn--toolbar item-detail-archive" type="button" @click="archive">
      <span v-if="archiving" class="spinner"></span>
      <Icon v-else :size="18" name="archive"/>
    </button>

    <div v-if="occurrence" class="muted editor-hint">{{ t('recurrence.edit.single') }}</div>
    <textarea
        ref="titleField"
        v-model="form.title"
        :class="{ done: item.done }"
        :placeholder="t('item.title')"
        class="item-detail-title"
        rows="1"
        @focus="startEdit"
        @input="fitTitle"
        @keydown.enter.prevent></textarea>

    <div class="item-detail-fields" @focusin="startEdit">
      <div class="field">
        <span class="field-label">{{ t('item.type') }}</span>
        <DropdownSelect v-model="form.type" :aria-label="t('item.type')" :options="typeOptions"/>
      </div>
      <div class="field" @focusin.stop>
        <span class="field-label">{{ t('item.status') }}</span>
        <DropdownSelect :aria-label="t('item.status')" :disabled="statusBusy" :model-value="status"
                        :options="statusOptions" @update:model-value="setStatus"/>
      </div>
      <div class="field">
        <span class="field-label">{{ t('item.priority') }}</span>
        <DropdownSelect v-model="form.priority" :aria-label="t('item.priority')" :options="priorityOptions"/>
      </div>
      <div class="field">
        <span class="field-label">{{ t('item.category') }}</span>
        <template v-if="formIsCategorised">
          <DropdownSelect v-model="form.category" :aria-label="t('item.category')" :delete-label="t('category.delete')"
                          :options="categoryOptions" @delete="removeCategory"/>
          <input v-if="form.category === NEW_CATEGORY" v-model="newCategory" :aria-label="t('item.category.new')"
                 :placeholder="t('item.category.new.placeholder')" class="field-input" maxlength="200">
        </template>
        <input v-else v-model="form.category" :aria-label="t('item.category')" class="field-input">
      </div>
      <div class="field">
        <span class="field-label">{{ t('item.due') }}</span>
        <DateSelect v-model="form.due_date" :aria-label="t('item.due')" placeholder="—"/>
      </div>
      <div class="field">
        <span class="field-label">{{ t('item.time') }}</span>
        <TimeSelect v-model="form.due_time" :aria-label="t('item.time')"/>
      </div>
      <template v-if="formIsAppointment">
        <div class="field">
          <span class="field-label">{{ t('item.end') }}</span>
          <DateSelect v-model="form.end_date" :aria-label="t('item.end')" placeholder="—"/>
        </div>
        <div class="field">
          <span class="field-label">{{ t('item.end.time') }}</span>
          <TimeSelect v-model="form.end_time" :aria-label="t('item.end.time')"/>
        </div>
        <div v-if="!occurrence" class="field">
          <span class="field-label">{{ t('item.recurrence') }}</span>
          <DropdownSelect v-model="form.recurrence" :aria-label="t('item.recurrence')"
                          :options="recurrenceOptionsList"/>
        </div>
      </template>
      <div v-if="!isPlan && projectKnown && plans.length" class="field" @focusin.stop>
        <span class="field-label">{{ t('item.project') }}</span>
        <DropdownSelect :aria-label="t('item.project')" :model-value="projectId" :options="projectOptions"
                        search @update:model-value="setProject"/>
      </div>
      <label class="field">
        <span class="field-label">{{ t('item.tags.short') }}</span>
        <input v-model="form.tags" :aria-label="t('item.tags')" :placeholder="t('item.tags.placeholder')"
               class="field-input">
      </label>
    </div>

    <div v-if="notesEditing" class="item-detail-notes">
      <textarea ref="notesField" v-model="form.notes" spellcheck="false"></textarea>
    </div>
    <div v-else class="item-detail-notes item-detail-notes-view" @click="startEditFromText">
      <MarkdownContent v-if="item.notes" :source="item.notes"/>
      <div v-else class="item-detail-empty-text">
        {{ item.type === 'NOTE' ? t('wiki.empty_note') : t('item.no_notes') }}
      </div>
    </div>

    <div v-if="rawInput" class="item-detail-raw">
      <span class="item-detail-raw-label">{{ t('item.raw_input') }}</span>
      <span class="item-detail-raw-text">„{{ rawInput }}“</span>
    </div>

    <div class="item-detail-stamps">
      {{ t('item.timestamps', {created: dateTime(item.created_at), touched: dateTime(item.updated_at)}) }}
    </div>

    <div v-if="editing && !dialog" class="modal-actions item-detail-actions-row">
      <button :disabled="saving || archiving" class="btn outlined" type="button" @click="cancel">
        {{ t('action.cancel') }}
      </button>
      <button :disabled="saving || archiving" class="btn primary" type="button" @click="save">
        <span v-if="saving" class="spinner"></span>
        {{ t('action.save') }}
      </button>
    </div>
    <div v-if="isIdea" class="item-detail-foot">
      <button :disabled="converting" class="btn outlined" type="button" @click="convert">
        <Icon :size="14" name="tasks"/>
        {{ t('ideas.to_task') }}
      </button>
    </div>
  </div>
</template>
