<script setup>
// The bucket labels under a bar chart; one column per bucket, same grid as
// the bars (the grid itself is set by the parent via --buckets).
defineProps({labels: {type: Array, required: true}})
</script>

<template>
  <div class="stat-axis">
    <span v-for="(label, index) in labels" :key="index" class="stat-axis-label">{{ label }}</span>
  </div>
</template>
