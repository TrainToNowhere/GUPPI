<script setup>
import {computed} from 'vue'
import {store, t} from '../store'
import {asDate, dateOnly, weekdayShort} from '../format'
import AppointmentRow from './AppointmentRow.vue'
import Icon from './Icon.vue'

// One week of the month calendar: seven day columns with their appointments.
// The calendar page loads the whole month once and hands every row its days
// and the appointments; editing and deleting are the page's job, so the row
// only reports what was clicked.
const props = defineProps({
  days: {type: Array, required: true},
  items: {type: Array, default: () => []},
  // The month shown (0–11); days of the months around it are dimmed.
  month: {type: Number, required: true},
})
const emit = defineEmits(['edit', 'delete'])

const todayKey = computed(() => new Date().toDateString())
// The row of the running calendar week is highlighted as a whole.
const isCurrent = computed(() => props.days.some((d) => d.toDateString() === todayKey.value))

const byDay = computed(() => {
  const map = new Map(props.days.map((d) => [d.toDateString(), {allday: [], timed: []}]))
  for (const item of props.items) {
    const d = asDate(item.due_at)
    if (!d) continue
    const bucket = map.get(d.toDateString())
    if (!bucket) continue
    if (item.all_day) bucket.allday.push(item)
    else bucket.timed.push(item)
  }
  for (const bucket of map.values()) {
    bucket.timed.sort((a, b) => String(a.due_at).localeCompare(String(b.due_at)))
  }
  return map
})

function bucket(d) {
  return byDay.value.get(d.toDateString()) || {allday: [], timed: []}
}
</script>

<template>
  <div :class="{ current: isCurrent }" class="agenda-week">
    <div v-for="d in days" :key="d.toISOString()"
         :class="{ today: d.toDateString() === todayKey, outside: d.getMonth() !== month }" class="agenda-day">
      <div class="agenda-day-head">
        <span class="dow">{{ weekdayShort(d) }}</span>
        <span class="date">{{ dateOnly(d.toISOString()).slice(0, 6) }}</span>
      </div>
      <div class="agenda-allday">
        <div v-for="item in bucket(d).allday" :key="item.occurrence_id || `${item.id}:${item.due_at}`"
             :class="{ focused: store.focusItemId === item.id }" :data-item-id="item.id" class="allday-chip"
             @click="emit('edit', item, $event)">
          <span v-if="item.recurrence" class="recurrence-badge"><Icon :size="11" name="refresh"/></span>
          <span class="allday-title">{{ item.title }}</span>
          <button :aria-label="t('appointments.delete')" :data-tip="t('appointments.delete')"
                  class="icon-btn row-delete tip tip--right" @click.stop="emit('delete', item)">
            <Icon :size="13" name="x"/>
          </button>
        </div>
      </div>
      <div v-if="!bucket(d).timed.length && !bucket(d).allday.length" class="agenda-empty">—</div>
      <AppointmentRow v-for="item in bucket(d).timed" :key="item.occurrence_id || `${item.id}:${item.due_at}`"
                      :item="item" deletable @delete="emit('delete', $event)"
                      @edit="(row, event) => emit('edit', row, event)"/>
    </div>
  </div>
</template>
