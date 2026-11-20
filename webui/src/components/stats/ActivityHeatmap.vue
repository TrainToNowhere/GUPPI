<script setup>
import {computed} from 'vue'
import {t} from '../../store'
import {weekdayShort} from '../../format'
import {asDate, toDateKey} from '../../dates'

// Rows Monday to Sunday, one column per week of the period. A day after today
// has no cell color; the five levels are relative to the busiest day.
const props = defineProps({days: {type: Array, required: true}})

const LEVELS = 4
const MONDAY = new Date(2024, 0, 1) // any Monday: the row labels come from Intl

const weekdays = computed(() => Array.from({length: 7}, (_, index) => {
  const day = new Date(MONDAY)
  day.setDate(MONDAY.getDate() + index)
  return weekdayShort(day).replace(/\.$/, '')
}))

const columns = computed(() => {
  if (!props.days.length) return []
  const today = toDateKey(new Date())
  const peak = Math.max(1, ...props.days.map((day) => day.count))
  const offset = (asDate(props.days[0].date).getDay() + 6) % 7
  const cells = Array(offset).fill(null)
  for (const day of props.days) {
    const future = day.date > today
    cells.push({
      level: future ? null : (day.count ? Math.ceil((day.count / peak) * LEVELS) : 0),
      title: future ? '' : t('stats.heatmap.events', {count: day.count}),
    })
  }
  while (cells.length % 7) cells.push(null)
  const weeks = []
  for (let index = 0; index < cells.length; index += 7) weeks.push(cells.slice(index, index + 7))
  return weeks
})
</script>

<template>
  <div class="stat-heat">
    <div :class="{'stat-heat-grid--dense': columns.length > 26}" :style="{'--weeks': columns.length}"
         class="stat-heat-grid">
      <span v-for="name in weekdays" :key="name" class="stat-heat-day">{{ name }}</span>
      <template v-for="(week, w) in columns" :key="w">
        <span v-for="(cell, d) in week" :key="d"
              :class="cell && cell.level !== null ? `heat-${cell.level}` : 'heat-none'"
              :data-tip="cell ? cell.title : ''" class="stat-heat-cell tip"/>
      </template>
    </div>
    <div class="stat-heat-legend">
      {{ t('stats.heatmap.less') }}
      <span v-for="level in 5" :key="level" :class="`heat-${level - 1}`" class="stat-heat-key"/>
      {{ t('stats.heatmap.more') }}
    </div>
  </div>
</template>
