<script setup>
import {store} from '../../store'
import {notify} from '../../notify'

function dismiss(id) {
  store.notices = store.notices.filter(notice => notice.id !== id)
}

// The action (an undo) may be async and may fail: the toast goes away at once,
// a failure is reported as a notice of its own instead of an unhandled rejection.
async function act(notice) {
  dismiss(notice.id)
  try {
    await notice.action?.()
  } catch (error) {
    notify(error?.message || String(error), 'error')
  }
}
</script>

<template>
  <div v-if="store.notices.length" class="toast-stack">
    <div v-for="notice in store.notices" :key="notice.id" :class="notice.kind" class="toast"
         @click="notice.actionLabel ? null : dismiss(notice.id)">
      <span>{{ notice.message }}</span>
      <button v-if="notice.actionLabel" class="toast-action" @click.stop="act(notice)">{{ notice.actionLabel }}</button>
    </div>
  </div>
</template>
