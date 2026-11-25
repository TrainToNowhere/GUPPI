<script setup>
import StatSparkline from './StatSparkline.vue'

// One key figure: label, big value, a line of context; an optional action
// (an icon button) in the top right corner, and an optional trend line across
// the period's buckets in a column of its own on the right.
defineProps({
  label: {type: String, required: true},
  value: {type: [String, Number], required: true},
  sub: {type: String, default: ''},
  danger: {type: Boolean, default: false},
  // [{value, tip}] per bucket, oldest first; null means no line.
  trend: {type: Array, default: null},
})
</script>

<template>
  <div :class="{'stat-kpi--trend': trend}" class="stat-kpi">
    <div class="stat-kpi-head">
      <span class="stat-kpi-label">{{ label }}</span>
      <slot name="action"/>
    </div>
    <span :class="{'stat-kpi-value--danger': danger}" class="stat-kpi-value truncate">{{ value }}</span>
    <span class="stat-kpi-sub">{{ sub }}</span>
    <StatSparkline v-if="trend" :label="label" :points="trend"/>
  </div>
</template>
