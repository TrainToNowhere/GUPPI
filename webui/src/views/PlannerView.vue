<script setup>
import {computed, nextTick, onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {closeEditor, notify, openEditor, setPage, store, t} from '../store'
import {api} from '../api'
import {localIso} from '../format'
import Icon from '../components/Icon.vue'
import DropdownSelect from '../components/DropdownSelect.vue'
import DateSelect from '../components/DateSelect.vue'
import PlanList from '../components/PlanList.vue'
import GanttChart from '../components/GanttChart.vue'
import {orderSuggestions} from '../planOrder.js'

// The planner: a plan (a GOAL with a plan_kind) with its entries as a list on
// the left and the timeline chart on the right. Both sit in ONE scroll
// container (.planner-scroll), so their rows stay aligned.
const LAST_PLAN_STORAGE = 'guppi.lastPlan'
const POLL_MS = 3000
const KIND_ZOOM = {DAY: 'day', WEEK: 'week', MONTH: 'month', YEAR: 'year', PROJECT: 'month'}

const plans = ref([])
const loaded = ref(false)
const planId = ref(null)
const detail = ref(null)
// The zoom of the chart (day | week | month | year); the chart slot reads it.
const zoom = ref('month')
const prompt = ref('')
const sending = ref(false)
let pollTimer = null
let loadToken = 0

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
const planOptions = computed(() => plans.value.map(plan => ({value: plan.id, label: plan.title})))

const entries = computed(() => detail.value?.entries || [])
const suggestions = computed(() => detail.value?.suggestions || [])
// The chart draws the suggestions in the order the list shows them.
const chartSuggestions = computed(() => orderSuggestions(suggestions.value).map(row => row.item))
const draft = computed(() => detail.value?.draft || null)
const drafting = computed(() => draft.value?.status === 'PENDING' || draft.value?.status === 'RUNNING')
const failed = computed(() => draft.value?.status === 'FAILED')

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
  if (!drafting.value || planId.value == null) return
  pollTimer = setTimeout(() => loadDetail(), POLL_MS)
}

function updateHeader() {
  setPage({title: t('nav.planner'), subtitle: t('planner.subtitle'), count: entries.value.length})
}

async function loadDetail() {
  stopPolling()
  const id = planId.value
  if (id == null) {
    detail.value = null
    updateHeader()
    return
  }
  const token = ++loadToken
  const previousStatus = draft.value?.status
  try {
    const data = await api(`/api/plans/${id}`)
    // The plan changed (or the view closed) while the request was running.
    if (token !== loadToken || id !== planId.value) return
    detail.value = data
  } catch (error) {
    if (token !== loadToken) return
    // One failed request must not freeze a running draft: keep asking, quietly —
    // a toast every three seconds would bury the page while the server is away.
    if (drafting.value) schedulePolling()
    else fail(error)
    return
  }
  // The request was turned into suggestions: the field is free for the next one.
  if (previousStatus && previousStatus !== 'DONE' && draft.value?.status === 'DONE') prompt.value = ''
  updateHeader()
  schedulePolling()
}

async function loadPlans(preferred = null) {
  try {
    plans.value = (await api('/api/plans')).plans
  } catch (error) {
    fail(error)
    return
  } finally {
    loaded.value = true
  }
  const ids = plans.value.map(plan => plan.id)
  const wanted = [preferred, planId.value, lastPlan()].find(id => id != null && ids.includes(id))
  const next = wanted ?? ids[0] ?? null
  if (next === planId.value) await loadDetail()
  else planId.value = next
}

watch(planId, async id => {
  loadToken += 1
  stopPolling()
  detail.value = null
  prompt.value = ''
  if (id == null) {
    updateHeader()
    return
  }
  rememberPlan(id)
  const plan = plans.value.find(item => item.id === id)
  if (plan) zoom.value = KIND_ZOOM[plan.plan_kind] || 'month'
  await loadDetail()
})

