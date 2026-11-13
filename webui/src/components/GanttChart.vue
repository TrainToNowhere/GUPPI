<script setup>
import {computed, onBeforeUnmount, ref, watch} from 'vue'
import {t} from '../store'
import {dateTime, locale} from '../format'
import {
  addSteps,
  addUnits,
  buildAxis,
  dateAt,
  floorUnit,
  isWeekend,
  isWeekStart,
  makeLabeler,
  parseLocal,
  position,
  sameMoment,
  snapMs,
  snapOf,
  toIsoLocal,
  unitOf,
} from '../gantt'
import {planRows} from '../planOrder'

// Gantt chart of a plan. Rows: the appointments, the entries, then the
// suggestions — one row each, in the order planOrder.js decides, which the list
// next to the chart uses too. Appointments are read-only context: fixed bars
// without drag or resize handlers. The page owns the vertical scroll, the chart
// only scrolls horizontally (.gantt-scroll).
const props = defineProps({
  plan: {type: Object, default: null},
  entries: {type: Array, default: () => []},
  suggestions: {type: Array, default: () => []},
  // {id, title, start_at, end_at, all_day} of the plan period, sorted by start.
  appointments: {type: Array, default: () => []},
  zoom: {type: String, default: 'week'},
  // A collapsed plan keeps its timeline, but with thin rows: all bars at a
  // glance, no drag and no resize (a half-rem row is no place to aim at).
  compact: {type: Boolean, default: false},
})
const emit = defineEmits(['span', 'open'])

const DRAG_THRESHOLD = 3

const canvas = ref(null)
const drag = ref(null)
const preview = ref(null)
let previewTimer = null

const axis = computed(() => buildAxis(props.plan?.start_at, props.plan?.due_at, props.zoom))
const snap = computed(() => snapOf(props.zoom))
const unit = computed(() => unitOf(props.zoom))

const columns = computed(() => {
  const label = makeLabeler(props.zoom, locale())
  const shaded = props.zoom === 'week' || props.zoom === 'month'
  const full = new Intl.DateTimeFormat(locale(), {dateStyle: 'full'})
  return axis.value.cols.map((date, index) => ({
    key: index,
    label: label(date),
    title: props.zoom === 'day' ? dateTime(toIsoLocal(date)) : full.format(date),
    weekend: shaded && isWeekend(date),
    weekStart: shaded && isWeekStart(date),
  }))
})

const todayPos = computed(() => {
  const pos = position(axis.value, new Date())
  return pos >= 0 && pos <= axis.value.cols.length ? pos : null
})

// The bar of an item: both edges as Dates, null for an empty row.
function edgesOf(start, due, milestone) {
  if (!start && !due) return null
  if (milestone) {
    const at = due || start
    return {start: at, end: at}
  }
  if (start && due) return {start, end: due < start ? start : due}
  if (due) return {start: addUnits(due, unit.value, -1), end: due}
  return {start, end: addUnits(start, unit.value, 1)}
}

// The span of an appointment bar. Timed with an end: start to end. Without an
// end (or an end that is not after the start): the start only — the bar is then
// a marker of fixed width (CSS min-width). All-day: whole days from the start
// day; an end at midnight is exclusive (calendar feeds send the next day 00:00),
// any other end covers its own day too; without an end it is the one day.
function appointmentEdges(item) {
  const start = parseLocal(item.start_at)
  if (!start) return null
  const end = parseLocal(item.end_at)
  if (item.all_day) {
    const first = floorUnit(start, 'day')
    const day = addUnits(first, 'day', 1)
    if (!end || end <= start) return {start: first, end: day}
    const last = floorUnit(end, 'day')
    const exclusive = last.getTime() === end.getTime()
    return {start: first, end: exclusive ? (end > day ? end : day) : addUnits(last, 'day', 1)}
  }
  return {start, end: end && end > start ? end : start}
}

function appointmentRow(source) {
  const item = source.item
  return {
    key: source.key,
    item,
    appointment: true,
    suggestion: false,
    milestone: false,
    edges: appointmentEdges(item),
  }
}

function rowOf(source, index) {
  if (source.kind === 'appointment') return appointmentRow(source)
  // The collapsed "+N more" row of the list: an empty row here.
  if (source.kind === 'more') return {key: source.key, appointment: false, suggestion: false, edges: null}
  const item = source.item
  const suggestion = source.kind === 'suggestion'
  const milestone = Boolean(item.is_milestone)
  const mine = preview.value && !suggestion && preview.value.id === item.id
  const start = mine ? preview.value.start : parseLocal(item.start_at)
  const due = mine ? preview.value.due : parseLocal(item.due_at)
  return {
    key: source.key,
    item,
    appointment: false,
    suggestion,
    milestone,
    start: parseLocal(item.start_at),
    due: parseLocal(item.due_at),
    edges: edgesOf(start, due, milestone),
  }
}

