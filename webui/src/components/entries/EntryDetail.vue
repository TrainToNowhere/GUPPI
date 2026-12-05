<script setup>
import {computed, nextTick, onMounted, onUnmounted, ref, watch} from 'vue'
import {refreshData, store, t, updateCounts} from '../../store'
import {notify} from '../../notify'
import {clearEditorGuard, closeEditor, setEditorGuard} from '../../editor'
import {loadCategories} from '../../categories'
import {api} from '../../api'
import {dateTime, isAtlassian} from '../../format'
import {hasTextSelection, isLinkClick} from '../../dom'
import {isoDate, isoTime} from '../../dates'
import {ICON_SIZE} from '../../icons'
import {priorityOptions, recurrenceOptions, statusOptions, typeOptions} from '../../entryMeta'
import {useEntryForm} from '../../composables/useEntryForm'
import Icon from '../ui/Icon.vue'
import DropdownSelect from '../ui/DropdownSelect.vue'
import DateSelect from '../ui/DateSelect.vue'
import TimeSelect from '../ui/TimeSelect.vue'
import MarkdownContent from '../ui/MarkdownContent.vue'
import CategoryField from './CategoryField.vue'
import PlanField from './PlanField.vue'

// One tile for both: the entry shows itself, and a click into a field turns
// the very same tile into the editor — the way Jira handles an issue.
// The inputs carry no frame; only on hover does it show that the entry can
// be edited.
// In the dialog the frame (EntryDialog) closes on Escape and offers "Done";
// in the detail pane of the entries page the tile carries its own save buttons.
const props = defineProps({
  item: {type: Object, required: true},
  dialog: {type: Boolean, default: false},
})

const typeOptionList = computed(typeOptions)
const priorityOptionList = computed(priorityOptions)
const statusOptionList = computed(statusOptions)

const editing = ref(false)
const notesEditing = ref(false)
const archiving = ref(false)
const titleField = ref(null)
const plans = ref([])
const statusBusy = ref(false)
const notesField = ref(null)

const {form, newCategory, occurrence, formIsAppointment, formCategoryKind, saving, fillForm, save} =
    useEntryForm(props, {editing, notesEditing, refresh})
const recurrenceOptionList = computed(() => recurrenceOptions(form.recurrence))

const isIdea = computed(() => props.item?.type === 'IDEA')
const status = computed(() => props.item?.archived_at ? 'archived' : props.item?.done ? 'done' : 'open')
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

// The notes grow with their text too, and never below the height the rendered
// view had: clicked into, the dialog kept collapsing to a few rows (GUPPI entry 1429).
const notesView = ref(null)
let notesViewHeight = 0

