<script setup>
import {computed, reactive, ref} from 'vue'
import {closeDialog, notify, refreshCurrent, showItemIn, store, t, updateCounts} from '../store'
import {api} from '../api'
import Icon from './Icon.vue'
import DropdownSelect from './DropdownSelect.vue'
import DateSelect from './DateSelect.vue'
import TimeSelect from './TimeSelect.vue'

defineProps({inline: Boolean})
const item = store.dialog?.item || null
const editing = Boolean(item)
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
  if (!form.title.trim()) {
    notify(t('item.title.required'), 'error');
    return
  }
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
    if (editing) saved = await api(`/api/items/${item.id}`, {method: 'PATCH', body: JSON.stringify(payload)})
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
  <!-- The editor in the right column. It follows the style of the text view:
       title on top, meta line below, text at the bottom. -->
  <div v-if="inline" class="item-editor">
    <div class="modal item-editor-panel editor-panel">
      <div v-if="undoMessageId" class="meeting-save-banner">
        <span>{{ t('meeting.auto_saved') }}</span>
        <button :disabled="undoing || saving || archiving" class="btn ghost small" @click="undoMeetingSave">
          <span v-if="undoing" class="spinner"></span>
          {{ t('action.undo') }}
        </button>
      </div>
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
          <span class="editor-meta-label">{{ t('item.category') }}</span>
          <input v-model="form.category" :aria-label="t('item.category')">
        </div>
        <div class="editor-meta-field">
          <span class="editor-meta-label">{{ t('item.tags.short') }}</span>
          <input v-model="form.tags" :aria-label="t('item.tags')" :placeholder="t('item.tags.hint')">
        </div>
      </div>
      <div class="editor-notes">
        <div class="editor-label">{{ t('item.notes') }}</div>
        <textarea v-model="form.notes" spellcheck="false"></textarea>
      </div>
      <div class="modal-actions">
        <button v-if="editing" :disabled="archiving || saving || undoing" class="btn ghost" @click="archive">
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

  <!-- The editor as a separate window — calendar and overview use it this way. -->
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
          <div v-if="form.type === 'APPOINTMENT'" class="setting span end-field"><label>{{ t('item.end') }}</label>
            <div class="datetime-pair">
              <DateSelect v-model="form.end_date" :aria-label="t('item.date')"/>
              <TimeSelect v-model="form.end_time" :aria-label="t('item.time')"/>
              <button :disabled="!form.end_date && !form.end_time" :title="t('item.end.clear')" class="icon-btn field-clear"
                      type="button" @click="clearEnd">
                <Icon :size="15" name="x"/>
              </button>
            </div>
          </div>
          <div class="setting span due-field"><label>{{ t('item.due') }}</label>
            <div class="datetime-pair">
              <DateSelect v-model="form.due_date" :aria-label="t('item.date')"/>
              <TimeSelect v-model="form.due_time" :aria-label="t('item.time')"/>
              <button :disabled="!form.due_date && !form.due_time" :title="t('item.due.clear')" class="icon-btn field-clear"
                      type="button" @click="clearDue">
                <Icon :size="15" name="x"/>
              </button>
            </div>
          </div>
        </div>
      </div>
      <div class="modal-actions">
        <button v-if="editing" :disabled="archiving || saving || undoing" class="btn ghost" @click="archive">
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
