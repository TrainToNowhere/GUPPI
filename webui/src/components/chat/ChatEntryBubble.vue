<script setup>
import {nextTick, ref} from 'vue'
import {t} from '../../store'
import {typeClass, typeIcon} from '../../nav'
import {dateTime, dueLabel, timeOnly} from '../../format'
import {isoTime} from '../../dates'
import {spanFromItem} from '../../wholeDays'
import {hasTextSelection, isInteractiveTarget} from '../../dom'
import {ICON_SIZE} from '../../icons'
import Icon from '../ui/Icon.vue'

// One bubble per entry an answer created: the entry itself, its own buttons and
// its time, and only as wide as it needs to be. `removable` shows the undo that
// removes just this entry from the answer `messageId`.
const props = defineProps({
  entry: {type: Object, required: true},
  messageId: {type: [String, Number], default: null},
  time: {type: String, default: ''},
  removable: {type: Boolean, default: false},
})
const emit = defineEmits(['open', 'copy', 'remove-entry', 'rename'])

// The name the entry has now: the answer recorded the model's title, and a
// rename since (here or in the editor) is what the entry is called.
const title = () => props.entry.title_now || props.entry.title

// Renaming in place: of the long dictated notes, more than half were renamed
// by hand (E50) — the name is the user's, so changing it should not need the
// editor. Enter or leaving the field saves, Escape keeps the old name.
const editing = ref(false)
const draft = ref('')
const field = ref(null)

async function startRename() {
  draft.value = title()
  editing.value = true
  await nextTick()
  field.value?.focus()
  field.value?.select()
}

function finishRename(save) {
  if (!editing.value) return
  editing.value = false
  const text = draft.value.trim()
  if (save && text && text !== title()) emit('rename', {itemId: props.entry.id, title: text})
}

// When the entry was understood to be due — the point of looking at the
// bubble after a capture. Recorded with the answer (pipeline summary), so it
// says what was understood then; older answers carry none.
// With its end since E142: "So., 4. Oktober – Fr., 8. Oktober · ganztägig", "Do., 19. November · 15:00–18:00".
function when(entry) {
  if (!entry.due_at) return ''
  const span = spanFromItem(entry)
  if (span.all_day) {
    const days = span.end_date ? `${dueLabel(span.due_date)} – ${dueLabel(span.end_date)}` : dueLabel(span.due_date)
    return `${days} · ${t('appointments.all_day')}`
  }
  const time = isoTime(entry.due_at)
  const start = time && time !== '00:00' ? timeOnly(entry.due_at) : ''
  if (!entry.end_at) return [dueLabel(entry.due_at), start].filter(Boolean).join(' · ')
  const end = span.end_date === span.due_date ? timeOnly(entry.end_at) : `${dueLabel(entry.end_at)} ${timeOnly(entry.end_at)}`
  return `${dueLabel(entry.due_at)} · ${start || timeOnly(entry.due_at)}–${end}`
}

// Clicking a created entry's bubble opens it; the footer buttons stop the
// click themselves.
function onEntryClick(event) {
  if (hasTextSelection(event)) return
  if (isInteractiveTarget(event)) return
  emit('open', props.entry.id)
}
</script>

<template>
  <div class="turn">
    <div class="bubble bubble-entry" @click="onEntryClick">
      <div class="bubble-entry-body">
        <span :aria-label="t(`item.type.${entry.type}`)" :class="`icon-ring--${typeClass(entry.type)}`"
              :data-tip="t(`item.type.${entry.type}`)" class="bubble-entry-icon icon-ring tip" role="img">
          <Icon :name="typeIcon(entry.type)" :size="ICON_SIZE.control"/>
        </span>
        <span class="bubble-entry-text">
          <input v-if="editing" ref="field" v-model="draft" :aria-label="t('chat.entry.rename')"
                 class="field-input bubble-entry-field" maxlength="500" type="text"
                 @blur="finishRename(true)" @keydown.enter.prevent="!$event.isComposing && finishRename(true)"
                 @keydown.esc.prevent.stop="finishRename(false)">
          <span v-else class="bubble-entry-title">{{ title() }}</span>
          <span v-if="when(entry)" class="bubble-entry-when">{{ when(entry) }}</span>
        </span>
      </div>
      <div class="bubble-footer">
        <div class="bubble-actions">
          <button :aria-label="t('chat.context.open')" :data-tip="t('chat.context.open')" class="icon-btn tip"
                  @click.stop="emit('open', entry.id)">
            <Icon :size="ICON_SIZE.toolbar" name="eye"/>
          </button>
          <button :aria-label="t('chat.entry.rename')" :data-tip="t('chat.entry.rename')" class="icon-btn tip"
                  @click.stop="startRename">
            <Icon :size="ICON_SIZE.toolbar" name="edit"/>
          </button>
          <button :aria-label="t('chat.copy')" :data-tip="t('chat.copy')" class="icon-btn tip"
                  @click.stop="emit('copy', title())">
            <Icon :size="ICON_SIZE.toolbar" name="copy"/>
          </button>
          <button v-if="removable" :aria-label="t('action.undo')" :data-tip="t('action.undo')"
                  class="icon-btn tip" @click.stop="emit('remove-entry', {messageId, itemId: entry.id})">
            <Icon :size="ICON_SIZE.toolbar" name="undo"/>
          </button>
        </div>
        <span :data-tip="t('chat.captured_at', {time: dateTime(time)})" class="bubble-time tip">{{
            timeOnly(time)
          }}</span>
      </div>
    </div>
  </div>
</template>
