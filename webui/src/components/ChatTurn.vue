<script setup>
import {computed} from 'vue'
import {store, t} from '../store'
import {dateTime, dueLabel, hasTextSelection, richText, timeOnly} from '../format'
import Icon from './Icon.vue'
import MarkdownContent from './MarkdownContent.vue'

const props = defineProps({turn: {type: Object, required: true}})
const emit = defineEmits(['copy', 'delete', 'retry', 'undo', 'prompt', 'open'])
const capture = computed(() => props.turn.capture)
const message = computed(() => props.turn.message)
const summary = computed(() => message.value?.summary || {})
const meetingMeta = computed(() => {
  const meeting = summary.value.meeting || {}
  const tags = Array.isArray(meeting.tags) ? meeting.tags : []
  return [meeting.category, ...tags.map(tag => `#${tag}`)].filter(Boolean).join(' · ')
})
const canUndo = computed(() => Boolean(
    message.value &&
    !summary.value.undone &&
    !summary.value.imported &&
    (summary.value.meeting || summary.value.created?.length || summary.value.applied?.length)
))
// Capture and meeting answers are attached to an entry. Clicking anywhere on
// the answer (except links and controls) opens that entry in its list.
const entryId = computed(() => {
  if (!['CAPTURE', 'MEETING'].includes(capture.value.mode)) return null
  return summary.value.accepted_item_id ||
      summary.value.created?.[0]?.id ||
      summary.value.applied?.[0]?.item_id ||
      null
})

function onBubbleClick(event) {
  if (!entryId.value || hasTextSelection(event)) return
  if (event.target?.closest?.('a, button, input, textarea, select, summary, pre, code')) return
  emit('open', entryId.value)
}

function clock(seconds) {
  const total = Math.max(0, Math.floor(seconds || 0))
  const h = Math.floor(total / 3600), m = Math.floor((total % 3600) / 60), s = total % 60
  return h ? `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}` : `${m}:${String(s).padStart(2, '0')}`
}

function summaryText() {
  const parts = []
  if (summary.value.query) parts.push(`${t('chat.request')}:\n${summary.value.query}`)
  if (summary.value.answer) parts.push(summary.value.answer)
  if (summary.value.tasks?.items?.length) parts.push(summary.value.tasks.items.map((item, index) => `${index + 1}. ${item.title}`).join('\n'))
  if (summary.value.created?.length) parts.push(summary.value.created.map(entry => `• ${t(`item.type.${entry.type}`)}: ${entry.title}`).join('\n'))
  if (summary.value.applied?.length) parts.push(summary.value.applied.map(change => `• ${change.reason || change.action}`).join('\n'))
  if (summary.value.research?.answer) parts.push(summary.value.research.answer)
  return parts.join('\n\n')
}

function copyText() {
  if (summary.value.meeting) return `${summary.value.meeting.title || ''}\n\n${summary.value.meeting.text || ''}`
  return summaryText()
}
</script>

