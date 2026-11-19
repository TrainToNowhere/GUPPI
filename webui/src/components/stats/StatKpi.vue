<script setup>
// One key figure: label, big value, a line of context.
defineProps({
  label: {type: String, required: true},
  value: {type: [String, Number], required: true},
  sub: {type: String, default: ''},
  danger: {type: Boolean, default: false},
})
</script>

<template>
  <div class="stat-kpi">
    <span class="stat-kpi-label">{{ label }}</span>
    <span :class="{'stat-kpi-value--danger': danger}" class="stat-kpi-value">{{ value }}</span>
    <span class="stat-kpi-sub">{{ sub }}</span>
  </div>
</template>
