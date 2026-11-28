<script setup>
import BarAxis from './BarAxis.vue'

// One bucketed bar chart: the bars come in through the default slot, the axis
// labels sit below on the same --buckets grid. `variant` picks the
// `stat-bars--<variant>` modifier; `grid`/`dense` come from useBucketChart.
defineProps({
  variant: {type: String, required: true},
  labels: {type: Array, required: true},
  grid: {type: Object, required: true},
  dense: {type: Boolean, default: false},
})
</script>

<template>
  <div class="stat-chart">
    <div :class="[`stat-bars--${variant}`, {'stat-bars--dense': dense}]" :style="grid" class="stat-bars">
      <slot/>
    </div>
    <BarAxis :class="{'stat-bars--dense': dense}" :labels="labels" :style="grid"/>
  </div>
</template>
