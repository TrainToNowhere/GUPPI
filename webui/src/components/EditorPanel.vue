<script setup>
import {computed} from 'vue'
import {store, t} from '../store'
import Icon from './Icon.vue'
import ItemDetail from './ItemDetail.vue'

// The detail pane of the entries page, right of the list. On every other page
// an entry opens in EditorDialog. The pane always stands: without a chosen
// entry it says what to do. Escape (handled in ItemDetail) or a second click
// on the row closes the entry.
const editor = computed(() => store.editor || {open: false, item: null, occurrence: null})
</script>

<template>
  <section class="entries-detail">
    <ItemDetail v-if="editor.item" :item="editor.item"/>
    <div v-else class="entries-detail-empty">
      <Icon :size="28" name="backlog"/>
      <span class="entries-detail-empty-title">{{ t('entries.detail.empty.title') }}</span>
      <span class="entries-detail-empty-hint">{{ t('entries.detail.empty.hint') }}</span>
    </div>
  </section>
</template>
