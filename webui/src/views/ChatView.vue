<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { store, t, setPage, notify, updateCounts, navigate, openItemDialog } from '../store'
import { api } from '../api'
import { dateTime } from '../format'
import Icon from '../components/Icon.vue'
import ChatTurn from '../components/ChatTurn.vue'
import DropdownSelect from '../components/DropdownSelect.vue'

const props = defineProps({ embedded: { type: Boolean, default: false } })

const modes = ['CAPTURE', 'ASK', 'REVIEW', 'RESEARCH', 'MEETING']
const modeIcons = { CAPTURE: 'capture', ASK: 'ask', REVIEW: 'review', RESEARCH: 'research', MEETING: 'meeting' }
const modeOptions = computed(() => modes.map((value) => ({ value, icon: modeIcons[value], label: t(`chat.mode.${value}`) })))
const mode = ref(store.chatMode)
const turns = ref([])
const counts = ref({})
const inputText = ref('')
const inputEl = ref(null)
const liveText = ref('')
const messagesEl = ref(null)
const promptText = ref('')
const signature = ref('')
let poll = null
const recording = ref(null)
let recordingCleanup = null
let stopSnapshots = null
let recordChunks = []
let screenNotes = []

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
  await openMeetingEditor(data)
  if (!props.embedded) {
    setPage({
      title: t('nav.chat'), subtitle: '', searchable: false,
      searchAction: { label: t('chat.clear'), icon: 'trash', onClick: clearChat },
    })
    store.searchHandler = null
  }
  await updateCounts()
  await nextTick(); scrollBottom()
}
async function refreshTurns() {
  const data = await api(`/api/chat?mode=${mode.value}&mark_seen=false`)
  const next = chatSignature(data)
  if (next !== signature.value) {
    turns.value = data.turns
    signature.value = next
    await openMeetingEditor(data)
    await updateCounts()
    await nextTick(); scrollBottom()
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
      navigate('nav.wiki')
      openItemDialog(item, 'NOTE', { inline: true, undoMessageId: turn.message.id })
    } catch (error) { notify(error.message, 'error') }
    break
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
function changeMode() { store.chatMode = mode.value; load() }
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
    } catch (_) { /* poll is a convenience */ }
  }, 900)
}
async function send() {
  const text = inputText.value.trim()
  if (!text) return
  inputText.value = ''
  await api('/api/chat', { method: 'POST', body: JSON.stringify({ text, mode: mode.value }) })
  await load()
}
function copy(text) {
  if (!text) return
  navigator.clipboard?.writeText(text).then(() => notify(t('chat.copied'), 'ok')).catch(() => {
    const area = document.createElement('textarea'); area.value = text; document.body.appendChild(area); area.select(); document.execCommand('copy'); area.remove(); notify(t('chat.copied'), 'ok')
  })
}
async function deleteTurn(id) { await api(`/api/chat/${id}`, { method: 'DELETE' }); notify(t('chat.deleted'), 'ok'); await load() }
async function retry(id) { await api(`/api/chat/${id}/retry`, { method: 'POST' }); await load() }
async function undo(messageId) { if (!messageId) return; await api(`/api/chat/message/${messageId}/undo`, { method: 'POST' }); notify(t('chat.undone'), 'ok'); await load(); await updateCounts() }
async function clearChat() {
  if (!confirm(t('chat.clear.title', { mode: t(`chat.mode.${mode.value}`) }) + '\n\n' + t('chat.clear.body'))) return
  const result = await api(`/api/chat/clear/${mode.value}`, { method: 'DELETE' })
  notify(t('chat.clear.done', { n: result.removed }), 'ok'); await load()
}
function showPrompt(prompt) { promptText.value = prompt }
function insertTextBlock(text) {
  const block = `${t('meeting.screen.label')} (${new Date().toLocaleTimeString(store.language === 'de' ? 'de-DE' : 'en-GB', { hour: '2-digit', minute: '2-digit' })}):\n${(text || '').trim()}`
  inputText.value = inputText.value.trim() ? `${inputText.value.trim()}\n\n${block}` : block
  notify(text ? t('chat.screen.inserted') : t('chat.screen.no_text'), 'ok')
}
async function postImage(blob) {
  const response = await fetch('/api/chat/image', { method: 'POST', headers: { 'Content-Type': blob.type || 'image/png' }, body: blob })
  const data = await response.json(); if (!response.ok) throw new Error(data.detail || response.statusText); return data
}
async function postPath(text) {
  const response = await fetch('/api/chat/image-path', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text }) })
  const data = await response.json(); if (!response.ok) throw new Error(data.detail || response.statusText); return data
}
async function insertScreenText() {
  try { const result = await api('/api/chat/screen', { method: 'POST' }); insertTextBlock(result.text) }
  catch (error) { notify(t('chat.screen.failed', { error: error.message }), 'error') }
}
async function insertClipboard() {
  if (!navigator.clipboard?.read) { notify(t('chat.paste.hint'), 'info'); return }
  try {
    for (const item of await navigator.clipboard.read()) {
      const imageType = item.types.find(type => type.startsWith('image/'))
      if (imageType) { insertTextBlock((await postImage(await item.getType(imageType))).text); return }
      if (item.types.includes('text/plain')) {
        const result = await postPath(await (await item.getType('text/plain')).text())
        if (result.text === null) notify(t('chat.image.none'), 'info'); else insertTextBlock(result.text)
        return
      }
    }
    notify(t('chat.image.none'), 'info')
  } catch (_) { notify(t('chat.image.no_tool'), 'error') }
}
async function onPaste(event) {
  const item = [...(event.clipboardData?.items || [])].find(entry => entry.type.startsWith('image/'))
  if (item) {
    event.preventDefault(); const file = item.getAsFile(); if (!file) return
    try { insertTextBlock((await postImage(file)).text) } catch (error) { notify(t('chat.screen.failed', { error: error.message }), 'error') }
    return
  }
  const text = event.clipboardData?.getData('text/plain')?.trim()
  if (text && /(?:^|\n)(?:file:\/\/|\/).+\.(?:png|jpe?g|webp|bmp|gif|tiff?)$/i.test(text)) {
    event.preventDefault()
    try { const result = await postPath(text); insertTextBlock(result.text) } catch (error) { notify(t('chat.screen.failed', { error: error.message }), 'error') }
  }
}
async function toggleAutoScreen(event) {
  if (event.target.checked) {
    const seconds = store.autoScreenSeconds || 60; store.screenAuto = seconds
    await api('/api/settings', { method: 'PATCH', body: JSON.stringify({ key: 'screen_auto', value: String(seconds) }) })
    notify(t('chat.auto_screen.on', { seconds }), 'ok')
  } else {
    store.autoScreenSeconds = store.screenAuto || 60; store.screenAuto = 0
    await api('/api/settings', { method: 'PATCH', body: JSON.stringify({ key: 'screen_auto', value: '0' }) })
    notify(t('chat.auto_screen.off'), 'info')
  }
}
async function recordingStream(mic) {
  if (mode.value !== 'MEETING' || !navigator.mediaDevices?.getDisplayMedia) return { stream: mic, cleanup: null, sharedAudio: false, display: null }
  let display
  try { display = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: true }) } catch (_) { return { stream: mic, cleanup: null, sharedAudio: false, display: null } }
  const audioTracks = display.getAudioTracks()
  const cleanup = () => display.getTracks().forEach(track => track.stop())
  if (!audioTracks.length) return { stream: mic, cleanup, sharedAudio: false, display }
  const context = new AudioContext(); const destination = context.createMediaStreamDestination()
  context.createMediaStreamSource(mic).connect(destination); context.createMediaStreamSource(new MediaStream(audioTracks)).connect(destination)
  return { stream: destination.stream, sharedAudio: true, display, cleanup: () => { display.getTracks().forEach(track => track.stop()); context.close().catch(() => {}) } }
}
function startSnapshots(display) {
  const seconds = Math.max(10, Number(store.screenAuto) || 60)
  const video = document.createElement('video'); video.muted = true; video.playsInline = true; video.style.display = 'none'; video.srcObject = display; document.body.appendChild(video)
  const canvas = document.createElement('canvas'); let stopped = false
  const capture = async () => {
    if (stopped || video.readyState < 2 || !video.videoWidth) return
    canvas.width = video.videoWidth; canvas.height = video.videoHeight; canvas.getContext('2d').drawImage(video, 0, 0)
    const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/png')); if (!blob) return
    try {
      const response = await fetch('/api/chat/image', { method: 'POST', headers: { 'Content-Type': 'image/png' }, body: blob })
      if (!response.ok) return
      const result = await response.json()
      if (result.text?.trim()) screenNotes.push(`${t('meeting.screen.label')} (${new Date().toLocaleTimeString(store.language === 'de' ? 'de-DE' : 'en-GB', { hour: '2-digit', minute: '2-digit' })}):\n${result.text.trim()}`)
    } catch (_) { /* snapshot is evidence */ }
  }
  video.addEventListener('loadedmetadata', () => video.play().catch(() => {}))
  setTimeout(capture, 1500); const timer = setInterval(capture, seconds * 1000)
  return () => { stopped = true; clearInterval(timer); video.pause(); video.srcObject = null; video.remove() }
}
function recordingMimeType() {
  // WebKitGTK's default MediaRecorder has no MIME type and emits empty blobs;
  // naming the format explicitly is what makes audio capture work there.
  const candidates = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/ogg']
  return candidates.find(type => window.MediaRecorder.isTypeSupported?.(type)) || ''
}
async function toggleRecording() {
  if (recording.value) { recording.value.stop(); return }
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) { notify(t('voice.unavailable', { error: 'MediaRecorder' }), 'error'); return }
  try {
    const mic = await navigator.mediaDevices.getUserMedia({ audio: true })
    const { stream, cleanup, sharedAudio, display } = await recordingStream(mic)
    const mimeType = recordingMimeType()
    const recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined); recordChunks = []; screenNotes = []; recordingCleanup = cleanup
    recorder.ondataavailable = event => { if (event.data.size) recordChunks.push(event.data) }
    recorder.onstop = async () => {
      stopSnapshots?.(); stopSnapshots = null; recordingCleanup?.(); recordingCleanup = null; mic.getTracks().forEach(track => track.stop()); recording.value = null
      const blob = new Blob(recordChunks, { type: recorder.mimeType || mimeType || 'audio/webm' }); if (!blob.size) { notify(t('voice.failed', { error: 'empty recording' }), 'error'); return }
      notify(t('voice.transcribing.long'), 'info')
      try {
        const form = new FormData(); form.append('audio', blob, `recording.${blob.type.includes('ogg') ? 'ogg' : 'webm'}`); form.append('screen_text', screenNotes.join('\n\n'))
        const response = await fetch(`/api/chat/record?mode=${mode.value}`, { method: 'POST', body: form })
        if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail || response.statusText)
        await load()
      } catch (error) { notify(t('voice.failed', { error: error.message }), 'error') }
    }
    recorder.start(1000); recording.value = recorder
    if (display) stopSnapshots = startSnapshots(display)
    notify(sharedAudio ? t('voice.recording.clock', { clock: '0:00' }) : t('voice.recording'), 'info')
  } catch (error) { notify(t('voice.unavailable', { error: error.message }), 'error') }
}
defineExpose({ clearChat })
onMounted(async () => { await load(); await nextTick(); resizeInput(); await startPoll() })
onUnmounted(() => { clearInterval(poll); stopSnapshots?.(); recordingCleanup?.() })
</script>

