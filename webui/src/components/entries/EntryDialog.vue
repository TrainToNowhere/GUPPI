<script setup>
import {computed, onBeforeUnmount, onMounted, ref} from 'vue'
import {store, t} from '../../store'
import {closeEditor} from '../../editor'
import {typeIcon} from '../../nav'
import {trapTab, useDialogFocus} from '../../dialogFocus'
import {ICON_SIZE} from '../../icons'
import Icon from '../ui/Icon.vue'
import EntryDetail from './EntryDetail.vue'

// The editor as a modal over any page. The body is the same EntryDetail the
// entries page shows as a detail pane; this component adds the frame: header
// with kicker, archive and close, and the "Done" footer that saves what is
// pending and closes.
const detail = ref(null)
const dialogEl = ref(null)
// Focus moves into the dialog, Tab stays inside, and the focus goes back to the
// row that opened it.
useDialogFocus(dialogEl, {initial: 'self'})
const item = computed(() => store.editor.item)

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
    <div class="modal-backdrop entry-dialog-backdrop" @mousedown.self="leave">
      <div ref="dialogEl" :aria-label="t('item.edit')" aria-modal="true" class="entry-dialog" role="dialog"
           tabindex="-1" @keydown="trapTab($event, dialogEl)">
        <div class="entry-dialog-head">
          <span class="entry-dialog-kicker">
            <Icon :name="typeIcon(item?.type)" :size="ICON_SIZE.control"/>{{ kicker }}
            <!-- The id, so an entry named by its number in a chat or a note can be told apart and found again. -->
            <span v-if="item?.id" :data-tip="t('item.id.tip')" class="entry-id tip">#{{ item.id }}</span>
          </span>
          <button v-if="!store.editor.occurrence && !item?.archived_at" :aria-label="t('item.archive')"
                  :data-tip="t('item.archive')" class="icon-btn icon-btn--row tip" type="button"
                  @click="detail?.archive()">
            <Icon :size="ICON_SIZE.toolbar" name="archive"/>
          </button>
          <button :aria-label="t('action.close')" :data-tip="t('action.close')" class="icon-btn icon-btn--row tip"
                  type="button" @click="leave">
            <Icon :size="ICON_SIZE.toolbar" name="x"/>
          </button>
        </div>
        <div class="entry-dialog-body">
          <EntryDetail ref="detail" :item="item" dialog/>
        </div>
        <div class="entry-dialog-foot">
          <button class="btn btn--primary btn--dialog" type="button" @click="detail?.finish()">{{
              t('editor.finish')
            }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>
