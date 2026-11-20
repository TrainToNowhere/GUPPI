<script setup>
import {computed, onBeforeUnmount, ref, watch} from 'vue'
import {t} from '../store'
import {locale, timeOnly} from '../format'
import {
  addDays,
  dayPos,
  daysBetween,
  moveFields,
  moveQuarterFields,
  parseLocal,
  QUARTER,
  quarterLength,
  QUARTERS_PER_DAY,
  resizeFields,
  resizeQuarterFields,
  spanDays,
  spanOf,
  startOfDay,
  timedInterval,
} from '../gantt'
import {timelineDays} from '../timeline'
import {planRows} from '../planOrder'
import {ENTRY_MIME, SHOPPING_LIST_MIME, UNPLANNABLE_MIME} from '../groupDrag'
import Icon from './Icon.vue'

// One plan as a card: the plan's own row (summary bar), and a row per step, per
// suggestion and (when shown) per appointment. The header with the weeks and days
// is one for the page (TimelineHeader). The columns are days; the range comes
// from the page, so all cards line up under one another. Bars drag in whole days
// (in the day view in quarter hours): the bar moves, the handle at its right
// edge changes the duration.
const props = defineProps({
  plan: {type: Object, required: true},
  // {entries, suggestions, appointments, draft}
  tree: {type: Object, default: () => ({})},
  // {view, start, len, dw, days} — see gantt.js viewRange
  range: {type: Object, required: true},
  color: {type: String, default: ''},
  open: {type: Boolean, default: true},
  // A draft request is being sent for this plan.
  busy: {type: Boolean, default: false},
  showEvents: {type: Boolean, default: false},
  // The selected step (an entry id), null for none.
  selectedId: {type: Number, default: null},
  // The plan edit bar is open for this plan.
  editing: {type: Boolean, default: false},
})
const emit = defineEmits(['toggle', 'draft', 'edit', 'select', 'open', 'span', 'accept', 'reject', 'attach', 'attachList', 'toggleDone', 'archive'])

const DRAG_THRESHOLD = 3
const TYPE_ICONS = {
  TASK: 'tasks',
  IDEA: 'ideas',
  GOAL: 'goals',
  SHOPPING_ITEM: 'shopping',
  NOTE: 'wiki',
  APPOINTMENT: 'appointments',
}

const entries = computed(() => props.tree.entries || [])
const suggestions = computed(() => props.tree.suggestions || [])
const appointments = computed(() => props.tree.appointments || [])
const draftStatus = computed(() => props.tree.draft?.status)
const drafting = computed(() => ['PENDING', 'RUNNING'].includes(draftStatus.value))
const failed = computed(() => draftStatus.value === 'FAILED')
const aiBusy = computed(() => props.busy || drafting.value)
const draftLabel = computed(() => failed.value ? t('planner.draft.retry') : t('planner.draft.create'))
const openSteps = computed(() => entries.value.filter(entry => !entry.done).length)

// --- Geometry ----------------------------------------------------------------
const today = computed(() => startOfDay(new Date()))
const cardStyle = computed(() => ({
  '--dw': `${props.range.dw}rem`,
  '--len': props.range.len,
  '--plan-color': props.color || undefined,
}))

// The columns behind the rows: weekend shading and day lines.
const days = computed(() => timelineDays(props.range))

// The line of today: at the time of day in the week view, mid-day otherwise.
const todayX = computed(() => {
  const x = daysBetween(props.range.start, today.value)
  if (x < 0 || x >= props.range.len) return null
  return ['day', 'week'].includes(props.range.view) ? dayPos(props.range, new Date()) : x + 0.5
})

const short = date => new Intl.DateTimeFormat(locale(), {day: '2-digit', month: '2-digit'}).format(date)

// "03.11.–14.11." for two days, one date for one.
function dayRange(first, last) {
  return daysBetween(first, last) > 0 ? `${short(first)}–${short(last)}` : short(first)
}

function planMeta() {
  const kind = t(`planner.kind.${String(props.plan.plan_kind || 'project').toLowerCase()}`)
  const start = parseLocal(props.plan.start_at)
  const due = parseLocal(props.plan.due_at)
  return start && due ? `${kind} · ${dayRange(start, due)}` : kind
}

