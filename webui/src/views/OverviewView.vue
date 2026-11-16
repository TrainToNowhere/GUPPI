<script setup>
import {computed, onMounted, ref, watch} from 'vue'
import {notify, openEditor, revealItem, setPage, store, t, updateCounts} from '../store'
import {api} from '../api'
import {dateOnly, hasTextSelection, isLinkClick, localIso, longDate, timeOnly} from '../format'
import AppointmentRow from '../components/AppointmentRow.vue'
import Icon from '../components/Icon.vue'

// The overview answers at a glance what today holds: appointments, tasks due
// and overdue, the open tasks of each priority (high, medium, low), the
// reminders, and what came in and was finished today. Nine cards in three rows
// of three; an empty card keeps its place, so the layout stays put.
const data = ref({appointments: [], tasks: [], created_today: [], done_today: [], selection: []})
// All open tasks, grouped by priority in the three priority cards.
const openTasks = ref([])
const priorities = [
  {key: 'HIGH', ring: 5},
  {key: 'MEDIUM', ring: 3},
  {key: 'LOW', ring: 1},
]
// The type mark of a row: the same icons the editor and the chat bubbles use.
const typeIcons = {
  TASK: 'tasks',
  IDEA: 'ideas',
  GOAL: 'goals',
  SHOPPING_ITEM: 'shopping',
  NOTE: 'wiki',
  APPOINTMENT: 'appointments',
}
const typeIcon = item => typeIcons[item.type] || 'tasks'
// "Today" is taken on every load: an overview left open past midnight must
// not keep counting with yesterday.
const todayKey = ref(localIso(new Date()).slice(0, 10))

async function load() {
  try {
    const [today, selection, tasks] = await Promise.all([
      api('/api/today'), api('/api/selection'), api('/api/items?type=TASK&filter=open'),
    ])
    openTasks.value = tasks.items || []
    todayKey.value = localIso(new Date()).slice(0, 10)
    data.value = {...today, selection: selection.items || []}
    setPage({title: t('nav.today'), subtitle: longDate()})
  } catch (error) {
    notify(error.message, 'error')
  }
}

const appointments = computed(() => data.value.appointments || [])
// Every open task with a due date, earliest first; the ones due in the current
// calendar week (Monday to Sunday) are highlighted.
const withDue = computed(() => openTasks.value
    .filter(item => !item.done && item.due_at)
    .sort((a, b) => String(a.due_at).localeCompare(String(b.due_at))))
const currentWeek = computed(() => {
  const today = new Date(`${todayKey.value}T00:00`)
  const monday = new Date(today)
  monday.setDate(today.getDate() - ((today.getDay() + 6) % 7))
  const nextMonday = new Date(monday)
  nextMonday.setDate(monday.getDate() + 7)
  return {from: localIso(monday).slice(0, 10), to: localIso(nextMonday).slice(0, 10)}
})

function inCurrentWeek(item) {
  const day = String(item.due_at).slice(0, 10)
  return day >= currentWeek.value.from && day < currentWeek.value.to
}

function dueText(item) {
  return [dateOnly(item.due_at).slice(0, 5), taskTime(item)].filter(Boolean).join(' ')
}
const overdue = computed(() => (data.value.tasks || [])
    .filter(item => !item.done && item.due_at && String(item.due_at).slice(0, 10) < todayKey.value)
    .sort((a, b) => String(a.due_at).localeCompare(String(b.due_at))))
const createdToday = computed(() => [...(data.value.created_today || [])]
    .sort((a, b) => String(b.created_at).localeCompare(String(a.created_at))))
const byPriority = computed(() => Object.fromEntries(priorities.map(({key}) => [
  key, openTasks.value.filter(item => !item.done && item.priority === key),
])))
const doneToday = computed(() => data.value.done_today || [])

function taskTime(item) {
  const raw = item.due_at ? String(item.due_at).slice(11, 16) : ''
  return raw && raw !== '00:00' ? timeOnly(item.due_at) : ''
}

function meta(item) {
  return [item.category || '', item.priority ? t(`item.priority.${item.priority}`) : ''].filter(Boolean).join(' · ')
}

function reminderMeta(item) {
  const parts = [item.category, ...(item.tags || []).map(tag => `#${tag}`)]
  if (item.open_weeks) parts.unshift(t('selection.open_weeks', {n: item.open_weeks}))
  return parts.filter(Boolean).join(' · ')
}

async function toggleDone(item, done) {
  await api(`/api/items/${item.id}/done`, {method: 'POST', body: JSON.stringify({done})})
  await updateCounts()
  await load()
}

