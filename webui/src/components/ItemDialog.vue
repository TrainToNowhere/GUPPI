<script setup>
import { computed, reactive, ref } from 'vue'
import { store, t, closeDialog, notify, updateCounts, refreshCurrent, showItemIn } from '../store'
import { api } from '../api'
import Icon from './Icon.vue'
import DropdownSelect from './DropdownSelect.vue'

defineProps({ inline: Boolean })
const item = store.dialog?.item || null
const editing = Boolean(item)
const types = ['TASK', 'IDEA', 'GOAL', 'SHOPPING_ITEM', 'NOTE', 'APPOINTMENT']
const priorities = ['', 'LOW', 'MEDIUM', 'HIGH']
const typeIcons = { TASK: 'tasks', IDEA: 'ideas', GOAL: 'goals', SHOPPING_ITEM: 'shopping', NOTE: 'wiki', APPOINTMENT: 'appointments' }
const priorityIcons = { '': 'priorityNone', LOW: 'priorityLow', MEDIUM: 'priorityMedium', HIGH: 'priorityHigh' }
const priorityOptions = computed(() => priorities.map((value) => ({
  value,
  icon: priorityIcons[value],
  label: value ? t(`item.priority.${value}`) : t('item.priority.none'),
})))
const typeOptions = computed(() => types.map((value) => ({ value, icon: typeIcons[value], label: t(`item.type.${value}`) })))
const form = reactive({
  type: item?.type || store.dialog?.defaultType || 'TASK',
  title: item?.title || '',
  notes: item?.notes || '',
  category: item?.category || '',
  tags: (item?.tags || []).join(', '),
  due_date: item?.due_at ? String(item.due_at).slice(0, 10) : '',
  due_time: item?.due_at ? String(item.due_at).slice(11, 16) : '',
  end_date: item?.end_at ? String(item.end_at).slice(0, 10) : '',
  end_time: item?.end_at ? String(item.end_at).slice(11, 16) : '',
  priority: item?.priority || '',
})
const saving = ref(false)
const archiving = ref(false)
const undoing = ref(false)
const undoMessageId = computed(() => store.dialog?.undoMessageId || null)

function moment(date, time) {
  return date ? `${date}T${time || '00:00'}` : null
}

function clearDue() {
  form.due_date = ''
  form.due_time = ''
}
function clearEnd() {
  form.end_date = ''
  form.end_time = ''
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
    end_at: form.type === 'APPOINTMENT' ? moment(form.end_date, form.end_time) : null,
    priority: form.priority || null,
  }
  saving.value = true
  try {
    let saved = null
    if (editing) saved = await api(`/api/items/${item.id}`, { method: 'PATCH', body: JSON.stringify(payload) })
    else saved = await api('/api/items', { method: 'POST', body: JSON.stringify(payload) })
    closeDialog(); notify(t('item.saved'), 'ok'); await updateCounts()
    // A changed type moves the entry: it now belongs to another list.
    if (editing && form.type !== item.type) showItemIn(form.type, saved?.id ?? item?.id)
    else refreshCurrent()
  } catch (error) { notify(error.message, 'error') }
  finally { saving.value = false }
}
async function archive() {
  if (archiving.value) return
  archiving.value = true
  try {
    await api(`/api/items/${item.id}/archive`, { method: 'POST' })
    closeDialog(); notify(t('item.archived'), 'ok'); await updateCounts(); refreshCurrent()
  } catch (error) { notify(error.message, 'error') }
  finally { archiving.value = false }
}
async function undoMeetingSave() {
  if (!undoMessageId.value || undoing.value) return
  undoing.value = true
  try {
    await api(`/api/chat/message/${undoMessageId.value}/undo`, { method: 'POST' })
    closeDialog(); notify(t('meeting.undo.done'), 'ok'); await updateCounts(); refreshCurrent()
  } catch (error) { notify(error.message, 'error') }
  finally { undoing.value = false }
}
</script>