const rows = computed(() => planRows(props.entries, props.suggestions, props.appointments).map(rowOf))

// Spoken name of an appointment bar: kind, title and time. No drag hint — it
// cannot be moved.
function appointmentLabel(item) {
  const start = item.all_day ? dateOnly(item.start_at) : dateTime(item.start_at)
  const end = item.end_at && !item.all_day ? ` – ${dateTime(item.end_at)}` : ''
  return `${t('planner.appointment')}: ${item.title}, ${start}${end}`
}

const bars = computed(() => rows.value.map((row) => {
  if (!row.edges) return {key: row.key, row, visible: false}
  const {start, end} = row.edges
  const a = axis.value
  const left = position(a, start)
  const right = position(a, end)
  const outStart = start < a.start
  const outEnd = end > a.end
  const out = outStart || outEnd
  if (row.appointment) {
    const timed = !row.item.all_day && right <= left
    return {
      key: row.key,
      row,
      visible: true,
      handles: false,
      // No end: only the start is known, the CSS min-width makes it a marker.
      style: {'--l': left, '--w': Math.max(right - left, 0)},
      classes: {'gantt-bar--appointment': true, 'gantt-bar--marker': timed},
      title: '',
      label: appointmentLabel(row.item),
    }
  }
  const dragging = drag.value?.row.key === row.key && drag.value.moved
  const title = [row.suggestion ? t('gantt.suggestion') : '', out ? t('gantt.out_of_range') : '']
      .filter(Boolean).join(' – ')
  return {
    key: row.key,
    row,
    visible: true,
    handles: !props.compact && !row.suggestion && !row.milestone,
    style: row.milestone ? {'--l': right} : {'--l': left, '--w': Math.max(right - left, .25)},
    classes: {
      'gantt-bar--milestone': row.milestone,
      'gantt-bar--done': Boolean(row.item.done),
      'gantt-bar--suggestion': row.suggestion,
      'gantt-bar--out': out,
      'gantt-bar--out-start': outStart,
      'gantt-bar--out-end': outEnd,
      'gantt-bar--dragging': dragging,
    },
    title,
    label: `${row.item.title}, ${dateTime(toIsoLocal(start))}${row.milestone ? '' : ` – ${dateTime(toIsoLocal(end))}`}`,
  }
}))

// The new span of a row after moving `steps` snap units. mode: 'move' (both
// ends), 'start' or 'end'. A bar is at least one snap unit long.
function shifted(row, mode, steps) {
  const s = snap.value
  const add = (date, n) => addSteps(date, n, s)
  const {start: es, end: ed} = row.edges
  if (row.milestone || mode === 'move') {
    return {
      start: row.start ? add(row.start, steps) : null,
      due: row.due ? add(row.due, steps) : null,
    }
  }
  if (mode === 'start') {
    const limit = add(ed, -1)
    const next = add(es, steps)
    return {start: next > limit ? limit : next, due: row.due || ed}
  }
  const limit = add(es, 1)
  const next = add(ed, steps)
  return {start: row.start, due: next < limit ? limit : next}
}

function changed(row, span) {
  return !sameMoment(span.start, row.start) || !sameMoment(span.due, row.due)
}

function emitSpan(row, span) {
  emit('span', {
    id: row.item.id,
    start_at: toIsoLocal(span.start),
    due_at: toIsoLocal(span.due),
  })
}

function holdPreview(row, span) {
  preview.value = {id: row.item.id, start: span.start, due: span.due}
  clearTimeout(previewTimer)
  previewTimer = setTimeout(() => (preview.value = null), 1500)
}

watch(() => [props.entries, props.suggestions], () => {
  clearTimeout(previewTimer)
  preview.value = null
})

function pointerPos(event) {
  const rect = canvas.value.getBoundingClientRect()
  return (event.clientX - rect.left) / (rect.width / axis.value.cols.length)
}

function onDown(event, bar, mode) {
  if (props.compact) return
  if (event.pointerType === 'mouse' && event.button !== 0) return
  if (drag.value || bar.row.appointment) return
  const row = bar.row
  event.currentTarget.setPointerCapture?.(event.pointerId)
  drag.value = {
    row,
    mode,
    pointerId: event.pointerId,
    x0: event.clientX,
    pos0: pointerPos(event),
    moved: false,
    span: null,
  }
  window.addEventListener('keydown', onEscape)
}

