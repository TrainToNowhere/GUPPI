<script setup>
import {computed, onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {notify, openEditor, store, t, updateCounts} from '../store'
import {api} from '../api'
import {appointmentTimeParts, asDate, dateOnly, hasTextSelection, isLinkClick, localIso, timeOnly} from '../format'
import {useGroupDrag} from '../groupDrag'
import Icon from '../components/Icon.vue'

// The overview answers at a glance what today holds: appointments, open entries
// due and overdue, the open entries of each priority (high, medium, low), the
// reminders, and what came in and was finished today. Nine tiles in a grid; an
// empty tile keeps its place, so the layout stays put.
const data = ref({appointments: [], tasks: [], created_today: [], done_today: [], selection: []})
const priorities = ['HIGH', 'MEDIUM', 'LOW']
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
const tileHue = tile => (tile.hue === undefined ? tile.key : tile.hue)
// "Today" is taken on every load: an overview left open past midnight must
// not keep counting with yesterday.
const todayKey = ref(localIso(new Date()).slice(0, 10))

async function load() {
  try {
    const [today, selection] = await Promise.all([api('/api/today'), api('/api/selection')])
    todayKey.value = localIso(new Date()).slice(0, 10)
    data.value = {...today, selection: selection.items || []}
  } catch (error) {
    notify(error.message, 'error')
  }
}

const appointments = computed(() => data.value.appointments || [])
// Open entries are the closable ones (task, goal, shopping item, idea) that are
// not ticked off; the backend sends them in one list.
const openEntries = computed(() => data.value.open_closable || [])
// Every open entry with a due date, earliest first; today's rows are highlighted.
const withDue = computed(() => openEntries.value
    .filter(item => !item.done && item.due_at)
    .sort((a, b) => String(a.due_at).localeCompare(String(b.due_at))))

function dueText(item) {
  return [dateOnly(item.due_at).slice(0, 5), taskTime(item)].filter(Boolean).join(' ')
}

// Overdue: the due moment has passed (a task due at 09:00 is overdue at 09:01).
const overdue = computed(() => withDue.value.filter(item => asDate(item.due_at) < now.value)
    .sort((a, b) => String(a.due_at).localeCompare(String(b.due_at))))
const createdToday = computed(() => [...(data.value.created_today || [])]
    .sort((a, b) => String(b.created_at).localeCompare(String(a.created_at))))
const byPriority = key => openEntries.value.filter(item => !item.done && item.priority === key)
const doneToday = computed(() => data.value.done_today || [])

function taskTime(item) {
  const raw = item.due_at ? String(item.due_at).slice(11, 16) : ''
  return raw && raw !== '00:00' ? timeOnly(item.due_at) : ''
}

// The muted line under a title: category, priority, tags, then an extra.
function meta(item, {prio = true, tags = false, extra = ''} = {}) {
  const parts = [item.category || '']
  if (prio && item.priority) parts.push(t(`item.priority.${item.priority}`))
  if (tags) parts.push(...(item.tags || []).map(tag => `#${tag}`))
  parts.push(extra)
  return parts.filter(Boolean).join(' · ')
}

// The clock, taken every minute: the next appointment follows the real time.
const now = ref(new Date())
let clock = null
onMounted(() => {
  clock = setInterval(() => {
    now.value = new Date()
  }, 60000)
})
onBeforeUnmount(() => clearInterval(clock))

const timedStart = item => (item.all_day ? null : asDate(item.due_at))
const nextAppointment = computed(() => appointments.value
    .find(item => timedStart(item) && timedStart(item) >= now.value))

function appointmentState(item) {
  if (item === nextAppointment.value) return 'next'
  const start = timedStart(item)
  if (!start) return ''
  return (asDate(item.end_at) || start) < now.value ? 'past' : ''
}

// Whole days since the due moment; under a day it reads "heute".
function lateText(item) {
  const days = Math.max(0, Math.floor((now.value - asDate(item.due_at)) / 86400000))
  return days ? t('today.row.since', {n: days}) : t('today.row.since_today')
}

// Rows are described once and drawn by one template. Fields: lead (check,
// icon, time), meta, right (+ tone), highlight, dim, actions.
const row = (item, fields = {}) => ({item, ...fields})
const tiles = computed(() => [
  {
    key: 'appointments', icon: 'calendar', rows: appointments.value.map(item => {
      const state = appointmentState(item)
      return row(item, {
        lead: 'time', time: appointmentTimeParts(item), highlight: state === 'next', dim: state === 'past',
        meta: meta(item, {
          prio: false,
          extra: state === 'next' ? t('today.row.next') : state === 'past' ? t('today.row.past') : ''
        }),
        id: item.occurrence_id || `${item.id}:${item.due_at}`,
      })
    }), empty: 'today.empty.appointments',
  },
  {
    key: 'due', icon: 'clock', rows: withDue.value.map(item => {
      const isToday = String(item.due_at).slice(0, 10) === todayKey.value
      return row(item, {
        lead: 'check',
        meta: meta(item),
        right: dueText(item),
        tone: isToday ? 'accent' : '',
        highlight: isToday
      })
    }), empty: 'today.empty.due',
  },
  {
    key: 'overdue', icon: 'warning', rows: overdue.value.map(item => row(item, {
      lead: 'check', meta: meta(item), right: lateText(item), tone: 'danger',
    })), empty: 'today.empty.overdue',
  },
  ...priorities.map(key => ({
    key: key.toLowerCase(), icon: 'tasks', rows: byPriority(key).map(item => row(item, {
      lead: 'check', meta: meta(item, {prio: false}), right: item.due_at ? dateOnly(item.due_at).slice(0, 5) : '',
    })), empty: 'today.empty.tasks',
  })),
  {
    key: 'reminders',
    hue: 'resurface',
    icon: 'bell',
    title: 'selection.title',
    rows: data.value.selection.map(item => row(item, {
      lead: 'icon', meta: meta(item, {
        prio: false, tags: true, extra: item.open_weeks ? t('selection.open_weeks', {n: item.open_weeks}) : '',
      }), actions: true,
    })),
    empty: 'selection.empty',
  },
  {
    key: 'created', hue: 'new', icon: 'plus', rows: createdToday.value.map(item => row(item, {
      lead: 'icon', meta: meta(item, {prio: false}), right: timeOnly(item.created_at),
    })), empty: 'today.empty.created',
  },
  {
    key: 'done', hue: null, icon: 'check', rows: doneToday.value.map(item => row(item, {
      lead: 'icon', meta: meta(item, {prio: false}),
    })), empty: 'today.empty.done',
  },
])

// An entry dragged from a row can be dropped on the chat button.
const {start: dragStart, end: dragEnd} = useGroupDrag({groupOf: () => null, accepts: () => false})

// A failed request puts the checkbox back (it is not bound to the item).
async function toggleDone(item, event) {
  const box = event.target
  const done = box.checked
  try {
    await api(`/api/items/${item.id}/done`, {method: 'POST', body: JSON.stringify({done})})
  } catch (error) {
    box.checked = !done
    notify(error.message, 'error')
    return
  }
  await updateCounts()
  await load()
}

// A row opens with Enter or Space while the row itself has the focus (Space on
// the checkbox or an action button keeps its own meaning).
function openByKey(item, event) {
  if (event.target !== event.currentTarget) return
  if (event.key !== 'Enter' && event.key !== ' ') return
  event.preventDefault()
  open(item, event)
}

// Every entry on the overview opens in the editor dialog over the page.
async function open(item, event) {
  if (hasTextSelection(event) || isLinkClick(event)) return
  await openEditor(item)
}

// The three answers of a reminder: done, later, archived.
async function remind(item, action) {
  try {
    await api(`/api/selection/${item.id}/${action}`, {method: 'POST'})
  } catch (error) {
    notify(error.message, 'error')
    return
  }
  await updateCounts()
  await load()
}

onMounted(load)
// The backend can change on its own — reload when it says so.
watch(() => store.dataTick, load)
</script>

<template>
  <div class="ov-grid">
    <section v-for="tile in tiles" :key="tile.key" :class="`ov-tile--${tileHue(tile) || 'none'}`" class="ov-tile">
      <div :data-tip="t(tile.title || `today.long.${tile.key}`)" class="ov-side tip">
        <Icon :name="tile.icon" :size="17"/>
        <span class="ov-count">{{ tile.rows.length }}</span>
        <span class="ov-label" lang="de">{{ t(`today.short.${tile.key}`) }}</span>
      </div>
      <div class="ov-list">
        <div v-for="r in tile.rows" :key="r.id || r.item.id" :class="{'ov-row--hl': r.highlight, 'ov-row--dim': r.dim}"
             class="ov-row" draggable="true" role="button" tabindex="0" @click="open(r.item, $event)"
             @dragend="dragEnd" @dragstart="dragStart(r.item, $event)" @keydown="openByKey(r.item, $event)">
          <input v-if="r.lead === 'check'" :aria-label="t('item.done')" :checked="r.item.done" class="checkbox ov-check"
                 type="checkbox" @change="toggleDone(r.item, $event)" @click.stop>
          <span v-else-if="r.lead === 'icon'" :aria-label="t(`item.type.${r.item.type}`)"
                :data-tip="t(`item.type.${r.item.type}`)" class="ov-type tip" role="img">
            <Icon :name="typeIcon(r.item)" :size="15"/>
          </span>
          <span v-else-if="r.lead === 'time'" class="ov-time">
            <span class="ov-time-start">{{ r.time.start }}</span>
            <span v-if="r.time.end" class="ov-time-end">{{ r.time.end }}</span>
          </span>
          <div class="ov-body">
            <span class="ov-title" lang="de">
              <span v-if="r.lead === 'check' && r.item.type !== 'TASK'" :aria-label="t(`item.type.${r.item.type}`)"
                    :data-tip="t(`item.type.${r.item.type}`)" class="ov-mark tip" role="img">
                <Icon :name="typeIcon(r.item)" :size="13"/>
              </span>{{ r.item.title }}</span>
            <span v-if="r.meta" class="ov-meta">{{ r.meta }}</span>
          </div>
          <span v-if="r.right" :class="r.tone && `ov-right--${r.tone}`" class="ov-right">{{ r.right }}</span>
          <div v-if="r.actions" class="ov-actions" @click.stop>
            <button v-for="action in ['done', 'later', 'archive']" :key="action" :aria-label="t(`selection.${action}`)"
                    :data-tip="t(`selection.${action}`)" class="icon-btn icon-btn--row ov-action tip" type="button"
                    @click="remind(r.item, action)">
              <Icon :name="action === 'done' ? 'check' : action === 'later' ? 'clock' : 'archive'" :size="16"/>
            </button>
          </div>
        </div>
        <div v-if="!tile.rows.length" class="ov-empty">{{ t(tile.empty) }}</div>
      </div>
    </section>
  </div>
</template>
