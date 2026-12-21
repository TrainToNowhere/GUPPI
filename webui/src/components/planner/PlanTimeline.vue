<script setup>
import {computed} from 'vue'
import {timelineDays, timelineWeeks} from '../../timeline'

// The time header of an open plan card, as the card's top row: the weeks (or the
// day, the month) and below them the days (hours, weeks). It has the geometry of
// the card's other rows (an empty sticky name cell, then the time track of
// --len days of --dw), so its columns line up with the bars below. It sticks to
// the top of the scroll region while its card scrolls by.
const props = defineProps({
  // {view, start, len, dw, days} — see gantt.js planRange
  range: {type: Object, required: true},
  // The public holidays in the range: [{x, name}]. Named beside the date where a day has
  // the room (the day and week views), everywhere else in the tooltip.
  holidays: {type: Array, default: () => []},
})

const days = computed(() => timelineDays(props.range))
const weeks = computed(() => {
  const cells = timelineWeeks(props.range)
  if (props.range.view !== 'day') return cells
  return cells.map(day => ({...day, range: props.holidays.find(holiday => holiday.x === day.x)?.name || ''}))
})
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
      <span v-for="holiday in holidays" :key="`h${holiday.x}`" :aria-label="holiday.name" :data-tip="holiday.name"
            :class="{ 'gt-holiday-mark--named': range.view === 'week' }" :style="{ '--x': holiday.x }"
            class="gt-holiday-mark truncate tip" role="img" tabindex="0">{{
          range.view === 'week' ? holiday.name : ''
        }}</span>
    </div>
  </div>
</template>
