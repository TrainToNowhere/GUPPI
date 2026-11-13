<script setup>
import {computed, nextTick, onMounted, onUnmounted, ref, watch} from 'vue'
import {notify, openEditor, revealItem, setPage, showItemIn, store, t, updateCounts} from '../store'
import {api} from '../api'
import Icon from '../components/Icon.vue'
import ChatTurn from '../components/ChatTurn.vue'
import ContextBadge from '../components/ContextBadge.vue'
import {ENTRY_MIME} from '../groupDrag'
import DropdownSelect from '../components/DropdownSelect.vue'
import {asDate, localIso, longDate} from '../format'

const props = defineProps({embedded: {type: Boolean, default: false}})

const modes = ['CAPTURE', 'ASK', 'REVIEW', 'RESEARCH', 'MEETING']
const modeIcons = {CAPTURE: 'capture', ASK: 'ask', REVIEW: 'review', RESEARCH: 'research', MEETING: 'meeting'}
const modeOptions = computed(() => modes.map((value) => ({
  value,
  icon: modeIcons[value],
  label: t(`chat.mode.${value}`)
})))
const mode = ref(store.chatMode)
const turns = ref([])

// The turns of one day sit under a line with that day's date.
function dayOf(turn) {
  const date = turn && asDate(turn.capture.created_at)
  return date ? localIso(date).slice(0, 10) : ''
}

function dayLabel(turn) {
  const date = asDate(turn.capture.created_at)
  return date ? longDate(date) : ''
}
const counts = ref({})
const inputText = ref('')
const inputEl = ref(null)
const liveText = ref('')
const messagesEl = ref(null)
const promptText = ref('')
const signature = ref('')
let poll = null
const recording = ref(null)
const trayOpen = ref(false)
const fileEl = ref(null)
// The send button replaces the microphone as soon as there is something to send.
const showSend = computed(() => !!inputText.value.trim() && !recording.value)
// What the file picker offers; the server (services/documents.py) decides what it
// can read and names the type it cannot.
const FILE_ACCEPT = [
  '.pdf', '.docx', '.xlsx', '.pptx', '.html', '.htm', '.epub',
  '.txt', '.md', '.csv', '.tsv', '.json', '.xml', '.yaml', '.yml', '.log',
  'image/*',
].join(',')
let recordingCleanup = null
let stopSnapshots = null
let recordChunks = []
let screenNotes = []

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
    turn.message?.id || '',
    turn.capture.processed_at || '',
    turn.message?.summary?.undone ? 'undone' : '',
    turn.message?.summary?.accepted_item_id || '',
  ].join(':')).join('|')
}

async function load() {
  const data = await api(`/api/chat?mode=${mode.value}`)
  store.chatMode = mode.value
  store.screenAuto = Number(data.screen_auto) || 0
  store.autoScreenSeconds = store.screenAuto || store.autoScreenSeconds || 60
  turns.value = data.turns
  counts.value = data.counts || {}
  signature.value = chatSignature(data)
  seenResearch.clear()
  for (const id of researchIds(data.turns)) seenResearch.add(id)
  await openMeetingEditor(data)
  if (!props.embedded) {
    setPage({
      title: t('nav.chat'), subtitle: '',
    })
  }
  await updateCounts()
  await nextTick();
  scrollBottom()
}

async function refreshTurns() {
  const data = await api(`/api/chat?mode=${mode.value}&mark_seen=false`)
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
    await nextTick();
    scrollBottom()
  }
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
      // Mark the entry in its list and open it in the editor, not just land
      // on the Wiki page next to it.
      showItemIn(item.type, item.id)
      await openEditor(item)
    } catch (error) {
      notify(error.message, 'error')
    }
    break
  }
}

// Entries dragged from a list into the input go along with the message as
// context (services/capture.context_snapshot). The backend has the same limits;
// they are checked here too, so a drop that would be refused is not accepted.
const MAX_CONTEXT = 5
const CONTEXT_MODES = ['CAPTURE', 'ASK', 'RESEARCH']
const attachments = ref([])
const dropActive = ref(false)
const takesContext = computed(() => CONTEXT_MODES.includes(mode.value))

