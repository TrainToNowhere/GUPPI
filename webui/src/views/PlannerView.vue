<script setup>
import {computed, nextTick, onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {leaveEditor, notify, openEditor, refreshData, store, t} from '../store'
import {trapTab} from '../dialogFocus'
import {api} from '../api'
import {localIso} from '../format'
import {dayPos, daysBetween, moveFields, parseLocal, resizeFields, spanOf, VIEW_NAMES, viewRange} from '../gantt'
import Icon from '../components/Icon.vue'
import DropdownSelect from '../components/DropdownSelect.vue'
import DateSelect from '../components/DateSelect.vue'
import PlanCard from '../components/PlanCard.vue'
import PlanEditBar from '../components/PlanEditBar.vue'
import StepEditBar from '../components/StepEditBar.vue'
import TimelineHeader from '../components/TimelineHeader.vue'
import BacklogPanel from '../components/BacklogPanel.vue'

// The planner: one card per plan (a plan is a GOAL with a plan_kind; its steps
// are the entries attached to it), all under one time range. The entries come
// from the entries panel left of the cards, below the toolbar: its rows are
// dragged onto a card. A plan or a step can be edited in the bar at the bottom
// of the cards.
const VIEW_STORAGE = 'guppi.planner.view'
const OPEN_STORAGE = 'guppi.plan.open.'
const EVENTS_STORAGE = 'guppi.plan.events.'
const POLL_MS = 3000

// Every plan with its tree: the cards are one stack, so all of them are loaded
// together.
const trees = ref([])
const loaded = ref(false)

function readStored(key, fallback) {
  try {
    return localStorage.getItem(key) ?? fallback
  } catch {
    return fallback
  }
}

function writeStored(key, value) {
  try {
    localStorage.setItem(key, value)
  } catch {
    // Not remembered — the next start uses the default.
  }
}

// The view (day | week | month | year); every card reads it. A remembered view that
// no longer exists (the old quarter view) falls back to month.
const savedView = readStored(VIEW_STORAGE, 'month')
const view = ref(VIEW_NAMES.includes(savedView) ? savedView : 'month')
const range = computed(() => viewRange(view.value))
// Per plan id: is the card open, are the appointments drawn. Kept in localStorage.
const openMap = ref({})
const eventsMap = ref({})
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

const viewOptions = computed(() => VIEW_NAMES.map(name => ({value: name, label: t(`planner.view.${name}`)})))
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
  view.value = name
  writeStored(VIEW_STORAGE, name)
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
  const track = box?.querySelector('.gt-head-time')
  const side = box?.querySelector('.gt-head-left')
  if (!track || !side) return
  const line = dayPos(range.value, new Date()) * track.getBoundingClientRect().width / range.value.len
  const visible = box.clientWidth - side.offsetWidth
  const inSight = line >= box.scrollLeft + TODAY_MARGIN && line <= box.scrollLeft + visible - TODAY_MARGIN
  if (view.value === 'year' || !inSight) box.scrollLeft = Math.max(0, line - visible / 2)
}

const isOpen = plan => openMap.value[plan.id] ?? true
const eventsOn = plan => eventsMap.value[plan.id] ?? false

// Read each plan's remembered state once, when the plan first shows up.
function restoreStates() {
  for (const plan of plans.value) {
    if (!(plan.id in openMap.value)) {
      openMap.value = {...openMap.value, [plan.id]: readStored(OPEN_STORAGE + plan.id, '1') !== '0'}
    }
    if (!(plan.id in eventsMap.value)) {
      eventsMap.value = {...eventsMap.value, [plan.id]: readStored(EVENTS_STORAGE + plan.id, '0') === '1'}
    }
  }
}

function setOpen(id, value) {
  openMap.value = {...openMap.value, [id]: value}
  writeStored(OPEN_STORAGE + id, value ? '1' : '0')
}

function setEvents(id, value) {
  eventsMap.value = {...eventsMap.value, [id]: value}
  writeStored(EVENTS_STORAGE + id, value ? '1' : '0')
}

// A stable pseudo-random colour per plan: the hue comes from the id (golden
// angle, so neighbouring ids are far apart), the rest is fixed to fit the light
// cards. A plan therefore keeps its colour across reloads.
function planColor(plan) {
  const hue = Math.round((Number(plan?.id) || 0) * 137.508) % 360
  return `oklch(0.56 0.09 ${hue})` // colour-literal-ok: computed hue, lightness/chroma fitted to light cards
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
  pollTimer = setTimeout(() => loadPlans(), POLL_MS)
}

