<script setup>
import {t} from '../../store'
import {dateTime} from '../../format'
import ModalDialog from '../ui/ModalDialog.vue'

// Asks whether a change to a recurring appointment applies to this date only
// or to the whole series. `choice` is {item, action: 'edit' | 'delete'}.
defineProps({choice: {type: Object, required: true}})
defineEmits(['choose', 'close'])
</script>

<template>
  <ModalDialog :title="t(choice.action === 'edit' ? 'recurrence.scope.edit_title' : 'recurrence.scope.delete_title')"
               modal-class="scope-modal" @close="$emit('close')">
    <div class="muted scope-item-title">{{ choice.item.title }}</div>
    <div class="faint scope-item-date">{{ dateTime(choice.item.due_at) }}</div>
    <div class="setting scope-options">
      <button class="scope-option" @click="$emit('choose', 'occurrence')">
        <strong>{{ t('recurrence.scope.occurrence') }}</strong>
        <span>{{ dateTime(choice.item.due_at) }}</span>
      </button>
      <button class="scope-option" @click="$emit('choose', 'series')">
        <strong>{{ t('recurrence.scope.series') }}</strong>
        <span>{{ t('recurrence.scope.series_hint') }}</span>
      </button>
    </div>
    <template #actions>
      <button class="btn btn--outlined btn--dialog" type="button" @click="$emit('close')">{{
          t('action.cancel')
        }}
      </button>
    </template>
  </ModalDialog>
</template>