function isEntryDrag(event) {
  return [...(event.dataTransfer?.types || [])].includes(ENTRY_MIME)
}

function onContextDragOver(event) {
  if (!isEntryDrag(event) || !takesContext.value) return
  event.preventDefault()
  event.dataTransfer.dropEffect = 'copy'
  dropActive.value = true
}

function onContextDragLeave(event) {
  if (!event.currentTarget.contains(event.relatedTarget)) dropActive.value = false
}

function onContextDrop(event) {
  if (!isEntryDrag(event)) return
  // Always: over the textarea the browser would otherwise type the id in.
  event.preventDefault()
  dropActive.value = false
  if (!takesContext.value) {
    notify(t('chat.context.mode'), 'info')
    return
  }
  let entry
  try {
    entry = JSON.parse(event.dataTransfer.getData(ENTRY_MIME))
  } catch (_) {
    return
  }
  if (!entry?.id || attachments.value.some(existing => existing.id === entry.id)) return
  if (attachments.value.length >= MAX_CONTEXT) {
    notify(t('chat.context.limit', {n: MAX_CONTEXT}), 'error')
    return
  }
  attachments.value.push({id: entry.id, type: entry.type, title: entry.title})
}

function removeAttachment(entry) {
  attachments.value = attachments.value.filter(existing => existing.id !== entry.id)
}

// An attached entry opens where it lives — its list, its group, the filter
// that shows it — and in the editor.
async function openAttached(entry) {
  try {
    const item = await api(`/api/items/${entry.id}`)
    revealItem(item)
    await openEditor(item)
  } catch (error) {
    notify(error.message, 'error')
  }
}

async function openEntryFromChat(itemId) {
  if (!itemId) return
  try {
    const item = await api(`/api/items/${itemId}`)
    showItemIn(item.type, item.id)
    await openEditor(item)
  } catch (error) {
    notify(error.message, 'error')
  }
}

function scrollBottom() {
  if (messagesEl.value) messagesEl.value.scrollTop = messagesEl.value.scrollHeight
}

function resizeInput() {
  const el = inputEl.value
  if (!el) return
  el.style.height = 'auto'
  const max = 200
  const height = Math.min(el.scrollHeight, max)
  el.style.height = `${height}px`
  el.style.overflowY = el.scrollHeight > max ? 'auto' : 'hidden'
}

watch(inputText, () => nextTick(resizeInput))

function changeMode() {
  store.chatMode = mode.value;
  // A review or a meeting reads no attachment; it would be dropped silently.
  if (!takesContext.value) attachments.value = []
  load()
}

async function startPoll() {
  poll = setInterval(async () => {
    if (props.embedded ? !store.chatOpen : store.currentKey !== 'nav.chat') return
    try {
      const live = await api('/api/chat/live')
      if (live.active) {
        store.liveText = live.active.text || ''
        liveText.value = store.liveText
      } else {
        store.liveText = ''
        liveText.value = ''
      }
      await refreshTurns()
    } catch (_) { /* poll is a convenience */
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
    const area = document.createElement('textarea');
    area.value = text;
    document.body.appendChild(area);
    area.select();
    document.execCommand('copy');
    area.remove();
    notify(t('chat.copied'), 'ok')
  })
}

async function retry(id) {
  await api(`/api/chat/${id}/retry`, {method: 'POST'});
  await load()
}

async function undo(messageId) {
  if (!messageId) return;
  await api(`/api/chat/message/${messageId}/undo`, {method: 'POST'});
  notify(t('chat.undone'), 'ok');
  await load();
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
  notify(t('chat.entry.removed'), 'ok');
  await load();
  await updateCounts()
}

async function clearChat() {
  if (!confirm(t('chat.clear.title', {mode: t(`chat.mode.${mode.value}`)}) + '\n\n' + t('chat.clear.body'))) return
  const result = await api(`/api/chat/clear/${mode.value}`, {method: 'DELETE'})
  notify(t('chat.clear.done', {n: result.removed}), 'ok');
  await load()
}

function showPrompt(prompt) {
  promptText.value = prompt
}

function addTextBlock(text) {
  const block = `${t('meeting.screen.label')} (${new Date().toLocaleTimeString(store.language === 'de' ? 'de-DE' : 'en-GB', {
    hour: '2-digit',
    minute: '2-digit'
  })}):\n${(text || '').trim()}`
  inputText.value = inputText.value.trim() ? `${inputText.value.trim()}\n\n${block}` : block
}

function insertTextBlock(text) {
  addTextBlock(text)
  notify(text ? t('chat.screen.inserted') : t('chat.screen.no_text'), 'ok')
}

async function postImage(blob) {
  const response = await fetch('/api/chat/image', {
    method: 'POST',
    headers: {'Content-Type': blob.type || 'image/png'},
    body: blob
  })
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || response.statusText);
  return data
}