// The backend or the editor changed something — reload in place.
watch(() => store.dataTick, () => {
  if (loaded.value) loadPlans()
})

onMounted(() => {
  updateHeader()
  loadPlans()
})
onBeforeUnmount(() => {
  loadToken += 1
  stopPolling()
})

// --- The draft bar ----------------------------------------------------------
async function createDraft() {
  const text = prompt.value.trim()
  if (!text || sending.value || drafting.value || planId.value == null) return
  sending.value = true
  try {
    await api(`/api/plans/${planId.value}/draft`, {method: 'POST', body: JSON.stringify({prompt: text})})
    await loadDetail()
  } catch (error) {
    fail(error)
  } finally {
    sending.value = false
  }
}

// --- The list's actions -----------------------------------------------------
async function run(request) {
  try {
    await request()
  } catch (error) {
    fail(error)
  }
  await loadDetail()
}

const addEntry = payload => run(() => api(`/api/plans/${planId.value}/entries`, {
  method: 'POST',
  body: JSON.stringify(payload),
}))
const detach = id => run(() => api(`/api/items/${id}/detach`, {method: 'POST'}))
const span = ({id, start_at, due_at}) => run(() => api(`/api/items/${id}`, {
  method: 'PATCH',
  body: JSON.stringify({start_at, due_at}),
}))
const accept = id => run(() => api(`/api/plan-suggestions/${id}/accept`, {method: 'POST'}))
const reject = id => run(() => api(`/api/plan-suggestions/${id}`, {method: 'DELETE'}))

async function open(id) {
  // The same row clicked again closes the editor, as in the lists.
  if (store.editor?.open && store.editor.item?.id === id) {
    closeEditor()
    return
  }
  const item = entries.value.find(entry => entry.id === id)
  if (item) await openEditor(item)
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
          <DropdownSelect v-model="planId" :aria-label="t('planner.plan')" :min-width="200" :options="planOptions"/>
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

    <template v-else-if="planId != null">
      <form class="planner-draft" @submit.prevent="createDraft">
        <textarea v-model="prompt" :aria-label="t('planner.draft.placeholder')" :disabled="sending || drafting"
                  maxlength="2000"
                  :placeholder="t('planner.draft.placeholder')" class="planner-draft-input" rows="2"
                  @keydown.ctrl.enter.prevent="createDraft"></textarea>
        <div class="planner-draft-side">
          <button :disabled="sending || drafting || !prompt.trim()" class="btn primary" type="submit">
            <span v-if="sending" class="spinner"></span>{{ t('planner.draft.create') }}
          </button>
          <span v-if="drafting" aria-live="polite" class="planner-draft-state" role="status">
            <span class="spinner"></span>{{ t('planner.draft.running') }}
          </span>
          <span v-else-if="failed" class="planner-draft-state planner-draft-state--error" role="alert">
            <span class="planner-draft-error">{{ draft.error_message }}</span>
            <button :disabled="sending || !prompt.trim()" class="btn ghost small" type="submit">
              {{ t('planner.draft.retry') }}
            </button>
          </span>
        </div>
      </form>

      <!-- ONE scroll container: list rows and chart rows scroll together. -->
      <div class="planner-scroll">
        <div class="planner-body">
          <PlanList :entries="entries" :plan-id="planId" :suggestions="suggestions" @accept="accept" @add="addEntry"
                    @detach="detach" @open="open" @reject="reject"/>
          <div class="planner-chart">
            <GanttChart :entries="entries" :plan="detail?.plan || null" :suggestions="chartSuggestions" :zoom="zoom"
                        @open="open" @span="span"/>
          </div>
        </div>
      </div>
    </template>

    <div v-if="dialogOpen" class="modal-backdrop" @click.self="closeDialog" @keydown.esc="closeDialog">
      <form class="modal planner-modal" @submit.prevent="createPlan">
        <button :title="t('action.close')" class="icon-btn modal-close" type="button" @click="closeDialog">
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
