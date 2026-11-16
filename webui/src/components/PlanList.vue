<script setup>
import {nextTick, ref} from 'vue'
import {t} from '../store'
import {asDate, locale} from '../format'
import {planRows} from '../planOrder'
import {ENTRY_MIME, SHOPPING_LIST_MIME, UNPLANNABLE_MIME} from '../groupDrag'
import Icon from './Icon.vue'

// The middle column of the planner: every plan is a collapsible group that
// stays in its place. Each group is paired with its own chart (the `chart`
// slot in the second grid column), so the two columns line up row by row and a
// collapsed plan keeps its chart. Which plans are open is the page's state
// (`openIds`); the details come as `{planId: {entries, suggestions, ...}}`.
const props = defineProps({
  plans: {type: Array, default: () => []},
  openIds: {type: Array, default: () => []},
  // planId -> {entries, suggestions, appointments, draft}
  details: {type: Object, default: () => ({})},
  // The plan a draft request is being sent for (before the server answers).
  busyId: {type: Number, default: null},
})
const emit = defineEmits(['toggle', 'attach', 'attachList', 'draft', 'archive', 'toggleDone', 'detach', 'accept', 'reject', 'open'])

const detailOf = plan => props.details[plan.id] || {}
const rowsFor = plan => planRows(
    detailOf(plan).entries || [],
    detailOf(plan).suggestions || [],
    detailOf(plan).appointments || [],
)
// The hint is about plan steps: appointments do not make a plan non-empty.
const hasSteps = plan => (detailOf(plan).entries || []).length > 0 || (detailOf(plan).suggestions || []).length > 0
const openSteps = plan => (detailOf(plan).entries || []).filter(entry => !entry.done).length
const draftingOf = plan => ['PENDING', 'RUNNING'].includes(detailOf(plan).draft?.status)
const failedOf = plan => detailOf(plan).draft?.status === 'FAILED'

const isOpen = plan => props.openIds.includes(plan.id)
// A draft runs whether the group is open or not, so the head says so either way.
const isBusy = plan => plan.id === props.busyId || draftingOf(plan)
const hasFailed = plan => failedOf(plan)
const draftLabel = plan => hasFailed(plan) ? t('planner.draft.retry') : t('planner.draft.create')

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

function appointmentName(item) {
  return `${t('planner.appointment')}: ${item.title}`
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

// A whole shopping list, dragged by its group header in the shopping page.
function carriesShoppingList(event) {
  return Array.from(event.dataTransfer?.types || []).includes(SHOPPING_LIST_MIME)
}

function dragOver(plan, event) {
  if (!carriesEntry(event) && !carriesShoppingList(event)) return
  event.preventDefault() // marks the group as a drop target
  event.dataTransfer.dropEffect = 'copy'
  dropId.value = plan.id
}

function dragLeave(plan, event) {
  // Moving between the children of a group fires leave on the group too.
  if (dropId.value === plan.id && !event.currentTarget.contains(event.relatedTarget)) dropId.value = null
}

function drop(plan, event) {
  const list = carriesShoppingList(event)
  if (!list && !carriesEntry(event)) return
  event.preventDefault()
  dropId.value = null
  try {
    if (list) {
      const payload = JSON.parse(event.dataTransfer.getData(SHOPPING_LIST_MIME))
      if (payload?.title) emit('attachList', {planId: plan.id, title: payload.title})
      return
    }
    const entry = JSON.parse(event.dataTransfer.getData(ENTRY_MIME))
    if (entry?.id != null) emit('attach', {planId: plan.id, itemId: entry.id})
  } catch {
    // A drag from another window carries no readable payload here.
  }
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
    <template v-for="plan in plans" :key="plan.id">
      <div :class="{ 'drop-target': dropId === plan.id }" :data-plan-id="plan.id" class="group-list plan-group"
           role="listitem" @dragleave="dragLeave(plan, $event)" @dragover="dragOver(plan, $event)"
           @drop="drop(plan, $event)">
        <div :class="{ open: isOpen(plan), done: plan.done }" class="group-head plan-head"
             @click="emit('toggle', plan.id)">
          <button :aria-expanded="isOpen(plan)" class="plan-head-toggle" type="button">
            <span :data-tip="plan.title" class="plan-head-title tip">{{ plan.title }}</span>
            <span v-if="draftingOf(plan)" aria-live="polite" class="plan-head-meta" role="status">
              {{ t('planner.draft.running') }}
            </span>
            <span v-else-if="hasFailed(plan)" :data-tip="detailOf(plan).draft?.error_message"
                  class="plan-head-meta plan-head-meta--error tip" role="alert">{{
                detailOf(plan).draft?.error_message
              }}</span>
            <span v-else class="plan-head-meta">{{ planMeta(plan) }}</span>
          </button>
          <span v-if="isOpen(plan)" :data-tip="t('planner.open_steps', { count: openSteps(plan) })"
                class="group-badge tip">{{ openSteps(plan) }}</span>
          <button :aria-busy="isBusy(plan)" :aria-label="draftLabel(plan)" :data-tip="draftLabel(plan)"
                  :disabled="isBusy(plan)" class="btn secondary small plan-head-ai tip" type="button"
                  @click.stop="emit('draft', plan.id)">
            <span v-if="isBusy(plan)" class="spinner"></span>
            <Icon v-else :size="16" name="ai"/>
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
          <template v-for="row in rowsFor(plan)" :key="row.key">
            <!-- An appointment is context, not a step: no checkbox, no remove button,
                 not draggable. The row is still inside the group, so a backlog entry
                 dropped on it attaches to the plan. -->
            <div v-if="row.kind === 'appointment'" :data-appointment-id="row.id"
                 class="planner-row plan-row plan-row--appointment" role="listitem" @click="emit('open', row.id)">
              <span class="plan-appointment-icon icon-ring icon-ring--type-APPOINTMENT">
                <Icon :size="12" name="calendar"/>
              </span>
              <button :aria-label="appointmentName(row.item)" :data-tip="row.item.title" class="plan-title tip"
                      type="button">{{ row.item.title }}
              </button>
            </div>
            <div v-else-if="row.kind === 'more'" class="planner-row plan-row plan-row--more" role="listitem">
              <span class="plan-title plan-title--static">{{
                  t('planner.appointments.more', {count: row.count})
                }}</span>
            </div>
            <div v-else-if="row.kind === 'entry'" :class="{ done: row.item.done }" :data-row-id="row.id"
                 :style="indent(row)" class="planner-row plan-row" role="listitem">
              <input :aria-label="t('item.done')" :checked="row.item.done" class="checkbox" type="checkbox"
                     @change="emit('toggleDone', { id: row.id, done: $event.target.checked })">
              <span :class="{ milestone: row.item.is_milestone, tip: row.item.is_milestone }"
                    :data-tip="t('planner.milestone')" class="plan-marker"></span>
              <button class="plan-title" type="button" @click="emit('open', row.id)">{{ row.item.title }}</button>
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
          <div v-if="!hasSteps(plan)" class="plan-empty">{{ t('planner.empty') }}</div>
        </div>
      </div>

      <!-- The chart of this plan, in the second grid column: the head of the
           group and the chart's date header share their height, the rows do too.
           A collapsed plan shows no chart — the cell stays, so the grid keeps
           its two columns. -->
      <div class="planner-chart">
        <template v-if="isOpen(plan)">
          <slot :plan="plan" name="chart"/>
        </template>
      </div>
    </template>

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