// A plan that was just created is open; a selection that no longer exists goes.
function reconcile(preferred) {
  restoreStates()
  if (preferred != null && details.value[preferred]) setOpen(preferred, true)
  if (editingId.value != null && !details.value[editingId.value]) editingId.value = null
  if (selected.value && !selectedItem.value) selected.value = null
}

async function loadPlans(preferred = null) {
  stopPolling()
  const previous = new Map(trees.value.map(tree => [tree.plan.id, tree.draft?.status]))
  const token = ++loadToken
  try {
    const data = await api('/api/plans/trees')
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
    await api(`/api/plans/${id}/draft`, {method: 'POST'})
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
  refreshBacklog()
}

// What is planned changed, so the backlog panel (its plan marks) and the
// counts follow. This page has reloaded itself already and skips that tick.
function refreshBacklog() {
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
  refreshBacklog()
}

const patch = (id, fields) => run(() => api(`/api/items/${id}`, {
  method: 'PATCH',
  body: JSON.stringify(fields),
}))
const attach = ({planId: target, itemId}) => run(() => api(`/api/plans/${target}/attach`, {
  method: 'POST',
  body: JSON.stringify({item_id: itemId}),
}))
const attachList = ({planId: target, title}) => run(() => api(`/api/plans/${target}/attach-list`, {
  method: 'POST',
  body: JSON.stringify({title}),
}))
const detach = id => run(() => api(`/api/items/${id}/detach`, {method: 'POST'}))
const toggleDone = ({id, done}) => run(() => api(`/api/items/${id}/done`, {
  method: 'POST',
  body: JSON.stringify({done}),
}))
const span = ({id, fields}) => patch(id, fields)
// A 409 here means the suggestion is gone (its entry is no longer available):
// the error path of run() reloads and the row disappears.
const accept = id => run(() => api(`/api/plan-suggestions/${id}/accept`, {method: 'POST'}))
const reject = id => run(() => api(`/api/plan-suggestions/${id}`, {method: 'DELETE'}))

// Removing a plan archives it; its entries stay and return to the backlog.
// The X on a plan card: asks first, the entries stay (loose again).
async function archivePlan(id) {
  if (!window.confirm(t('planner.archive.text'))) return
  if (editingId.value === id) editingId.value = null
  try {
    await api(`/api/plans/${id}/archive`, {method: 'POST'})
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

async function openEntry(item) {
  // The same row clicked again closes the editor, as in the lists.
  if (store.editor?.open && store.editor.item?.id === item.id) {
    await leaveEditor()
    return
  }
  await openEditor(item)
}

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
    await openEditor(await api(`/api/items/${id}`))
  } catch (error) {
    fail(error)
  }
}

// --- New plan ---------------------------------------------------------------
const dialogOpen = ref(false)
const form = ref({title: '', kind: 'WEEK', start: '', end: ''})
const titleField = ref(null)
const planModal = ref(null)
// Where the focus was before the dialog opened; it goes back there on close.
let dialogOpener = null
const creating = ref(false)

const ymd = date => localIso(date).slice(0, 10)

// Start and end a plan of this kind covers today, as dates ("YYYY-MM-DD").
function periodFor(kind, now = new Date()) {
  const day = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const at = (y, m, d) => new Date(y, m, d)
  switch (kind) {
    case 'DAY':
      return [ymd(day), ymd(day)]
    case 'WEEK': {
      const monday = at(day.getFullYear(), day.getMonth(), day.getDate() - ((day.getDay() + 6) % 7))
      return [ymd(monday), ymd(at(monday.getFullYear(), monday.getMonth(), monday.getDate() + 6))]
    }
    case 'MONTH':
      return [ymd(at(day.getFullYear(), day.getMonth(), 1)), ymd(at(day.getFullYear(), day.getMonth() + 1, 0))]
    case 'YEAR':
      return [ymd(at(day.getFullYear(), 0, 1)), ymd(at(day.getFullYear(), 11, 31))]
    default:
      return [ymd(day), ymd(at(day.getFullYear(), day.getMonth(), day.getDate() + 30))]
  }
}

function applyKind(kind) {
  const [start, end] = periodFor(kind)
  form.value = {...form.value, kind, start, end}
}

async function openDialog() {
  dialogOpener = document.activeElement
  form.value = {title: '', kind: 'WEEK', start: '', end: ''}
  applyKind('WEEK')
  dialogOpen.value = true
  await nextTick()
  titleField.value?.focus()
}

function closeDialog() {
  dialogOpen.value = false
  if (dialogOpener && document.contains(dialogOpener)) dialogOpener.focus({preventScroll: true})
  dialogOpener = null
}

// Tab stays inside the dialog; Escape closes it unless an open dropdown or
// date picker took the key first (they mark the event as handled).
function onDialogKeydown(event) {
  if (event.key === 'Escape') {
    if (event.defaultPrevented) return
    event.preventDefault()
    closeDialog()
    return
  }
  trapTab(event, planModal.value)
}

async function createPlan() {
  const title = form.value.title.trim()
  if (!title) {
    notify(t('planner.title_required'), 'error')
    return
  }
  // The dates are ISO days (YYYY-MM-DD), which compare as text.
  const {start, end} = form.value
  if (!start || !end || end < start) {
    notify(t('planner.dates.invalid'), 'error')
    return
  }
  if (creating.value) return
  creating.value = true
  try {
    const plan = await api('/api/plans', {
      method: 'POST',
      body: JSON.stringify({
        title,
        plan_kind: form.value.kind,
        start_at: `${form.value.start}T00:00`,
        due_at: `${form.value.end}T23:59`,
      }),
    })
    closeDialog()
    await loadPlans(plan.id)
  } catch (error) {
    fail(error)
  } finally {
    creating.value = false
  }
}
</script>

<template>
  <div class="planner-page">
    <div v-if="plans.length" class="planner-toolbar on-bg">
      <span class="planner-hint">{{ t('planner.hint') }}</span>
      <div :aria-label="t('planner.view')" class="segmented segmented--text" role="group">
        <button v-for="option in viewOptions" :key="option.value" :aria-pressed="view === option.value"
                :class="{ active: view === option.value }" class="segment" type="button"
                @click="setView(option.value)">{{ option.label }}
        </button>
      </div>
      <button class="btn outlined" type="button" @click="openDialog">
        <Icon :size="14" name="plus"/>
        {{ t('planner.new') }}
      </button>
    </div>

    <div class="planner-body">
      <BacklogPanel/>
      <div class="planner-main">
        <div v-if="loaded && !plans.length" class="empty planner-empty on-bg">
          <div class="empty-illust">○</div>
          {{ t('planner.none') }}
          <div class="planner-empty-action">
            <button class="btn primary" type="button" @click="openDialog">
              <Icon :size="14" name="plus"/>
              {{ t('planner.new') }}
            </button>
          </div>
        </div>

        <!-- ONE scroll region for all cards: they share the range, so the days line
             up and the cards scroll sideways together. -->
        <div v-else-if="plans.length" ref="scroller" :aria-label="t('planner.list')"
             :class="{ 'with-bar': editingPlan || selectedItem }" class="planner-scroll" role="region">
          <div class="planner-stack">
            <TimelineHeader :range="range"/>
            <PlanCard v-for="plan in plans" :key="plan.id" :busy="sendingId === plan.id" :color="planColor(plan)"
                      :editing="editingId === plan.id" :open="isOpen(plan)" :plan="plan" :range="range"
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

    <div v-if="dialogOpen" class="modal-backdrop" @keydown="onDialogKeydown" @click.self="closeDialog">
      <form ref="planModal" :aria-label="t('planner.new.title')" aria-modal="true" class="modal planner-modal"
            role="dialog" tabindex="-1" @submit.prevent="createPlan">
        <button :data-tip="t('action.close')" class="icon-btn modal-close tip tip--right" type="button"
                @click="closeDialog">
          <Icon :size="20" name="x"/>
        </button>
        <h2>{{ t('planner.new.title') }}</h2>
        <div class="field planner-field">
          <label class="field-label" for="planner-title">{{ t('planner.field.title') }}</label>
          <input id="planner-title" ref="titleField" v-model="form.title" class="field-input" maxlength="500"
                 type="text">
        </div>
        <div class="field planner-field">
          <label class="field-label" for="planner-kind">{{ t('planner.field.kind') }}</label>
          <DropdownSelect id="planner-kind" :aria-label="t('planner.field.kind')" :model-value="form.kind"
                          :options="kindOptions" @update:model-value="applyKind"/>
        </div>
        <div class="planner-field-row">
          <div class="field planner-field">
            <span class="field-label">{{ t('planner.field.start') }}</span>
            <DateSelect v-model="form.start" :aria-label="t('planner.field.start')"/>
          </div>
          <div class="field planner-field">
            <span class="field-label">{{ t('planner.field.end') }}</span>
            <DateSelect v-model="form.end" :aria-label="t('planner.field.end')"/>
          </div>
        </div>
        <div class="modal-actions">
          <button class="btn outlined btn--dialog" type="button" @click="closeDialog">{{ t('action.cancel') }}</button>
          <button :disabled="creating" class="btn primary btn--dialog" type="submit">{{ t('planner.create') }}</button>
        </div>
      </form>
    </div>
  </div>
</template>
