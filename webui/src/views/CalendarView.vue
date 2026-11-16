<script setup>
import {computed, nextTick, onMounted, ref, watch} from 'vue'
import {notify, openEditor, setPage, store, t, updateCounts} from '../store'
import {api} from '../api'
import {asDate, dateTime, hasTextSelection, isLinkClick, locale, localIso} from '../format'
import Icon from '../components/Icon.vue'
import WeekAgenda from '../components/WeekAgenda.vue'

// The calendar page: one calendar month, one row per week. The grid runs from
// the Monday on or before the 1st to the Sunday on or after the last day, so
// every row is a full week; the days of the months around it are dimmed.
const items = ref([])
const scopeChoice = ref(null)

function firstOfMonth(value = new Date()) {
  return new Date(value.getFullYear(), value.getMonth(), 1)
}

// The month is set before anything loads, so the first visit asks once.
if (!store.monthStart) store.monthStart = firstOfMonth()
const month = computed(() => store.monthStart || firstOfMonth())

const weeks = computed(() => {
  const first = month.value
  const start = new Date(first)
  start.setDate(start.getDate() - ((start.getDay() + 6) % 7))
  const last = new Date(first.getFullYear(), first.getMonth() + 1, 0)
  const rows = []
  for (const d = new Date(start); d <= last || rows.at(-1)?.length < 7; d.setDate(d.getDate() + 1)) {
    if (!rows.length || rows.at(-1).length === 7) rows.push([])
    rows.at(-1).push(new Date(d))
  }
  return rows
})

// The badge counts the month's own appointments, not those of the dimmed days.
const monthCount = computed(() => items.value.filter(item => asDate(item.due_at)?.getMonth() === month.value.getMonth()).length)

const monthLabel = computed(() => new Intl.DateTimeFormat(locale(), {
  month: 'long',
  year: 'numeric'
}).format(month.value))

// Paging quickly starts several loads; only the newest one may fill the grid,
// or a late answer for the month before would land in this month's rows.
let latest = 0

async function load() {
  const mine = ++latest
  const start = weeks.value[0][0]
  const end = new Date(weeks.value.at(-1)[6])
  end.setDate(end.getDate() + 1)
  let data
  try {
    data = await api(`/api/appointments?start=${encodeURIComponent(localIso(start))}&end=${encodeURIComponent(localIso(end))}`)
  } catch (error) {
    if (mine === latest) notify(error.message, 'error')
    return
  }
  if (mine !== latest) return
  items.value = data.items || []
  setPage({title: t('nav.calendar'), subtitle: monthLabel.value, count: monthCount.value})
  if (store.focusItemId) {
    await nextTick()
    const row = document.querySelector(`.agenda-item[data-item-id="${store.focusItemId}"]`)
        || document.querySelector(`.allday-chip[data-item-id="${store.focusItemId}"]`)
    row?.scrollIntoView({block: 'center', behavior: 'smooth'})
  }
}

function shift(months) {
  const d = month.value
  store.monthStart = new Date(d.getFullYear(), d.getMonth() + months, 1)
}

function goToday() {
  store.monthStart = firstOfMonth()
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
  await updateCounts()
  await load()
}

onMounted(load)
// The backend can change on its own — reload when it says so.
watch(() => store.dataTick, load)
watch(() => store.monthStart, load)
</script>

<template>
  <div class="calendar-page">
    <!-- Turning the page belongs to the page header, next to month and count. -->
    <Teleport defer to="#page-actions">
      <div class="week-toolbar">
        <div class="week-nav">
          <button :aria-label="t('month.previous')" :data-tip="t('month.previous')" class="btn secondary small tip"
                  @click="shift(-1)">
            <Icon :size="18" name="chevronLeft"/>
          </button>
          <button :aria-label="t('month.next')" :data-tip="t('month.next')" class="btn secondary small tip"
                  @click="shift(1)">
            <Icon :size="18" name="chevronRight"/>
          </button>
        </div>
        <button class="btn ghost small month-today" @click="goToday">{{ t('month.this') }}</button>
      </div>
    </Teleport>
    <section class="tile tile--flush tile--bare calendar-month">
      <div class="tile-body month-weeks">
        <WeekAgenda v-for="days in weeks" :key="days[0].toISOString()" :days="days" :items="items"
                    :month="month.getMonth()" @delete="requestDelete" @edit="edit"/>
      </div>
    </section>

    <div v-if="scopeChoice" class="modal-backdrop" @click.self="scopeChoice = null">
      <div class="modal scope-modal">
        <button :data-tip="t('action.close')" class="icon-btn modal-close tip tip--right" @click="scopeChoice = null">
          <Icon :size="20" name="x"/>
        </button>
        <h2>{{
            t(scopeChoice.action === 'edit' ? 'recurrence.scope.edit_title' : 'recurrence.scope.delete_title')
          }}</h2>
        <div class="muted scope-item-title">{{ scopeChoice.item.title }}</div>
        <div class="faint scope-item-date">{{ dateTime(scopeChoice.item.due_at) }}</div>
        <div class="setting scope-options">
          <button class="scope-option" @click="chooseScope('occurrence')">
            <strong>{{ t('recurrence.scope.occurrence') }}</strong>
            <span>{{ dateTime(scopeChoice.item.due_at) }}</span>
          </button>
          <button class="scope-option" @click="chooseScope('series')">
            <strong>{{ t('recurrence.scope.series') }}</strong>
            <span>{{ t('recurrence.scope.series_hint') }}</span>
          </button>
        </div>
        <div class="modal-actions">
          <button class="btn secondary" @click="scopeChoice = null">{{ t('action.cancel') }}</button>
        </div>
      </div>
    </div>
  </div>
</template>
