<script setup>
import {computed, nextTick, onMounted, onUnmounted, ref, watch} from 'vue'
import {refreshData, store, t, updateCounts} from '../../store'
import {notify} from '../../notify'
import {openEditor} from '../../editor'
import {api} from '../../api'
import EmptyState from '../ui/EmptyState.vue'
import ModalDialog from '../ui/ModalDialog.vue'
import {useConfirm} from '../../composables/useConfirm'
import {useChatAttachments} from '../../composables/useChatAttachments'
import {useChatRecorder} from '../../composables/useChatRecorder'
import {createChatUpload} from '../../chatUpload'
import ChatTurn from './ChatTurn.vue'
import ChatComposer from './ChatComposer.vue'
import {longDate} from '../../format'
import {asDate, toDateKey} from '../../dates'
import {DEFAULT_SCREEN_SECONDS} from '../../timing'

// The mode is chosen in the header of the chat window (ChatWindow).
const mode = computed(() => store.chatMode)
const turns = ref([])

// The turns of one day sit under a line with that day's date.
function dayOf(turn) {
  const date = turn && asDate(turn.capture.created_at)
  return date ? toDateKey(date) : ''
}

function dayLabel(turn) {
  const date = asDate(turn.capture.created_at)
  return date ? longDate(date) : ''
}
const inputText = ref('')
const composer = ref(null)
const messagesEl = ref(null)
const promptText = ref('')
const signature = ref('')
const names = ref('')
let poll = null
// The window may be closed while a recording runs or an upload is under way:
// the recording is then stopped and uploaded without the component's state.
let unmounted = false
let loadToken = 0
let polling = false

const {
  attachments, dropActive, onContextDragOver, onContextDragLeave, onContextDrop, removeAttachment, openAttached,
  takesContext,
} = useChatAttachments(mode)
const {recording, toggleRecording, toggleAutoScreen, release: releaseRecorder} = useChatRecorder({
  mode, load, refreshTurns, isUnmounted: () => unmounted,
})
const {busy: reading, insertScreenText, onFilePicked, insertClipboard, onPaste} = createChatUpload(inputText)

// The research that ran on its own — one entry, one answer in its notes.
const seenResearch = new Set()

function researchIds(list) {
  return (list || [])
      .map(turn => turn.message?.summary?.research?.item_id)
      .filter(Boolean)
}

function chatSignature(data) {
  return (data.turns || []).map(turn => [
    turn.capture.id,
    turn.capture.status,
    // A pending capture with a reason waits for its model server (chat.waiting).
    turn.capture.error_message ? 'reason' : '',
    turn.capture.ahead || 0,
    turn.message?.id || '',
    turn.capture.processed_at || '',
    turn.message?.summary?.undone ? 'undone' : '',
    turn.message?.summary?.accepted_item_id || '',
  ].join(':')).join('|')
}

// The names of the created entries, apart from the signature above: a rename
// (in the editor, or in a bubble) updates the bubbles but is no reason to
// scroll to the end.
function namesSignature(data) {
  return (data.turns || []).flatMap(turn => (turn.message?.summary?.created || [])
      .map(entry => `${entry.id}=${entry.title_now || ''}`)).join('|')
}

// Only the newest load counts: a slower answer for the mode the user has left
// must not overwrite the turns of the mode they are in now.
async function load() {
  const token = ++loadToken
  let data
  try {
    data = await api(`/api/chat?mode=${mode.value}`)
  } catch (error) {
    if (token === loadToken && !unmounted) notify(error.message, 'error')
    return
  }
  if (token !== loadToken || unmounted) return
  store.screenAuto = Number(data.screen_auto) || 0
  store.autoScreenSeconds = store.screenAuto || store.autoScreenSeconds || DEFAULT_SCREEN_SECONDS
  turns.value = data.turns
  signature.value = chatSignature(data)
  names.value = namesSignature(data)
  seenResearch.clear()
  for (const id of researchIds(data.turns)) seenResearch.add(id)
  await openMeetingEditor(data)
  await updateCounts()
  await nextTick()
  scrollBottom()
}

