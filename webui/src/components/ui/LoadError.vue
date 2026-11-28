<script setup>
import {t} from '../../store'

// A failed load with a retry button; `error` is the message to show.
defineProps({error: {type: String, required: true}})
defineEmits(['retry'])
</script>

<template>
  <div class="empty" role="alert">
    {{ t('error.load', {error}) }}
    <div>
      <button class="btn btn--outlined" type="button" @click="$emit('retry')">{{ t('action.retry') }}</button>
    </div>
  </div>
</template>
