<script setup>
import {computed, nextTick, ref} from 'vue'
import {t} from '../store'
import {asDate, locale, timeOnly} from '../format'
import {planRows} from '../planOrder'
import {ENTRY_MIME, UNPLANNABLE_MIME} from '../groupDrag'
import Icon from './Icon.vue'

// The middle column of the planner: every plan is a collapsible group, exactly
// one is open (the one the chart shows). Its rows — the appointments of the
// period (read-only context, no plan steps), the entries, then the AI
// suggestions — have the height --planner-row, so the chart next to the list
// can draw its bars in the same rows (see planOrder.js for the order).
//
// Alignment with the chart: the OPEN group is rendered first. Its head has the
// height --planner-head, the same as the chart's date header, and its rows
// start right below it — exactly where the chart's rows start. The heads of the
// other plans follow below the open group's rows, where the chart has no rows.
const props = defineProps({
  plans: {type: Array, default: () => []},
  planId: {type: Number, default: null},
  entries: {type: Array, default: () => []},
  suggestions: {type: Array, default: () => []},
  // {id, title, start_at, end_at, all_day} of the plan period, sorted by start.
  appointments: {type: Array, default: () => []},
  draft: {type: Object, default: null},
  // The plan a draft request is being sent for (before the server answers).
  busyId: {type: Number, default: null},
})
const emit = defineEmits(['select', 'attach', 'draft', 'archive', 'toggleDone', 'detach', 'accept', 'reject', 'open'])

const rows = computed(() => planRows(props.entries, props.suggestions, props.appointments))
// The hint is about plan steps: appointments do not make a plan non-empty.
const hasSteps = computed(() => props.entries.length > 0 || props.suggestions.length > 0)
const openSteps = computed(() => props.entries.filter(entry => !entry.done).length)
const drafting = computed(() => props.draft?.status === 'PENDING' || props.draft?.status === 'RUNNING')
const failed = computed(() => props.draft?.status === 'FAILED')

// The open plan first, the others in the order of the API.
const ordered = computed(() => {
  const open = props.plans.filter(plan => plan.id === props.planId)
  return open.concat(props.plans.filter(plan => plan.id !== props.planId))
})

const isOpen = plan => plan.id === props.planId
const isBusy = plan => plan.id === props.busyId || (isOpen(plan) && drafting.value)
const hasFailed = plan => isOpen(plan) && failed.value

function short(iso) {
  const date = asDate(iso)
  return date ? new Intl.DateTimeFormat(locale(), {day: '2-digit', month: '2-digit'}).format(date) : ''
}

// "03.11.–14.11.", or one date when start and due fall on the same day or only
// a due date is set; empty without a due date.
function range(item) {
  if (!item.due_at) return ''
  const due = short(item.due_at)
  const start = item.start_at ? short(item.start_at) : ''
  return start && start !== due ? `${start}–${due}` : due
}

// Compact time of an appointment: "05.01. 10:00–11:00" (the end only when it is
// on the same day), "05.01." for an all-day one.
function when(item) {
  const day = short(item.start_at)
  if (item.all_day) return day
  const end = item.end_at && short(item.end_at) === day ? `–${timeOnly(item.end_at)}` : ''
  return `${day} ${timeOnly(item.start_at)}${end}`
}

function appointmentName(item) {
  return `${t('planner.appointment')}: ${item.title}, ${when(item)}`
}

function planMeta(plan) {
  const kind = t(`planner.kind.${String(plan.plan_kind || 'project').toLowerCase()}`)
  const period = range(plan)
  return period ? `${kind} · ${period}` : kind
}

function indent(row) {
  return {'--depth': Math.max(0, row.depth - 1)}
}

// --- Drop: an entry dragged in from the backlog -----------------------------
const dropId = ref(null)

// An entry from the backlog panel, unless it is marked as one no plan takes.
function carriesEntry(event) {
  const types = Array.from(event.dataTransfer?.types || [])
  return types.includes(ENTRY_MIME) && !types.includes(UNPLANNABLE_MIME)
}

function dragOver(plan, event) {
  if (!carriesEntry(event)) return
  event.preventDefault() // marks the group as a drop target
  event.dataTransfer.dropEffect = 'move'
  dropId.value = plan.id
}

function dragLeave(plan, event) {
  // Moving between the children of a group fires leave on the group too.
  if (dropId.value === plan.id && !event.currentTarget.contains(event.relatedTarget)) dropId.value = null
}

function drop(plan, event) {
  if (!carriesEntry(event)) return
  event.preventDefault()
  dropId.value = null
  let entry = null
  try {
    entry = JSON.parse(event.dataTransfer.getData(ENTRY_MIME))
  } catch {
    return
  }
  if (entry?.id != null) emit('attach', {planId: plan.id, itemId: entry.id})
}

// --- Remove a plan (archive) after asking ------------------------------------
const confirming = ref(null)
const cancelButton = ref(null)
let opener = null

async function askArchive(plan, event) {
  opener = event.currentTarget
  confirming.value = plan
  await nextTick()
  cancelButton.value?.focus()
}

function closeConfirm() {
  confirming.value = null
  opener?.focus?.()
}

function confirmArchive() {
  const plan = confirming.value
  confirming.value = null
  if (plan) emit('archive', plan.id)
}
</script>

