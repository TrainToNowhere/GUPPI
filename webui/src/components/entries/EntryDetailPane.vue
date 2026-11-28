<script setup>
import {store, t} from '../../store'
import {ICON_SIZE} from '../../icons'
import Icon from '../ui/Icon.vue'
import EntryDetail from './EntryDetail.vue'

// The detail pane of the entries page, right of the list. On every other page
// an entry opens in EntryDialog. The pane always stands: without a chosen
// entry it says what to do. Escape (handled in EntryDetail) or a second click
// on the row closes the entry.
</script>

<template>
  <section class="entry-detail-pane">
    <EntryDetail v-if="store.editor?.item" :item="store.editor.item"/>
    <div v-else class="entry-detail-pane-empty">
      <Icon :size="ICON_SIZE.hero" name="entries"/>
      <span class="entry-detail-pane-empty-title">{{ t('entries.detail.empty.title') }}</span>
      <span class="entry-detail-pane-empty-hint">{{ t('entries.detail.empty.hint') }}</span>
    </div>
  </section>
</template>
