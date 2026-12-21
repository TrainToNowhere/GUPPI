<script setup>
import {computed, ref} from 'vue'
import {t} from '../../store'
import {locale} from '../../format'
import {DAY_WIDE, planRange} from '../../gantt'
import {parseLocal} from '../../dates'
import {timelineDays} from '../../timeline'
import {holidaysByDay} from '../../holidayDays'
import {planRows, visibleAppointments} from '../../planOrder'
import {
  appointmentGeometry,
  dayRange as formatDayRange,
  stepGeometry,
  stepLabel,
  summaryBar,
  todayPosition,
} from '../../ganttGeometry'
import {useBarDrag} from '../../composables/useBarDrag'
import {carriesPlannableEntry, carriesShoppingList, readDroppedEntry, SHOPPING_LIST_MIME} from '../../groupDrag'
import {ICON_SIZE} from '../../icons'
import Icon from '../ui/Icon.vue'
import PlanTimeline from './PlanTimeline.vue'
import PlanRowEvent from './PlanRowEvent.vue'
import PlanRowStep from './PlanRowStep.vue'
import PlanRowSuggestion from './PlanRowSuggestion.vue'

// One plan as a card: the plan's own row (summary bar), and a row per step, per
// suggestion and (when shown) per appointment. An open card starts with the
// header of the weeks and days (PlanTimeline). The columns are the days of the
// plan, all of them (task 1843); the view only scales them. Bars drag in whole days
// (in the day view in quarter hours): the bar moves, the handle at its right
// edge changes the duration (useBarDrag).
const props = defineProps({
  plan: {type: Object, required: true},
  // {entries, suggestions, appointments, draft, holidays}
  tree: {type: Object, default: () => ({})},
  // The scale (gantt.js VIEW_NAMES) and the width the timeline has, in rem.
  view: {type: String, required: true},
  room: {type: Number, default: 0},
  color: {type: String, default: ''},
  expanded: {type: Boolean, default: true},
  // A draft request is being sent for this plan.
  busy: {type: Boolean, default: false},
  showEvents: {type: Boolean, default: false},
  // Categories of appointments that are not drawn ('' for none).
  hiddenCategories: {type: Array, default: () => []},
  // The selected step (an entry id), null for none.
  selectedId: {type: Number, default: null},
  // The plan edit bar is open for this plan.
  editing: {type: Boolean, default: false},
})
const emit = defineEmits(['toggle', 'draft', 'edit', 'select', 'open', 'span', 'accept', 'reject', 'attach', 'attachList', 'toggleDone', 'archive'])

const entries = computed(() => props.tree.entries || [])
const suggestions = computed(() => props.tree.suggestions || [])
const appointments = computed(() => visibleAppointments(props.tree.appointments, props.hiddenCategories))
const draftStatus = computed(() => props.tree.draft?.status)
const drafting = computed(() => ['PENDING', 'RUNNING'].includes(draftStatus.value))
const failed = computed(() => draftStatus.value === 'FAILED')
const aiBusy = computed(() => props.busy || drafting.value)
// The draft is started in the new-plan dialog only (task 1841); the card leads to one
// that is there: running, failed, or with suggestions to accept or revise.
const hasDraft = computed(() => aiBusy.value || failed.value || suggestions.value.length > 0)
const draftLabel = computed(() => failed.value ? t('planner.draft.retry') : t('planner.draft.bar'))
const openSteps = computed(() => entries.value.filter(entry => !entry.done).length)

// --- Geometry ----------------------------------------------------------------
const range = computed(() => planRange(props.view, props.plan, props.room))
const cardStyle = computed(() => ({
  '--dw': `${range.value.dw}rem`,
  '--len': range.value.len,
  '--plan-color': props.color || undefined,
}))

// The columns behind the rows: weekend shading and day lines.
const days = computed(() => timelineDays(range.value))

// The public holidays as columns: {x, name}.
const holidays = computed(() => {
  const named = holidaysByDay(props.tree.holidays, range.value.start, range.value.len)
  return range.value.days.flatMap((day, x) => {
    const list = named.get(day.toDateString())
    return list ? [{x, name: list.map(holiday => holiday.name).join(', ')}] : []
  })
})

// The line of today: at the time of day in the week view, mid-day otherwise.
const todayX = computed(() => todayPosition(range.value, new Date()))

// Its column is tinted while the card is open (task 1843).
const todayColumn = computed(() => props.expanded && todayX.value !== null ? Math.floor(todayX.value) : null)

function dayRange(first, last) {
  return formatDayRange(first, last, locale())
}

function planMeta() {
  const start = parseLocal(props.plan.start_at)
  const due = parseLocal(props.plan.due_at)
  return start && due ? dayRange(start, due) : ''
}

// --- Rows --------------------------------------------------------------------
const {previewOf, onDown, onKey} = useBarDrag({
  range,
  entries,
  resetOn: () => [props.tree.entries, props.tree.suggestions],
  onSelect: id => emit('select', id),
  onSpan: change => emit('span', change),
})

function decorate(row) {
  const loc = locale()
  if (row.kind === 'appointment') return {...row, geo: appointmentGeometry(row.item, range.value, loc)}
  if (row.kind === 'more') return row
  const ghost = row.kind === 'suggestion'
  const fmt = {loc, daysLabel: count => t('planner.days', {count})}
  const geo = stepGeometry(row.item, range.value, ghost ? null : previewOf(row.item.id), fmt)
  // The line under the title names the step's times too (task 1639); while a bar is dragged, the days it lands on.
  const meta = geo ? (geo.dragging ? dayRange(geo.first, geo.last) : stepLabel(row.item, loc)) : ''
  return {...row, geo, meta}
}

