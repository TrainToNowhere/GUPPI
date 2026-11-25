<script setup>
import {computed} from 'vue'
import {sparkGeometry} from '../../sparkline'

// The trend of one key figure across the period's buckets: a thin line in the
// de-emphasis ink, the current bucket marked in the accent. One series, so no
// legend — the tile's label names it. Gaps, lone points and all-zero series:
// sparkline.js. Each bucket is a full-height column that carries its own
// tooltip, wider than the line it explains.
const props = defineProps({
  // [{value: number|null, tip: string}], oldest first.
  points: {type: Array, required: true},
  label: {type: String, required: true},
})

const geometry = computed(() => sparkGeometry(props.points.map((point) => point.value)))

// The tooltips are for the mouse; a screen reader gets the first and the last
// bucket with the label (review 2026-11-25).
const spoken = computed(() => {
  const tips = props.points.map((point) => point.tip).filter(Boolean)
  if (!tips.length) return props.label
  return tips.length === 1 ? `${props.label}: ${tips[0]}` : `${props.label}: ${tips[0]} … ${tips[tips.length - 1]}`
})

// The drawing box is 32 high; a dot is placed in percent of it.
const BOX = 32

function hitStyle(hit) {
  return {left: `${hit.left}%`, width: `${hit.width}%`, '--at': `${hit.at}%`}
}
</script>

<template>
  <div v-if="geometry.drawn" :aria-label="spoken" class="stat-spark" role="img">
    <svg aria-hidden="true" class="stat-spark-svg" preserveAspectRatio="none" viewBox="0 0 100 32">
      <path v-if="geometry.path" :d="geometry.path" class="stat-spark-line" vector-effect="non-scaling-stroke"/>
    </svg>
    <i v-for="dot in geometry.dots" :key="dot.index" :style="{left: `${dot.x}%`, top: `${(dot.y / BOX) * 100}%`}"
       class="stat-spark-dot"/>
    <i v-if="geometry.last" :style="{left: `${geometry.last.x}%`, top: `${(geometry.last.y / BOX) * 100}%`}"
       class="stat-spark-now"/>
    <span v-for="(hit, index) in geometry.hits" :key="index" :data-tip="points[index].tip" :style="hitStyle(hit)"
          class="stat-spark-hit tip"/>
  </div>
  <div v-else aria-hidden="true" class="stat-spark stat-spark--empty"/>
</template>