async function refreshTurns() {
  if (unmounted) return
  const token = loadToken
  const data = await api(`/api/chat?mode=${mode.value}&mark_seen=false`)
  if (token !== loadToken || unmounted) return
  const next = chatSignature(data)
  if (next !== signature.value) {
    turns.value = data.turns
    signature.value = next
    // A research that ran on its own is worth a word in the corner — the
    // user is not necessarily looking at the chat.
    for (const id of researchIds(data.turns)) {
      if (seenResearch.has(id)) continue
      seenResearch.add(id)
      const turn = data.turns.find(entry => entry.message?.summary?.research?.item_id === id)
      const found = turn?.message?.summary?.research
      if (found) notify(t('chat.research.note', {title: found.title || ''}), 'ok')
    }
    await openMeetingEditor(data)
    await updateCounts()
    await nextTick()
    scrollBottom()
  } else if (namesSignature(data) !== names.value) {
    turns.value = data.turns
  }
  names.value = namesSignature(data)
}

async function openMeetingEditor(data) {
  // The backend marks the jump as claimed in the same response that carries
  // the target, so this runs once per saved meeting even across reloads.
  for (const turn of data.turns || []) {
    const summary = turn.message?.summary
    const itemId = summary?.meeting_open_item_id
    if (!itemId) continue
    try {
      const item = await api(`/api/items/${itemId}`)
      refreshData()
      await openEditor(item)
    } catch (error) {
      notify(error.message, 'error')
    }
    break
  }
}

async function openEntryFromChat(itemId) {
  if (!itemId) return
  try {
    const item = await api(`/api/items/${itemId}`)
    refreshData()
    await openEditor(item)
  } catch (error) {
    notify(error.message, 'error')
  }
}

function scrollBottom() {
  if (messagesEl.value) messagesEl.value.scrollTop = messagesEl.value.scrollHeight
}

watch(mode, () => {
  // A review or a meeting reads no attachment; it would be dropped silently.
  if (!takesContext.value) attachments.value = []
  load()
})

function startPoll() {
  poll = setInterval(async () => {
    if (!store.chatOpen || polling) return
    polling = true
    try {
      const live = await api('/api/chat/live')
      if (live.active) {
        store.liveText = live.active.text || ''
        store.liveFound = live.active.found || null
        store.liveCaptureId = live.active.capture_id
      } else {
        store.liveText = ''
        store.liveFound = null
        store.liveCaptureId = null
      }
      await refreshTurns()
    } catch (_) { /* poll is a convenience */
    } finally {
      polling = false
    }
  }, 900)
}

async function send() {
  const text = inputText.value.trim()
  if (!text) return
  const attached = attachments.value
  inputText.value = ''
  attachments.value = []
  try {
    await api('/api/chat', {
      method: 'POST',
      body: JSON.stringify({text, mode: mode.value, context: attached.map(entry => entry.id)}),
    })
  } catch (error) {
    // Nothing was sent: the input comes back as it was.
    inputText.value = text
    attachments.value = attached
    notify(error.message, 'error')
    return
  }
  await load()
}

function copy(text) {
  if (!text) return
  navigator.clipboard?.writeText(text).then(() => notify(t('chat.copied'), 'ok')).catch(() => {
    const area = document.createElement('textarea')
    area.value = text
    document.body.appendChild(area)
    area.select()
    document.execCommand('copy')
    area.remove()
    notify(t('chat.copied'), 'ok')
  })
}

async function retry(id) {
  try {
    await api(`/api/chat/${id}/retry`, {method: 'POST'})
  } catch (error) {
    notify(error.message, 'error')
    return
  }
  await load()
}

async function undo(messageId) {
  if (!messageId) return
  try {
    await api(`/api/chat/message/${messageId}/undo`, {method: 'POST'})
  } catch (error) {
    notify(error.message, 'error')
    return
  }
  notify(t('chat.undone'), 'ok')
  await load()
  await updateCounts()
}

