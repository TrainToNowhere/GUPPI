<script setup>
import {computed, nextTick, onMounted, ref, watch} from 'vue'
import {notify, openItemDialog, store, t, updateCounts} from '../store'
import {api} from '../api'
import {
  appointmentTimeParts,
  asDate,
  dateOnly,
  dateTime,
  hasTextSelection,
  isLinkClick,
  localIso,
  weekdayShort
} from '../format'
import Icon from './Icon.vue'

// The week calendar. It is shown as the first tile of the overview and
// stands alone on its own page.
const items = ref([])
const scopeChoice = ref(null)

function mondayOf(value = new Date()) {
  const d = new Date(value.getFullYear(), value.getMonth(), value.getDate())
  const day = (d.getDay() + 6) % 7
  d.setDate(d.getDate() - day)
  return d
}

const days = computed(() => {
  const start = store.weekStart || mondayOf()
  return [...Array(7)].map((_, i) => {
    const d = new Date(start)
    d.setDate(d.getDate() + i)
    return d
  })
})

const todayKey = new Date().toDateString()

const byDay = computed(() => {
  const map = new Map(days.value.map((d) => [d.toDateString(), {allday: [], timed: []}]))
  for (const item of items.value) {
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

const weekLabel = computed(() => `${dateOnly(days.value[0].toISOString())} – ${dateOnly(days.value[6].toISOString())}`)

async function load() {
  if (!store.weekStart) store.weekStart = mondayOf()
  const start = new Date(store.weekStart)
  const end = new Date(start)
  end.setDate(end.getDate() + 7)
  const data = await api(`/api/appointments?start=${encodeURIComponent(localIso(start))}&end=${encodeURIComponent(localIso(end))}`)
  items.value = data.items || []
  if (store.focusItemId) {
    await nextTick()
    const row = document.querySelector(`.agenda-item[data-item-id="${store.focusItemId}"]`)
        || document.querySelector(`.allday-chip[data-item-id="${store.focusItemId}"]`)
    row?.scrollIntoView({block: 'center', behavior: 'smooth'})
  }
}

function shift(weeks) {
  const d = new Date(store.weekStart || mondayOf())
  d.setDate(d.getDate() + weeks * 7)
  store.weekStart = d
  load()
}

function goToday() {
  store.weekStart = mondayOf()
  load()
}

async function edit(item, event) {
  if (hasTextSelection(event) || isLinkClick(event)) return
  if (item.recurrence && item.occurrence_at) scopeChoice.value = {item, action: 'edit'}
  else openItemDialog(await api(`/api/items/${item.id}`).catch(() => item))
}

function requestScope(item, action) {
  if (item.recurrence && item.occurrence_at) scopeChoice.value = {item, action}
  else if (action === 'delete') remove(item)
  else openItemDialog(item)
}

async function chooseScope(scope) {
  const choice = scopeChoice.value
  scopeChoice.value = null
  if (!choice) return
  const {item, action} = choice
  if (action === 'delete') {
    await remove(item, scope);
    return
  }
  if (scope === 'series') openItemDialog(await api(`/api/items/${item.id}`))
  else openItemDialog(item, 'APPOINTMENT', {occurrenceAt: item.occurrence_at})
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
watch(() => store.weekStart, load)
</script>

<template>
  <div class="week-agenda">
    <div class="tile-head today-card-head calendar-head">
      <span class="tile-icon"><Icon :size="18" name="calendar"/></span>
      <span class="tile-title today-card-title">{{ t('overview.calendar') }}</span>
      <span class="count-badge">{{ items.length }}</span>
      <div class="week-toolbar">
        <div class="week-nav">
          <button class="btn secondary small" @click="shift(-1)">‹</button>
          <button class="btn secondary small" @click="shift(1)">›</button>
        </div>
        <button class="btn ghost small" @click="goToday">{{ t('week.this') }}</button>
        <div class="week-title">{{ weekLabel }}</div>
      </div>
    </div>
    <div class="tile-body">
    <div class="agenda-week">
      <div v-for="d in days" :key="d.toISOString()" :class="{ today: d.toDateString() === todayKey }"
           class="agenda-day">
        <div class="agenda-day-head">
          <span class="dow">{{ weekdayShort(d) }}</span>
          <span class="date">{{ dateOnly(d.toISOString()).slice(0, 6) }}</span>
        </div>
        <div class="agenda-allday">
          <div v-for="item in (byDay.get(d.toDateString())?.allday || [])"
               :key="item.occurrence_id || `${item.id}:${item.due_at}`"
               :class="{ focused: store.focusItemId === item.id }" :data-item-id="item.id" class="allday-chip"
               @click="edit(item, $event)">
            <span v-if="item.recurrence" class="recurrence-badge">↻</span>
            <span class="allday-title">{{ item.title }}</span>
            <button :title="t('appointments.delete')" class="icon-btn row-delete"
                    @click.stop="requestScope(item, 'delete')">×
            </button>
          </div>
        </div>
        <div v-if="!(byDay.get(d.toDateString())?.timed.length) && !(byDay.get(d.toDateString())?.allday.length)"
             class="agenda-empty">—
        </div>
        <div v-for="item in (byDay.get(d.toDateString())?.timed || [])"
             :key="item.occurrence_id || `${item.id}:${item.due_at}`"
             :class="{ focused: store.focusItemId === item.id }" :data-item-id="item.id" class="agenda-item"
             @click="edit(item, $event)">
          <span class="agenda-time">
            <span>{{ appointmentTimeParts(item).start }}</span>
            <span v-if="appointmentTimeParts(item).end" class="agenda-time-end">{{
                appointmentTimeParts(item).end
              }}</span>
          </span>
          <div class="agenda-body">
            <div class="atitle">{{ item.title }}</div>
            <div v-if="item.category" class="asub">{{ item.category }}</div>
          </div>
          <span v-if="item.recurrence" class="recurrence-badge">↻</span>
          <button :title="t('appointments.delete')" class="icon-btn row-delete"
                  @click.stop="requestScope(item, 'delete')">×
          </button>
        </div>
      </div>
    </div>
    </div>

    <div v-if="scopeChoice" class="modal-backdrop" @click.self="scopeChoice = null">
      <div class="modal scope-modal">
        <button :title="t('action.close')" class="icon-btn modal-close" @click="scopeChoice = null">
          <Icon :size="20" name="x"/>
        </button>
        <h2>{{
            t(scopeChoice.action === 'edit' ? 'recurrence.scope.edit_title' : 'recurrence.scope.delete_title')
          }}</h2>
        <div class="muted" style="margin-bottom:6px">{{ scopeChoice.item.title }}</div>
        <div class="faint" style="margin-bottom:16px">{{ dateTime(scopeChoice.item.due_at) }}</div>
        <div class="setting" style="gap:8px">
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
