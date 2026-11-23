<script setup>
import {computed} from 'vue'
import {timelineDays, timelineWeeks} from '../../timeline'

// The time header of an open plan card, as the card's top row: the weeks (or the
// day, the year) and below them the days (hours, months). It has the geometry of
// the card's other rows (an empty sticky name cell, then the time track of
// --len days of --dw), so its columns line up with the bars below. It sticks to
// the top of the scroll region while its card scrolls by.
const props = defineProps({
  // {view, start, len, dw, days} — see gantt.js viewRange
  range: {type: Object, required: true},
})

const days = computed(() => timelineDays(props.range))
const weeks = computed(() => timelineWeeks(props.range))
</script>

<template>
  <div class="gt-row gt-row--head">
    <div aria-hidden="true" class="gt-left"></div>
    <div class="gt-time">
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
