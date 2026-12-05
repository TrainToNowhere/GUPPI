<script setup>
import {computed, nextTick, onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {store, t, updateCounts} from '../store'
import {notify} from '../notify'
import {openEditor} from '../editor'
import {api} from '../api'
import {appointmentTimeParts, locale, weekdayShort} from '../format'
import {hasTextSelection, isLinkClick} from '../dom'
import {CLOCK_TICK_MS} from '../timing'
import {addDays, daysBetween, startOfDay, toIsoLocal} from '../dates'
import {coveredDays} from '../gantt'
import {holidaysByDay} from '../holidayDays'
import {appointmentStripe} from '../appointmentColor'
import {loadCategories} from '../categories'
import {ICON_SIZE} from '../icons'
import Icon from '../components/ui/Icon.vue'
import ScopeChoiceDialog from '../components/calendar/ScopeChoiceDialog.vue'

// The calendar page, straight on the page background. From WIDE_MIN pixels it
// is a month grid: one card per day of the anchor's month, under the weekday
// columns Monday to Sunday (the cells before the 1st stay empty); narrower it
// is an agenda of 14 days starting at the anchor. The arrows shift by one
// month or by 14 days.
const WIDE_MIN = 1500 // bp-calendar-grid
const AGENDA_DAYS = 14

const items = ref([])
// Public and school holidays of the visible range, and whether the school ones
// could not be fetched; both stay empty when no state is chosen.
const holidayList = ref([])
const schoolUnavailable = ref(false)
const scopeChoice = ref(null)
const root = ref(null)
const wide = ref(true)
let observer = null

const todayStart = ref(startOfDay(new Date()))
const anchor = computed(() => (store.calAnchor ? startOfDay(store.calAnchor) : todayStart.value))
const first = computed(() => (wide.value
    ? new Date(anchor.value.getFullYear(), anchor.value.getMonth(), 1)
    : anchor.value))
const length = computed(() => (wide.value
    ? new Date(first.value.getFullYear(), first.value.getMonth() + 1, 0).getDate()
    : AGENDA_DAYS))
// Empty cells before the 1st, so every day stands under its weekday.
const lead = computed(() => (wide.value ? (first.value.getDay() + 6) % 7 : 0))

// One entry per visible day: the date, its distance from today and the sorted
// appointments of the day.
const days = computed(() => {
  const buckets = new Map()
  for (const item of items.value) {
    // An appointment over several days stands in every one of them.
    for (const day of coveredDays(item)) {
      const key = day.toDateString()
      if (!buckets.has(key)) buckets.set(key, [])
      buckets.get(key).push(item)
    }
  }
  const holidays = holidaysByDay(holidayList.value, first.value, length.value)
  return Array.from({length: length.value}, (_, index) => {
    const date = addDays(first.value, index)
    const offset = daysBetween(todayStart.value, date)
    const weekend = date.getDay() === 0 || date.getDay() === 6
    const events = (buckets.get(date.toDateString()) || []).slice().sort((a, b) => {
      if (Boolean(a.all_day) !== Boolean(b.all_day)) return a.all_day ? -1 : 1
      return String(a.due_at).localeCompare(String(b.due_at))
    })
    return {
      key: date.toISOString(),
      date,
      offset,
      weekend,
      events,
      holidays: holidays.get(date.toDateString()) || [],
      cls: {
        'cal-day--today': offset === 0,
        'cal-day--soon': offset > 0 && offset < 7,
        'cal-day--past': offset < 0,
        'cal-day--weekend': weekend,
      },
    }
  })
})

const monthLabel = computed(() => new Intl.DateTimeFormat(locale(), {
  month: 'long',
  year: 'numeric'
}).format(wide.value ? first.value : addDays(first.value, Math.floor(length.value / 2))))

function dayParts(date) {
  return {
    weekday: weekdayShort(date).replace('.', ''),
    month: new Intl.DateTimeFormat(locale(), {month: 'short'}).format(date).replace('.', ''),
  }
}

// Paging quickly starts several loads; only the newest one may fill the view,
// or a late answer for the screen before would land in this one.
let latest = 0

async function load() {
  const mine = ++latest
  const start = first.value
  const end = addDays(start, length.value)
  const query = `start=${encodeURIComponent(toIsoLocal(start))}&end=${encodeURIComponent(toIsoLocal(end))}`
  // Its own request: a failing holiday layer must never hold back the appointments.
  const holidayRequest = api(`/api/holidays?${query}`).catch(() => ({days: [], school_unavailable: false}))
  let data
  try {
    data = await api(`/api/appointments?${query}`)
  } catch (error) {
    if (mine === latest) notify(error.message, 'error')
    return
  }
  if (mine !== latest) return
  items.value = data.items || []
  // The appointments show at once; the layer follows when its answer is in.
  holidayRequest.then((holidayData) => {
    if (mine !== latest) return
    holidayList.value = holidayData.days || []
    schoolUnavailable.value = Boolean(holidayData.school_unavailable)
  })
  if (store.focusItemId) {
    await nextTick()
    const row = document.querySelector(`.cal-event[data-item-id="${store.focusItemId}"]`)
    row?.scrollIntoView({block: 'center', behavior: 'smooth'})
  }
}

function shift(direction) {
  store.calAnchor = wide.value
      ? new Date(first.value.getFullYear(), first.value.getMonth() + direction, 1)
      : addDays(anchor.value, direction * AGENDA_DAYS)
}

function goToday() {
  store.calAnchor = null
}

function edit(item, event) {
  if (hasTextSelection(event) || isLinkClick(event)) return
  if (item.recurrence && item.occurrence_at) scopeChoice.value = {item, action: 'edit'}
  else openEditor(item)
}

function requestDelete(item) {
  if (item.recurrence && item.occurrence_at) scopeChoice.value = {item, action: 'delete'}
  else remove(item)
}

async function chooseScope(scope) {
  const choice = scopeChoice.value
  scopeChoice.value = null
  if (!choice) return
  const {item, action} = choice
  if (action === 'delete') {
    await remove(item, scope)
    return
  }
  if (scope === 'series') openEditor(item)
  else openEditor(item, {occurrence: item})
}

async function remove(item, scope = 'series') {
  try {
    await archiveEntry(item, scope)
  } catch (error) {
    notify(error.message, 'error')
    return
  }
  await updateCounts()
  await load()
}

// The request and the undo notice. The undo runs from the toast, which reports
// its failure.
async function archiveEntry(item, scope) {
  if (scope === 'occurrence') {
    const occurrenceAt = item.occurrence_at
    await api(`/api/items/${item.id}/occurrence/archive`, {
      method: 'POST',
      body: JSON.stringify({occurrence_at: occurrenceAt})
    })
    notify(t('recurrence.occurrence.deleted'), 'ok', t('action.undo'), async () => {
      await api(`/api/items/${item.id}/occurrence/restore`, {
        method: 'POST',
        body: JSON.stringify({occurrence_at: occurrenceAt})
      })
      await load()
    })
  } else {
    await api(`/api/items/${item.id}/archive`, {method: 'POST'})
    notify(t('appointments.deleted', {title: item.title}), 'ok', t('action.undo'), async () => {
      await api(`/api/items/${item.id}/restore`, {method: 'POST'})
      await updateCounts()
      await load()
    })
  }
}

onMounted(() => {
  wide.value = (root.value?.clientWidth || WIDE_MIN) >= WIDE_MIN
  observer = new ResizeObserver(([entry]) => {
    wide.value = entry.contentRect.width >= WIDE_MIN
  })
  observer.observe(root.value)
  load()
  // The stripe colours of the appointment categories (task 1520) come with the lists.
  loadCategories().catch(() => {
  })
})
// Midnight passes while the page stays open: "today" follows the clock.
const clock = setInterval(() => {
  todayStart.value = startOfDay(new Date())
}, CLOCK_TICK_MS)
onBeforeUnmount(() => {
  observer?.disconnect()
  clearInterval(clock)
})
// The backend can change on its own — reload when it says so.
watch(() => store.dataTick, () => {
  todayStart.value = startOfDay(new Date())
  load()
})
// The range is the grid or agenda start and its length.
watch(() => `${first.value.getTime()}:${length.value}`, load)
</script>

<template>
  <div ref="root" :class="wide ? 'cal--grid' : 'cal--agenda'" class="page-stack">
    <div class="cal-toolbar on-bg">
      <span class="cal-label">{{ monthLabel }}</span>
      <span v-if="schoolUnavailable" class="cal-hint">{{ t('calendar.school_unavailable') }}</span>
      <button :aria-label="t('calendar.previous')" :data-tip="t('calendar.previous')"
              class="icon-btn icon-btn--toolbar tip" type="button" @click="shift(-1)">
        <Icon :size="ICON_SIZE.toolbar" name="chevronLeft"/>
      </button>
      <button :aria-label="t('calendar.next')" :data-tip="t('calendar.next')"
              class="icon-btn icon-btn--toolbar tip" type="button" @click="shift(1)">
        <Icon :size="ICON_SIZE.toolbar" name="chevronRight"/>
      </button>
      <button class="btn btn--outlined" type="button" @click="goToday">{{ t('month.this') }}</button>
    </div>
    <div class="cal-scroll">
      <div class="cal-days">
        <div v-for="n in lead" :key="`lead-${n}`" aria-hidden="true" class="cal-day-blank"></div>
        <section v-for="day in days" :key="day.key" :class="day.cls" class="cal-day">
          <div class="cal-date">
            <span class="cal-wd">{{ dayParts(day.date).weekday }}</span>
            <span class="cal-num">{{ day.date.getDate() }}</span>
            <span class="cal-mon">{{ dayParts(day.date).month }}</span>
            <!-- Holidays as marks under the date, named in a tooltip (GUPPI entry 1509): the day's list stays its
                 appointments. -->
            <span v-if="day.holidays.length" class="cal-holidays">
              <span v-for="(holiday, index) in day.holidays" :key="`${holiday.kind}:${holiday.name}:${index}`"
                    :aria-label="holiday.name" :class="`cal-holiday--${holiday.kind}`" :data-tip="holiday.name"
                    class="cal-holiday tip" role="img" tabindex="0">
                <Icon :name="holiday.kind === 'public' ? 'holiday' : 'vacation'" :size="ICON_SIZE.control"/>
              </span>
            </span>
          </div>
          <div class="cal-events">
            <div v-for="item in day.events" :key="item.occurrence_id || `${item.id}:${item.due_at}`"
                 :class="{'is-focused': store.focusItemId === item.id, 'has-stripe': appointmentStripe(item, store.appointmentColors)}"
                 :data-item-id="item.id" :style="appointmentStripe(item, store.appointmentColors)" class="cal-event"
                 @click="edit(item, $event)">
              <span class="cal-time">
                <span class="cal-time-start">{{ appointmentTimeParts(item).start }}</span>
                <span v-if="appointmentTimeParts(item).end" class="cal-time-end">{{
                    appointmentTimeParts(item).end
                  }}</span>
              </span>
              <span class="cal-title">{{ item.title }}</span>
              <span v-if="item.recurrence" class="cal-recurs">
                <Icon :size="ICON_SIZE.badge" name="refresh"/>
              </span>
              <button :aria-label="t('appointments.delete')" :data-tip="t('appointments.delete')"
                      class="icon-btn icon-btn--row cal-delete tip tip--right" type="button"
                      @click.stop="requestDelete(item)">
                <Icon :size="ICON_SIZE.toolbar" name="x"/>
              </button>
            </div>
            <span v-if="!day.events.length" class="cal-empty">{{ wide ? '—' : t('calendar.empty') }}</span>
          </div>
        </section>
      </div>
    </div>

    <ScopeChoiceDialog v-if="scopeChoice" :choice="scopeChoice" @choose="chooseScope" @close="scopeChoice = null"/>
  </div>
</template>
