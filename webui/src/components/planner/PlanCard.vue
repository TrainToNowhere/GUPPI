<script setup>
import {computed, ref} from 'vue'
import {t} from '../../store'
import {locale} from '../../format'
import {DAY_WIDE} from '../../gantt'
import {parseLocal} from '../../dates'
import {timelineDays} from '../../timeline'
import {planRows} from '../../planOrder'
import {
  appointmentGeometry,
  dayRange as formatDayRange,
  stepGeometry,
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
// header of the weeks and days (PlanTimeline). The columns are days; the range
// comes from the page, so all cards line up under one another. Bars drag in whole days
// (in the day view in quarter hours): the bar moves, the handle at its right
// edge changes the duration (useBarDrag).
const props = defineProps({
  plan: {type: Object, required: true},
  // {entries, suggestions, appointments, draft}
  tree: {type: Object, default: () => ({})},
  // {view, start, len, dw, days} — see gantt.js viewRange
  range: {type: Object, required: true},
  color: {type: String, default: ''},
  expanded: {type: Boolean, default: true},
  // A draft request is being sent for this plan.
  busy: {type: Boolean, default: false},
  showEvents: {type: Boolean, default: false},
  // The selected step (an entry id), null for none.
  selectedId: {type: Number, default: null},
  // The plan edit bar is open for this plan.
  editing: {type: Boolean, default: false},
})
const emit = defineEmits(['toggle', 'draft', 'edit', 'select', 'open', 'span', 'accept', 'reject', 'attach', 'attachList', 'toggleDone', 'archive'])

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
const cardStyle = computed(() => ({
  '--dw': `${props.range.dw}rem`,
  '--len': props.range.len,
  '--plan-color': props.color || undefined,
}))

// The columns behind the rows: weekend shading and day lines.
const days = computed(() => timelineDays(props.range))

// The line of today: at the time of day in the week view, mid-day otherwise.
const todayX = computed(() => todayPosition(props.range, new Date()))

function dayRange(first, last) {
  return formatDayRange(first, last, locale())
}

function planMeta() {
  const kind = t(`planner.kind.${String(props.plan.plan_kind || 'project').toLowerCase()}`)
  const start = parseLocal(props.plan.start_at)
  const due = parseLocal(props.plan.due_at)
  return start && due ? `${kind} · ${dayRange(start, due)}` : kind
}

// --- Rows --------------------------------------------------------------------
const {previewOf, onDown, onKey} = useBarDrag({
  range: () => props.range,
  entries,
  resetOn: () => [props.tree.entries, props.tree.suggestions],
  onSelect: id => emit('select', id),
  onSpan: change => emit('span', change),
})

function decorate(row) {
  const loc = locale()
  if (row.kind === 'appointment') return {...row, geo: appointmentGeometry(row.item, props.range, loc)}
  if (row.kind === 'more') return row
  const ghost = row.kind === 'suggestion'
  const fmt = {loc, daysLabel: count => t('planner.days', {count})}
  const geo = stepGeometry(row.item, props.range, ghost ? null : previewOf(row.item.id), fmt)
  return {...row, geo, meta: geo ? dayRange(geo.first, geo.last) : ''}
}

const rows = computed(() => planRows(entries.value, suggestions.value, props.showEvents ? appointments.value : [])
    .map(decorate))

// The plan's own bar: from the first to the last day of its steps.
const summary = computed(() => summaryBar(entries.value, props.range))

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
    <!-- Weekend shading, day lines and today run behind the rows of the card. -->
    <div aria-hidden="true" class="gt-underlay">
      <template v-for="day in days" :key="day.id">
        <span v-if="day.weekend" :style="{ '--x': day.x }" class="gt-weekend"></span>
        <span v-if="day.line" :style="{ '--x': day.x }" class="gt-vline"></span>
      </template>
    </div>
    <span v-if="todayX !== null" :style="{ '--x': todayX }" class="gt-today"></span>

    <PlanTimeline v-if="expanded" :range="range"/>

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
        <button :aria-busy="aiBusy" :aria-label="draftLabel" :data-tip="draftLabel" :disabled="aiBusy"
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
