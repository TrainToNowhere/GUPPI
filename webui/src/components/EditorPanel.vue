<script setup>
import {computed, onMounted, onUnmounted} from 'vue'
import {closeEditor, store, t} from '../store'
import ItemDetail from './ItemDetail.vue'
import ItemEditorView from '../views/ItemEditorView.vue'

// The editor is a column of the workspace, like chat and search: the
// list stays a list, the entry stands next to it. No X button — the
// editor belongs to the list; Escape or a second click on the entry
// closes it.
//
// With the list the editor always stands: if no entry is chosen yet,
// the column waits for one. Without a list (overview, settings) the
// editor only opens when an entry is open.
const editor = computed(() => store.editor || {open: false, item: null, mode: 'detail', type: 'TASK'})
const isNew = computed(() => editor.value.mode === 'new')

function onKeydown(event) {
  if (event.key !== 'Escape') return
  if (!editor.value.open) return
  // The detail field handles Escape itself while it is being edited.
  if (editor.value.mode === 'detail') return
  closeEditor()
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onUnmounted(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <section class="tile tile--shell editor-tile">
    <div class="editor-tile-body">
      <ItemEditorView v-if="isNew" inline/>
      <ItemDetail v-else-if="editor.item" :item="editor.item"/>
      <!-- No entry chosen yet: the column waits. -->
      <div v-else class="item-detail-placeholder">{{ t('list.detail.placeholder') }}</div>
    </div>
  </section>
</template>
