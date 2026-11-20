<script setup>
import {computed} from 'vue'
import {store, t} from '../store'
import {dateTime, dueLabel, hasTextSelection, richText, timeOnly} from '../format'
import {isHttpUrl} from '../linkify'
import ContextBadge from './ContextBadge.vue'
import Icon from './Icon.vue'
import MarkdownContent from './MarkdownContent.vue'

const props = defineProps({turn: {type: Object, required: true}})
const emit = defineEmits(['copy', 'retry', 'undo', 'prompt', 'open', 'open-context', 'remove-entry'])
// Same mapping as the editor: one bubble per created entry carries its type
// as an icon, not just as a word.
const typeIcons = {
  TASK: 'tasks',
  IDEA: 'ideas',
  GOAL: 'goals',
  SHOPPING_ITEM: 'shopping',
  NOTE: 'wiki',
  APPOINTMENT: 'appointments'
}
const capture = computed(() => props.turn.capture)
const message = computed(() => props.turn.message)
const summary = computed(() => message.value?.summary || {})
const meetingMeta = computed(() => {
  const meeting = summary.value.meeting || {}
  const tags = Array.isArray(meeting.tags) ? meeting.tags : []
  return [meeting.category, ...tags.map(tag => `#${tag}`)].filter(Boolean).join(' · ')
})
// The entries of this answer that no category fit: they stand under
// "Unsortiert", and the bubble says so in its last sentence. A meeting page is
// a new entry too.
const uncategorised = computed(() => {
  if (summary.value.undone) return []
  const titles = (summary.value.uncategorised || []).map(entry => entry.title)
  const meeting = summary.value.meeting
  if (meeting?.text && !meeting.category) titles.push(meeting.title)
  return titles.filter(Boolean)
})
const uncategorisedText = computed(() => {
  const titles = uncategorised.value
  if (!titles.length) return ''
  return titles.length === 1
      ? t('chat.uncategorised.one', {title: titles[0]})
      : t('chat.uncategorised.many', {titles: titles.map(title => t('chat.uncategorised.quote', {title})).join(', ')})
})
const canUndo = computed(() => Boolean(
    message.value &&
    !summary.value.undone &&
    !summary.value.imported &&
    (summary.value.meeting || summary.value.created?.length || summary.value.applied?.length)
))
// Every entry this answer created gets a bubble of its own (see the template),
// so the answer bubble no longer opens the first of them.
const entryId = computed(() => {
  if (!['CAPTURE', 'MEETING'].includes(capture.value.mode)) return null
  return summary.value.accepted_item_id ||
      summary.value.applied?.[0]?.item_id ||
      null
})
// The created entries stand as their own bubbles, each with its own footer.
// An undone answer has no live entries left, so its bubbles go with them.
const created = computed(() => (summary.value.undone ? [] : summary.value.created || []))
// Removing one is an undo, and an imported turn has nothing here to undo: it
// came over from another instance, and its entries are ordinary ones there.
const canRemoveCreated = computed(() => !summary.value.undone && !summary.value.imported)
const createdTime = computed(() => capture.value.processed_at || capture.value.created_at)
// A capture that only created entries needs no answer bubble of its own: every
// entry stands as its own bubble, and the undo sits with it. "Created" alone is
// a heading without a text.
const showAnswer = computed(() => {
  const s = summary.value
  if (capture.value.status !== 'DONE' || s.meeting || s.undone) return true
  if (!created.value.length) return true
  return Boolean(
      s.answer || s.query || s.tasks || s.applied?.length ||
      s.research || s.unresolved?.length || uncategorisedText.value
  )
})

function onBubbleClick(event) {
  if (!entryId.value || hasTextSelection(event)) return
  if (event.target?.closest?.('a, button, input, textarea, select, summary, pre, code')) return
  emit('open', entryId.value)
}

