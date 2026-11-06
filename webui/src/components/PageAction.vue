<script setup>
import {computed} from 'vue'
import {store} from '../store'
import Icon from './Icon.vue'

// The plus button belongs to the overview page only — everywhere else, new
// entries come from the chat or from the search. The overview's button opens
// whatever the page decides to make of it.
const isOverview = computed(() => store.currentKey === 'nav.today')
</script>

<template>
  <button v-if="isOverview && store.page.action" :aria-label="store.page.action.label" :title="store.page.action.label"
          class="fab" type="button"
          @click="store.page.action.onClick">
    <Icon :size="24" name="plus"/>
  </button>
</template>
