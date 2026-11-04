<script setup>
import { computed } from 'vue'
import { store, navigate } from '../store'
import Icon from './Icon.vue'

const navItems = computed(() => store.nav.map((item, index) => ({
  ...item,
  break: index > 0 && item.group !== store.nav[index - 1].group,
})))
</script>

<template>
  <aside class="sidebar collapsed">
    <div class="sidebar-nav">
      <div v-for="node in navItems" :key="node.key" class="nav-item"
           :class="{ active: store.currentKey === node.key, 'rail-break': node.break }"
           :data-key="node.key" :data-tip="node.label" :aria-label="node.label" @click="navigate(node.key)">
        <span class="nav-icon"><Icon :name="node.icon" :size="23" /></span>
      </div>
    </div>
  </aside>
</template>
