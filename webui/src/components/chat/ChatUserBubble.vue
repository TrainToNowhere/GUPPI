<script setup>
import {t} from '../../store'
import {dateTime, richText, timeOnly} from '../../format'
import {ICON_SIZE} from '../../icons'
import Icon from '../ui/Icon.vue'
import ContextBadge from './ContextBadge.vue'

// The user's side of a turn: what was typed, said or attached.
defineProps({capture: {type: Object, required: true}})
const emit = defineEmits(['copy', 'open-context'])

function clock(seconds) {
  const total = Math.max(0, Math.floor(seconds || 0))
  const h = Math.floor(total / 3600), m = Math.floor((total % 3600) / 60), s = total % 60
  return h ? `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}` : `${m}:${String(s).padStart(2, '0')}`
}
</script>

<template>
  <div class="turn turn--user">
    <div class="bubble">
      <div v-if="capture.audio_path">
        <div class="muted">{{ t('meeting.note') }} · {{ clock(capture.audio_seconds || 0) }}</div>
        <details>
          <summary class="muted">{{ t('meeting.transcript') }}</summary>
          <div class="bubble-copy" v-html="richText(capture.raw_text)"></div>
        </details>
      </div>
      <div v-else class="bubble-copy" v-html="richText(capture.raw_text)"></div>
      <div v-if="capture.context?.length" class="context-badges">
        <ContextBadge v-for="entry in capture.context" :key="entry.id" :entry="entry"
                      @open="emit('open-context', $event)"/>
      </div>
      <div class="bubble-footer">
        <div class="bubble-actions">
          <button v-if="capture.raw_text.trim()" :aria-label="t('chat.copy')" :data-tip="t('chat.copy')"
                  class="icon-btn tip tip--right" @click="emit('copy', capture.raw_text)">
            <Icon :size="ICON_SIZE.toolbar" name="copy"/>
          </button>
        </div>
        <span :data-tip="dateTime(capture.created_at)" class="bubble-time tip">{{ timeOnly(capture.created_at) }}</span>
      </div>
    </div>
  </div>
</template>