async function postPath(text) {
  const response = await fetch('/api/chat/image-path', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({text})
  })
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || response.statusText);
  return data
}

async function insertScreenText() {
  notify(t('chat.screen.working'), 'info')
  try {
    const result = await api('/api/chat/screen', {method: 'POST'});
    const text = (result.text || '').trim()
    if (text) {
      addTextBlock(text)
      const preview = text.replace(/\s+/g, ' ').trim()
      notify(t('chat.screen.taken', {text: preview.length > 90 ? `${preview.slice(0, 90)}…` : preview}), 'ok')
    } else {
      notify(t('chat.screen.no_text'), 'info')
    }
  } catch (error) {
    notify(t('chat.screen.failed', {error: error.message}), 'error')
  }
}

// A tool from the tray runs and the tray closes again.
async function trayAction(action) {
  trayOpen.value = false
  await action()
}

async function postFile(file) {
  const response = await fetch('/api/chat/file', {
    method: 'POST',
    headers: {'Content-Type': 'application/octet-stream', 'X-Filename': encodeURIComponent(file.name)},
    body: file
  })
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || response.statusText);
  return data
}

async function onFilePicked(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  trayOpen.value = false
  if (!file) return
  notify(t('chat.file.working', {name: file.name}), 'info')
  try {
    const text = ((await postFile(file)).text || '').trim()
    if (!text) {
      notify(t('chat.file.empty', {name: file.name}), 'info')
      return
    }
    inputText.value = inputText.value.trim() ? `${inputText.value.trim()}\n\n${text}` : text
    notify(t('chat.file.inserted', {name: file.name}), 'ok')
  } catch (error) {
    notify(t('chat.file.failed', {error: error.message}), 'error')
  }
}

async function insertClipboard() {
  if (!navigator.clipboard?.read) {
    notify(t('chat.paste.hint'), 'info');
    return
  }
  try {
    for (const item of await navigator.clipboard.read()) {
      const imageType = item.types.find(type => type.startsWith('image/'))
      if (imageType) {
        insertTextBlock((await postImage(await item.getType(imageType))).text);
        return
      }
      if (item.types.includes('text/plain')) {
        const result = await postPath(await (await item.getType('text/plain')).text())
        if (result.text === null) notify(t('chat.image.none'), 'info'); else insertTextBlock(result.text)
        return
      }
    }
    notify(t('chat.image.none'), 'info')
  } catch (_) {
    notify(t('chat.image.no_tool'), 'error')
  }
}

async function onPaste(event) {
  const item = [...(event.clipboardData?.items || [])].find(entry => entry.type.startsWith('image/'))
  if (item) {
    event.preventDefault();
    const file = item.getAsFile();
    if (!file) return
    try {
      insertTextBlock((await postImage(file)).text)
    } catch (error) {
      notify(t('chat.screen.failed', {error: error.message}), 'error')
    }
    return
  }
  const text = event.clipboardData?.getData('text/plain')?.trim()
  if (text && /(?:^|\n)(?:file:\/\/|\/).+\.(?:png|jpe?g|webp|bmp|gif|tiff?)$/i.test(text)) {
    event.preventDefault()
    try {
      const result = await postPath(text);
      insertTextBlock(result.text)
    } catch (error) {
      notify(t('chat.screen.failed', {error: error.message}), 'error')
    }
  }
}