// Clicking a created entry's bubble opens it; the footer buttons stop the
// click themselves.
function onEntryClick(entry, event) {
  if (hasTextSelection(event)) return
  if (event.target?.closest?.('a, button, input, textarea, select, summary, pre, code')) return
  emit('open', entry.id)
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
  if (uncategorisedText.value) parts.push(uncategorisedText.value)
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
      <div v-if="capture.context?.length" class="context-badges">
        <ContextBadge v-for="entry in capture.context" :key="entry.id" :entry="entry"
                      @open="emit('open-context', $event)"/>
      </div>
      <div class="bubble-footer">
        <div class="bubble-actions">
          <button v-if="capture.raw_text.trim()" :aria-label="t('chat.copy')" :data-tip="t('chat.copy')"
                  class="icon-btn tip tip--right" @click="emit('copy', capture.raw_text)">
            <Icon :size="17" name="copy"/>
          </button>
        </div>
        <span :data-tip="dateTime(capture.created_at)" class="bubble-time tip">{{ timeOnly(capture.created_at) }}</span>
      </div>
    </div>
  </div>

  <div v-if="showAnswer" :class="{ failed: capture.status === 'FAILED' }" class="turn">
    <div :class="{ draft: summary.meeting, 'bubble-openable': entryId }" class="bubble" @click="onBubbleClick">
      <template v-if="capture.status === 'FAILED'">
        <div class="bubble-error">{{ t('chat.failed', {error: capture.error_message || '?'}) }}</div>
        <button v-if="capture.raw_text.trim()" class="btn ghost" @click="emit('retry', capture.id)">
          <Icon :size="16" name="refresh"/>
          {{ t('chat.retry') }}
        </button>
      </template>
      <template v-else-if="['PENDING','PROCESSING','TRANSCRIBING'].includes(capture.status)">
        <div class="bubble-status"><span class="spinner"></span><span class="muted">{{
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
        <!-- The query behind the question: it is part of the answer and can be
             run — it runs against the database, not against a model. -->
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
        <!-- The entries themselves stand below as bubbles of their own; the
             answer keeps the heading that names them. -->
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
        <div v-if="uncategorisedText" class="chat-uncategorised">{{ uncategorisedText }}</div>
      </template>
      <div class="bubble-footer">
        <button v-if="canUndo" class="btn ghost small bubble-undo" @click="emit('undo', message.id)">
          <Icon :size="15" name="undo"/>
          {{ t('action.undo') }}
        </button>
        <div class="bubble-actions">
          <button v-if="copyText()" :aria-label="t('chat.copy')" :data-tip="t('chat.copy')" class="icon-btn tip"
                  @click="emit('copy', copyText())">
            <Icon :size="17" name="copy"/>
          </button>
        </div>
        <span :data-tip="dateTime(createdTime)" class="bubble-time tip">{{ timeOnly(createdTime) }}</span>
      </div>
    </div>
  </div>

  <!-- One bubble per entry this answer created: the entry itself, its own
       buttons and its time, and only as wide as it needs to be. -->
  <div v-for="entry in created" :key="`created-${entry.id}`" class="turn">
    <div class="bubble bubble-entry" @click="onEntryClick(entry, $event)">
      <div class="bubble-entry-body">
        <span :aria-label="t(`item.type.${entry.type}`)" :class="`icon-ring--type-${entry.type}`"
              :data-tip="t(`item.type.${entry.type}`)" class="bubble-entry-icon icon-ring tip" role="img">
          <Icon :name="typeIcons[entry.type] || 'tasks'" :size="17"/>
        </span>
        <span class="bubble-entry-title">{{ entry.title }}</span>
      </div>
      <div class="bubble-footer">
        <div class="bubble-actions">
          <button :aria-label="t('chat.context.open')" :data-tip="t('chat.context.open')" class="icon-btn tip"
                  @click.stop="emit('open', entry.id)">
            <Icon :size="17" name="eye"/>
          </button>
          <button :aria-label="t('chat.copy')" :data-tip="t('chat.copy')" class="icon-btn tip"
                  @click.stop="emit('copy', entry.title)">
            <Icon :size="17" name="copy"/>
          </button>
          <button v-if="canRemoveCreated" :aria-label="t('action.undo')" :data-tip="t('action.undo')"
                  class="icon-btn tip" @click.stop="emit('remove-entry', {messageId: message.id, itemId: entry.id})">
            <Icon :size="17" name="undo"/>
          </button>
        </div>
        <span :data-tip="dateTime(createdTime)" class="bubble-time tip">{{ timeOnly(createdTime) }}</span>
      </div>
    </div>
  </div>
</template>