<template>
  <div :aria-label="t('planner.list')" class="plan-list" role="list">
    <div v-for="plan in ordered" :key="plan.id" :class="{ 'drop-target': dropId === plan.id }" :data-plan-id="plan.id"
         class="group-list" role="listitem" @dragleave="dragLeave(plan, $event)" @dragover="dragOver(plan, $event)"
         @drop="drop(plan, $event)">
      <div :class="{ open: isOpen(plan) }" class="group-head plan-head" @click="emit('select', plan.id)">
        <button :aria-expanded="isOpen(plan)" class="plan-head-toggle" type="button">
          <span :data-tip="plan.title" class="plan-head-title tip">{{ plan.title }}</span>
          <span v-if="isOpen(plan) && drafting" aria-live="polite" class="plan-head-meta" role="status">
            {{ t('planner.draft.running') }}
          </span>
          <span v-else-if="hasFailed(plan)" :data-tip="draft.error_message"
                class="plan-head-meta plan-head-meta--error tip" role="alert">{{ draft.error_message }}</span>
          <span v-else class="plan-head-meta">{{ planMeta(plan) }}</span>
        </button>
        <span v-if="isOpen(plan)" :data-tip="t('planner.open_steps', { count: openSteps })" class="group-badge tip">{{
            openSteps
          }}</span>
        <button :aria-busy="isBusy(plan)" :disabled="isBusy(plan)" class="btn secondary small plan-head-ai"
                type="button" @click.stop="emit('draft', plan.id)">
          <span v-if="isBusy(plan)" class="spinner"></span>{{
            hasFailed(plan) ? t('planner.draft.retry') : t('planner.draft.create')
          }}
        </button>
        <span :data-tip="t('planner.archive')" class="tip tip--right plan-action">
          <button :aria-label="`${t('planner.archive')}: ${plan.title}`" class="icon-btn" type="button"
                  @click.stop="askArchive(plan, $event)">
            <Icon :size="16" name="x"/>
          </button>
        </span>
        <span :style="{ transform: isOpen(plan) ? 'rotate(180deg)' : '' }" aria-hidden="true" class="chevron">
          <Icon :size="18" name="chevron"/>
        </span>
      </div>
      <div v-if="isOpen(plan)" class="plan-rows" role="list">
        <template v-for="row in rows" :key="row.key">
          <!-- An appointment is context, not a step: no checkbox, no remove button,
               not draggable. The row is still inside the group, so a backlog entry
               dropped on it attaches to the plan. -->
          <div v-if="row.kind === 'appointment'" :data-appointment-id="row.id"
               class="planner-row plan-row plan-row--appointment" role="listitem" @click="emit('open', row.id)">
            <Icon :size="14" class="plan-appointment-icon" name="calendar"/>
            <button :aria-label="appointmentName(row.item)" :data-tip="row.item.title" class="plan-title tip"
                    type="button">{{ row.item.title }}
            </button>
            <span class="plan-range">{{ when(row.item) }}</span>
          </div>
          <div v-else-if="row.kind === 'more'" class="planner-row plan-row plan-row--more" role="listitem">
            <span class="plan-title plan-title--static">{{ t('planner.appointments.more', {count: row.count}) }}</span>
          </div>
          <div v-else-if="row.kind === 'entry'" :class="{ done: row.item.done }" :data-row-id="row.id"
               :style="indent(row)" class="planner-row plan-row" role="listitem">
            <input :aria-label="t('item.done')" :checked="row.item.done" class="checkbox" type="checkbox"
                   @change="emit('toggleDone', { id: row.id, done: $event.target.checked })">
            <span :class="{ milestone: row.item.is_milestone, tip: row.item.is_milestone }"
                  :data-tip="t('planner.milestone')" class="plan-marker"></span>
            <button class="plan-title" type="button" @click="emit('open', row.id)">{{ row.item.title }}</button>
            <span v-if="range(row.item)" class="plan-range">{{ range(row.item) }}</span>
            <span v-else class="plan-range plan-range--none">{{ t('planner.no_period') }}</span>
            <span :data-tip="t('planner.remove')" class="tip tip--right plan-action">
              <button :aria-label="t('planner.remove')" class="icon-btn" type="button"
                      @click="emit('detach', row.id)">
                <Icon :size="16" name="x"/>
              </button>
            </span>
          </div>
          <div v-else :data-suggestion-id="row.id" :style="indent(row)"
               class="planner-row plan-row plan-row--suggestion" role="listitem">
            <span class="plan-marker"></span>
            <span :data-tip="row.item.title" class="plan-title plan-title--static tip">{{ row.item.title }}</span>
            <span class="plan-tag">{{ t('planner.suggestion') }}</span>
            <button class="btn primary small" type="button" @click="emit('accept', row.id)">{{
                t('planner.accept')
              }}
            </button>
            <button class="btn ghost small" type="button" @click="emit('reject', row.id)">{{
                t('planner.reject')
              }}
            </button>
          </div>
        </template>
        <div v-if="!hasSteps" class="plan-empty">{{ t('planner.empty') }}</div>
      </div>
    </div>

    <div v-if="confirming" class="modal-backdrop" @click.self="closeConfirm" @keydown.esc="closeConfirm">
      <form class="modal planner-modal" @submit.prevent="confirmArchive">
        <button :data-tip="t('action.close')" class="icon-btn modal-close tip tip--right" type="button"
                @click="closeConfirm">
          <Icon :size="20" name="x"/>
        </button>
        <h2>{{ t('planner.archive.title') }}</h2>
        <p class="planner-confirm-text">{{ t('planner.archive.body', {title: confirming.title}) }}</p>
        <div class="modal-actions">
          <button ref="cancelButton" class="btn secondary" type="button" @click="closeConfirm">
            {{ t('action.cancel') }}
          </button>
          <button class="btn primary" type="submit">{{ t('planner.archive.confirm') }}</button>
        </div>
      </form>
    </div>
  </div>
</template>