// Every entry on the overview opens where it lives — its list, or the
// calendar in its month — with the editor next to it.
async function open(item, event) {
  if (hasTextSelection(event) || isLinkClick(event)) return
  const full = await api(`/api/items/${item.id}`).catch(() => item)
  // A recurring appointment shows today's occurrence: its month is the one to
  // open, not the month the series started in.
  revealItem({...full, due_at: item.due_at || full.due_at})
  await openEditor(full)
}

// The three answers of a reminder: done, later, archived.
async function remind(item, action) {
  await api(`/api/selection/${item.id}/${action}`, {method: 'POST'})
  await updateCounts()
  await load()
}

onMounted(load)
// The backend can change on its own — reload when it says so.
watch(() => store.dataTick, load)
</script>

<template>
  <div class="today-page tile-grid today-cards">
    <section class="tile tile--flush today-card">
      <header class="tile-head today-card-head">
        <span class="tile-icon icon-ring icon-ring--2"><Icon :size="16" name="calendar"/></span>
        <span class="tile-title today-card-title">{{ t('today.appointments') }}</span>
        <span class="count-badge">{{ appointments.length }}</span>
      </header>
      <div class="tile-body">
        <div v-if="appointments.length" class="today-card-list">
          <AppointmentRow v-for="item in appointments" :key="item.occurrence_id || `${item.id}:${item.due_at}`"
                          :item="item" @edit="open"/>
        </div>
        <div v-else class="today-card-empty">{{ t('today.card.empty') }}</div>
      </div>
    </section>

    <section class="tile tile--flush today-card">
      <header class="tile-head today-card-head">
        <span class="tile-icon icon-ring icon-ring--3"><Icon :size="16" name="tasks"/></span>
        <span class="tile-title today-card-title">{{ t('today.tasks') }}</span>
        <span class="count-badge">{{ withDue.length }}</span>
      </header>
      <div class="tile-body">
        <div v-if="withDue.length" class="today-card-list">
          <div v-for="item in withDue" :key="item.id" :class="{ 'today-card-item--week': inCurrentWeek(item) }"
               class="today-card-item" @click="open(item, $event)">
            <input :aria-label="t('item.done')" :checked="item.done" class="checkbox" type="checkbox"
                   @change="toggleDone(item, $event.target.checked)" @click.stop>
            <div class="today-card-body">
              <div class="today-card-item-title">{{ item.title }}</div>
              <div v-if="meta(item)" class="today-card-item-meta">{{ meta(item) }}</div>
            </div>
            <span :class="{ tip: inCurrentWeek(item) }" :data-tip="t('today.tasks.week')"
                  class="today-card-time">{{
                dueText(item)
              }}</span>
          </div>
        </div>
        <div v-else class="today-card-empty">{{ t('today.card.empty') }}</div>
      </div>
    </section>

    <section :class="{ 'tile--alert': overdue.length }" class="tile tile--flush today-card">
      <header class="tile-head today-card-head">
        <span class="tile-icon icon-ring icon-ring--5"><Icon :size="16" name="warning"/></span>
        <span class="tile-title today-card-title">{{ t('today.overdue') }}</span>
        <span class="count-badge">{{ overdue.length }}</span>
      </header>
      <div class="tile-body">
        <div v-if="overdue.length" class="today-card-list">
          <div v-for="item in overdue" :key="item.id" class="today-card-item" @click="open(item, $event)">
            <input :aria-label="t('item.done')" :checked="item.done" class="checkbox" type="checkbox"
                   @change="toggleDone(item, $event.target.checked)" @click.stop>
            <div class="today-card-body">
              <div class="today-card-item-title">{{ item.title }}</div>
              <div v-if="meta(item)" class="today-card-item-meta">{{ meta(item) }}</div>
            </div>
            <span class="today-card-time">{{ dateOnly(item.due_at).slice(0, 5) }}</span>
          </div>
        </div>
        <div v-else class="today-card-empty">{{ t('today.card.empty') }}</div>
      </div>
    </section>

    <section v-for="priority in priorities" :key="priority.key" class="tile tile--flush today-card">
      <header class="tile-head today-card-head">
        <span :class="`icon-ring--${priority.ring}`" class="tile-icon icon-ring"><Icon :size="16" name="tasks"/></span>
        <span class="tile-title today-card-title">{{ t(`today.priority.${priority.key}`) }}</span>
        <span class="count-badge">{{ byPriority[priority.key].length }}</span>
      </header>
      <div class="tile-body">
        <div v-if="byPriority[priority.key].length" class="today-card-list">
          <div v-for="item in byPriority[priority.key]" :key="item.id" class="today-card-item"
               @click="open(item, $event)">
            <input :aria-label="t('item.done')" :checked="item.done" class="checkbox" type="checkbox"
                   @change="toggleDone(item, $event.target.checked)" @click.stop>
            <div class="today-card-body">
              <div class="today-card-item-title">{{ item.title }}</div>
              <div v-if="item.category" class="today-card-item-meta">{{ item.category }}</div>
            </div>
            <span class="today-card-time">{{ item.due_at ? dateOnly(item.due_at).slice(0, 5) : '' }}</span>
          </div>
        </div>
        <div v-else class="today-card-empty">{{ t('today.card.empty') }}</div>
      </div>
    </section>

    <!-- The reminders: entries open for weeks first, then the day's pick of
         open tasks, ideas and goals — with three answers each. -->
    <section class="tile tile--flush today-card">
      <header class="tile-head today-card-head">
        <span class="tile-icon icon-ring icon-ring--4"><Icon :size="16" name="bell"/></span>
        <span class="tile-title today-card-title">{{ t('selection.title') }}</span>
        <span class="count-badge">{{ data.selection.length }}</span>
      </header>
      <div class="tile-body">
        <div v-if="data.selection.length" class="today-card-list">
          <div v-for="item in data.selection" :key="item.id" class="today-card-item selection-item"
               @click="open(item, $event)">
            <span :aria-label="t(`item.type.${item.type}`)" :class="`today-type-${item.type}`"
                  :data-tip="t(`item.type.${item.type}`)" class="today-card-type tip" role="img">
              <Icon :name="typeIcon(item)" :size="15"/>
            </span>
            <div class="today-card-body">
              <div class="today-card-item-title">{{ item.title }}</div>
              <div v-if="reminderMeta(item)" class="today-card-item-meta">{{ reminderMeta(item) }}</div>
            </div>
            <div class="selection-actions" @click.stop>
              <button :aria-label="t('selection.done')" :data-tip="t('selection.done')" class="icon-btn tip"
                      type="button" @click="remind(item, 'done')">
                <Icon :size="16" name="check"/>
              </button>
              <button :aria-label="t('selection.later')" :data-tip="t('selection.later')" class="icon-btn tip"
                      type="button" @click="remind(item, 'later')">
                <Icon :size="16" name="clock"/>
              </button>
              <button :aria-label="t('selection.archive')" :data-tip="t('selection.archive')" class="icon-btn tip"
                      type="button" @click="remind(item, 'archive')">
                <Icon :size="16" name="archive"/>
              </button>
            </div>
          </div>
        </div>
        <div v-else class="today-card-empty">{{ t('selection.empty') }}</div>
      </div>
    </section>

    <section class="tile tile--flush today-card">
      <header class="tile-head today-card-head">
        <span class="tile-icon icon-ring icon-ring--6"><Icon :size="16" name="plus"/></span>
        <span class="tile-title today-card-title">{{ t('today.created') }}</span>
        <span class="count-badge">{{ createdToday.length }}</span>
      </header>
      <div class="tile-body">
        <div v-if="createdToday.length" class="today-card-list">
          <div v-for="item in createdToday" :key="item.id" class="today-card-item" @click="open(item, $event)">
            <span :aria-label="t(`item.type.${item.type}`)" :class="`today-type-${item.type}`"
                  :data-tip="t(`item.type.${item.type}`)" class="today-card-type tip" role="img">
              <Icon :name="typeIcon(item)" :size="15"/>
            </span>
            <div class="today-card-body">
              <div class="today-card-item-title">{{ item.title }}</div>
              <div v-if="item.category" class="today-card-item-meta">{{ item.category }}</div>
            </div>
            <span class="today-card-time">{{ timeOnly(item.created_at) }}</span>
          </div>
        </div>
        <div v-else class="today-card-empty">{{ t('today.card.none') }}</div>
      </div>
    </section>

    <section class="tile tile--flush today-card">
      <header class="tile-head today-card-head">
        <span class="tile-icon icon-ring icon-ring--1"><Icon :size="16" name="check"/></span>
        <span class="tile-title today-card-title">{{ t('today.done') }}</span>
        <span class="count-badge">{{ doneToday.length }}</span>
      </header>
      <div class="tile-body">
        <div v-if="doneToday.length" class="today-card-list">
          <div v-for="item in doneToday" :key="item.id" class="today-card-item" @click="open(item, $event)">
            <span :aria-label="t(`item.type.${item.type}`)" :class="`today-type-${item.type}`"
                  :data-tip="t(`item.type.${item.type}`)" class="today-card-type tip" role="img">
              <Icon :name="typeIcon(item)" :size="15"/>
            </span>
            <div class="today-card-body">
              <div class="today-card-item-title">{{ item.title }}</div>
              <div v-if="item.category" class="today-card-item-meta">{{ item.category }}</div>
            </div>
          </div>
        </div>
        <div v-else class="today-card-empty">{{ t('today.card.none') }}</div>
      </div>
    </section>
  </div>
</template>
