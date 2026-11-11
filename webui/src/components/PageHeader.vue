<script setup>
import {computed} from 'vue'
import {store} from '../store'
import Icon from './Icon.vue'
import {navIcon} from '../nav'

const pageIcon = computed(() => navIcon(store.currentKey, store.nav.find(entry => entry.key === store.currentKey)?.icon || 'today'))
// A count in the header makes the views distinguishable at a glance — the
// subtitle says what they are, the badge says how full they are.
const count = computed(() => store.page.count)
</script>

<template>
  <div class="page-header">
    <div class="page-title-row">
      <span class="page-title-icon"><Icon :name="pageIcon" :size="24"/></span>
      <h1 id="page-title" class="page-title">{{ store.page.title }}</h1>
      <span v-if="count != null" :title="String(count)" class="count-badge page-count-badge">{{ count }}</span>
    </div>
    <div id="page-subtitle" class="page-subtitle">{{ store.page.subtitle }}</div>
    <!-- A view can put its own controls here (Teleport to #page-actions). -->
    <div id="page-actions" class="page-actions"></div>
  </div>
</template>
