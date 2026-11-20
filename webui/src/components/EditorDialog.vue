<script setup>
import {computed, onBeforeUnmount, onMounted, ref} from 'vue'
import {closeEditor, store, t} from '../store'
import {trapTab, useDialogFocus} from '../dialogFocus'
import Icon from './Icon.vue'
import ItemDetail from './ItemDetail.vue'

// The editor as a modal over any page. The body is the same ItemDetail the
// the entries page shows as a detail pane; this component adds the frame: header
// with kicker, archive and close, and the "Done" footer that saves what is
// pending and closes.
const detail = ref(null)
const dialogEl = ref(null)
// Focus moves into the dialog, Tab stays inside, and the focus goes back to the
// row that opened it.
useDialogFocus(dialogEl, {initial: 'self'})
const item = computed(() => store.editor.item)

const typeIcons = {
  TASK: 'tasks',
  IDEA: 'ideas',
  GOAL: 'goals',
  SHOPPING_ITEM: 'shopping',
  NOTE: 'wiki',
  APPOINTMENT: 'appointments',
}
const statusKey = computed(() => item.value?.archived_at ? 'archived' : item.value?.done ? 'done' : 'open')
const kicker = computed(() => `${t(`item.type.${item.value?.type}`)} · ${t(`item.status.${statusKey.value}`)}`)

// Every way out saves what is pending (Escape, backdrop, close button), like
// "Done": status and project already act at once, so a silent discard of the
// remaining fields would lose work. A failed save keeps the dialog open.
function leave() {
  if (detail.value) detail.value.finish()
  else closeEditor()
}

// An open dropdown or date picker takes the Escape key first; it marks the
// event as handled.
function onKeydown(event) {
  if (event.key !== 'Escape' || event.defaultPrevented) return
  event.preventDefault()
  leave()
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <Teleport to="#modal-root">
    <div class="modal-backdrop editor-dialog-backdrop" @mousedown.self="leave">
      <div ref="dialogEl" :aria-label="t('item.edit')" aria-modal="true" class="editor-dialog" role="dialog"
           tabindex="-1" @keydown="trapTab($event, dialogEl)">
        <div class="editor-dialog-head">
          <span class="editor-dialog-kicker">
            <Icon :name="typeIcons[item?.type] || 'tasks'" :size="16"/>{{ kicker }}
          </span>
          <button v-if="!store.editor.occurrence && !item?.archived_at" :aria-label="t('item.archive')"
                  :data-tip="t('item.archive')" class="icon-btn icon-btn--row tip" type="button"
                  @click="detail?.archive()">
            <Icon :size="18" name="archive"/>
          </button>
          <button :aria-label="t('action.close')" :data-tip="t('action.close')" class="icon-btn icon-btn--row tip"
                  type="button" @click="leave">
            <Icon :size="18" name="x"/>
          </button>
        </div>
        <div class="editor-dialog-body">
          <ItemDetail ref="detail" :item="item" dialog/>
        </div>
        <div class="editor-dialog-foot">
          <button class="btn primary btn--dialog" type="button" @click="detail?.finish()">{{
              t('editor.finish')
            }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>