function onMove(event) {
  const state = drag.value
  if (!state || event.pointerId !== state.pointerId || state.row.suggestion) return
  if (!state.moved && Math.abs(event.clientX - state.x0) < DRAG_THRESHOLD) return
  state.moved = true
  const ms = dateAt(axis.value, pointerPos(event)).getTime() - dateAt(axis.value, state.pos0).getTime()
  const steps = Math.round(ms / snapMs(snap.value))
  state.span = shifted(state.row, state.mode, steps)
  preview.value = {id: state.row.item.id, start: state.span.start, due: state.span.due}
}

function endDrag() {
  window.removeEventListener('keydown', onEscape)
  drag.value = null
}

function onUp(event) {
  const state = drag.value
  if (!state || event.pointerId !== state.pointerId) return
  endDrag()
  if (!state.moved) {
    preview.value = null
    // A suggestion is not an entry yet: there is nothing to open.
    if (!state.row.suggestion) emit('open', state.row.item.id)
    return
  }
  if (state.span && changed(state.row, state.span)) {
    emitSpan(state.row, state.span)
    holdPreview(state.row, state.span)
  } else preview.value = null
}

function cancelDrag() {
  if (!drag.value) return
  endDrag()
  clearTimeout(previewTimer)
  preview.value = null
}

function onEscape(event) {
  if (event.key === 'Escape') cancelDrag()
}

function onKey(event, bar) {
  const row = bar.row
  if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    if (!row.suggestion) emit('open', row.item.id)
    return
  }
  // An appointment is fixed: the arrow keys do nothing.
  if (row.appointment) return
  if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
  event.preventDefault()
  if (row.suggestion) return
  const span = shifted(row, event.shiftKey ? 'end' : 'move', event.key === 'ArrowLeft' ? -1 : 1)
  if (changed(row, span)) emitSpan(row, span)
}

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onEscape)
  clearTimeout(previewTimer)
})
</script>

<template>
  <div :class="[`gantt--${zoom}`, { 'gantt--compact': compact }]" class="gantt">
    <div class="gantt-scroll">
      <div ref="canvas" :style="{'--gantt-cols': columns.length}" class="gantt-canvas">
        <div class="gantt-head">
          <div
              v-for="col in columns"
              :key="col.key"
              :class="{'gantt-head-cell--weekend': col.weekend, 'gantt-head-cell--week': col.weekStart}"
              :data-tip="col.title"
              class="gantt-head-cell tip"
          >{{ col.label }}
          </div>
        </div>
        <div class="gantt-body">
          <template v-for="col in columns" :key="col.key">
            <div v-if="col.weekend" :style="{'--i': col.key}" class="gantt-shade"></div>
            <div v-if="col.weekStart" :style="{'--i': col.key}" class="gantt-weekline"></div>
          </template>
          <div v-if="todayPos !== null" :style="{'--l': todayPos}" class="gantt-today"></div>
          <div
              v-for="bar in bars"
              :key="bar.key"
              class="gantt-row"
          >
            <!-- An appointment: click and keyboard only (opens the editor), no
                 pointer handlers, so it cannot be dragged or resized. -->
            <div
                v-if="bar.visible && bar.row.appointment"
                :aria-label="bar.label"
                :class="bar.classes"
                :style="bar.style"
                class="gantt-bar"
                role="button"
                tabindex="0"
                @click="emit('open', bar.row.item.id)"
                @keydown="onKey($event, bar)"
            ></div>
            <div
                v-else-if="bar.visible"
                :aria-label="bar.label"
                :class="[bar.classes, { tip: !!bar.title }]"
                :data-tip="bar.title"
                :style="bar.style"
                class="gantt-bar"
                role="button"
                tabindex="0"
                @keydown="onKey($event, bar)"
                @pointercancel="cancelDrag"
                @pointerdown="onDown($event, bar, 'move')"
                @pointermove="onMove"
                @pointerup="onUp"
            >
              <span v-if="bar.row.milestone" class="gantt-diamond"></span>
              <template v-if="bar.handles">
                                <span
                                    :data-tip="t('gantt.handle_start')"
                                    aria-hidden="true"
                                    class="gantt-handle gantt-handle--start tip"
                                    @pointerdown.stop="onDown($event, bar, 'start')"
                                ></span>
                <span
                    :data-tip="t('gantt.handle_end')"
                    aria-hidden="true"
                    class="gantt-handle gantt-handle--end tip"
                    @pointerdown.stop="onDown($event, bar, 'end')"
                ></span>
              </template>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