async function toggleAutoScreen() {
  if (!(store.screenAuto > 0)) {
    const seconds = store.autoScreenSeconds || 60;
    store.screenAuto = seconds
    await api('/api/settings', {method: 'PATCH', body: JSON.stringify({key: 'screen_auto', value: String(seconds)})})
    notify(t('chat.auto_screen.on', {seconds}), 'ok')
  } else {
    store.autoScreenSeconds = store.screenAuto || 60;
    store.screenAuto = 0
    await api('/api/settings', {method: 'PATCH', body: JSON.stringify({key: 'screen_auto', value: '0'})})
    notify(t('chat.auto_screen.off'), 'info')
  }
}

// getDisplayMedia must be called while the click gesture is still active.
// This function starts the request immediately; the caller awaits it later.
function startDisplayRequest() {
  if (mode.value !== 'MEETING' || !Number(store.screenAuto)) return null
  if (!navigator.mediaDevices?.getDisplayMedia) return Promise.resolve({error: t('chat.screen.unavailable')})
  try {
    return navigator.mediaDevices.getDisplayMedia({video: true, audio: true})
        .then(display => ({display}))
        .catch(error => ({error: error?.message || error?.name || String(error)}))
  } catch (error) {
    return Promise.resolve({error: error?.message || error?.name || String(error)})
  }
}

async function recordingStream(mic, displayRequest) {
  if (!displayRequest) return {
    stream: mic,
    cleanup: null,
    sharedAudio: false,
    display: null,
    displayError: null
  }
  const result = await displayRequest
  const display = result?.display || null
  const displayError = result?.error || null
  if (!display) return {
    stream: mic,
    cleanup: null,
    sharedAudio: false,
    display: null,
    displayError
  }
  const audioTracks = display.getAudioTracks()
  const cleanup = () => display.getTracks().forEach(track => track.stop())
  if (!audioTracks.length) return {stream: mic, cleanup, sharedAudio: false, display, displayError: null}
  const context = new AudioContext();
  const destination = context.createMediaStreamDestination()
  context.createMediaStreamSource(mic).connect(destination);
  context.createMediaStreamSource(new MediaStream(audioTracks)).connect(destination)
  return {
    stream: destination.stream, sharedAudio: true, display, displayError: null, cleanup: () => {
      display.getTracks().forEach(track => track.stop());
      context.close().catch(() => {
      })
    }
  }
}

function startSnapshots(display) {
  const seconds = Math.max(10, Number(store.screenAuto) || 60)
  const video = document.createElement('video');
  video.muted = true;
  video.playsInline = true;
  video.style.display = 'none';
  video.srcObject = display;
  document.body.appendChild(video)
  const canvas = document.createElement('canvas');
  let stopped = false
  const capture = async () => {
    if (stopped || video.readyState < 2 || !video.videoWidth) return
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext('2d').drawImage(video, 0, 0)
    const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
    if (!blob) return
    try {
      const response = await fetch('/api/chat/image', {
        method: 'POST',
        headers: {'Content-Type': 'image/png'},
        body: blob
      })
      if (!response.ok) return
      const result = await response.json()
      if (result.text?.trim()) screenNotes.push(`${t('meeting.screen.label')} (${new Date().toLocaleTimeString(store.language === 'de' ? 'de-DE' : 'en-GB', {
        hour: '2-digit',
        minute: '2-digit'
      })}):\n${result.text.trim()}`)
    } catch (_) { /* snapshot is evidence */
    }
  }
  video.addEventListener('loadedmetadata', () => video.play().catch(() => {
  }))
  setTimeout(capture, 1500);
  const timer = setInterval(capture, seconds * 1000)
  return () => {
    stopped = true;
    clearInterval(timer);
    video.pause();
    video.srcObject = null;
    video.remove()
  }
}

function recordingMimeType() {
  // Name the format explicitly: browsers differ in what they record, and the
  // upload needs a type the transcription can open.
  const candidates = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/ogg']
  return candidates.find(type => window.MediaRecorder.isTypeSupported?.(type)) || ''
}

