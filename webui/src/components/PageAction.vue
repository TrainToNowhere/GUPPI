<script setup>
import { store } from '../store'
import Icon from './Icon.vue'
</script>

<template>
  <button v-if="store.page.action && !store.dialog?.inline" class="fab" type="button"
          :title="store.page.action.label" :aria-label="store.page.action.label"
          @click="store.page.action.onClick">
    <Icon name="plus" :size="24" />
  </button>
</template>
