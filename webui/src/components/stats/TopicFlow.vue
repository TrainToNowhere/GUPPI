<script setup>
import {computed, ref} from 'vue'
import {store, t} from '../../store'
import {locale} from '../../format'
import {asDate} from '../../dates'
import {num} from '../../statsFormat'

// The topic flow (services/topics.py `_flow`): how attention moved over the
// period. One stream per busy topic, stacked around a centre line so the whole
// river widens and narrows with the activity; the quieter topics are counted
// in the legend. Pointing at a stream lets the others step back; a click searches.
const props = defineProps({
  flow: {type: Object, required: true},
  // 'topics' (tags, coloured by rank) or 'categories' (coloured by their
  // place in the category list, so an area keeps its colour in every period).
  lens: {type: String, default: 'topics'},
})
const PALETTE = 11
const emit = defineEmits(['search'])

const WIDTH = 1000
const HEIGHT = 200
const PAD = 6

const focused = ref(null)

// The quieter topics are not drawn: on a real tag set (72 % of the tags used
// once) their band was four times as wide as all streams together and buried
// them. The legend names how much activity they hold instead.
function colour(row, index) {
  const place = props.lens === 'categories' ? store.categories.indexOf(row.tag) : -1
  return `var(--data-${(place >= 0 ? place : index) % PALETTE + 1})`
}

const streams = computed(() => props.flow.series
    .map((row, index) => ({...row, key: row.tag, colour: colour(row, index)})))
const uncategorised = computed(() => (props.flow.uncategorised || []).reduce((a, b) => a + b, 0))
const otherTotal = computed(() => props.flow.other.reduce((a, b) => a + b, 0))

const count = computed(() => props.flow.buckets.length)
const totals = computed(() => Array.from({length: count.value},
    (_, i) => streams.value.reduce((sum, row) => sum + row.values[i], 0)))
const peak = computed(() => Math.max(1, ...totals.value))
const hasData = computed(() => totals.value.some(Boolean))


function x(i) {
  return count.value < 2 ? WIDTH / 2 : (i / (count.value - 1)) * WIDTH
}

// Smooth: between two buckets the curve leaves and arrives horizontally, so a
// stream never overshoots below zero the way a spline would.
function curve(points) {
  let d = ''
  points.forEach(([px, py], i) => {
    if (i === 0) {
      d += `M${px},${py}`
      return
    }
    const [qx, qy] = points[i - 1]
    const mid = (qx + px) / 2
    d += ` C${mid},${qy} ${mid},${py} ${px},${py}`
  })
  return d
}

const paths = computed(() => {
  const scale = (HEIGHT - 2 * PAD) / peak.value
  // Silhouette: every bucket's stack is centred on the middle line.
  const floor = totals.value.map((total) => HEIGHT / 2 - (total * scale) / 2)
  const below = floor.slice()
  return streams.value.map((row) => {
    const lower = below.map((y, i) => [x(i), y])
    const upper = below.map((y, i) => [x(i), y + row.values[i] * scale])
    upper.forEach(([, y], i) => {
      below[i] = y
    })
    const back = upper.slice().reverse()
    const d = `${curve(lower)} L${back[0][0]},${back[0][1]} ${curve(back).slice(1)} Z`
    return {...row, d, total: row.values.reduce((a, b) => a + b, 0)}
  })
})

function tip(row) {
  return t('stats.topics.flow.tip', {tag: row.tag, n: num(row.total)})
}

function short(iso) {
  const d = asDate(iso)
  return d ? new Intl.DateTimeFormat(locale(), {day: '2-digit', month: '2-digit'}).format(d) : ''
}

const ticks = computed(() => {
  const last = count.value - 1
  const picks = count.value > 2 ? [0, Math.round(last / 2), last] : [0, last]
  return [...new Set(picks)].filter((i) => i >= 0).map((i) => ({
    i,
    label: short(props.flow.buckets[i]),
    left: `${(x(i) / WIDTH) * 100}%`
  }))
})

function pick(row) {
  if (row.search) emit('search', row)
}
</script>

<template>
  <p v-if="!hasData" class="stat-empty">{{ t('stats.empty.topics') }}</p>
  <div v-else class="topic-flow" @mouseleave="focused = null">
    <svg :viewBox="`0 0 ${WIDTH} ${HEIGHT}`" aria-hidden="true" class="topic-flow-svg" preserveAspectRatio="none">
      <path v-for="row in paths" :key="row.key" :class="{'is-dim': focused !== null && focused !== row.key,
                                                        'is-link': row.search}"
            :d="row.d" :data-tip="tip(row)" :style="{fill: row.colour}" class="topic-flow-band tip"
            @click="pick(row)" @mouseenter="focused = row.key"/>
    </svg>
    <div class="topic-flow-axis">
      <span v-for="tick in ticks" :key="tick.i" :style="{left: tick.left}">{{ tick.label }}</span>
    </div>
    <div class="topic-flow-legend">
      <button v-for="row in paths" :key="row.key" :class="{'is-dim': focused !== null && focused !== row.key}"
              :disabled="!row.search" class="topic-flow-key" type="button" @blur="focused = null"
              @click="pick(row)" @focus="focused = row.key" @mouseenter="focused = row.key">
        <i :style="{background: row.colour}" class="stat-swatch"/>{{ row.tag }}
        <span class="stat-muted">{{ num(row.total) }}</span>
      </button>
      <span v-if="otherTotal" class="topic-flow-rest stat-muted">{{
          t(`stats.topics.flow.rest.${lens}`, {n: num(otherTotal), topics: num(props.flow.other_topics)})
        }}</span>
      <span v-if="uncategorised" class="topic-flow-rest stat-muted">{{
          t('stats.topics.flow.uncategorised', {n: num(uncategorised)})
        }}</span>
    </div>
  </div>
</template>
