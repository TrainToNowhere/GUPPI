<script setup>
import {computed} from 'vue'

// The trend of one key figure across the period's buckets: a thin line in the
// de-emphasis ink, the current bucket marked in the accent. One series, so no
// legend — the tile's label names it. A bucket without a value (no request, so
// no mean time) is a gap, not a zero. Each bucket is a full-height column that
// carries its own tooltip, wider than the line it explains.
const props = defineProps({
  // [{value: number|null, tip: string}], oldest first.
  points: {type: Array, required: true},
  label: {type: String, required: true},
})

const values = computed(() => props.points.map((point) => point.value))
const known = computed(() => values.value.filter((value) => value !== null && value !== undefined))
const peak = computed(() => Math.max(...known.value, 0))
const drawn = computed(() => known.value.length > 1 && peak.value > 0)

function x(index) {
  const count = props.points.length
  return count > 1 ? (index / (count - 1)) * 100 : 50
}

function y(value) {
  // 0 at the bottom, the peak at the top; 2 units of air so the line is not cut.
  return 30 - (value / peak.value) * 28
}

// A bucket's hover column reaches halfway to its neighbours on either side.
function hit(index) {
  const step = props.points.length > 1 ? 100 / (props.points.length - 1) : 100
  const left = Math.max(0, x(index) - step / 2)
  const right = Math.min(100, x(index) + step / 2)
  const width = right - left
  // Where the point sits inside its column: the edge columns are half as wide.
  const at = width > 0 ? ((x(index) - left) / width) * 100 : 50
  return {left: `${left}%`, width: `${width}%`, '--at': `${at}%`}
}

// One path, broken where a bucket has no value.
const path = computed(() => {
  let d = ''
  let open = false
  values.value.forEach((value, index) => {
    if (value === null || value === undefined) {
      open = false
      return
    }
    d += `${open ? 'L' : 'M'}${x(index).toFixed(2)} ${y(value).toFixed(2)} `
    open = true
  })
  return d.trim()
})

const last = computed(() => {
  const index = values.value.length - 1
  const value = values.value[index]
  if (!drawn.value || value === null || value === undefined) return null
  return {left: `${x(index)}%`, top: `${(y(value) / 32) * 100}%`}
})
</script>

<template>
  <div v-if="drawn" :aria-label="label" class="stat-spark" role="img">
    <svg aria-hidden="true" class="stat-spark-svg" preserveAspectRatio="none" viewBox="0 0 100 32">
      <path :d="path" class="stat-spark-line" vector-effect="non-scaling-stroke"/>
    </svg>
    <i v-if="last" :style="last" class="stat-spark-now"/>
    <span v-for="(point, index) in points" :key="index" :data-tip="point.tip" :style="hit(index)"
          class="stat-spark-hit tip"/>
  </div>
  <div v-else aria-hidden="true" class="stat-spark stat-spark--empty"/>
</template>
