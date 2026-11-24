<script setup>
import {computed} from 'vue'
import {t} from '../../store'
import ChatUserBubble from './ChatUserBubble.vue'
import ChatAnswerBubble from './ChatAnswerBubble.vue'
import ChatEntryBubble from './ChatEntryBubble.vue'

// One turn of the chat as up to three kinds of bubbles in a row: what the user
// said, the answer (unless the entries it created say it all) and one bubble
// per entry the answer created.
const props = defineProps({turn: {type: Object, required: true}})
const emit = defineEmits(['copy', 'retry', 'undo', 'prompt', 'open', 'open-context', 'remove-entry', 'rename'])
const capture = computed(() => props.turn.capture)
const message = computed(() => props.turn.message)
const summary = computed(() => message.value?.summary || {})
// The entries of this answer that no category fit: they stand under
// "Unsortiert", and the bubble says so in its last sentence. A meeting page is
// a new entry too.
const uncategorized = computed(() => {
  if (summary.value.undone) return []
  const titles = (summary.value.uncategorised || []).map(entry => entry.title)
  const meeting = summary.value.meeting
  if (meeting?.text && !meeting.category) titles.push(meeting.title)
  return titles.filter(Boolean)
})
const uncategorizedText = computed(() => {
  const titles = uncategorized.value
  if (!titles.length) return ''
  return titles.length === 1
      ? t('chat.uncategorised.one', {title: titles[0]})
      : t('chat.uncategorised.many', {titles: titles.map(title => t('chat.uncategorised.quote', {title})).join(', ')})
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
// a heading without a text. A "Denk dran" (cues) is a text of its own: the
// memory speaking up must not be hidden behind the created bubbles.
const showAnswer = computed(() => {
  const s = summary.value
  if (capture.value.status !== 'DONE' || s.meeting || s.undone) return true
  if (!created.value.length) return true
  return Boolean(
      s.answer || s.query || s.tasks || s.applied?.length ||
      s.research || s.unresolved?.length || s.cues?.length || uncategorizedText.value
  )
})
</script>

<template>
  <ChatUserBubble :capture="capture" @copy="emit('copy', $event)" @open-context="emit('open-context', $event)"/>

  <ChatAnswerBubble v-if="showAnswer" :created="created" :turn="turn" :uncategorized-text="uncategorizedText"
                    @copy="emit('copy', $event)" @open="emit('open', $event)" @prompt="emit('prompt', $event)"
                    @retry="emit('retry', $event)" @undo="emit('undo', $event)"/>

  <ChatEntryBubble v-for="entry in created" :key="`created-${entry.id}`" :entry="entry"
                   :message-id="message?.id" :removable="canRemoveCreated" :time="createdTime"
                   @copy="emit('copy', $event)" @open="emit('open', $event)"
                   @remove-entry="emit('remove-entry', $event)" @rename="emit('rename', $event)"/>
</template>
