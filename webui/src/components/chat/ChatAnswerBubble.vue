<script setup>
// A line of `unresolved` is either the model's sentence worded as done
// ("Zahnarzttermin auf 10:00 verschoben.") — struck through, so it cannot read
// as a confirmation — or a bare fallback (search words, a count), which stays
// plain: a struck-through single word says nothing (review 2026-11-23).
function isSentence(text) {
  return String(text || '').trim().split(/\s+/).length >= 3
}

import {computed} from 'vue'
import {store, t} from '../../store'
import {dateTime, dueLabel, timeOnly} from '../../format'
import {hasTextSelection, isInteractiveTarget} from '../../dom'
import {isHttpUrl} from '../../markdown/linkify'
import {ICON_SIZE} from '../../icons'
import Icon from '../ui/Icon.vue'
import MarkdownContent from '../ui/MarkdownContent.vue'
import ChatFound from './ChatFound.vue'
import {openEditor} from '../../editor'

// The answer side of a turn: what the assistant said, found, changed or could
// not do. `created` are the entries it made (they stand as bubbles of their
// own; the answer only keeps their heading), `uncategorizedText` is the
// closing sentence about those that fit no category.
const props = defineProps({
  turn: {type: Object, required: true},
  created: {type: Array, required: true},
  uncategorizedText: {type: String, default: ''},
})
const emit = defineEmits(['copy', 'retry', 'undo', 'prompt', 'open'])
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
// Every entry this answer created gets a bubble of its own (ChatEntryBubble),
// so the answer bubble no longer opens the first of them.
const entryId = computed(() => {
  if (!['CAPTURE', 'MEETING'].includes(capture.value.mode)) return null
  return summary.value.accepted_item_id ||
      summary.value.applied?.[0]?.item_id ||
      null
})
const createdTime = computed(() => capture.value.processed_at || capture.value.created_at)

function onBubbleClick(event) {
  if (!entryId.value || hasTextSelection(event)) return
  if (isInteractiveTarget(event)) return
  emit('open', entryId.value)
}

function summaryText() {
  const parts = []
  if (summary.value.query) parts.push(`${t('chat.request')}:\n${summary.value.query}`)
  if (summary.value.answer) parts.push(summary.value.answer)
  if (summary.value.tasks?.items?.length) parts.push(summary.value.tasks.items.map((item, index) => `${index + 1}. ${item.title}`).join('\n'))
  if (summary.value.created?.length) parts.push(summary.value.created.map(entry => `• ${t(`item.type.${entry.type}`)}: ${entry.title}`).join('\n'))
  if (summary.value.applied?.length) parts.push(summary.value.applied.map(change => `• ${change.reason || change.action}`).join('\n'))
  if (summary.value.research?.answer) parts.push(summary.value.research.answer)
  if (props.uncategorizedText) parts.push(props.uncategorizedText)
  return parts.join('\n\n')
}

function copyText() {
  if (summary.value.meeting) return `${summary.value.meeting.title || ''}\n\n${summary.value.meeting.text || ''}`
  return summaryText()
}
</script>

