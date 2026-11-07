<script setup>
import {computed, onMounted, onUnmounted} from 'vue'
import {closeEditor, store, t} from '../store'
import ItemDetail from './ItemDetail.vue'
import ItemEditorView from '../views/ItemEditorView.vue'

// Der Editor ist eine Spalte des Arbeitsbereichs, wie Chat und Suche: die
// Liste bleibt eine Liste, der Eintrag steht daneben. Kein X-Knopf — der
// Editor gehört zur Liste, Escape oder ein zweiter Klick auf den Eintrag
// schließt ihn.
//
// Mit der Liste steht der Editor immer: ist noch kein Eintrag gewählt,
// wartet die Spalte auf einen. Ohne Liste (Übersicht, Einstellungen) öffnet
// der Editor nur, wenn ein Eintrag offen ist.
const editor = computed(() => store.editor || {open: false, item: null, mode: 'detail', type: 'TASK'})
const isNew = computed(() => editor.value.mode === 'new')

function onKeydown(event) {
  if (event.key !== 'Escape') return
  if (!editor.value.open) return
  // Das Detailfeld behandelt Escape selbst, solange es bearbeitet wird.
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
      <!-- Noch kein Eintrag gewählt: die Spalte wartet. -->
      <div v-else class="item-detail-placeholder">{{ t('list.detail.placeholder') }}</div>
    </div>
  </section>
</template>
