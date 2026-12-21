<script setup>
import {computed, nextTick, onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {refreshData, store, t} from '../store'
import {notify} from '../notify'
import {leaveEditor, openEditor, toggleEditor} from '../editor'
import {PLAN_POLL_MS} from '../timing'
import {ICON_SIZE} from '../icons'
import Icon from '../components/ui/Icon.vue'
import EmptyState from '../components/ui/EmptyState.vue'
import {usePlannerState} from '../composables/usePlannerState'
import {useConfirm} from '../composables/useConfirm'
import {
  acceptAllSuggestions,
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
import DraftBar from '../components/planner/DraftBar.vue'
import StepEditBar from '../components/planner/StepEditBar.vue'
import PlannerToolbar from '../components/planner/PlannerToolbar.vue'
import NewPlanDialog from '../components/planner/NewPlanDialog.vue'
import EntriesPanel from '../components/entries/EntriesPanel.vue'

// The planner: one card per plan (a plan is a GOAL with a plan_kind; its steps
// are the entries attached to it), each showing its whole period. The entries come
// from the entries panel left of the cards, below the toolbar: its rows are
// dragged onto a card. A plan or a step can be edited in the bar at the bottom
// of the cards.
// Every plan with its tree: the cards are one stack, so all of them are loaded
// together.
const trees = ref([])
const loaded = ref(false)
// A cloud model is set up, so the new-plan dialog can offer it.
const cloudAvailable = ref(false)

// The view and the remembered open/events state per plan.
const {
  view, setView: rememberView, isOpen, eventsOn, restoreStates, setOpen, setEvents, hiddenCategories, toggleCategory,
  namesHidden, toggleNames,
} = usePlannerState()
// The plan being edited, the selected step ({planId, id}) and the plan whose
// draft bar is open; only one of them.
const editingId = ref(null)
const selected = ref(null)
const draftingId = ref(null)
// The plan a draft request is being sent for.
const sendingId = ref(null)
let pollTimer = null
let loadToken = 0
// The reload this page asked for itself (see run): its own watcher skips it.
let ownTick = -1
// The page has scrolled to today once after the first load.
let positioned = false

const plans = computed(() => trees.value.map(tree => tree.plan))
// planId -> {plan, entries, suggestions, appointments, draft}
const details = computed(() => Object.fromEntries(trees.value.map(tree => [tree.plan.id, tree])))
const drafting = computed(() => trees.value.some(
    tree => ['PENDING', 'RUNNING'].includes(tree.draft?.status)))
const editingPlan = computed(() => details.value[editingId.value]?.plan || null)
// The bar needs a draft to speak about: one that runs, failed or left suggestions.
const draftTree = computed(() => {
  const tree = details.value[draftingId.value]
  const alive = sendingId.value === draftingId.value || ['PENDING', 'RUNNING', 'FAILED'].includes(tree?.draft?.status)
  return tree && (alive || tree.suggestions.length) ? tree : null
})
const selectedItem = computed(() => {
  if (!selected.value) return null
  return (details.value[selected.value.planId]?.entries || []).find(entry => entry.id === selected.value.id) || null
})

function setView(name) {
  rememberView(name)
  showToday()
}

// --- The width of the timelines -------------------------------------------------
// A plan that needs less than the window fills it, so the cards know how much
// room there is beside the name column (rem; changes with the window, the
// entries panel and the fold of the names).
const scroller = ref(null)
const room = ref(0)
const CARD_FRAME = 4 // px: the borders of a card, so a filled one never scrolls
let resizer = null

function measure() {
  const box = scroller.value
  const side = box?.querySelector('.plan-card .gt-left')
  if (!side) return
  const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16
  room.value = Math.max(0, box.clientWidth - side.offsetWidth - CARD_FRAME) / rem
}

watch(scroller, box => {
  resizer?.disconnect()
  resizer = null
  if (!box) return
  resizer = new ResizeObserver(measure)
  resizer.observe(box)
})
watch([namesHidden, () => trees.value.length], () => nextTick(measure))

// --- Scroll to today ----------------------------------------------------------
// A plan wider than the window opens on today: the line of the first plan that has
// one goes to the middle, unless it is in sight already.
const TODAY_MARGIN = 24 // px of air between the line and the edge of the visible timeline

async function showToday() {
  await nextTick()
  measure()
  await nextTick()
  const box = scroller.value
  const line = box?.querySelector('.plan-card .gt-today')
  const side = box?.querySelector('.plan-card .gt-left')
  if (!line || !side) return
  const at = line.getBoundingClientRect().left - box.getBoundingClientRect().left
  const inSight = at >= side.offsetWidth + TODAY_MARGIN && at <= box.clientWidth - TODAY_MARGIN
  if (!inSight) box.scrollLeft += at - (side.offsetWidth + box.clientWidth) / 2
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
  if (draftingId.value != null && !details.value[draftingId.value]) draftingId.value = null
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
    cloudAvailable.value = Boolean(data.cloud_available)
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
  resizer?.disconnect()
})

// --- The AI button and its bar -------------------------------------------------
// A draft starts in the new-plan dialog (task 1841). The button opens its bar (task
// 1639): the progress, trying again after a failure; with open suggestions, take
// them all or revise them.
function openDraftBar(id) {
  editingId.value = null
  selected.value = null
  draftingId.value = draftingId.value === id ? null : id
}

async function createDraft(id, body = {}) {
  if (sendingId.value != null || ['PENDING', 'RUNNING'].includes(details.value[id]?.draft?.status)) return
  sendingId.value = id
  // Open the card so its suggestions are seen when the draft lands.
  setOpen(id, true)
  try {
    await requestDraft(id, body)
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

// Every open suggestion at once; the ones whose entry went meanwhile are counted.
async function acceptAll(id) {
  let counts = null
  await run(async () => {
    counts = await acceptAllSuggestions(id)
  })
  if (counts?.stale) notify(t('planner.draft.accept_all.stale', {count: counts.stale}))
}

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
  draftingId.value = null
  editingId.value = editingId.value === id ? null : id
}

function selectStep(planId, id) {
  editingId.value = null
  draftingId.value = null
  selected.value = selected.value?.id === id ? null : {planId, id}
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

// `draft` is what the AI should do with the new plan, null for nothing.
async function onPlanCreated(plan, draft) {
  dialogOpen.value = false
  await loadPlans(plan.id)
  document.querySelector(`.plan-card[data-plan-id="${plan.id}"]`)?.scrollIntoView({block: 'nearest'})
  if (!draft) return
  editingId.value = null
  selected.value = null
  draftingId.value = plan.id
  await createDraft(plan.id, draft)
}
</script>

<template>
  <div class="page-stack">
    <PlannerToolbar v-if="plans.length" :names-hidden="namesHidden" :view="view"
                    @new="dialogOpen = true" @toggle-names="toggleNames" @view="setView"/>

    <div :class="{'is-names-hidden': namesHidden}" class="planner-body">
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

        <!-- ONE scroll region for all cards; a plan wider than the window scrolls sideways. -->
        <div v-else-if="plans.length" ref="scroller" :aria-label="t('planner.list')"
             :class="{ 'planner-scroll--bar': draftTree || editingPlan || selectedItem }" class="planner-scroll" role="region">
          <div class="planner-stack">
            <PlanCard v-for="plan in plans" :key="plan.id" :busy="sendingId === plan.id" :color="planColor(plan)"
                      :editing="editingId === plan.id" :expanded="isOpen(plan)" :hidden-categories="hiddenCategories(plan)"
                      :plan="plan" :room="room" :view="view"
                      :selected-id="selected?.planId === plan.id ? selected.id : null"
                      :show-events="eventsOn(plan)" :tree="details[plan.id]"
                      @accept="accept" @archive="archivePlan(plan.id)" @attach="attach" @draft="openDraftBar(plan.id)"
                      @edit="editPlan(plan.id)" @open="open" @reject="reject" @select="selectStep(plan.id, $event)"
                      @span="span" @toggle="setOpen(plan.id, !isOpen(plan))"
                      @attach-list="attachList" @toggle-done="toggleDone"/>
          </div>
        </div>

        <DraftBar v-if="draftTree" :key="`draft-${draftTree.plan.id}`" :busy="sendingId === draftTree.plan.id"
                  :tree="draftTree" @accept-all="acceptAll(draftTree.plan.id)" @close="draftingId = null"
                  @draft="createDraft(draftTree.plan.id, $event)" @revise="createDraft(draftTree.plan.id, $event)"/>
        <PlanEditBar v-else-if="editingPlan" :key="editingPlan.id" :appointments="details[editingPlan.id].appointments"
                     :hidden-categories="hiddenCategories(editingPlan)" :plan="editingPlan"
                     :show-events="eventsOn(editingPlan)"
                     @close="editingId = null"
                     @period="patch(editingPlan.id, $event)"
                     @rename="patch(editingPlan.id, { title: $event })"
                     @toggle-category="toggleCategory(editingPlan.id, $event)"
                     @update:show-events="setEvents(editingPlan.id, $event)"/>
        <StepEditBar v-else-if="selectedItem" :key="selectedItem.id" :item="selectedItem" @close="selected = null"
                     @detach="detachSelected" @period="patch(selectedItem.id, $event)"
                     @milestone="patch(selectedItem.id, { is_milestone: $event })"
                     @open="open(selectedItem.id)"
                     @title="patch(selectedItem.id, { title: $event })"/>
      </div>
    </div>

    <NewPlanDialog v-if="dialogOpen" :cloud-available="cloudAvailable" @close="dialogOpen = false"
                   @created="onPlanCreated"/>
  </div>
</template>