<template>
  <div class="turn user">
    <div class="bubble">
      <div v-if="capture.audio_path">
        <div class="muted">{{ t('meeting.note') }} · {{ clock(capture.audio_seconds || 0) }}</div>
        <details>
          <summary class="muted">{{ t('meeting.transcript') }}</summary>
          <div class="bubble-copy" v-html="richText(capture.raw_text)"></div>
        </details>
      </div>
      <div v-else class="bubble-copy" v-html="richText(capture.raw_text)"></div>
      <div class="bubble-footer">
        <div class="bubble-actions">
          <button v-if="capture.raw_text.trim()" :title="t('chat.copy')" class="icon-btn"
                  @click="emit('copy', capture.raw_text)">
            <Icon :size="17" name="copy"/>
          </button>
          <button :title="t('chat.delete')" class="icon-btn" @click="emit('delete', capture.id)">
            <Icon :size="17" name="trash"/>
          </button>
        </div>
        <span class="bubble-time" :title="dateTime(capture.created_at)">{{ timeOnly(capture.created_at) }}</span>
      </div>
    </div>
  </div>

  <div :class="{ failed: capture.status === 'FAILED' }" class="turn">
    <div :class="{ draft: summary.meeting, 'bubble-openable': entryId }" class="bubble" @click="onBubbleClick">
      <template v-if="capture.status === 'FAILED'">
        <div style="color:var(--error)">{{ t('chat.failed', {error: capture.error_message || '?'}) }}</div>
        <button v-if="capture.raw_text.trim()" class="btn ghost" @click="emit('retry', capture.id)">
          <Icon :size="16" name="refresh"/>
          {{ t('chat.retry') }}
        </button>
      </template>
      <template v-else-if="['PENDING','PROCESSING','TRANSCRIBING'].includes(capture.status)">
        <div style="display:flex;gap:6px;align-items:center"><span class="spinner"></span><span class="muted">{{
            capture.status === 'TRANSCRIBING' ? (capture.mode === 'MEETING' ? t('meeting.transcribing') : t('voice.transcribing')) : t('chat.processing')
          }}</span></div>
        <div class="streaming">{{ store.liveText }}</div>
      </template>
      <template v-else-if="summary.meeting && message">
        <div class="kicker">{{ summary.meeting_auto_saved ? t('meeting.saved') : t('meeting.draft') }}</div>
        <div class="meeting-readonly">
          <h3 class="meeting-title">{{ summary.meeting.title }}</h3>
          <div v-if="meetingMeta" class="meeting-meta">{{ meetingMeta }}</div>
          <MarkdownContent :source="summary.meeting.text"/>
        </div>
        <div v-if="summary.undone" class="muted">{{ t('chat.undone') }}</div>
      </template>
      <template v-else>
        <MarkdownContent v-if="summary.answer" :source="summary.answer"/>
        <!-- Die Anfrage hinter der Frage: sie steht in der Antwort und ist
             ausführbar — sie läuft gegen die Datenbank, nicht gegen ein Modell. -->
        <div v-if="summary.query" class="chat-request">
          <div class="kicker">{{ t('chat.request') }}</div>
          <code class="chat-request-clause">{{ summary.query }}</code>
          <div class="muted">{{ t('chat.request.count', {n: summary.query_count ?? 0}) }}</div>
        </div>
        <template v-if="summary.tasks">
          <div v-if="summary.tasks.shown" class="kicker">{{
              summary.tasks.shown === summary.tasks.total ? t('tasks.count.all', {n: summary.tasks.total}) : t('tasks.count.filtered', {
                shown: summary.tasks.shown,
                total: summary.tasks.total
              })
            }}
          </div>
          <div v-if="summary.tasks.items?.length" class="tasks-list">
            <div v-for="(item, index) in summary.tasks.items" :key="item.id" class="task-line">{{ index + 1 }}. <strong>{{
                item.title
              }}</strong> {{
                [item.due_at ? dueLabel(item.due_at) : '', item.priority ? t(`item.priority.${item.priority}`) : '', item.category || ''].filter(Boolean).join(' · ')
              }}
            </div>
          </div>
          <div v-else class="muted">{{ t('tasks.empty') }}</div>
          <button v-if="summary.tasks.prompt" class="btn ghost" @click="emit('prompt', summary.tasks.prompt)">
            <Icon :size="16" name="copy"/>
            {{ t('tasks.prompt') }}
          </button>
        </template>
        <template v-if="summary.created?.length">
          <div class="kicker">{{ t('chat.created') }}</div>
          <div v-for="entry in summary.created" :key="entry.id" class="task-line">• {{ t(`item.type.${entry.type}`) }}:
            {{ entry.title }}
          </div>
        </template>
        <template v-if="summary.applied?.length">
          <div class="kicker">{{ t('chat.applied') }}</div>
          <div v-for="(change, index) in summary.applied" :key="index" class="task-line">•
            {{ change.reason || change.action }}
          </div>
        </template>
        <!-- Die Recherche, die von selbst lief: das Ergebnis steht in den
             Notizen des Eintrags — und hier, damit man es nicht suchen muss. -->
        <template v-if="summary.research">
          <div class="kicker">{{ t('chat.research') }}</div>
          <div v-if="summary.research.query" class="muted">{{
              t('chat.research.query', {query: summary.research.query})
            }}
          </div>
          <MarkdownContent :source="summary.research.answer || ''"/>
          <div v-if="summary.research.sources?.length" class="research-sources">
            <span class="muted">{{ t('chat.research.sources') }}:</span>
            <a v-for="source in summary.research.sources" :key="source.url" :href="source.url" rel="noreferrer"
               target="_blank">{{ source.title }}</a>
          </div>
          <div class="muted">{{ t('chat.research.note', {title: summary.research.title || ''}) }}</div>
        </template>
        <template v-if="summary.unresolved?.length">
          <div class="kicker" style="color:var(--text-muted)">{{
              t('chat.unresolved', {n: summary.unresolved.length})
            }}
          </div>
          <div v-for="(reason, index) in summary.unresolved" :key="index" class="muted">• {{ reason }}</div>
        </template>
        <div v-if="summary.undone" class="muted">{{ t('chat.undone') }}</div>
        <div
            v-if="!summary.answer && !summary.tasks && !summary.created?.length && !summary.applied?.length && !summary.unresolved?.length && !summary.research"
            class="muted">{{ t('chat.noop') }}
        </div>
      </template>
      <div class="bubble-footer">
        <button v-if="canUndo" class="btn ghost small bubble-undo" @click="emit('undo', message.id)">
          <Icon :size="15" name="undo"/>
          {{ t('action.undo') }}
        </button>
        <div class="bubble-actions">
          <button v-if="copyText()" :title="t('chat.copy')" class="icon-btn" @click="emit('copy', copyText())">
            <Icon :size="17" name="copy"/>
          </button>
          <button :title="t('chat.delete')" class="icon-btn" @click="emit('delete', capture.id)">
            <Icon :size="17" name="trash"/>
          </button>
        </div>
        <span class="bubble-time"
              :title="dateTime(capture.processed_at || capture.created_at)">{{ timeOnly(capture.processed_at || capture.created_at) }}</span>
      </div>
    </div>
  </div>
</template>
