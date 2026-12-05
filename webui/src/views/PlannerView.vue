<script setup>
import {computed, nextTick, onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {refreshData, store, t} from '../store'
import {notify} from '../notify'
import {leaveEditor, openEditor, toggleEditor} from '../editor'
import {PLAN_POLL_MS} from '../timing'
import {daysBetween, parseLocal} from '../dates'
import {dayPos, moveFields, resizeFields, spanOf} from '../gantt'
import {ICON_SIZE} from '../icons'
import Icon from '../components/ui/Icon.vue'
import EmptyState from '../components/ui/EmptyState.vue'
import {usePlannerState} from '../composables/usePlannerState'
import {useConfirm} from '../composables/useConfirm'
import {
  acceptSuggestion,
  archivePlan as archivePlanRequest,
  attachItem,
  attachList as attachListRequest,
  detachItem,
  fetchItem,
  fetchTrees,
  patchItem,
  rejectSuggestion,
  requestDraft,
  setItemDone,
} from '../plannerApi'
import PlanCard from '../components/planner/PlanCard.vue'
import PlanEditBar from '../components/planner/PlanEditBar.vue'
import StepEditBar from '../components/planner/StepEditBar.vue'
import PlannerToolbar from '../components/planner/PlannerToolbar.vue'
import NewPlanDialog from '../components/planner/NewPlanDialog.vue'
import EntriesPanel from '../components/entries/EntriesPanel.vue'

// The planner: one card per plan (a plan is a GOAL with a plan_kind; its steps
// are the entries attached to it), all under one time range. The entries come
// from the entries panel left of the cards, below the toolbar: its rows are
// dragged onto a card. A plan or a step can be edited in the bar at the bottom
// of the cards.
// Every plan with its tree: the cards are one stack, so all of them are loaded
// together.
const trees = ref([])
const loaded = ref(false)

// The view and the remembered open/events state per plan.
const {view, range, setView: rememberView, isOpen, eventsOn, restoreStates, setOpen, setEvents} = usePlannerState()
// The plan being edited and the selected step ({planId, id}); only one of them.
const editingId = ref(null)
const selected = ref(null)
// The plan a draft request is being sent for.
const sendingId = ref(null)
let pollTimer = null
let loadToken = 0
// The reload this page asked for itself (see run): its own watcher skips it.
let ownTick = -1
// The page has scrolled to today once after the first load.
let positioned = false

const kindOptions = computed(() => [
  {value: 'DAY', label: t('planner.kind.day')},
  {value: 'WEEK', label: t('planner.kind.week')},
  {value: 'MONTH', label: t('planner.kind.month')},
  {value: 'YEAR', label: t('planner.kind.year')},
  {value: 'PROJECT', label: t('planner.kind.project')},
])

const plans = computed(() => trees.value.map(tree => tree.plan))
// planId -> {plan, entries, suggestions, appointments, draft}
const details = computed(() => Object.fromEntries(trees.value.map(tree => [tree.plan.id, tree])))
const drafting = computed(() => trees.value.some(
    tree => ['PENDING', 'RUNNING'].includes(tree.draft?.status)))
const editingPlan = computed(() => details.value[editingId.value]?.plan || null)
const selectedItem = computed(() => {
  if (!selected.value) return null
  return (details.value[selected.value.planId]?.entries || []).find(entry => entry.id === selected.value.id) || null
})

function setView(name) {
  rememberView(name)
  showToday()
}

// --- Scroll to today ----------------------------------------------------------
// The year view is wider than the window: opening it (or the page in it) puts the
// line of today in the middle. The other views stay where they are while today
// is in sight, else they scroll to it too.
const scroller = ref(null)
const TODAY_MARGIN = 24 // px of air between the line and the edge of the visible timeline

async function showToday() {
  await nextTick()
  const box = scroller.value
  // Every row of a card has the same track and name cell, an open or a folded one.
  const track = box?.querySelector('.plan-card .gt-time')
  const side = box?.querySelector('.plan-card .gt-left')
  if (!track || !side) return
  const line = dayPos(range.value, new Date()) * track.getBoundingClientRect().width / range.value.len
  const visible = box.clientWidth - side.offsetWidth
  const inSight = line >= box.scrollLeft + TODAY_MARGIN && line <= box.scrollLeft + visible - TODAY_MARGIN
  if (view.value === 'year' || !inSight) box.scrollLeft = Math.max(0, line - visible / 2)
}

// A stable pseudo-random color per plan: the hue comes from the id (golden
// angle, so neighbouring ids are far apart), the rest is fixed to fit the light
// cards. A plan therefore keeps its color across reloads.
function planColor(plan) {
  const hue = Math.round((Number(plan?.id) || 0) * 137.508) % 360
  return `oklch(0.56 0.09 ${hue})` // color-literal-ok: computed hue, lightness/chroma fitted to light cards
}

function fail(error) {
  notify(error?.message || String(error), 'error')
}

function stopPolling() {
  clearTimeout(pollTimer)
  pollTimer = null
}

// Poll only while the AI works on a draft; every other state is final.
function schedulePolling() {
  stopPolling()
  if (!drafting.value) return
  pollTimer = setTimeout(() => loadPlans(), PLAN_POLL_MS)
}

// A plan that was just created is open; a selection that no longer exists goes.
function reconcile(preferred) {
  restoreStates(plans.value)
  if (preferred != null && details.value[preferred]) setOpen(preferred, true)
  if (editingId.value != null && !details.value[editingId.value]) editingId.value = null
  if (selected.value && !selectedItem.value) selected.value = null
}

async function loadPlans(preferred = null) {
  stopPolling()
  const previous = new Map(trees.value.map(tree => [tree.plan.id, tree.draft?.status]))
  const token = ++loadToken
  try {
    const data = await fetchTrees()
    if (token !== loadToken) return
    trees.value = data.plans || []
  } catch (error) {
    if (token !== loadToken) return
    // One failed request must not freeze a running draft: keep asking, quietly —
    // a toast every three seconds would bury the page while the server is away.
    if (drafting.value) schedulePolling()
    else fail(error)
    return
  } finally {
    loaded.value = true
  }
  reconcile(preferred)
  if (!positioned && trees.value.length) {
    positioned = true
    showToday()
  }
  // A draft that just finished without picking anything is worth a word.
  for (const tree of trees.value) {
    const before = previous.get(tree.plan.id)
    if ((before === 'PENDING' || before === 'RUNNING') && tree.draft?.status === 'DONE'
        && !tree.suggestions.length) notify(t('planner.draft.nothing'))
  }
  schedulePolling()
}

// The backend or the editor changed something — reload in place.
watch(() => store.dataTick, tick => {
  if (loaded.value && tick !== ownTick) loadPlans()
})

onMounted(() => loadPlans())
onBeforeUnmount(() => {
  loadToken += 1
  stopPolling()
})

// --- The AI button ----------------------------------------------------------
async function createDraft(id) {
  if (sendingId.value != null || ['PENDING', 'RUNNING'].includes(details.value[id]?.draft?.status)) return
  sendingId.value = id
  // Open the card so its suggestions are seen when the draft lands.
  setOpen(id, true)
  try {
    await requestDraft(id)
    await loadPlans()
  } catch (error) {
    fail(error)
    await reloadAll()
  } finally {
    sendingId.value = null
  }
}

// --- The cards' actions -----------------------------------------------------
// After an error the cards may be stale (a suggestion the server dropped, an
// entry planned elsewhere): show the server's message, then reload everything.
async function reloadAll() {
  await loadPlans()
  refreshEntries()
}

// What is planned changed, so the entries panel (its plan marks) and the
// counts follow. This page has reloaded itself already and skips that tick.
function refreshEntries() {
  ownTick = store.dataTick + 1
  refreshData()
}

async function run(request) {
  try {
    await request()
  } catch (error) {
    fail(error)
    await reloadAll()
    return
  }
  await loadPlans()
  refreshEntries()
}

const patch = (id, fields) => run(() => patchItem(id, fields))
const attach = ({planId: target, itemId}) => run(() => attachItem(target, itemId))
const attachList = ({planId: target, title}) => run(() => attachListRequest(target, title))
const detach = id => run(() => detachItem(id))
const toggleDone = ({id, done}) => run(() => setItemDone(id, done))
const span = ({id, fields}) => patch(id, fields)
// A 409 here means the suggestion is gone (its entry is no longer available):
// the error path of run() reloads and the row disappears.
const accept = id => run(() => acceptSuggestion(id))
const reject = id => run(() => rejectSuggestion(id))

// Removing a plan archives it; its entries stay and return to the entries list.
// The X on a plan card: asks first, the entries stay (loose again).
const confirm = useConfirm()

async function archivePlan(id) {
  if (!await confirm({title: t('planner.archive.text'), confirmLabel: t('planner.archive')})) return
  if (editingId.value === id) editingId.value = null
  try {
    await archivePlanRequest(id)
  } catch (error) {
    fail(error)
  }
  await reloadAll()
}

// --- Selection and the two edit bars ------------------------------------------
function editPlan(id) {
  selected.value = null
  editingId.value = editingId.value === id ? null : id
}

function selectStep(planId, id) {
  editingId.value = null
  selected.value = selected.value?.id === id ? null : {planId, id}
}

function stepStart(key) {
  const item = selectedItem.value
  const first = item && spanOf(item)?.first
  const next = parseLocal(key)
  if (!first || !next) return
  const fields = moveFields(item, daysBetween(first, next))
  if (Object.keys(fields).length) patch(item.id, fields)
}

function stepDuration(count) {
  const item = selectedItem.value
  const fields = item ? resizeFields(item, count) : {}
  if (Object.keys(fields).length) patch(item.id, fields)
}

async function detachSelected() {
  const id = selected.value?.id
  selected.value = null
  if (id != null) await detach(id)
}

// The same row clicked again closes the editor, as in the lists.
const openEntry = item => toggleEditor(item)

// An entry of the plan is at hand; an appointment is not (it only comes with
// the fields the chart needs), so its entry is fetched.
async function open(id) {
  for (const tree of trees.value) {
    const item = tree.entries.find(entry => entry.id === id)
    if (item) return openEntry(item)
  }
  // The same appointment clicked again closes the editor without a request.
  if (store.editor?.open && store.editor.item?.id === id) {
    await leaveEditor()
    return
  }
  try {
    await openEditor(await fetchItem(id))
  } catch (error) {
    fail(error)
  }
}

// --- New plan ---------------------------------------------------------------
const dialogOpen = ref(false)

async function onPlanCreated(plan) {
  dialogOpen.value = false
  await loadPlans(plan.id)
}
</script>

<template>
  <div class="page-stack">
    <PlannerToolbar v-if="plans.length" :view="view" @new="dialogOpen = true" @view="setView"/>

    <div class="planner-body">
      <EntriesPanel/>
      <div class="planner-main">
        <EmptyState v-if="loaded && !plans.length" class="planner-empty on-bg" illustration="○">
          {{ t('planner.none') }}
          <p class="planner-empty-hint muted">{{ t('planner.none.hint') }}</p>
          <template #action>
            <button class="btn btn--primary" type="button" @click="dialogOpen = true">
              <Icon :size="ICON_SIZE.button" name="plus"/>
              {{ t('planner.new') }}
            </button>
          </template>
        </EmptyState>

        <!-- ONE scroll region for all cards: they share the range, so the days line
             up and the cards scroll sideways together. -->
        <div v-else-if="plans.length" ref="scroller" :aria-label="t('planner.list')"
             :class="{ 'planner-scroll--bar': editingPlan || selectedItem }" class="planner-scroll" role="region">
          <div class="planner-stack">
            <PlanCard v-for="plan in plans" :key="plan.id" :busy="sendingId === plan.id" :color="planColor(plan)"
                      :editing="editingId === plan.id" :expanded="isOpen(plan)" :plan="plan" :range="range"
                      :selected-id="selected?.planId === plan.id ? selected.id : null"
                      :show-events="eventsOn(plan)" :tree="details[plan.id]"
                      @accept="accept" @archive="archivePlan(plan.id)" @attach="attach" @draft="createDraft(plan.id)"
                      @edit="editPlan(plan.id)" @open="open" @reject="reject" @select="selectStep(plan.id, $event)"
                      @span="span" @toggle="setOpen(plan.id, !isOpen(plan))"
                      @attach-list="attachList" @toggle-done="toggleDone"/>
          </div>
        </div>

        <PlanEditBar v-if="editingPlan" :key="editingPlan.id" :kind-options="kindOptions" :plan="editingPlan"
                     :show-events="eventsOn(editingPlan)"
                     @close="editingId = null" @kind="patch(editingPlan.id, { plan_kind: $event })"
                     @period="patch(editingPlan.id, $event)"
                     @rename="patch(editingPlan.id, { title: $event })"
                     @update:show-events="setEvents(editingPlan.id, $event)"/>
        <StepEditBar v-else-if="selectedItem" :key="selectedItem.id" :item="selectedItem" @close="selected = null"
                     @detach="detachSelected" @duration="stepDuration"
                     @milestone="patch(selectedItem.id, { is_milestone: $event })"
                     @open="open(selectedItem.id)" @start="stepStart"
                     @title="patch(selectedItem.id, { title: $event })"/>
      </div>
    </div>

    <NewPlanDialog v-if="dialogOpen" @close="dialogOpen = false" @created="onPlanCreated"/>
  </div>
</template>
