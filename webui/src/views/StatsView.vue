<script setup>
import {computed, onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {store, t} from '../store'
import {notify} from '../notify'
import {api} from '../api'
import {readStored, removeStored, writeStored} from '../storage'
import EntriesTab from '../components/stats/EntriesTab.vue'
import AiTab from '../components/stats/AiTab.vue'
import TopicsTab from '../components/stats/TopicsTab.vue'
import LoadError from '../components/ui/LoadError.vue'

// Statistics: three tabs (entries, topics, AI usage) over one period. The period and
// the tab are remembered per window.
const TABS = ['entries', 'topics', 'ai']
const PERIODS = ['7d', '30d', '90d', 'year']
const TAB_KEY = 'guppi.stats.tab'
// The lens of the Themen tab: by area (default — on a real database the areas
// drew 41 % of the movement, the tags 18 %) or by topic. It belongs to the
// whole tab, so it stands in the toolbar, not in one card.
const LENSES = ['categories', 'topics']
const LENS_KEY = 'guppi.stats.flowLens'
const PERIOD_KEY = 'guppi.stats.period'
// Keys of the removed tile board; a stale layout must not stay behind.
const OLD_KEYS = ['guppi.stats.content', 'guppi.stats.infrastructure']

function remembered(key, allowed, fallback) {
  const value = readStored(key)
  return allowed.includes(value) ? value : fallback
}

const tab = ref(remembered(TAB_KEY, TABS, 'entries'))
const period = ref(remembered(PERIOD_KEY, PERIODS, '30d'))
const lens = ref(remembered(LENS_KEY, LENSES, 'categories'))
const lenses = computed(() => LENSES.map((value) => ({value, label: t(`stats.topics.flow.lens.${value}`)})))

function pickLens(value) {
  lens.value = value
  writeStored(LENS_KEY, value)
}
const data = ref(null)
const loadError = ref('')
const creditsBusy = ref(false)
let request = 0
let alive = true

const tabs = computed(() => TABS.map((value) => ({value, label: t(`stats.tab.${value}`)})))
const periods = computed(() => PERIODS.map((value) => ({value, label: t(`stats.period.${value}`)})))

async function load() {
  const ticket = ++request
  try {
    const fresh = await api(`/api/stats?period=${period.value}`)
    // Only the newest answer counts: a slow one must not overwrite a fast one.
    if (alive && ticket === request) {
      data.value = fresh
      loadError.value = ''
    }
  } catch (error) {
    // The last numbers stay (if there are any); without them the page shows
    // the error and a retry.
    if (alive && ticket === request) loadError.value = error.message || String(error)
  }
}

async function refreshCredits() {
  creditsBusy.value = true
  try {
    const fresh = await api('/api/stats/credits', {method: 'POST'})
    if (data.value) data.value.ai.credits = fresh.state === 'no_key' ? null : fresh
  } catch (error) {
    // The card keeps the last known state.
    notify(error.message, 'error')
  } finally {
    creditsBusy.value = false
  }
}

function pickTab(value) {
  tab.value = value
  writeStored(TAB_KEY, value)
}

function pickPeriod(value) {
  period.value = value
  writeStored(PERIOD_KEY, value)
}

onMounted(() => {
  OLD_KEYS.forEach(removeStored)
  load()
})
onBeforeUnmount(() => {
  alive = false
})
watch(period, load)
// The backend can change on its own — reload when it says so.
watch(() => store.dataTick, load)
</script>

<template>
  <div class="page-stack">
    <div class="stats-toolbar on-bg">
      <div :aria-label="t('stats.tabs')" class="segmented segmented--text" role="group">
        <button v-for="option in tabs" :key="option.value" :aria-pressed="tab === option.value"
                :class="{ 'is-active': tab === option.value }" class="segment" type="button"
                @click="pickTab(option.value)">
          {{ option.label }}
        </button>
      </div>
      <div v-if="tab === 'topics'" :aria-label="t('stats.topics.flow.lens')"
           class="segmented segmented--text stats-lens" role="group">
        <button v-for="option in lenses" :key="option.value" :aria-pressed="lens === option.value"
                :class="{ 'is-active': lens === option.value }" class="segment" type="button"
                @click="pickLens(option.value)">
          {{ option.label }}
        </button>
      </div>
      <div :aria-label="t('stats.periods')" class="segmented segmented--text" role="group">
        <button v-for="option in periods" :key="option.value" :aria-pressed="period === option.value"
                :class="{ 'is-active': period === option.value }" class="segment" type="button"
                @click="pickPeriod(option.value)">
          {{ option.label }}
        </button>
      </div>
    </div>
    <LoadError v-if="loadError" :error="loadError" @retry="load"/>
    <div v-if="data" class="stats-scroll">
      <div class="stats-stack">
        <EntriesTab v-if="tab === 'entries'" :entries="data.entries" :period="data.period"/>
        <TopicsTab v-else-if="tab === 'topics'" :lens="lens" :topics="data.topics"/>
        <AiTab v-else :ai="data.ai" :credits-busy="creditsBusy" :period="data.period"
               @refresh-credits="refreshCredits"/>
      </div>
    </div>
  </div>
</template>