// --- Rows --------------------------------------------------------------------
// A drag in progress, and the last drag until the reload brings the saved dates.
const drag = ref(null)
const held = ref(null)
let heldTimer = null

function previewOf(id) {
  const state = drag.value?.id === id ? drag.value : held.value?.id === id ? held.value : null
  return state ? {mode: state.mode, steps: state.steps, dragging: drag.value?.id === id && drag.value.moved} : null
}

const dayView = computed(() => props.range.view === 'day')
const clock = date => new Intl.DateTimeFormat(locale(), {hour: '2-digit', minute: '2-digit'}).format(date)
const shiftMinutes = (date, by) => new Date(date.getFullYear(), date.getMonth(), date.getDate(), date.getHours(), date.getMinutes() + by)

// A step in the day view, on the hour scale: a bar from its start to its end, a
// milestone as a diamond at its time (x is the day cell the diamond is centred
// in, so it sits half a day left of the time).
function timedGeometry(item, preview) {
  const interval = timedInterval(item)
  const milestone = Boolean(item.is_milestone)
  const minutes = preview ? preview.steps * QUARTER : 0
  const move = preview && (preview.mode === 'move' || milestone)
  const start = shiftMinutes(interval.start, move ? minutes : 0)
  let end = shiftMinutes(interval.end, minutes)
  if (!move && end < shiftMinutes(start, QUARTER)) end = shiftMinutes(start, QUARTER)
  const at = dayPos(props.range, start)
  const width = milestone ? 1 : Math.max(dayPos(props.range, end) - at, 1 / QUARTERS_PER_DAY)
  const x = milestone ? at - 0.5 : at
  return {
    first: startOfDay(start),
    last: startOfDay(shiftMinutes(end, -1)),
    n: width,
    x,
    milestone,
    visible: x + width > 0 && x < props.range.len,
    label: preview?.dragging ? (milestone ? clock(start) : `${clock(start)}–${clock(end)}`) : '',
    dragging: Boolean(preview?.dragging),
  }
}

function stepGeometry(item, ghost) {
  const span = spanOf(item)
  if (!span) return null
  const preview = ghost ? null : previewOf(item.id)
  if (dayView.value) return timedGeometry(item, preview)
  const milestone = Boolean(item.is_milestone)
  const shift = preview && (preview.mode === 'move' || milestone) ? preview.steps : 0
  const first = addDays(span.first, shift)
  const length = Math.max(1, spanDays(span) + (preview && preview.mode === 'resize' && !milestone ? preview.steps : 0))
  const last = addDays(first, length - 1)
  const x = daysBetween(props.range.start, first)
  return {
    first,
    last,
    n: length,
    x,
    milestone,
    visible: x + length > 0 && x < props.range.len,
    label: preview?.dragging
        ? (milestone ? short(first) : `${dayRange(first, last)} · ${t('planner.days', {count: length})}`)
        : '',
    dragging: Boolean(preview?.dragging),
  }
}

function decorate(row) {
  if (row.kind === 'appointment') return {...row, geo: appointmentGeometry(row.item)}
  if (row.kind === 'more') return row
  const ghost = row.kind === 'suggestion'
  const geo = stepGeometry(row.item, ghost)
  return {...row, geo, meta: geo ? dayRange(geo.first, geo.last) : ''}
}

const rows = computed(() => planRows(entries.value, suggestions.value, props.showEvents ? appointments.value : [])
    .map(decorate))

// The plan's own bar: from the first to the last day of its steps.
const summary = computed(() => {
  const spans = entries.value.map(spanOf).filter(Boolean)
  if (!spans.length) return null
  const first = spans.reduce((min, span) => span.first < min ? span.first : min, spans[0].first)
  const last = spans.reduce((max, span) => span.last > max ? span.last : max, spans[0].last)
  return {x: daysBetween(props.range.start, first), n: daysBetween(first, last) + 1}
})

