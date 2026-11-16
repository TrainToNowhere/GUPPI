<script setup>
import {computed, nextTick, onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {closeEditor, notify, openEditor, refreshData, setPage, store, t} from '../store'
import {api} from '../api'
import {localIso} from '../format'
import Icon from '../components/Icon.vue'
import DropdownSelect from '../components/DropdownSelect.vue'
import DateSelect from '../components/DateSelect.vue'
import PlanList from '../components/PlanList.vue'
import GanttChart from '../components/GanttChart.vue'
import {orderSuggestions} from '../planOrder.js'

// The planner: the plans as groups (a plan is a GOAL with a plan_kind; the open
// one lists its entries) and the timeline chart of the open plan. The plan list
// and the chart sit in ONE scroll container (.planner-scroll), so their rows
// stay aligned. The entries come from the backlog panel, which the workspace
// puts left of this page (App.vue): its rows are dragged onto a plan.
const LAST_PLAN_STORAGE = 'guppi.lastPlan'
const POLL_MS = 3000
const KIND_ZOOM = {DAY: 'day', WEEK: 'week', MONTH: 'month', YEAR: 'year', PROJECT: 'month'}

// Every plan with its tree: the list and each plan's chart are one grid row, so
// all of them are loaded together.
const trees = ref([])
const loaded = ref(false)
// The plans that are expanded. Each has its own chart, so several can be open.
const openIds = ref([])
// The zoom of the charts (day | week | month | year); every chart reads it.
const zoom = ref('month')
// The plan a draft request is being sent for.
const sendingId = ref(null)
let pollTimer = null
let loadToken = 0
// The reload this page asked for itself (see run): its own watcher skips it.
let ownTick = -1

const zoomOptions = computed(() => [
  {value: 'day', label: t('planner.zoom.day')},
  {value: 'week', label: t('planner.zoom.week')},
  {value: 'month', label: t('planner.zoom.month')},
  {value: 'year', label: t('planner.zoom.year')},
])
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
// Steps across all plans, the badge in the page header.
const totalSteps = computed(() => trees.value.reduce((sum, tree) => sum + tree.entries.length, 0))

// What a chart draws: the plan's own rows, in the order the list shows them.
function chartData(plan) {
  const tree = details.value[plan.id] || {}
  return {
    entries: tree.entries || [],
    suggestions: orderSuggestions(tree.suggestions || []).map(row => row.item),
    appointments: tree.appointments || [],
  }
}

function zoomFor(plan) {
  return KIND_ZOOM[plan?.plan_kind] || 'month'
}

// A stable pseudo-random colour per plan: the hue comes from the id (golden
// angle, so neighbouring ids are far apart), the rest is fixed to fit the dark
// theme. A plan therefore keeps its colour across reloads.
function planColor(plan) {
  const hue = Math.round((Number(plan?.id) || 0) * 137.508) % 360
  return `hsl(${hue} 60% 48%)`
}

function fail(error) {
  notify(error?.message || String(error), 'error')
}

function rememberPlan(id) {
  try {
    localStorage.setItem(LAST_PLAN_STORAGE, String(id))
  } catch {
    // Not remembered — the next start opens the first plan.
  }
}

function lastPlan() {
  try {
    return Number(localStorage.getItem(LAST_PLAN_STORAGE)) || null
  } catch {
    return null
  }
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

function updateHeader() {
  setPage({title: t('nav.planner'), subtitle: t('planner.subtitle'), count: totalSteps.value})
}

function openPlan(id) {
  if (id == null || openIds.value.includes(id)) return
  openIds.value = [...openIds.value, id]
  rememberPlan(id)
}

// Keep the plans that are still there open; on a fresh page open the remembered
// plan (or the first). `preferred` is a plan that was just created or asked for.
function reconcileOpen(preferred) {
  const ids = plans.value.map(plan => plan.id)
  const kept = openIds.value.filter(id => ids.includes(id))
  if (kept.length) {
    openIds.value = kept
  } else {
    const wanted = [preferred, lastPlan()].find(id => id != null && ids.includes(id))
    const first = wanted ?? ids[0] ?? null
    openIds.value = first != null ? [first] : []
    if (first != null) zoom.value = zoomFor(plans.value.find(plan => plan.id === first))
  }
  if (preferred != null && ids.includes(preferred) && !openIds.value.includes(preferred)) {
    openIds.value = [...openIds.value, preferred]
    rememberPlan(preferred)
  }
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
  reconcileOpen(preferred)
  // A draft that just finished without picking anything is worth a word.
  for (const tree of trees.value) {
    const before = previous.get(tree.plan.id)
    if ((before === 'PENDING' || before === 'RUNNING') && tree.draft?.status === 'DONE'
        && !tree.suggestions.length) notify(t('planner.draft.nothing'))
  }
  updateHeader()
  schedulePolling()
}

// The backend or the editor changed something — reload in place.
watch(() => store.dataTick, tick => {
  if (loaded.value && tick !== ownTick) loadPlans()
})

onMounted(() => {
  updateHeader()
  loadPlans()
})
onBeforeUnmount(() => {
  loadToken += 1
  stopPolling()
})

// --- The AI button ----------------------------------------------------------
async function createDraft(id) {
  if (sendingId.value != null || ['PENDING', 'RUNNING'].includes(details.value[id]?.draft?.status)) return
  sendingId.value = id
  // Open the plan so its suggestions are seen when the draft lands.
  openPlan(id)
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

// --- The list's actions -----------------------------------------------------
// After an error the lists may be stale (a suggestion the server dropped, an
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

// A plan head toggles its rows; several plans can be open at once, each with
// its chart.
const toggle = id => {
  openIds.value = openIds.value.includes(id)
      ? openIds.value.filter(open => open !== id)
      : [...openIds.value, id]
  if (openIds.value.includes(id)) rememberPlan(id)
}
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
const span = ({id, start_at, due_at}) => run(() => api(`/api/items/${id}`, {
  method: 'PATCH',
  body: JSON.stringify({start_at, due_at}),
}))
// A 409 here means the suggestion is gone (its entry is no longer available):
// the error path of run() reloads and the row disappears.
const accept = id => run(() => api(`/api/plan-suggestions/${id}/accept`, {method: 'POST'}))
const reject = id => run(() => api(`/api/plan-suggestions/${id}`, {method: 'DELETE'}))

// Removing a plan archives it; its entries stay and return to the backlog.
async function archivePlan(id) {
  try {
    await api(`/api/plans/${id}/archive`, {method: 'POST'})
  } catch (error) {
    fail(error)
  }
  await reloadAll()
}

async function openEntry(item) {
  // The same row clicked again closes the editor, as in the lists.
  if (store.editor?.open && store.editor.item?.id === item.id) {
    closeEditor()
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
    closeEditor()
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
  form.value = {title: '', kind: 'WEEK', start: '', end: ''}
  applyKind('WEEK')
  dialogOpen.value = true
  await nextTick()
  titleField.value?.focus()
}

function closeDialog() {
  dialogOpen.value = false
}

async function createPlan() {
  const title = form.value.title.trim()
  if (!title) {
    notify(t('planner.title_required'), 'error')
    return
  }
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
    dialogOpen.value = false
    await loadPlans(plan.id)
  } catch (error) {
    fail(error)
  }
}
</script>

<template>
  <div class="planner-page">
    <Teleport defer to="#page-actions">
      <div class="planner-toolbar">
        <template v-if="plans.length">
          <div :aria-label="t('planner.zoom')" class="filters planner-zoom" role="group">
            <button v-for="option in zoomOptions" :key="option.value" :aria-pressed="zoom === option.value"
                    :class="{ active: zoom === option.value }" class="chip" type="button"
                    @click="zoom = option.value">{{ option.label }}
            </button>
          </div>
          <button class="btn secondary small" type="button" @click="openDialog">
            <Icon :size="14" name="plus"/>
            {{ t('planner.new') }}
          </button>
        </template>
      </div>
    </Teleport>

    <div v-if="loaded && !plans.length" class="empty planner-empty">
      <div class="empty-illust">○</div>
      {{ t('planner.none') }}
      <div class="planner-empty-action">
        <button class="btn primary" type="button" @click="openDialog">
          <Icon :size="14" name="plus"/>
          {{ t('planner.new') }}
        </button>
      </div>
    </div>

    <!-- ONE scroll container: every plan is a grid row of list + chart, so the
         two columns line up and each plan keeps its chart when collapsed. -->
    <div v-else-if="plans.length" class="planner-scroll">
      <div class="planner-body">
        <PlanList :busy-id="sendingId" :details="details" :open-ids="openIds" :plans="plans"
                  @accept="accept" @archive="archivePlan" @attach="attach" @detach="detach"
                  @draft="createDraft" @open="open" @reject="reject" @toggle="toggle"
                  @attach-list="attachList" @toggle-done="toggleDone">
          <template #chart="{ plan }">
            <GanttChart :color="planColor(plan)" :plan="plan" :zoom="zoom" v-bind="chartData(plan)"
                        @open="open" @span="span"/>
          </template>
        </PlanList>
      </div>
    </div>

    <div v-if="dialogOpen" class="modal-backdrop" @click.self="closeDialog" @keydown.esc="closeDialog">
      <form class="modal planner-modal" @submit.prevent="createPlan">
        <button :data-tip="t('action.close')" class="icon-btn modal-close tip tip--right" type="button"
                @click="closeDialog">
          <Icon :size="20" name="x"/>
        </button>
        <h2>{{ t('planner.new.title') }}</h2>
        <div class="planner-field">
          <label for="planner-title">{{ t('planner.field.title') }}</label>
          <input id="planner-title" ref="titleField" v-model="form.title" maxlength="500" type="text">
        </div>
        <div class="planner-field">
          <label for="planner-kind">{{ t('planner.field.kind') }}</label>
          <DropdownSelect id="planner-kind" :aria-label="t('planner.field.kind')" :model-value="form.kind"
                          :options="kindOptions" @update:model-value="applyKind"/>
        </div>
        <div class="planner-field-row">
          <div class="planner-field">
            <label>{{ t('planner.field.start') }}</label>
            <DateSelect v-model="form.start" :aria-label="t('planner.field.start')"/>
          </div>
          <div class="planner-field">
            <label>{{ t('planner.field.end') }}</label>
            <DateSelect v-model="form.end" :aria-label="t('planner.field.end')"/>
          </div>
        </div>
        <div class="modal-actions">
          <button class="btn secondary" type="button" @click="closeDialog">{{ t('action.cancel') }}</button>
          <button class="btn primary" type="submit">{{ t('planner.create') }}</button>
        </div>
      </form>
    </div>
  </div>
</template>
