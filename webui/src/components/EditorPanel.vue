<script setup>
import {computed} from 'vue'
import {store, t} from '../store'
import ItemDetail from './ItemDetail.vue'

// The editor is a column of the workspace, like chat and search: the
// list stays a list, the entry stands next to it. No X button — the
// editor belongs to the list; Escape (handled in ItemDetail) or a second
// click on the entry closes it.
//
// With the list the editor always stands: if no entry is chosen yet,
// the column waits for one. Without a list (overview, settings) the
// editor only opens when an entry is open.
const editor = computed(() => store.editor || {open: false, item: null, occurrence: null})
</script>

<template>
  <section class="tile tile--shell editor-tile">
    <div class="editor-tile-body">
      <ItemDetail v-if="editor.item" :item="editor.item"/>
      <!-- No entry chosen yet: the column waits. -->
      <div v-else class="item-detail-placeholder">{{ t('list.detail.placeholder') }}</div>
    </div>
  </section>
</template>