const rows = computed(() => planRows(entries.value, suggestions.value, props.showEvents ? appointments.value : [])
    .map(decorate))

// The plan's own bar: from the first to the last day of its steps.
const summary = computed(() => summaryBar(entries.value, range.value))

// --- Drop: an entry dragged in from the entries panel ---------------------------------
const dropping = ref(false)

function dragOver(event) {
  if (!carriesPlannableEntry(event) && !carriesShoppingList(event)) return
  event.preventDefault() // marks the card as a drop target
  event.dataTransfer.dropEffect = 'copy'
  dropping.value = true
}

function dragLeave(event) {
  if (!event.currentTarget.contains(event.relatedTarget)) dropping.value = false
}

function drop(event) {
  const list = carriesShoppingList(event)
  if (!list && !carriesPlannableEntry(event)) return
  event.preventDefault()
  dropping.value = false
  if (list) {
    const payload = readDroppedEntry(event, SHOPPING_LIST_MIME)
    if (payload?.title) emit('attachList', {planId: props.plan.id, title: payload.title})
    return
  }
  const entry = readDroppedEntry(event)
  if (entry?.id != null) emit('attach', {planId: props.plan.id, itemId: entry.id})
}

const hasSteps = computed(() => entries.value.length > 0 || suggestions.value.length > 0)
</script>

<template>
  <section :class="{ 'is-drop-target': dropping }" :data-plan-id="plan.id" :style="cardStyle"
           class="plan-card" @dragleave="dragLeave" @dragover="dragOver" @drop="drop">
    <!-- Weekend shading, holidays, day lines and today run behind the rows of the card. -->
    <div aria-hidden="true" class="gt-underlay">
      <template v-for="day in days" :key="day.id">
        <span v-if="day.weekend" :style="{ '--x': day.x }" class="gt-weekend"></span>
        <span v-if="day.line" :style="{ '--x': day.x }" class="gt-vline"></span>
      </template>
      <span v-for="holiday in holidays" :key="`h${holiday.x}`" :style="{ '--x': holiday.x }" class="gt-holiday"></span>
      <span v-if="todayColumn !== null" :style="{ '--x': todayColumn }" class="gt-today-column"></span>
    </div>
    <span v-if="todayX !== null" :style="{ '--x': todayX }" class="gt-today"></span>

    <PlanTimeline v-if="expanded" :holidays="holidays" :range="range"/>

    <!-- The plan's own row. -->
    <div :class="{ 'is-open': expanded }" class="gt-row gt-row--plan" @click="emit('toggle')">
      <div class="gt-left">
        <button :aria-expanded="expanded" :aria-label="expanded ? t('planner.collapse') : t('planner.expand')"
                class="gt-chevron" type="button" @click.stop="emit('toggle')">
          <Icon :size="ICON_SIZE.row" name="chevron"/>
        </button>
        <div class="gt-name">
          <span :data-tip="plan.title" class="gt-title truncate tip">{{ plan.title }}</span>
          <span v-if="drafting" aria-live="polite" class="gt-meta truncate" role="status">{{
              t('planner.draft.running')
            }}</span>
          <span v-else-if="failed" :data-tip="tree.draft?.error_message" class="gt-meta gt-meta--error truncate tip"
                role="alert">{{ tree.draft?.error_message }}</span>
          <span v-else class="gt-meta truncate">{{ planMeta() }}</span>
        </div>
        <span :data-tip="t('planner.open_steps', { count: openSteps })" class="pill tip">{{ entries.length }}</span>
        <!-- Opens the draft bar, also while the AI drafts: the bar shows the progress (task 1639). -->
        <button v-if="hasDraft" :aria-busy="aiBusy" :aria-label="draftLabel" :data-tip="draftLabel"
                class="gt-btn tip" type="button" @click.stop="emit('draft')">
          <span v-if="aiBusy" class="spinner"></span>
          <Icon v-else :size="ICON_SIZE.row" name="ai"/>
        </button>
        <button :aria-label="t('planner.edit')" :class="{ 'is-active': editing }" :data-tip="t('planner.edit')"
                class="gt-btn tip" type="button" @click.stop="emit('edit')">
          <Icon :size="ICON_SIZE.row" name="edit"/>
        </button>
        <button :aria-label="t('planner.archive')" :data-tip="t('planner.archive')"
                class="gt-btn tip" type="button" @click.stop="emit('archive')">
          <Icon :size="ICON_SIZE.row" name="x"/>
        </button>
      </div>
      <div class="gt-time">
        <span v-if="summary" :style="{ '--x': summary.x, '--n': summary.n }" class="gt-summary"></span>
      </div>
    </div>

    <template v-if="expanded">
      <template v-for="row in rows" :key="row.key">
        <PlanRowEvent v-if="row.kind === 'appointment'" :row="row" :wide="range.dw >= DAY_WIDE"
                      @open="emit('open', $event)"/>
        <div v-else-if="row.kind === 'more'" class="gt-row gt-row--more">
          <div class="gt-left"><span class="gt-meta truncate">{{
              t('planner.appointments.more', {count: row.count})
            }}</span>
          </div>
          <div class="gt-time"></div>
        </div>
        <PlanRowStep v-else-if="row.kind === 'entry'" :row="row" :selected="selectedId === row.id"
                     @bar-down="(event, mode) => onDown(event, row, mode)" @bar-key="onKey($event, row)"
                     @select="emit('select', $event)" @toggle-done="emit('toggleDone', $event)"/>
        <PlanRowSuggestion v-else :row="row" @accept="emit('accept', $event)" @reject="emit('reject', $event)"/>
      </template>
      <div v-if="!hasSteps" class="gt-empty">{{ t('planner.empty') }}</div>
    </template>
  </section>
</template>
