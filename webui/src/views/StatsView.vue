<script setup>
import {computed, onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {notify, store, t} from '../store'
import {api} from '../api'
import EntriesTab from '../components/stats/EntriesTab.vue'
import AiTab from '../components/stats/AiTab.vue'

// Statistics: two tabs (entries, AI usage) over one period. The period and
// the tab are remembered per window.
const TABS = ['entries', 'ai']
const PERIODS = ['7d', '30d', '90d', 'year']
const TAB_KEY = 'guppi.stats.tab'
const PERIOD_KEY = 'guppi.stats.period'
// Keys of the removed tile board; a stale layout must not stay behind.
const OLD_KEYS = ['guppi.stats.content', 'guppi.stats.infrastructure']

function remembered(key, allowed, fallback) {
  try {
    const value = localStorage.getItem(key)
    return allowed.includes(value) ? value : fallback
  } catch (_) {
    return fallback
  }
}

function remember(key, value) {
  try {
    localStorage.setItem(key, value)
  } catch (_) { /* a window without storage just forgets */
  }
}

const tab = ref(remembered(TAB_KEY, TABS, 'entries'))
const period = ref(remembered(PERIOD_KEY, PERIODS, '30d'))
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
  remember(TAB_KEY, value)
}

function pickPeriod(value) {
  period.value = value
  remember(PERIOD_KEY, value)
}

onMounted(() => {
  try {
    OLD_KEYS.forEach((key) => localStorage.removeItem(key))
  } catch (_) { /* nothing to clean up */
  }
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
  <div class="stats-page">
    <div class="stats-toolbar on-bg">
      <div :aria-label="t('stats.tabs')" class="segmented segmented--text" role="group">
        <button v-for="option in tabs" :key="option.value" :aria-pressed="tab === option.value"
                :class="{ active: tab === option.value }" class="segment" type="button" @click="pickTab(option.value)">
          {{ option.label }}
        </button>
      </div>
      <div :aria-label="t('stats.periods')" class="segmented segmented--text" role="group">
        <button v-for="option in periods" :key="option.value" :aria-pressed="period === option.value"
                :class="{ active: period === option.value }" class="segment" type="button"
                @click="pickPeriod(option.value)">
          {{ option.label }}
        </button>
      </div>
    </div>
    <div v-if="loadError" class="empty" role="alert">
      {{ t('error.load', {error: loadError}) }}
      <div>
        <button class="btn outlined" type="button" @click="load">{{ t('action.retry') }}</button>
      </div>
    </div>
    <div v-if="data" class="stats-scroll">
      <div class="stats-stack">
        <EntriesTab v-if="tab === 'entries'" :entries="data.entries" :period="data.period"/>
        <AiTab v-else :ai="data.ai" :credits-busy="creditsBusy" :period="data.period"
               @refresh-credits="refreshCredits"/>
      </div>
    </div>
  </div>
</template>