function fitNotes() {
  nextTick(() => {
    const field = notesField.value
    if (!field) return
    field.style.height = 'auto'
    field.style.height = `${Math.max(field.scrollHeight, notesViewHeight)}px`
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
  // The text area inside the box: the view's height less the box's padding.
  const view = notesView.value
  notesViewHeight = view ? view.clientHeight - parseFloat(getComputedStyle(view).paddingTop)
      - parseFloat(getComputedStyle(view).paddingBottom) : 0
  editing.value = true
  notesEditing.value = true
  fitNotes()
  nextTick(() => notesField.value?.focus())
}

function cancel() {
  editing.value = false
  notesEditing.value = false
  fillForm(props.item)
}

// "Done" in the dialog and the pane's close button: save what is pending, then close.
async function finish() {
  if (editing.value && !(await save())) return
  closeEditor()
}

// Status and project act on the entry at once, without the save buttons.
async function afterAction() {
  await updateCounts()
  await refresh()
  refreshData()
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
    form.due_date = isoDate(saved?.due_at)
    form.due_time = isoTime(saved?.due_at)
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
    refreshData()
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
  <div :class="{ 'entry-detail--dialog': dialog }" class="entry-detail">
    <!-- Top right of the pane: archive, and close — on the phone the pane fills the screen and had no way out but
         the back key (task 1638). Close saves what was typed, then closes. -->
    <div v-if="!dialog" class="entry-detail-actions">
      <button v-if="!occurrence && status !== 'archived'" :aria-label="t('item.archive')"
              :data-tip="t('item.archive')" :disabled="archiving || saving"
              class="tip icon-btn icon-btn--toolbar" type="button" @click="archive">
        <span v-if="archiving" class="spinner"></span>
        <Icon v-else :size="ICON_SIZE.toolbar" name="archive"/>
      </button>
      <button :aria-label="t('action.close')" :data-tip="t('action.close')" :disabled="saving"
              class="tip tip--right icon-btn icon-btn--toolbar entry-detail-close" type="button" @click="finish">
        <Icon :size="ICON_SIZE.toolbar" name="x"/>
      </button>
    </div>

    <div v-if="occurrence" class="muted editor-hint">{{ t('recurrence.edit.single') }}</div>
    <!-- A mirror's title, time and text come from its source at every sync; an edit there
         is overwritten within minutes, while category and tags stay (E116). -->
    <div v-if="item.external_source" class="muted editor-hint">{{
        isAtlassian(item) ? t('sync.mirror.atlassian') : t('sync.mirror.calendar')
      }}
    </div>
    <textarea
        ref="titleField"
        v-model="form.title"
        :class="{ 'is-done': item.done }"
        :placeholder="t('item.title')"
        class="entry-detail-title"
        rows="1"
        @focus="startEdit"
        @input="fitTitle"
        @keydown.enter.prevent></textarea>

    <div class="entry-detail-fields" @focusin="startEdit">
      <div class="field">
        <span class="field-label">{{ t('item.type') }}</span>
        <DropdownSelect v-model="form.type" :aria-label="t('item.type')" :options="typeOptionList"/>
      </div>
      <div class="field" @focusin.stop>
        <span class="field-label">{{ t('item.status') }}</span>
        <DropdownSelect :aria-label="t('item.status')" :disabled="statusBusy" :model-value="status"
                        :options="statusOptionList" @update:model-value="setStatus"/>
      </div>
      <div class="field">
        <span class="field-label">{{ t('item.priority') }}</span>
        <DropdownSelect v-model="form.priority" :aria-label="t('item.priority')" :options="priorityOptionList"/>
      </div>
      <CategoryField v-model="form.category" v-model:new-name="newCategory" :kind="formCategoryKind || ''"
                     :current="item?.category || ''"/>
      <!-- An appointment begins and ends; a task is due (lived in, E64: "Fällig" next to "Ende"). -->
      <div class="field">
        <span class="field-label">{{ t(formIsAppointment ? 'item.start' : 'item.due') }}</span>
        <DateSelect v-model="form.due_date" :aria-label="t(formIsAppointment ? 'item.start' : 'item.due')"
                    placeholder="—"/>
      </div>
      <!-- Whole days hide the times: a vacation has a first and a last day, no clock. -->
      <div v-if="formIsAppointment" class="field">
        <span class="field-label">{{ t('item.all_day') }}</span>
        <label class="all-day-toggle">
          <input v-model="form.all_day" class="checkbox" type="checkbox">
          {{ t('item.all_day.hint') }}
        </label>
      </div>
      <div v-if="!(formIsAppointment && form.all_day)" class="field">
        <span class="field-label">{{ t('item.time') }}</span>
        <TimeSelect v-model="form.due_time" :aria-label="t('item.time')"/>
      </div>
      <template v-if="formIsAppointment">
        <div class="field">
          <span class="field-label">{{ t(form.all_day ? 'item.end.last_day' : 'item.end') }}</span>
          <DateSelect v-model="form.end_date" :aria-label="t(form.all_day ? 'item.end.last_day' : 'item.end')"
                      placeholder="—"/>
        </div>
        <div v-if="!form.all_day" class="field">
          <span class="field-label">{{ t('item.end.time') }}</span>
          <TimeSelect v-model="form.end_time" :aria-label="t('item.end.time')"/>
        </div>
        <div v-if="!occurrence" class="field">
          <span class="field-label">{{ t('item.recurrence') }}</span>
          <DropdownSelect v-model="form.recurrence" :aria-label="t('item.recurrence')"
                          :options="recurrenceOptionList"/>
        </div>
      </template>
      <PlanField :item="item" :plans="plans" @select="setProject"/>
      <label class="field">
        <span class="field-label">{{ t('item.tags.short') }}</span>
        <input v-model="form.tags" :aria-label="t('item.tags')" :placeholder="t('item.tags.placeholder')"
               class="field-input">
      </label>
    </div>

    <!-- Written by the app from the notes (task 1536), so marked as such; hidden while the notes are edited. After an
         edit the last one stays and says so, until the app writes a new one (task 1671). -->
    <div v-if="item.summary && !notesEditing" :class="{ 'is-stale': item.summary_stale }" class="entry-detail-summary">
      <span class="kicker">{{ t('item.summary') }}</span>
      <p>{{ item.summary }}</p>
      <span v-if="item.summary_stale" class="summary-stale">{{ t('item.summary.stale') }}</span>
    </div>
    <div v-if="notesEditing" class="entry-detail-notes">
      <textarea ref="notesField" v-model="form.notes" spellcheck="false" @input="fitNotes"></textarea>
    </div>
    <div v-else ref="notesView" class="entry-detail-notes entry-detail-notes-view" @click="startEditFromText">
      <MarkdownContent v-if="item.notes" :source="item.notes"/>
      <div v-else class="entry-detail-empty-text">
        {{ item.type === 'NOTE' ? t('wiki.empty_note') : t('item.no_notes') }}
      </div>
    </div>

    <div class="entry-detail-stamps">
      {{ t('item.timestamps', {created: dateTime(item.created_at), touched: dateTime(item.updated_at)}) }}
    </div>

    <div v-if="editing && !dialog" class="modal-actions entry-detail-actions-row">
      <button :disabled="saving || archiving" class="btn btn--outlined" type="button" @click="cancel">
        {{ t('action.cancel') }}
      </button>
      <button :disabled="saving || archiving" class="btn btn--primary" type="button" @click="save">
        <span v-if="saving" class="spinner"></span>
        {{ t('action.save') }}
      </button>
    </div>
    <div v-if="isIdea" class="entry-detail-foot">
      <button :disabled="converting" class="btn btn--outlined" type="button" @click="convert">
        <Icon :size="ICON_SIZE.button" name="tasks"/>
        {{ t('ideas.to_task') }}
      </button>
    </div>
  </div>
</template>
