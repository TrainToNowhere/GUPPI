<script setup>
import {ICON_SIZE} from '../../icons'
import Icon from '../ui/Icon.vue'

// A card of the statistics page: icon, title, an optional slot in the head
// (legend) and the body. `empty` swaps the body for a placeholder text.
defineProps({
  icon: {type: String, required: true},
  title: {type: String, required: true},
  wide: {type: Boolean, default: false},
  empty: {type: String, default: ''},
  danger: {type: Boolean, default: false},
})
</script>

<template>
  <section :class="{'stat-card--wide': wide, 'stat-card--danger': danger}" class="tile tile--flush stat-card">
    <header class="stat-card-head">
      <span class="stat-card-icon"><Icon :name="icon" :size="ICON_SIZE.control"/></span>
      <h2 class="stat-card-title">{{ title }}</h2>
      <div v-if="$slots.head" class="stat-card-legend">
        <slot name="head"/>
      </div>
    </header>
    <p v-if="empty" class="stat-empty">{{ empty }}</p>
    <slot v-else/>
  </section>
</template>
