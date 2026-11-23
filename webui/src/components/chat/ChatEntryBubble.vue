<script setup>
import {t} from '../../store'
import {typeClass, typeIcon} from '../../nav'
import {dateTime, dueLabel, timeOnly} from '../../format'
import {isoTime} from '../../dates'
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
const emit = defineEmits(['open', 'copy', 'remove-entry'])

// When the entry was understood to be due — the point of looking at the
// bubble after a capture. Recorded with the answer (pipeline summary), so it
// says what was understood then; older answers carry none.
function when(entry) {
  if (!entry.due_at) return ''
  const time = isoTime(entry.due_at)
  return [dueLabel(entry.due_at), time && time !== '00:00' ? timeOnly(entry.due_at) : ''].filter(Boolean).join(' · ')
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
          <span class="bubble-entry-title">{{ entry.title }}</span>
          <span v-if="when(entry)" class="bubble-entry-when">{{ when(entry) }}</span>
        </span>
      </div>
      <div class="bubble-footer">
        <div class="bubble-actions">
          <button :aria-label="t('chat.context.open')" :data-tip="t('chat.context.open')" class="icon-btn tip"
                  @click.stop="emit('open', entry.id)">
            <Icon :size="ICON_SIZE.toolbar" name="eye"/>
          </button>
          <button :aria-label="t('chat.copy')" :data-tip="t('chat.copy')" class="icon-btn tip"
                  @click.stop="emit('copy', entry.title)">
            <Icon :size="ICON_SIZE.toolbar" name="copy"/>
          </button>
          <button v-if="removable" :aria-label="t('action.undo')" :data-tip="t('action.undo')"
                  class="icon-btn tip" @click.stop="emit('remove-entry', {messageId, itemId: entry.id})">
            <Icon :size="ICON_SIZE.toolbar" name="undo"/>
          </button>
        </div>
        <span :data-tip="t('chat.captured_at', {time: dateTime(time)})" class="bubble-time tip">{{ timeOnly(time) }}</span>
      </div>
    </div>
  </div>
</template>
