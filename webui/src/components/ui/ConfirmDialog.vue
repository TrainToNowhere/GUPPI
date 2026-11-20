<script setup>
import {pendingConfirm, settleConfirm} from '../../composables/useConfirm'
import {t} from '../../store'
import ModalDialog from './ModalDialog.vue'

// The one instance of the app (see useConfirm): shows the pending question.
</script>

<template>
  <ModalDialog v-if="pendingConfirm" :title="pendingConfirm.title" initial="[data-autofocus]"
               @close="settleConfirm(false)">
    <div v-if="pendingConfirm.body" class="muted">{{ pendingConfirm.body }}</div>
    <template #actions>
      <button class="btn outlined btn--dialog" type="button" @click="settleConfirm(false)">{{ t('action.cancel') }}
      </button>
      <button class="btn primary btn--dialog" data-autofocus type="button" @click="settleConfirm(true)">{{
        pendingConfirm.confirmLabel
        }}
      </button>
    </template>
  </ModalDialog>
</template>
