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
  // The colour of this plan: its head and its bars. Empty keeps the accent.
  color: {type: String, default: ''},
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

// The day view is a run of 24 hourly columns per day. Each day gets a tone of
// its own, so the eye can tell the 24 h blocks apart without counting hours.
const dayBands = computed(() => {
  if (props.zoom !== 'day') return []
  const bands = []
  for (let index = 0; index < axis.value.cols.length; index++) {
    const key = axis.value.cols[index].toDateString()
    const last = bands.at(-1)
    if (last?.key === key) last.end = index + 1
    else bands.push({key, start: index, end: index + 1, tone: (bands.length % 8) + 1})
  }
  return bands
})

const columns = computed(() => {
  const label = makeLabeler(props.zoom, locale())
  const shaded = props.zoom === 'week' || props.zoom === 'month'
  const full = new Intl.DateTimeFormat(locale(), {dateStyle: 'full'})
  const toneAt = new Map()
  for (const band of dayBands.value) {
    for (let index = band.start; index < band.end; index++) toneAt.set(index, band.tone)
  }
  return axis.value.cols.map((date, index) => ({
    key: index,
    label: label(date),
    title: props.zoom === 'day' ? dateTime(toIsoLocal(date)) : full.format(date),
    weekend: shaded && isWeekend(date),
    weekStart: shaded && isWeekStart(date),
    tone: toneAt.get(index) || null,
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
    start,
    due,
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
    const label = appointmentLabel(row.item)
    return {
      key: row.key,
      row,
      visible: true,
      handles: false,
      // No end: only the start is known, the CSS min-width makes it a marker.
      style: {'--l': left, '--w': Math.max(right - left, 0)},
      classes: {'gantt-bar--appointment': true, 'gantt-bar--marker': timed},
      label,
      tip: label,
    }
  }
  const dragging = drag.value?.row.key === row.key && drag.value.moved
  const notes = [row.suggestion ? t('gantt.suggestion') : '', out ? t('gantt.out_of_range') : '']
      .filter(Boolean)
  // The tooltip names the entry's own dates, not the bar edges derived for a
  // row that only has a due date.
  const from = row.start || (row.due ? null : start)
  const to = row.due || (row.start ? null : end)
  const period = row.milestone || !from || !to || sameMoment(from, to)
      ? dateTime(toIsoLocal(from || to))
      : `${dateTime(toIsoLocal(from))} – ${dateTime(toIsoLocal(to))}`
  const label = `${row.item.title}, ${period}`
  return {
    key: row.key,
    row,
    visible: true,
    handles: !row.suggestion && !row.milestone,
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
    label,
    tip: [label, ...notes].join(' – '),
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
  <div :class="`gantt--${zoom}`" :style="color ? { '--plan-color': color } : null" class="gantt">
    <div class="gantt-scroll">
      <div ref="canvas" :style="{'--gantt-cols': columns.length}" class="gantt-canvas">
        <div class="gantt-head">
          <div
              v-for="col in columns"
              :key="col.key"
              :class="{'gantt-head-cell--weekend': col.weekend, 'gantt-head-cell--week': col.weekStart, 'gantt-head-cell--day': col.tone}"
              :data-tip="col.title"
              :style="col.tone ? {'--day-tone': `var(--data-${col.tone})`} : null"
              class="gantt-head-cell tip"
          >{{ col.label }}
          </div>
        </div>
        <div class="gantt-body">
          <div
              v-for="band in dayBands"
              :key="`band-${band.key}`"
              :style="{'--i': band.start, '--n': band.end - band.start, '--day-tone': `var(--data-${band.tone})`}"
              aria-hidden="true"
              class="gantt-dayband"
          ></div>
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
                :data-tip="bar.tip"
                :style="bar.style"
                class="gantt-bar tip"
                role="button"
                tabindex="0"
                @click="emit('open', bar.row.item.id)"
                @keydown="onKey($event, bar)"
            ></div>
            <div
                v-else-if="bar.visible"
                :aria-label="bar.label"
                :class="bar.classes"
                :data-tip="bar.tip"
                :style="bar.style"
                class="gantt-bar tip"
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
