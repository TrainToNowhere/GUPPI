<script setup>
import {computed, onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {typeIcon} from '../nav'
import {openSearchFor, setDone, store, t, updateCounts} from '../store'
import {answerTopic, letGoTopic} from '../topicActions'
import {notify} from '../notify'
import {openEditor} from '../editor'
import {api} from '../api'
import {CLOCK_TICK_MS} from '../timing'
import {appointmentTimeParts, dateOnly, timeOnly} from '../format'
import {hasTextSelection, isLinkClick} from '../dom'
import {asDate, daysBetween, isoDate, isOverdue, isoTime, toDateKey} from '../dates'
import {startEntryDrag} from '../groupDrag'
import {ICON_SIZE} from '../icons'
import Icon from '../components/ui/Icon.vue'

// The overview answers at a glance what today holds: appointments, open entries
// due and overdue, the open entries of each priority (high, medium, low), the
// reminders, and what came in and was finished today. Nine tiles in a grid; an
// empty tile keeps its place, so the layout stays put.
const data = ref({appointments: [], tasks: [], created_today: [], done_today: [], selection: [], topic: null, cues: []})
const priorities = ['HIGH', 'MEDIUM', 'LOW']
const tileHue = tile => (tile.hue === undefined ? tile.key : tile.hue)
// "Today" is taken on every load: an overview left open past midnight must
// not keep counting with yesterday.
const todayKey = ref(toDateKey(new Date()))

async function load() {
  try {
    const [today, selection] = await Promise.all([api('/api/today'), api('/api/selection')])
    todayKey.value = toDateKey(new Date())
    data.value = {...today, selection: selection.items || [], topic: selection.topic || null}
    loaded.value = true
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

// Each dated entry stands in exactly one tile: due or overdue (dates.isOverdue).
const overdue = computed(() => withDue.value.filter(item => isOverdue(item.due_at, now.value)))
const dueAhead = computed(() => withDue.value.filter(item => !isOverdue(item.due_at, now.value)))
const createdToday = computed(() => [...(data.value.created_today || [])]
    .sort((a, b) => String(b.created_at).localeCompare(String(a.created_at))))
const byPriority = key => openEntries.value.filter(item => !item.done && item.priority === key)
const doneToday = computed(() => data.value.done_today || [])

function taskTime(item) {
  const raw = isoTime(item.due_at)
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
  }, CLOCK_TICK_MS)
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

// Calendar days since the due day: yesterday 21:00 is "1 T." at 08:00.
function lateText(item) {
  const days = Math.max(0, daysBetween(asDate(item.due_at), now.value))
  return days ? t('today.row.since', {n: days}) : t('today.row.since_today')
}

// Rows are described once and drawn by one template. Fields: lead (check,
// icon, time), meta, right (+ tone), highlight, dim, actions.
const row = (item, fields = {}) => ({item, ...fields})
// A topic is no entry: it searches on click and offers one gesture, letting go.
const topicRow = topic => ({
  item: {title: t('today.topic.title', {tag: topic.tag})}, topic, lead: 'tag', id: `topic:${topic.tag}`,
  meta: t(`today.topic.meta.${topic.open === 1 ? 'one' : 'other'}`, {days: topic.quiet_days, n: topic.open}),
})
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
    key: 'due', icon: 'clock', rows: dueAhead.value.map(item => {
      const isToday = isoDate(item.due_at) === todayKey.value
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
    rows: [
      // At most one topic that fell asleep, turning daily: the quiet line of
      // the mirror on the page that is looked at every day.
      // Entries waiting for a cue that one of today's appointments names:
      // "Denk dran" before the meeting, not after it (services/cues.py).
      ...(data.value.cues || []).map(cue => row({id: cue.id, title: cue.title, type: 'TASK'}, {
        lead: 'icon', id: `cue:${cue.id}`, meta: t('today.cue.meta', {appointment: cue.appointment}),
        tone: 'accent', right: t('today.cue.right'),
      })),
      ...(data.value.topic ? [topicRow(data.value.topic)] : []),
      ...data.value.selection.map(item => row(item, {
        lead: 'icon', meta: meta(item, {
          prio: false, tags: true, extra: item.open_weeks ? t('selection.open_weeks', {n: item.open_weeks}) : '',
        }), actions: true,
      })),
    ],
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

// On the first start — nothing in the database at all — "Neu heute" says how
// everything begins: nine empty tiles alone gave a newcomer no way in (found
// by using the app as one, 2026-11-23). Once anything exists, the short text.
// Only once the data is in, and only when the database really holds nothing
// (`has_entries` from /api/today) — not when the tiles merely happen to be
// empty (review 2026-11-23).
const loaded = ref(false)
const nothingYet = computed(() => loaded.value && data.value.has_entries === false)

function emptyText(tile) {
  return tile.key === 'created' && nothingYet.value ? 'today.empty.first' : tile.empty
}

// A failed request puts the checkbox back (it is not bound to the item).
async function toggleDone(item, event) {
  const box = event.target
  const done = box.checked
  try {
    await setDone(item, done)
  } catch (error) {
    box.checked = !done
    notify(error.message, 'error')
  }
}

// A row opens with Enter or Space while the row itself has the focus (Space on
// the checkbox or an action button keeps its own meaning).
function activateByKey(r, event) {
  if (event.target !== event.currentTarget) return
  if (event.key !== 'Enter' && event.key !== ' ') return
  event.preventDefault()
  activate(r, event)
}

async function answerTopicRow(topic, action) {
  if (await answerTopic(topic, action)) {
    await updateCounts()
    await load()
  }
}

// An entry opens in the editor; a topic opens the search with its tag.
function activate(r, event) {
  if (r.topic) {
    if (!hasTextSelection(event)) openSearchFor(`#${r.topic.search}`)
    return
  }
  open(r.item, event)
}

// Every entry on the overview opens in the editor dialog over the page.
async function open(item, event) {
  if (hasTextSelection(event) || isLinkClick(event)) return
  await openEditor(item)
}

// The three answers of a reminder: done, later, archived. Each says what it
// did and can be taken back — the buttons stand close together, and a slipped
// click on "Archiv" used to make an entry vanish without a word (lived in, E64).
async function remind(item, action) {
  let answer
  try {
    answer = await api(`/api/selection/${item.id}/${action}`, {method: 'POST'})
  } catch (error) {
    notify(error.message, 'error')
    return
  }
  await updateCounts()
  await load()
  notify(t(`selection.${action}.notice`, {title: item.title}), 'ok', t('action.undo'), async () => {
    try {
      await api(`/api/selection/${item.id}/undo`, {method: 'POST', body: JSON.stringify(answer.before)})
    } catch (error) {
      notify(error.message, 'error')
      return
    }
    await updateCounts()
    await load()
  })
}

onMounted(load)
// The backend can change on its own — reload when it says so.
watch(() => store.dataTick, load)
</script>

<template>
  <div class="ov-grid">
    <section v-for="tile in tiles" :key="tile.key" :class="`ov-tile--${tileHue(tile) || 'none'}`" class="ov-tile">
      <div :data-tip="t(tile.title || `today.long.${tile.key}`)" class="ov-side tip">
        <Icon :name="tile.icon" :size="ICON_SIZE.control"/>
        <span class="ov-count">{{ tile.rows.length }}</span>
        <span class="ov-label" lang="de">{{ t(`today.short.${tile.key}`) }}</span>
      </div>
      <div class="ov-list">
        <div v-for="r in tile.rows" :key="r.id || r.item.id" :class="{'ov-row--hl': r.highlight, 'ov-row--dim': r.dim}"
             class="ov-row" :draggable="!r.topic" role="button" tabindex="0" @click="activate(r, $event)"
             @dragstart="r.topic || startEntryDrag(r.item, $event)" @keydown="activateByKey(r, $event)">
          <input v-if="r.lead === 'check'" :aria-label="t('item.done')" :checked="r.item.done" class="checkbox ov-check"
                 type="checkbox" @change="toggleDone(r.item, $event)" @click.stop>
          <span v-else-if="r.lead === 'icon'" :aria-label="t(`item.type.${r.item.type}`)"
                :data-tip="t(`item.type.${r.item.type}`)" class="ov-type tip" role="img">
            <Icon :name="typeIcon(r.item.type)" :size="ICON_SIZE.row"/>
          </span>
          <span v-else-if="r.lead === 'tag'" class="ov-type">
            <Icon :size="ICON_SIZE.row" name="tag"/>
          </span>
          <span v-else-if="r.lead === 'time'" class="ov-time">
            <span class="ov-time-start">{{ r.time.start }}</span>
            <span v-if="r.time.end" class="ov-time-end">{{ r.time.end }}</span>
          </span>
          <div class="ov-body">
            <span class="ov-title" lang="de">
              <span v-if="r.lead === 'check' && r.item.type !== 'TASK'" :aria-label="t(`item.type.${r.item.type}`)"
                    :data-tip="t(`item.type.${r.item.type}`)" class="ov-mark tip" role="img">
                <Icon :name="typeIcon(r.item.type)" :size="ICON_SIZE.row"/>
              </span>{{ r.item.title }}</span>
            <span v-if="r.meta" class="ov-meta">{{ r.meta }}</span>
          </div>
          <span v-if="r.right" :class="r.tone && `ov-right--${r.tone}`" class="ov-right">{{ r.right }}</span>
          <div v-if="r.topic" class="ov-actions" @click.stop>
            <!-- Done and later as on every entry beside it (GUPPI entry 1410), then letting go. -->
            <button v-for="action in ['done', 'later']" :key="action" :aria-label="t(`selection.${action}`)"
                    :data-tip="t(`selection.${action}`)" class="icon-btn icon-btn--row ov-action tip" type="button"
                    @click="answerTopicRow(r.topic, action)">
              <Icon :name="action === 'done' ? 'check' : 'clock'" :size="ICON_SIZE.toolbar"/>
            </button>
            <button :aria-label="t('stats.topics.letgo')" :data-tip="t('stats.topics.letgo')"
                    class="icon-btn icon-btn--row ov-action tip" type="button" @click="letGoTopic(r.topic)">
              <Icon :size="ICON_SIZE.toolbar" name="archive"/>
            </button>
          </div>
          <div v-if="r.actions" class="ov-actions" @click.stop>
            <button v-for="action in ['done', 'later', 'archive']" :key="action" :aria-label="t(`selection.${action}`)"
                    :data-tip="t(`selection.${action}`)" class="icon-btn icon-btn--row ov-action tip" type="button"
                    @click="remind(r.item, action)">
              <Icon :name="action === 'done' ? 'check' : action === 'later' ? 'clock' : 'archive'"
                    :size="ICON_SIZE.toolbar"/>
            </button>
          </div>
        </div>
        <div v-if="!tile.rows.length" class="ov-empty">{{ t(emptyText(tile)) }}</div>
      </div>
    </section>
  </div>
</template>