<template>
  <!-- Der Editor in der rechten Spalte. Er folgt dem Stil der Textanzeige:
       Titel oben, Meta-Zeile darunter, Text unten. -->
  <div v-if="inline" class="item-editor">
    <div class="modal item-editor-panel editor-panel">
      <div v-if="undoMessageId" class="meeting-save-banner">
        <span>{{ t('meeting.auto_saved') }}</span>
        <button class="btn ghost small" :disabled="undoing || saving || archiving" @click="undoMeetingSave">
          <span v-if="undoing" class="spinner"></span>
          {{ t('action.undo') }}
        </button>
      </div>
      <div class="editor-title-row">
        <input class="editor-title" v-model="form.title" :placeholder="t('item.title')" autofocus>
        <button class="icon-pill-btn" :title="t('action.close')" :aria-label="t('action.close')" @click="closeDialog">
          <Icon name="x" :size="16" />
        </button>
      </div>
      <div class="editor-meta">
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
        <div class="editor-meta-field">
          <span class="editor-meta-label">{{ t('item.category') }}</span>
          <input v-model="form.category" :aria-label="t('item.category')">
        </div>
        <div class="editor-meta-field">
          <span class="editor-meta-label">{{ t('item.tags.short') }}</span>
          <input v-model="form.tags" :placeholder="t('item.tags.hint')" :aria-label="t('item.tags')">
        </div>
      </div>
      <div class="editor-notes">
        <div class="editor-label">{{ t('item.notes') }}</div>
        <textarea v-model="form.notes" spellcheck="false"></textarea>
      </div>
      <div class="modal-actions">
        <button v-if="editing" class="btn ghost" :disabled="archiving || saving || undoing" @click="archive">
          <span v-if="archiving" class="spinner"></span>
          {{ t('item.archive') }}
        </button>
        <button class="btn secondary" :disabled="saving || archiving || undoing" @click="closeDialog">{{ t('action.cancel') }}</button>
        <button class="btn primary" :disabled="saving || archiving || undoing" @click="save">
          <span v-if="saving" class="spinner"></span>
          {{ t('action.save') }}
        </button>
      </div>
    </div>
  </div>

  <!-- Der Editor als eigenes Fenster — Kalender und Übersicht nutzen ihn so. -->
  <div v-else class="modal-backdrop" @click.self="closeDialog()">
    <div class="modal">
      <button class="icon-btn modal-close" :title="t('action.close')" @click="closeDialog"><Icon name="x" :size="20" /></button>
      <h2>{{ editing ? t('item.edit') : t('item.new') }}</h2>
      <div v-if="undoMessageId" class="meeting-save-banner">
        <span>{{ t('meeting.auto_saved') }}</span>
        <button class="btn ghost small" :disabled="undoing || saving || archiving" @click="undoMeetingSave">
          <span v-if="undoing" class="spinner"></span>
          {{ t('action.undo') }}
        </button>
      </div>
      <div class="form-grid">
        <div class="editor-main">
          <div class="setting priority-field"><label>{{ t('item.priority') }}</label><DropdownSelect v-model="form.priority" :options="priorityOptions" /></div>
          <div class="setting type-field"><label>{{ t('item.type') }}</label><DropdownSelect v-model="form.type" :options="typeOptions" /></div>
          <div class="setting title-field"><label>{{ t('item.title') }}</label><input v-model="form.title" autofocus></div>
          <div class="setting notes-field"><label>{{ t('item.notes') }}</label><textarea v-model="form.notes"></textarea></div>
        </div>
        <div class="editor-fields">
          <div class="setting category-field"><label>{{ t('item.category') }}</label><input v-model="form.category"></div>
          <div class="setting tags-field"><label>{{ t('item.tags') }}</label><input v-model="form.tags"></div>
          <div v-if="form.type === 'APPOINTMENT'" class="setting span end-field"><label>{{ t('item.end') }}</label>
            <div class="datetime-pair">
              <input v-model="form.end_date" type="date" :aria-label="t('item.date')">
              <input v-model="form.end_time" type="time" :aria-label="t('item.time')">
              <button type="button" class="icon-btn field-clear" :title="t('item.end.clear')" :disabled="!form.end_date && !form.end_time" @click="clearEnd">
                <Icon name="x" :size="15" />
              </button>
            </div>
          </div>
          <div class="setting span due-field"><label>{{ t('item.due') }}</label>
            <div class="datetime-pair">
              <input v-model="form.due_date" type="date" :aria-label="t('item.date')">
              <input v-model="form.due_time" type="time" :aria-label="t('item.time')">
              <button type="button" class="icon-btn field-clear" :title="t('item.due.clear')" :disabled="!form.due_date && !form.due_time" @click="clearDue">
                <Icon name="x" :size="15" />
              </button>
            </div>
          </div>
        </div>
      </div>
      <div class="modal-actions">
        <button v-if="editing" class="btn ghost" :disabled="archiving || saving || undoing" @click="archive">
          <span v-if="archiving" class="spinner"></span>
          {{ t('item.archive') }}
        </button>
        <button class="btn secondary" :disabled="saving || archiving || undoing" @click="closeDialog">{{ t('action.cancel') }}</button>
        <button class="btn primary" :disabled="saving || archiving || undoing" @click="save">
          <span v-if="saving" class="spinner"></span>
          {{ t('action.save') }}
        </button>
      </div>
    </div>
  </div>
</template>
