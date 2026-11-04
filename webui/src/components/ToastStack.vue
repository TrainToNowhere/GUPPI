<script setup>
import { store } from '../store'

function dismiss(id) {
  store.notices = store.notices.filter(notice => notice.id !== id)
}

function act(notice) {
  notice.action?.()
  dismiss(notice.id)
}
</script>

<template>
  <div v-if="store.notices.length" class="toast-stack">
    <div v-for="notice in store.notices" :key="notice.id" class="toast" :class="notice.kind"
         @click="notice.actionLabel ? null : dismiss(notice.id)">
      <span>{{ notice.message }}</span>
      <button v-if="notice.actionLabel" class="toast-action" @click.stop="act(notice)">{{ notice.actionLabel }}</button>
    </div>
  </div>
</template>
