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
      <!-- A recording says what it is and how long it ran. A dictation shows
           what was said, like typed text; a meeting's transcript is long and
           folds away, and unfolded it scrolls inside the bubble (GUPPI entry 1409).
           The length marks a recording, not the file: the daily sweep deletes
           the file, and a dictation never keeps one. -->
      <div v-if="capture.audio_path || capture.audio_seconds != null" class="bubble-recording">
        <div class="bubble-recording-head">
          <Icon :size="ICON_SIZE.row" name="mic"/>
          {{ t(capture.mode === 'MEETING' ? 'meeting.note' : 'voice.note') }} · {{ clock(capture.audio_seconds || 0) }}
        </div>
        <!-- The recording itself, while its file is kept: GET /api/chat/audio was served all along, but no
             view played it — an interrupted transcription promised "the recording still plays" (2026-12-03). -->
        <audio v-if="capture.audio_path" :src="`/api/chat/audio/${capture.id}`" class="bubble-audio" controls
               preload="none"></audio>
        <details v-if="capture.mode === 'MEETING'">
          <summary class="muted">{{ t('meeting.transcript') }}</summary>
          <div class="bubble-copy bubble-transcript" v-html="richText(capture.raw_text)"></div>
        </details>
        <div v-else-if="capture.raw_text.trim()" class="bubble-copy" v-html="richText(capture.raw_text)"></div>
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