// An appointment: at its time of day; an all-day one covers whole days (an end
// at midnight is exclusive, calendar feeds send the next day 00:00).
function appointmentGeometry(item) {
  const start = parseLocal(item.start_at)
  if (!start) return null
  const end = parseLocal(item.end_at)
  const timeText = item.all_day ? '' : timeOnly(item.start_at)
  if (item.all_day) {
    const first = startOfDay(start)
    let last = first
    if (end && end > start) {
      const endDay = startOfDay(end)
      last = endDay.getTime() === end.getTime() ? addDays(endDay, -1) : endDay
      if (last < first) last = first
    }
    const x = daysBetween(props.range.start, first)
    const n = daysBetween(first, last) + 1
    return {x, n, time: '', tip: item.title, visible: x + n > 0 && x < props.range.len}
  }
  const x = dayPos(props.range, start)
  const n = end && end > start ? dayPos(props.range, end) - x : 0
  const span = end && item.end_at ? `${timeText}–${timeOnly(item.end_at)}` : timeText
  return {x, n, time: timeText, tip: `${item.title} · ${span}`, visible: x + n > 0 && x < props.range.len}
}

function appointmentMeta(item) {
  const start = parseLocal(item.start_at)
  if (!start) return ''
  const name = new Intl.DateTimeFormat(locale(), {weekday: 'short'}).format(start).replace(/\.$/, '')
  return item.all_day ? name : `${name} ${timeOnly(item.start_at)}`
}

function indent(row) {
  return {'--depth': Math.max(0, (row.depth || 1) - 1)}
}

const iconOf = row => row.item.is_milestone ? 'goals' : (TYPE_ICONS[row.item.type] || 'tasks')

// --- Bars: drag and keys ---------------------------------------------------------
function clearHeld() {
  clearTimeout(heldTimer)
  held.value = null
}

watch(() => [props.tree.entries, props.tree.suggestions], clearHeld)

// The step as it is NOW: a reload can replace the entries between pointer-down
// and the end of the drag, and the dates in the PATCH must come from the
// current ones.
const currentEntry = id => entries.value.find(entry => entry.id === id) || null

function onDown(event, row, mode) {
  if (event.pointerType === 'mouse' && event.button !== 0) return
  if (drag.value || row.kind !== 'entry') return
  const track = event.currentTarget.closest('.gt-time')
  if (!track) return
  clearHeld()
  drag.value = {
    id: row.id,
    mode: mode === 'resize' && !row.item.is_milestone ? 'resize' : 'move',
    x0: event.clientX,
    // Pixels per step: a day, in the day view a quarter hour.
    perStep: track.getBoundingClientRect().width / props.range.len / (dayView.value ? QUARTERS_PER_DAY : 1),
    steps: 0,
    moved: false,
  }
  window.addEventListener('pointermove', onMove)
  window.addEventListener('pointerup', onUp)
  window.addEventListener('pointercancel', cancelDrag)
  window.addEventListener('keydown', onEscape)
}

function onMove(event) {
  const state = drag.value
  if (!state) return
  const dx = event.clientX - state.x0
  if (!state.moved && Math.abs(dx) < DRAG_THRESHOLD) return
  state.moved = true
  const steps = Math.round(dx / state.perStep)
  const item = currentEntry(state.id)
  if (!item) return
  const length = dayView.value ? quarterLength(item) : spanDays(spanOf(item))
  state.steps = state.mode === 'resize' ? Math.max(steps, 1 - length) : steps
}

// The PATCH fields of a drag or an arrow key: `steps` days (quarter hours in the
// day view) of moving, or of growing the duration.
function changeFields(item, mode, steps) {
  if (dayView.value) return mode === 'resize' ? resizeQuarterFields(item, steps) : moveQuarterFields(item, steps)
  return mode === 'resize' ? resizeFields(item, spanDays(spanOf(item)) + steps) : moveFields(item, steps)
}

function endDrag() {
  window.removeEventListener('pointermove', onMove)
  window.removeEventListener('pointerup', onUp)
  window.removeEventListener('pointercancel', cancelDrag)
  window.removeEventListener('keydown', onEscape)
}

