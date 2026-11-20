<script setup>
import {computed} from 'vue'
import {t} from '../../store'
import {timelineDays, timelineWeeks} from '../../timeline'

// The one header of the planner's timeline: the weeks (or the day, the year) and
// below them the days (hours, months). It is as wide as the cards, sticks to the
// top of the scroll region and scrolls sideways with them; its first cell sticks
// to the left like the name column of every row.
const props = defineProps({
  // {view, start, len, dw, days} — see gantt.js viewRange
  range: {type: Object, required: true},
})

const days = computed(() => timelineDays(props.range))
const weeks = computed(() => timelineWeeks(props.range))
const style = computed(() => ({'--dw': `${props.range.dw}rem`, '--len': props.range.len}))
</script>

<template>
  <div :style="style" class="gt-head gt-head--shared">
    <div class="gt-left gt-head-left">{{ t('planner.col.plan') }}</div>
    <div class="gt-time gt-head-time">
      <template v-for="day in days" :key="`l${day.id}`">
        <span v-if="day.line" :style="{ '--x': day.x }" class="gt-vline gt-vline--head"></span>
      </template>
      <div v-for="week in weeks" :key="week.id" :style="{ '--x': week.x, '--n': week.n }" class="gt-week">
        <strong>{{ week.kw }}</strong>
        <span v-if="week.range"> · {{ week.range }}</span>
      </div>
      <div v-for="day in days" :key="day.id" :class="{ 'gt-day--wide': day.wide, 'gt-day--weekend': day.weekend }"
           :style="{ '--x': day.x, '--n': day.n }" class="gt-day">
        <span :class="{ 'is-today': day.today && day.label }">{{ day.label }}</span>
      </div>
    </div>
  </div>
</template>
