<script setup>
import { computed } from 'vue'
import { store } from '../store'
import Icon from './Icon.vue'
import { navIcon } from '../nav'

const pageIcon = computed(() => navIcon(store.currentKey, store.nav.find(entry => entry.key === store.currentKey)?.icon || 'today'))
</script>

<template>
  <div class="page-header">
    <div class="page-title-row">
      <span class="page-title-icon"><Icon :name="pageIcon" :size="24" /></span>
      <h1 id="page-title" class="page-title">{{ store.page.title }}</h1>
    </div>
    <div id="page-subtitle" class="page-subtitle">{{ store.page.subtitle }}</div>
  </div>
</template>