<template>
  <div class="chat-view">
    <div ref="messagesEl" class="chat-messages">
      <div v-if="!turns.length" class="empty" style="text-align:center">{{ t('chat.empty', { mode: t(`chat.mode.${mode}`) }) }}</div>
      <ChatTurn v-for="turn in turns" :key="turn.capture.id" :turn="turn" @copy="copy" @delete="deleteTurn" @retry="retry" @undo="undo" @prompt="showPrompt" />
    </div>
    <div class="chat-composer">
      <textarea ref="inputEl" v-model="inputText" class="chat-input" rows="1" :placeholder="t('chat.input.hint')" @keydown.enter.exact.prevent="send" @paste="onPaste"></textarea>
      <div class="chat-composer-actions">
        <DropdownSelect v-model="mode" variant="compact" :options="modeOptions" :counts="counts" :title="t('chat.mode')" @change="changeMode" />
        <label v-if="mode === 'MEETING'" class="auto-screen"><input type="checkbox" :checked="store.screenAuto > 0" @change="toggleAutoScreen"> {{ t('chat.auto_screen') }}</label>
        <div class="chat-composer-buttons">
          <button class="icon-btn" :title="t('chat.image')" @click="insertClipboard"><Icon name="image" :size="20" /></button>
          <button class="icon-btn" :title="t('chat.screen')" @click="insertScreenText"><Icon name="screen" :size="20" /></button>
          <button class="icon-btn" :class="{ 'is-recording': !!recording }" :title="recording ? t('chat.voice.stop') : t('chat.voice')" :aria-pressed="!!recording" @click="toggleRecording"><Icon name="mic" :size="20" /></button>
          <button class="icon-btn" :title="t('chat.send')" @click="send"><Icon name="send" :size="20" /></button>
        </div>
      </div>
    </div>

    <div v-if="promptText" class="modal-backdrop" @click.self="promptText = ''">
      <div class="modal">
        <h2>{{ t('tasks.prompt.title') }}</h2>
        <div class="muted">{{ t('tasks.prompt.hint') }}</div>
        <textarea style="width:100%;min-height:260px;margin-top:8px">{{ promptText }}</textarea>
        <div class="modal-actions"><button class="btn secondary" @click="promptText = ''">{{ t('action.close') }}</button><button class="btn primary" @click="copy(promptText); promptText = ''">{{ t('action.copy') }}</button></div>
      </div>
    </div>
  </div>
</template>