<template>
  <div :class="{ 'is-failed': capture.status === 'FAILED' }" class="turn">
    <div :class="{ 'bubble--draft': summary.meeting, 'is-openable': entryId }" class="bubble" @click="onBubbleClick">
      <template v-if="capture.status === 'FAILED'">
        <div class="bubble-error">{{ t('chat.failed', {error: capture.error_message || '?'}) }}</div>
        <button v-if="capture.raw_text.trim()" class="btn btn--ghost" @click="emit('retry', capture.id)">
          <Icon :size="ICON_SIZE.button" name="refresh"/>
          {{ t('chat.retry') }}
        </button>
      </template>
      <template v-else-if="['PENDING','PROCESSING','TRANSCRIBING'].includes(capture.status)">
        <div class="bubble-status"><span class="spinner"></span><span class="muted">{{
            capture.status === 'TRANSCRIBING' ? (capture.mode === 'MEETING' ? t('meeting.transcribing') : t('voice.transcribing'))
                : capture.status === 'PENDING' && capture.error_message ? t('chat.waiting')
                    : capture.status === 'PENDING' && capture.ahead > 0 ? t('chat.queued', {n: capture.ahead}) : t('chat.processing')
          }}</span><span v-if="capture.status === 'TRANSCRIBING' && capture.progress != null" class="muted">{{
            Math.round(capture.progress * 100)
          }} %</span></div>
        <ChatFound v-if="store.liveFound && store.liveCaptureId === capture.id" :found="store.liveFound"/>
        <div class="is-streaming">{{ store.liveText }}</div>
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
        <ChatFound v-if="summary.found" :found="summary.found"/>
        <!-- The query behind the question: it is part of the answer and can be
             run — it runs against the database, not against a model. -->
        <div v-if="summary.query" class="chat-request">
          <div class="kicker">{{ t('chat.request') }}</div>
          <code class="chat-request-clause">{{ summary.query }}</code>
          <div v-if="summary.query_count != null" class="muted">{{
              t('chat.request.count', {n: summary.query_count})
            }}
          </div>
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
          <div v-else class="muted">{{
              summary.tasks.needle ? t('tasks.empty.topic', {needle: summary.tasks.needle}) : t('tasks.empty')
            }}
          </div>
          <button v-if="summary.tasks.prompt" class="btn btn--ghost" @click="emit('prompt', summary.tasks.prompt)">
            <Icon :size="ICON_SIZE.button" name="copy"/>
            {{ t('tasks.prompt') }}
          </button>
        </template>
        <!-- The entries themselves stand below as bubbles of their own; the
             answer keeps the heading that names them. -->
        <!-- Entries that waited for a cue this sentence names ("Wenn ich Herrn
             Kaya sehe, …"): the memory speaking up at the right moment. -->
        <template v-if="summary.cues?.length">
          <div class="kicker chat-cues">{{ t('chat.cues') }}</div>
          <button v-for="cue in summary.cues" :key="cue.id" class="chat-cue-line" type="button"
                  @click.stop="openEditor({id: cue.id})">
            • <strong>{{ cue.title }}</strong> <span class="muted">{{ t('chat.cues.when', {cue: cue.cue}) }}</span>
          </button>
        </template>
        <div v-if="created.length" class="kicker">{{ t('chat.created') }}</div>
        <template v-if="summary.applied?.length">
          <div class="kicker">{{ t('chat.applied') }}</div>
          <div v-for="(change, index) in summary.applied" :key="index" class="task-line">•
            {{ change.reason || change.action }}
          </div>
        </template>
        <!-- The research that ran on its own: the result is in the entry's
             notes — and here, so nobody has to look for it. -->
        <template v-if="summary.research">
          <div class="kicker">{{ t('chat.research') }}</div>
          <div v-if="summary.research.query" class="muted">{{
              t('chat.research.query', {query: summary.research.query})
            }}
          </div>
          <MarkdownContent :source="summary.research.answer || ''"/>
          <div v-if="summary.research.sources?.length" class="research-sources">
            <span class="muted">{{ t('chat.research.sources') }}:</span>
            <template v-for="source in summary.research.sources" :key="source.url">
              <a v-if="isHttpUrl(source.url)" :href="source.url" rel="noopener noreferrer"
                 target="_blank">{{ source.title || source.url }}</a>
              <span v-else>{{ source.title || source.url }}</span>
            </template>
          </div>
          <div class="muted">{{ t('chat.research.note', {title: summary.research.title || ''}) }}</div>
        </template>
        <template v-if="summary.unresolved?.length">
          <div class="kicker chat-unresolved">{{
              t(`chat.unresolved.${summary.unresolved.length === 1 ? 'one' : 'other'}`, {n: summary.unresolved.length})
            }}
          </div>
          <!-- The model words each change as done ("auf 10:00 verschoben"); a
               change that did not happen is struck through, so the sentence
               cannot be read as a confirmation. -->
          <div v-for="(reason, index) in summary.unresolved" :key="index" class="muted chat-unresolved-line">
            • <s v-if="isSentence(reason)">{{ reason }}</s>
            <template v-else>{{ reason }}</template>
          </div>
        </template>
        <div v-if="summary.undone" class="muted">{{ t('chat.undone') }}</div>
        <div
            v-if="!summary.answer && !summary.tasks && !summary.created?.length && !summary.applied?.length && !summary.unresolved?.length && !summary.research"
            class="muted">{{ t('chat.noop') }}
        </div>
        <div v-if="uncategorizedText" class="chat-uncategorized">{{ uncategorizedText }}</div>
      </template>
      <div class="bubble-footer">
        <button v-if="canUndo" class="btn btn--ghost btn--small bubble-undo" @click="emit('undo', message.id)">
          <Icon :size="ICON_SIZE.button" name="undo"/>
          {{ t('action.undo') }}
        </button>
        <div class="bubble-actions">
          <!-- The bubble opens its entry on a click; this is the same for the keyboard and a
               screen reader, as on an entry bubble (E110). -->
          <button v-if="entryId" :aria-label="t('chat.context.open')" :data-tip="t('chat.context.open')"
                  class="icon-btn tip" @click.stop="emit('open', entryId)">
            <Icon :size="ICON_SIZE.toolbar" name="eye"/>
          </button>
          <button v-if="copyText()" :aria-label="t('chat.copy')" :data-tip="t('chat.copy')" class="icon-btn tip"
                  @click="emit('copy', copyText())">
            <Icon :size="ICON_SIZE.toolbar" name="copy"/>
          </button>
        </div>
        <span :data-tip="dateTime(createdTime)" class="bubble-time tip">{{ timeOnly(createdTime) }}</span>
      </div>
    </div>
  </div>
</template>
