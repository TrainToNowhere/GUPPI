<script setup>
// One key figure: label, big value, a line of context; an optional action
// (an icon button) in the top right corner.
defineProps({
  label: {type: String, required: true},
  value: {type: [String, Number], required: true},
  sub: {type: String, default: ''},
  danger: {type: Boolean, default: false},
})
</script>

<template>
  <div class="stat-kpi">
    <div class="stat-kpi-head">
      <span class="stat-kpi-label">{{ label }}</span>
      <slot name="action"/>
    </div>
    <span :class="{'stat-kpi-value--danger': danger}" class="stat-kpi-value truncate">{{ value }}</span>
    <span class="stat-kpi-sub">{{ sub }}</span>
  </div>
</template>