async function toggleRecording() {
  if (recording.value) {
    recording.value.stop();
    return
  }
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    notify(t('voice.unavailable', {error: 'MediaRecorder'}), 'error');
    return
  }
  try {
    // Start the screen picker first: a later await would consume the gesture.
    const displayRequest = startDisplayRequest()
    let mic
    try {
      mic = await navigator.mediaDevices.getUserMedia({audio: true})
    } catch (error) {
      displayRequest?.then(result => result.display?.getTracks().forEach(track => track.stop())).catch(() => {
      })
      throw error
    }
    const {stream, cleanup, sharedAudio, display, displayError} = await recordingStream(mic, displayRequest)
    const mimeType = recordingMimeType()
    const recorder = new MediaRecorder(stream, mimeType ? {mimeType} : undefined);
    recordChunks = [];
    screenNotes = [];
    recordingCleanup = cleanup
    recorder.ondataavailable = event => {
      if (event.data.size) recordChunks.push(event.data)
    }
    recorder.onstop = async () => {
      stopSnapshots?.();
      stopSnapshots = null;
      recordingCleanup?.();
      recordingCleanup = null;
      mic.getTracks().forEach(track => track.stop());
      recording.value = null
      const blob = new Blob(recordChunks, {type: recorder.mimeType || mimeType || 'audio/webm'});
      if (!blob.size) {
        notify(t('voice.failed', {error: 'empty recording'}), 'error');
        return
      }
      notify(t('voice.transcribing.long'), 'info')
      // The server writes the capture before the first word is decoded. Poll
      // while the upload/transcription is running so the bubble appears at
      // once instead of after the whole meeting has been heard.
      const waiting = setInterval(() => refreshTurns().catch(() => {
      }), 400)
      try {
        const form = new FormData();
        form.append('audio', blob, `recording.${blob.type.includes('ogg') ? 'ogg' : 'webm'}`);
        form.append('screen_text', screenNotes.join('\n\n'))
        const response = await fetch(`/api/chat/record?mode=${mode.value}`, {method: 'POST', body: form})
        if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail || response.statusText)
        await load()
      } catch (error) {
        notify(t('voice.failed', {error: error.message}), 'error')
      } finally {
        clearInterval(waiting)
      }
    }
    recorder.start(1000);
    recording.value = recorder
    if (display) {
      stopSnapshots = startSnapshots(display)
      notify(t('chat.screen.shared', {seconds: Math.max(10, Number(store.screenAuto) || 60)}), 'ok')
    } else if (displayError) {
      notify(t('chat.screen.failed', {error: displayError}), 'error')
    }
    notify(sharedAudio ? t('voice.recording.clock', {clock: '0:00'}) : t('voice.recording'), 'info')
  } catch (error) {
    notify(t('voice.unavailable', {error: error.message}), 'error')
  }
}

defineExpose({clearChat})
onMounted(async () => {
  await load();
  await nextTick();
  resizeInput();
  await startPoll()
})
onUnmounted(() => {
  clearInterval(poll);
  stopSnapshots?.();
  recordingCleanup?.()
})
</script>