// A single bubble in the answer: remove just the entry it stands for.
async function removeEntry({messageId, itemId}) {
  if (!messageId || !itemId) return
  try {
    await api(`/api/chat/message/${messageId}/entry/${itemId}`, {method: 'DELETE'})
  } catch (error) {
    // A stale backend (an app started before this route existed) answers 404;
    // saying so beats a button that seems to do nothing.
    notify(error.message, 'error')
    return
  }
  notify(t('chat.entry.removed'), 'ok')
  await load()
  await updateCounts()
}

// A created entry renamed in its bubble: the same save as the editor's. The
// bubble takes the new name in place — a reload would scroll to the end, and
// one renames upwards through the chat. The next poll brings the same name.
async function renameEntry({itemId, title}) {
  try {
    await api(`/api/items/${itemId}`, {method: 'PATCH', body: JSON.stringify({title})})
  } catch (error) {
    notify(error.message, 'error')
    return
  }
  for (const turn of turns.value) {
    for (const entry of turn.message?.summary?.created || []) {
      if (entry.id === itemId) entry.title_now = title === entry.title ? '' : title
    }
  }
  names.value = namesSignature({turns: turns.value})
  notify(t('chat.entry.renamed'), 'ok')
  refreshData()
}

const confirm = useConfirm()

async function clearChat() {
  if (!await confirm({
    title: t('chat.clear.title', {mode: t(`chat.mode.${mode.value}`)}),
    body: t('chat.clear.body'),
    confirmLabel: t('chat.clear.confirm'),
  })) return
  let result
  try {
    result = await api(`/api/chat/clear/${mode.value}`, {method: 'DELETE'})
  } catch (error) {
    notify(error.message, 'error')
    return
  }
  notify(t('chat.clear.done', {n: result.removed}), 'ok')
  await load()
}

function showPrompt(prompt) {
  promptText.value = prompt
}

defineExpose({clearChat})
onMounted(async () => {
  await load()
  await nextTick()
  composer.value?.resizeInput()
  startPoll()
})
onUnmounted(() => {
  unmounted = true
  clearInterval(poll)
  releaseRecorder()
})
</script>

<template>
  <div class="chat-view">
    <div ref="messagesEl" class="chat-messages">
      <EmptyState v-if="!turns.length">{{ t('chat.empty', {mode: t(`chat.mode.${mode}`)}) }}</EmptyState>
      <template v-for="(turn, index) in turns" :key="turn.capture.id">
        <div v-if="dayOf(turn) !== dayOf(turns[index - 1])" class="chat-day" role="separator">
          <span class="chat-day-label">{{ dayLabel(turn) }}</span>
        </div>
        <ChatTurn :turn="turn" @copy="copy"
                  @open="openEntryFromChat" @prompt="showPrompt" @retry="retry" @undo="undo"
                  @rename="renameEntry" @remove-entry="removeEntry" @open-context="openAttached"/>
      </template>
    </div>
    <ChatComposer ref="composer" v-model="inputText" :attachments="attachments" :drop-active="dropActive"
                  :reading="reading"
                  :mode="mode" :recording="!!recording" @paste="onPaste"
                  @send="send" @context-dragleave="onContextDragLeave" @context-dragover="onContextDragOver"
                  @context-drop="onContextDrop" @file-picked="onFilePicked"
                  @insert-clipboard="insertClipboard" @insert-screen="insertScreenText" @open-attached="openAttached"
                  @remove-attachment="removeAttachment" @toggle-auto-screen="toggleAutoScreen" @toggle-recording="toggleRecording"/>

    <ModalDialog v-if="promptText" :title="t('tasks.prompt.title')" @close="promptText = ''">
      <div class="muted">{{ t('tasks.prompt.hint') }}</div>
      <textarea class="prompt-text">{{ promptText }}</textarea>
      <template #actions>
        <button class="btn btn--outlined btn--dialog" type="button" @click="promptText = ''">{{
            t('action.close')
          }}
        </button>
        <button class="btn btn--primary btn--dialog" type="button" @click="copy(promptText); promptText = ''">{{
          t('action.copy') }}
        </button>
      </template>
    </ModalDialog>
  </div>
</template>
