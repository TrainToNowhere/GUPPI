<script setup>
// The entries an Ask answer is read from (task 1523): shown while the model still reads —
// the search takes a second, the answer minutes — and kept under the answer as its sources.
// A long note shows its summary (task 1536) — often the answer itself, a second after asking — and says when that
// summary was written before the note's last change (task 1671).
// After a ranked search only the hits near the best are named (`best`, E165); the model still reads all.
// A click opens the entry.
import {t} from '../../store'
import {openEditor} from '../../editor'

defineProps({
  found: {type: Object, required: true}, // {entries: [{id, title, type, summary}], total, best}
})
</script>

<template>
  <div v-if="found.entries?.length" class="chat-found">
    <div class="kicker">{{
        found.best ? t('chat.found.best', {n: found.total})
            : found.total > found.entries.length ? t('chat.found.some', {n: found.total}) : t('chat.found')
      }}
    </div>
    <button v-for="entry in found.entries" :key="entry.id" class="chat-cue-line" type="button"
            @click.stop="openEditor({id: entry.id})">
      • <strong>{{ entry.title }}</strong> <span class="muted">{{ t(`item.type.${entry.type}`) }}</span>
      <span v-if="entry.summary" class="chat-found-summary">{{ entry.summary }}</span>
      <span v-if="entry.summary_stale" class="summary-stale">{{ t('item.summary.stale') }}</span>
    </button>
  </div>
</template>