<template>
  <div class="chat-view">
    <div ref="messagesEl" class="chat-messages">
      <div v-if="!turns.length" class="empty">
        {{ t('chat.empty', {mode: t(`chat.mode.${mode}`)}) }}
      </div>
      <template v-for="(turn, index) in turns" :key="turn.capture.id">
        <div v-if="dayOf(turn) !== dayOf(turns[index - 1])" class="chat-day" role="separator">
          <span class="chat-day-label">{{ dayLabel(turn) }}</span>
        </div>
        <ChatTurn :turn="turn" @copy="copy"
                  @open="openEntryFromChat" @prompt="showPrompt" @retry="retry" @undo="undo"
                  @remove-entry="removeEntry" @open-context="openAttached"/>
      </template>
    </div>
    <div :class="{ 'drop-active': dropActive }" class="chat-composer" @dragleave="onContextDragLeave"
         @dragover="onContextDragOver" @drop="onContextDrop">
      <div v-if="attachments.length" class="context-badges">
        <ContextBadge v-for="entry in attachments" :key="entry.id" :entry="entry" removable
                      @open="openAttached" @remove="removeAttachment"/>
      </div>
      <textarea ref="inputEl" v-model="inputText" :placeholder="t('chat.input.hint')" class="chat-input" rows="1"
                @paste="onPaste" @keydown.enter.exact.prevent="send"></textarea>
      <div class="chat-composer-actions">
        <button v-if="mode === 'MEETING'" :aria-checked="store.screenAuto > 0" :data-tip="t('chat.auto_screen.hint')"
                class="auto-screen tip tip--up" role="switch" type="button" @click="toggleAutoScreen">
          <span :class="{ on: store.screenAuto > 0 }" aria-hidden="true" class="switch"></span>
          {{ t('chat.auto_screen') }}
        </button>
        <div class="chat-composer-buttons">
          <!-- The tray: the less used tools sit behind the plus button and
               slide out to its left. -->
          <div :class="{ open: trayOpen }" class="composer-tray" @keydown.esc="trayOpen = false">
            <div :inert="!trayOpen" class="composer-tray-items">
              <span :data-tip="t('chat.mode')" class="tip tip--up">
                <DropdownSelect v-model="mode" :counts="counts" :options="modeOptions" variant="compact"
                                @change="changeMode"/>
              </span>
              <button :aria-label="t('chat.image')" :data-tip="t('chat.image')" class="icon-btn tip tip--up"
                      type="button" @click="trayAction(insertClipboard)">
                <Icon :size="20" name="image"/>
              </button>
              <button :aria-label="t('chat.screen')" :data-tip="t('chat.screen')" class="icon-btn tip tip--up"
                      type="button" @click="trayAction(insertScreenText)">
                <Icon :size="20" name="screen"/>
              </button>
              <button :aria-label="t('chat.file')" :data-tip="t('chat.file')" class="icon-btn tip tip--up"
                      type="button" @click="fileEl.click()">
                <Icon :size="20" name="paperclip"/>
              </button>
              <input ref="fileEl" :accept="FILE_ACCEPT" class="composer-file" tabindex="-1" type="file"
                     @change="onFilePicked">
            </div>
            <button :aria-expanded="trayOpen" :aria-label="trayOpen ? t('chat.more.close') : t('chat.more')"
                    :data-tip="trayOpen ? t('chat.more.close') : t('chat.more')"
                    class="icon-btn composer-tray-toggle tip tip--up tip--right" type="button"
                    @click="trayOpen = !trayOpen">
              <Icon :size="20" name="plus"/>
            </button>
          </div>
          <!-- One place for the main action: the microphone while the input is
               empty (or a recording runs), the send button once there is text. -->
          <button v-if="showSend" :aria-label="t('chat.send')" :data-tip="t('chat.send')"
                  class="icon-btn tip tip--up tip--right" type="button" @click="send">
            <Icon :size="20" name="send"/>
          </button>
          <button v-else :aria-label="recording ? t('chat.voice.stop') : t('chat.voice')"
                  :aria-pressed="!!recording" :class="{ 'is-recording': !!recording }"
                  :data-tip="recording ? t('chat.voice.stop') : t('chat.voice')"
                  class="icon-btn tip tip--up tip--right" type="button" @click="toggleRecording">
            <Icon :size="20" name="mic"/>
          </button>
        </div>
      </div>
    </div>

    <div v-if="promptText" class="modal-backdrop" @click.self="promptText = ''">
      <div class="modal">
        <h2>{{ t('tasks.prompt.title') }}</h2>
        <div class="muted">{{ t('tasks.prompt.hint') }}</div>
        <textarea class="prompt-text">{{ promptText }}</textarea>
        <div class="modal-actions">
          <button class="btn secondary" @click="promptText = ''">{{ t('action.close') }}</button>
          <button class="btn primary" @click="copy(promptText); promptText = ''">{{ t('action.copy') }}</button>
        </div>
      </div>
    </div>
  </div>
</template>
