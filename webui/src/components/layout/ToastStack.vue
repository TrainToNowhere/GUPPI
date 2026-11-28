<script setup>
import {store} from '../../store'
import {dismissNotice, notify} from '../../notify'

// The action (an undo) may be async and may fail: the toast goes away at once,
// a failure is reported as a notice of its own instead of an unhandled rejection.
async function act(notice) {
  dismissNotice(notice.id)
  try {
    await notice.action?.()
  } catch (error) {
    notify(error?.message || String(error), 'error')
  }
}
</script>

<template>
  <div v-if="store.notices.length" class="toast-stack">
    <div v-for="notice in store.notices" :key="notice.id" :class="`toast--${notice.kind}`" class="toast"
         @click="notice.actionLabel ? null : dismissNotice(notice.id)">
      <span>{{ notice.message }}</span>
      <button v-if="notice.actionLabel" class="toast-action" @click.stop="act(notice)">{{ notice.actionLabel }}</button>
    </div>
  </div>
</template>