function onUp() {
  const state = drag.value
  if (!state) return
  endDrag()
  if (!state.moved) {
    drag.value = null
    emit('select', state.id)
    return
  }
  const item = currentEntry(state.id)
  // The step is gone (deleted or detached meanwhile): nothing to change.
  const fields = item ? changeFields(item, state.mode, state.steps) : {}
  held.value = Object.keys(fields).length ? {id: state.id, mode: state.mode, steps: state.steps} : null
  drag.value = null
  clearTimeout(heldTimer)
  heldTimer = setTimeout(clearHeld, 1500)
  if (held.value) emit('span', {id: state.id, fields})
}

function cancelDrag() {
  if (!drag.value) return
  endDrag()
  drag.value = null
}

function onEscape(event) {
  if (event.key === 'Escape') cancelDrag()
}

let keyRun = null
let keyTimer = null

// Enter selects; the arrow keys move by a day (a quarter hour in the day view), with Shift they change the duration.
function onKey(event, row) {
  if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    if (row.kind === 'entry') emit('select', row.id)
    return
  }
  if (row.kind !== 'entry' || (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight')) return
  event.preventDefault()
  const mode = event.shiftKey ? 'resize' : 'move'
  const item = currentEntry(row.id)
  if (!item) return
  // Presses in quick succession add up: the PATCH carries absolute dates, so
  // each one is computed from the step as it was at the first press (the
  // reload of the first answer may not have arrived yet).
  if (!keyRun || keyRun.id !== row.id || keyRun.mode !== mode) keyRun = {id: row.id, mode, base: item, steps: 0}
  keyRun.steps += event.key === 'ArrowLeft' ? -1 : 1
  clearTimeout(keyTimer)
  keyTimer = setTimeout(() => {
    keyRun = null
  }, 1500)
  const fields = changeFields(keyRun.base, mode, keyRun.steps)
  if (Object.keys(fields).length) emit('span', {id: row.id, fields})
}

// Space and Enter activate what a mouse click does.
function onActivateKey(event, action) {
  if (event.target !== event.currentTarget) return
  if (event.key !== 'Enter' && event.key !== ' ') return
  event.preventDefault()
  action()
}

onBeforeUnmount(() => {
  endDrag()
  clearTimeout(heldTimer)
  clearTimeout(keyTimer)
})

// --- Drop: an entry dragged in from the backlog ---------------------------------
const dropping = ref(false)

function carriesEntry(event) {
  const types = Array.from(event.dataTransfer?.types || [])
  return types.includes(ENTRY_MIME) && !types.includes(UNPLANNABLE_MIME)
}

function carriesShoppingList(event) {
  return Array.from(event.dataTransfer?.types || []).includes(SHOPPING_LIST_MIME)
}

function dragOver(event) {
  if (!carriesEntry(event) && !carriesShoppingList(event)) return
  event.preventDefault() // marks the card as a drop target
  event.dataTransfer.dropEffect = 'copy'
  dropping.value = true
}

function dragLeave(event) {
  if (!event.currentTarget.contains(event.relatedTarget)) dropping.value = false
}

function drop(event) {
  const list = carriesShoppingList(event)
  if (!list && !carriesEntry(event)) return
  event.preventDefault()
  dropping.value = false
  try {
    if (list) {
      const payload = JSON.parse(event.dataTransfer.getData(SHOPPING_LIST_MIME))
      if (payload?.title) emit('attachList', {planId: props.plan.id, title: payload.title})
      return
    }
    const entry = JSON.parse(event.dataTransfer.getData(ENTRY_MIME))
    if (entry?.id != null) emit('attach', {planId: props.plan.id, itemId: entry.id})
  } catch {
    // A drag from another window carries no readable payload here.
  }
}

const hasSteps = computed(() => entries.value.length > 0 || suggestions.value.length > 0)
</script>

<template>
  <section :class="{ 'drop-target': dropping, closed: !open }" :data-plan-id="plan.id" :style="cardStyle"
           class="plan-card" @dragleave="dragLeave" @dragover="dragOver" @drop="drop">
    <!-- Weekend shading, day lines and today run behind the rows of the card. -->
    <div aria-hidden="true" class="gt-underlay">
      <template v-for="day in days" :key="day.id">
        <span v-if="day.weekend" :style="{ '--x': day.x }" class="gt-weekend"></span>
        <span v-if="day.line" :style="{ '--x': day.x }" class="gt-vline"></span>
      </template>
    </div>
    <span v-if="todayX !== null" :style="{ '--x': todayX }" class="gt-today"></span>

    <!-- The plan's own row. -->
    <div :class="{ open, editing }" class="gt-row gt-row--plan" @click="emit('toggle')">
      <div class="gt-left">
        <button :aria-expanded="open" :aria-label="open ? t('planner.collapse') : t('planner.expand')"
                class="gt-chevron" type="button" @click.stop="emit('toggle')">
          <Icon :size="15" name="chevron"/>
        </button>
        <div class="gt-name">
          <span :data-tip="plan.title" class="gt-title tip">{{ plan.title }}</span>
          <span v-if="drafting" aria-live="polite" class="gt-meta" role="status">{{ t('planner.draft.running') }}</span>
          <span v-else-if="failed" :data-tip="tree.draft?.error_message" class="gt-meta gt-meta--error tip"
                role="alert">{{ tree.draft?.error_message }}</span>
          <span v-else class="gt-meta">{{ planMeta() }}</span>
        </div>
        <span :data-tip="t('planner.open_steps', { count: openSteps })" class="pill tip">{{ entries.length }}</span>
        <button :aria-busy="aiBusy" :aria-label="draftLabel" :data-tip="draftLabel" :disabled="aiBusy"
                class="gt-btn tip" type="button" @click.stop="emit('draft')">
          <span v-if="aiBusy" class="spinner"></span>
          <Icon v-else :size="15" name="ai"/>
        </button>
        <button :aria-label="t('planner.edit')" :class="{ active: editing }" :data-tip="t('planner.edit')"
                class="gt-btn tip" type="button" @click.stop="emit('edit')">
          <Icon :size="15" name="edit"/>
        </button>
        <button :aria-label="t('planner.archive')" :data-tip="t('planner.archive')"
                class="gt-btn tip" type="button" @click.stop="emit('archive')">
          <Icon :size="15" name="x"/>
        </button>
      </div>
      <div class="gt-time">
        <span v-if="summary" :style="{ '--x': summary.x, '--n': summary.n }" class="gt-summary"></span>
      </div>
    </div>

    <template v-if="open">
      <template v-for="row in rows" :key="row.key">
        <!-- An appointment: context, not a step. -->
        <div v-if="row.kind === 'appointment'" :data-appointment-id="row.id" class="gt-row gt-row--event"
             @click="emit('open', row.id)">
          <div :style="indent(row)" class="gt-left">
            <span class="gt-icon gt-icon--event"><Icon :size="14" name="calendar"/></span>
            <div class="gt-name">
              <span :data-tip="row.item.title" class="gt-title tip">{{ row.item.title }}</span>
              <span class="gt-meta">{{ appointmentMeta(row.item) }}</span>
            </div>
          </div>
          <div class="gt-time">
            <template v-if="row.geo?.visible">
              <span :aria-label="`${t('planner.appointment')}: ${row.geo.tip}`" :data-tip="row.geo.tip"
                    :style="{ '--x': row.geo.x, '--n': row.geo.n }"
                    class="gt-event tip" role="button"
                    tabindex="0" @click.stop="emit('open', row.id)"
                    @keydown="onActivateKey($event, () => emit('open', row.id))"></span>
              <span v-if="row.geo.time && range.dw >= 6.25" :style="{ '--x': row.geo.x + row.geo.n }"
                    class="gt-side gt-side--muted">{{ row.geo.time }}</span>
            </template>
          </div>
        </div>

        <div v-else-if="row.kind === 'more'" class="gt-row gt-row--more">
          <div class="gt-left"><span class="gt-meta">{{ t('planner.appointments.more', {count: row.count}) }}</span>
          </div>
          <div class="gt-time"></div>
        </div>

        <!-- A step: an entry of the plan. -->
        <div v-else-if="row.kind === 'entry'"
             :class="{ done: row.item.done, selected: selectedId === row.id }" :data-row-id="row.id"
             class="gt-row gt-row--step">
          <div :aria-pressed="selectedId === row.id" :style="indent(row)" class="gt-left" role="button"
               tabindex="0" @click="emit('select', row.id)"
               @keydown="onActivateKey($event, () => emit('select', row.id))">
            <button :aria-label="t('item.done')" :aria-pressed="row.item.done" :data-tip="t('item.done')"
                    class="gt-icon gt-icon--toggle tip" type="button"
                    @click.stop="emit('toggleDone', { id: row.id, done: !row.item.done })">
              <Icon :name="row.item.done ? 'check' : iconOf(row)" :size="14"/>
            </button>
            <div class="gt-name">
              <span :data-tip="row.item.title" class="gt-title tip">{{ row.item.title }}</span>
              <span class="gt-meta">{{ row.meta }}</span>
            </div>
          </div>
          <div class="gt-time">
            <template v-if="row.geo?.visible">
              <span v-if="row.geo.milestone"
                    :aria-label="row.item.title" :class="{ dragging: row.geo.dragging }"
                    :style="{ '--x': row.geo.x }" class="gt-milestone" role="button" tabindex="0"
                    @keydown="onKey($event, row)" @pointerdown="onDown($event, row, 'move')"></span>
              <span v-else :aria-label="`${row.item.title}, ${row.meta}`" :class="{ dragging: row.geo.dragging }"
                    :style="{ '--x': row.geo.x, '--n': row.geo.n }" class="gt-bar" role="button" tabindex="0"
                    @keydown="onKey($event, row)" @pointerdown="onDown($event, row, 'move')">
                <Icon v-if="row.item.done" :size="12" class="gt-bar-check" name="check"/>
                <span :data-tip="t('planner.handle')" aria-hidden="true" class="gt-handle tip"
                      @pointerdown.stop.prevent="onDown($event, row, 'resize')"><i></i></span>
              </span>
              <span v-if="row.geo.milestone" :class="{ drag: row.geo.dragging }" :style="{ '--x': row.geo.x + 0.5 }"
                    class="gt-side gt-side--milestone">{{ row.geo.label || row.item.title }}</span>
              <span v-else-if="row.geo.label" :style="{ '--x': row.geo.x + row.geo.n }"
                    class="gt-side drag">{{ row.geo.label }}</span>
            </template>
          </div>
        </div>

        <!-- A suggestion of the AI draft: a ghost, accept or dismiss. -->
        <div v-else :data-suggestion-id="row.id" class="gt-row gt-row--ghost">
          <div :style="indent(row)" class="gt-left">
            <span class="gt-icon gt-icon--ghost"><Icon :size="14" name="ai"/></span>
            <div class="gt-name">
              <span :data-tip="row.item.title" class="gt-title tip">{{ row.item.title }}</span>
              <span class="gt-meta">{{ t('planner.suggestion') }}<template v-if="row.meta"> · {{ row.meta }}</template></span>
            </div>
            <button :aria-label="t('planner.accept')" :data-tip="t('planner.accept')" class="gt-btn gt-btn--accept tip"
                    type="button" @click="emit('accept', row.id)">
              <Icon :size="15" name="check"/>
            </button>
            <button :aria-label="t('planner.reject')" :data-tip="t('planner.reject')" class="gt-btn tip"
                    type="button" @click="emit('reject', row.id)">
              <Icon :size="15" name="x"/>
            </button>
          </div>
          <div class="gt-time">
            <template v-if="row.geo?.visible">
              <span v-if="row.geo.milestone" :style="{ '--x': row.geo.x }"
                    class="gt-milestone gt-milestone--ghost"></span>
              <span v-else :style="{ '--x': row.geo.x, '--n': row.geo.n }" class="gt-bar gt-bar--ghost"></span>
            </template>
          </div>
        </div>
      </template>
      <div v-if="!hasSteps" class="gt-empty">{{ t('planner.empty') }}</div>
    </template>
  </section>
</template>
