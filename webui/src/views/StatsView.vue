<script setup>
import {computed, nextTick, onMounted, ref, watch} from 'vue'
import {setPage, store, t} from '../store'
import {api} from '../api'
import {dateTimeShort, formatSize, inferenceSeconds, numberShort} from '../format'
import GridBoard from '../components/GridBoard.vue'
import GridGrip from '../components/GridGrip.vue'
import DonutChart from '../components/DonutChart.vue'

const data = ref(null)
const tab = ref('content')
const creditsBusy = ref(false)
const creditsCheckedAt = ref(null)
const board = ref(null)

// The data palette. Every series gets its own colour — and the same colour
// everywhere, so a type is recognisable in the list and in the chart.
const PALETTE = ['--data-1', '--data-2', '--data-3', '--data-4', '--data-5', '--data-6', '--data-7', '--data-8']

// The six entry types get fixed colours — the order of the type list is the
// order of the palette, so a type never changes its colour between views.
const TYPE_COLORS = {
  TASK: PALETTE[0],
  NOTE: PALETTE[1],
  IDEA: PALETTE[2],
  GOAL: PALETTE[3],
  APPOINTMENT: PALETTE[4],
  SHOPPING_ITEM: PALETTE[5],
}
const TYPE_ICONS = {
  TASK: 'tasks',
  NOTE: 'wiki',
  IDEA: 'ideas',
  GOAL: 'goals',
  APPOINTMENT: 'appointments',
  SHOPPING_ITEM: 'shopping',
}

// --- the grid ------------------------------------------------------------
// The two dashboards live in a grid of twenty columns — the same measure the
// rest of the app uses. Every tile is a block the user can move and resize;
// this is the arrangement the grid falls back to when nothing was saved yet.
// Only the widths are given: the grid puts the tiles in rows by itself and
// gives every tile the height its content needs.
const CONTENT_LAYOUT = [
  {id: 'kpi-entries', w: 4, minW: 2},
  {id: 'kpi-today', w: 4, minW: 2},
  {id: 'kpi-week', w: 4, minW: 2},
  {id: 'kpi-month', w: 4, minW: 2},
  {id: 'kpi-captures', w: 4, minW: 2},
  {id: 'by-type', w: 12, h: 18, minW: 6},
  {id: 'by-category', w: 8, minW: 6},
]
const INFRA_LAYOUT = [
  {id: 'credits', w: 10, minW: 6},
  {id: 'budget', w: 10, minW: 6},
  {id: 'kpi-calls', w: 4, minW: 2},
  {id: 'kpi-latency', w: 4, minW: 2},
  {id: 'kpi-throughput', w: 4, minW: 2},
  {id: 'kpi-retries', w: 4, minW: 2},
  {id: 'kpi-models', w: 4, minW: 2},
  // The charts and the tables keep the height of the grid: they are the
  // tiles the user wants to make bigger or smaller.
  {id: 'tokens-chart', w: 12, h: 15, minW: 6},
  {id: 'calls-chart', w: 8, h: 15, minW: 6},
  {id: 'model-matrix', w: 20, minW: 10},
  {id: 'recent', w: 12, minW: 6},
  {id: 'memory', w: 8, minW: 5},
]

// --- content: entries ----------------------------------------------------
const usage = computed(() => data.value?.usage || {
  by_type: {},
  today: {},
  this_week: {},
  this_month: {},
  top_categories: []
})
const totalEntries = computed(() => Object.values(usage.value.by_type || {}).reduce((sum, n) => sum + Number(n || 0), 0))
const typeRows = computed(() => Object.entries(usage.value.by_type || {})
    .filter(([, count]) => Number(count || 0) > 0)
    .sort((a, b) => b[1] - a[1]))
// The pie chart: the whole circle is the total of all entries, every type
// takes the share it has of that total.
const pieSlices = computed(() => {
    const total = totalEntries.value
    if (!total) return []
    return typeRows.value.map(([kind, count]) => ({
        kind,
        label: typeLabel(kind),
        value: Number(count || 0),
        color: typeColor(kind),
    }))
})
const maxCategoryCount = computed(() => Math.max(1, ...usage.value.top_categories.map(row => row.count)))
const totalToday = computed(() => Object.values(usage.value.today || {}).reduce((sum, n) => sum + Number(n || 0), 0))
const totalWeek = computed(() => Object.values(usage.value.this_week || {}).reduce((sum, n) => sum + Number(n || 0), 0))
const totalMonth = computed(() => Object.values(usage.value.this_month || {}).reduce((sum, n) => sum + Number(n || 0), 0))

function typeLabel(kind) {
  return t(`item.type.${kind}`)
}

function typeColor(kind) {
  return `var(${TYPE_COLORS[kind] || PALETTE[0]})`
}

// The canvas does not know the CSS variables of the app: they have to be
// read out for it.
function colorValue(color) {
  const match = /^var\((--[^)]+)\)$/.exec(String(color || '').trim())
  if (!match) return color
  return getComputedStyle(document.documentElement).getPropertyValue(match[1]).trim() || color
}

function categoryColor(index) {
  return `var(${PALETTE[index % PALETTE.length]})`
}

function percent(count, max) {
  return max ? Math.round((count / max) * 100) : 0
}

// A share that rounds to zero is not zero: "unter 1 %" tells more than "0 %".
function shareLabel(count, total) {
  if (!total || !count) return '0 %'
  const share = (count / total) * 100
  if (share < 0.5) return '<1 %'
  return Math.round(share) + ' %'
}

// --- infrastructure: money and models ------------------------------------
const credits = computed(() => data.value?.credits || {state: 'off'})
const budget = computed(() => data.value?.budget || {})
const tokens = computed(() => data.value?.tokens || {})
const tokenHistory = computed(() => data.value?.token_history || [])
const models = computed(() => data.value?.models || [])
const performance = computed(() => data.value?.performance || {today: {}, hourly: []})
const recent = computed(() => data.value?.recent || [])

const maxDayTokens = computed(() => Math.max(1, ...tokenHistory.value.map(row => row.prompt_tokens + row.output_tokens)))
const maxDayCost = computed(() => Math.max(0, ...tokenHistory.value.map(row => row.cost)))
const maxModelTokens = computed(() => Math.max(1, ...models.value.map(row => row.total_tokens)))
const maxModelDuration = computed(() => Math.max(1, ...models.value.map(row => row.avg_ms || 0)))
const maxModelThroughput = computed(() => Math.max(1, ...models.value.map(row => row.tokens_per_second || 0)))

function money(value) {
  if (value === null || value === undefined) return '–'
  const amount = Number(value)
  if (!amount) return '$0.00'
  if (amount < 0.01) return `$${amount.toFixed(4)}`
  if (amount < 1) return `$${amount.toFixed(3)}`
  return `$${amount.toFixed(2)}`
}

function costLabel(row) {
  // A local model is free; a cloud model without a known price must not be
  // shown as zero — that would read like "it did not cost anything". A free
  // cloud model does cost zero, and the two must not look alike.
  if (row.provider === 'local') return t('stats.tokens.cost.zero')
  if (!row.priced) return t('stats.tokens.cost.unknown')
  return money(row.cost)
}

function modelColor(index) {
  return `var(${PALETTE[index % PALETTE.length]})`
}

// --- charts ---------------------------------------------------------------
function inputHeight(row) {
  const total = row.prompt_tokens + row.output_tokens
  if (!total) return 0
  return (row.prompt_tokens / total) * (row.prompt_tokens / maxDayTokens.value * 100)
}

function outputHeight(row) {
  const total = row.prompt_tokens + row.output_tokens
  if (!total) return 0
  return (row.output_tokens / total) * (row.prompt_tokens / maxDayTokens.value * 100)
}

function costPoints() {
  if (!maxDayCost.value) return ''
  return tokenHistory.value.map((row, index) => {
    const x = tokenHistory.value.length === 1 ? 0 : (index / (tokenHistory.value.length - 1)) * 100
    const y = 100 - Math.min(100, (row.cost / maxDayCost.value) * 100)
    return `${x.toFixed(2)},${y.toFixed(2)}`
  }).join(' ')
}

const peak = computed(() => Math.max(0, ...(performance.value.hourly || []).map(row => row.calls)))
const slowest = computed(() => Math.max(0, ...(performance.value.hourly || []).map(row => row.avg_ms)))
const maxCalls = computed(() => Math.max(1, peak.value))
const avgTps = computed(() => performance.value.today?.tokens_per_second ? `${Math.round(performance.value.today.tokens_per_second)} tok/s` : '–')
const latencyWarn = computed(() => (performance.value.today?.avg_ms || 0) >= 15000)
const callTicks = computed(() => {
  if (!peak.value) return [0, 0, 0]
  const half = peak.value < 4 ? (peak.value / 2).toFixed(1) : Math.round(peak.value / 2)
  return [peak.value, half, 0]
})
const latencyPoints = computed(() => {
  const rows = performance.value.hourly || []
  if (!rows.length) return ''
  const max = Math.max(1, slowest.value)
  return rows.map((row, index) => {
    const x = rows.length === 1 ? 0 : (index / (rows.length - 1)) * 100
    const y = 100 - Math.min(100, row.avg_ms / max * 100)
    return `${x.toFixed(2)},${y.toFixed(2)}`
  }).join(' ')
})

// --- credits --------------------------------------------------------------
const creditsLabel = computed(() => {
  const state = credits.value.state
  if (state === 'ok') return t('stats.credits.state.ok')
  if (state === 'no_key') return t('stats.credits.state.no_key')
  if (state === 'error') return t('stats.credits.state.error')
  return t('stats.credits.state.off')
})
const creditsNote = computed(() => {
  const state = credits.value.state
  if (state === 'no_key') return t('stats.credits.state.no_key.note')
  if (state === 'off') return t('stats.credits.state.off.note')
  if (state === 'error') return t('stats.credits.state.error.note', {reason: credits.value.error || '–'})
  return ''
})
const creditsPercent = computed(() => {
  if (credits.value.state !== 'ok') return null
  const total = Number(credits.value.total || 0)
  const remaining = Number(credits.value.remaining || 0)
  if (!total) return null
  return Math.max(0, Math.min(100, Math.round(remaining / total * 100)))
})
// The ring around the balance: the part that is left, drawn as the part of
// the circle that is still there. The circle carries pathLength="100", so the
// dash pattern is read as a percentage of the way round.
const ringDash = computed(() => {
  const percent = creditsPercent.value
  if (percent === null) return '0 100'
  return `${percent} ${100 - percent}`
})

async function refreshCredits() {
  creditsBusy.value = true
  try {
    const fresh = await api('/api/stats/credits', {method: 'POST'})
    if (data.value) data.value.credits = fresh
    creditsCheckedAt.value = new Date()
  } catch (_) { /* the panel keeps the last known state */
  } finally {
    creditsBusy.value = false
  }
}

// --- hardware -------------------------------------------------------------
const vramUsed = computed(() => (data.value?.memory || []).reduce((sum, row) => sum + Number(row.size_vram || 0), 0))
const vramPercent = computed(() => data.value?.gpu?.vram ? Math.min(100, Math.round(vramUsed.value / data.value.gpu.vram * 100)) : null)
const memoryRows = computed(() => (data.value?.memory || []).map((row, index) => ({
  ...row,
  color: `var(${PALETTE[index % PALETTE.length]})`,
})))

function recentStatus(row) {
  return row.validation_retries ? t('inference.status.retry') : t('inference.status.ok')
}

// The grid keeps the arrangement the user has made. This puts the tiles
// back into their starting positions.
function resetLayout() {
  board.value?.reset()
}

async function load() {
  data.value = await api('/api/stats')
  creditsCheckedAt.value = new Date()
  setPage({title: t('stats.title'), subtitle: data.value.subtitle})
  // New numbers, new heights: the tiles have to measure themselves again.
  await nextTick()
  board.value?.refresh()
}

onMounted(load)
// The backend can change on its own — reload when it says so.
watch(() => store.dataTick, load)
</script>

<template>
  <div v-if="data" class="stats-page">
    <!-- The two dashboards: content and infrastructure. Separate because they
         answer different questions and are read by different people. -->
    <div class="stats-tabs">
      <button :class="{ active: tab === 'content' }" class="stats-tab" @click="tab = 'content'">
        <span class="tab-dot" style="background: var(--data-2)"></span>
        {{ t('stats.tab.content') }}
      </button>
      <button :class="{ active: tab === 'infra' }" class="stats-tab" @click="tab = 'infra'">
        <span class="tab-dot" style="background: var(--data-1)"></span>
        {{ t('stats.tab.infrastructure') }}
      </button>
      <span class="stats-layout-hint">{{ t('stats.layout.hint') }}</span>
      <button class="btn btn-ghost stats-layout-reset" @click="resetLayout">
        {{ t('stats.layout.reset') }}
      </button>
    </div>

    <!-- ============================================================ -->
    <!-- Dashboard 1: Knowledge base & productivity                 -->
    <!-- ============================================================ -->
    <GridBoard v-if="tab === 'content'"
               ref="board"
               class="stats-kpis"
               storage-key="guppi.stats.content"
               :defaults="CONTENT_LAYOUT">
      <div class="grid-stack-item" gs-auto-position="true" gs-id="kpi-entries" gs-w="4" gs-h="7" gs-min-w="2">
        <div class="grid-stack-item-content">
          <div class="tile tile--compact stat inference-stat" style="--tone: var(--data-1)">
            <div class="lbl">{{ t('stats.usage.tile.entries') }}</div>
            <div class="num">{{ totalEntries }}</div>
            <div :data-tip="t('stats.usage.tile.entries.note')" class="stat-note tip">
              {{ t('stats.usage.tile.entries.note') }}
            </div>
            <GridGrip/>
          </div>
        </div>
      </div>

      <div class="grid-stack-item" gs-auto-position="true" gs-id="kpi-today" gs-w="4" gs-h="7" gs-min-w="2">
        <div class="grid-stack-item-content">
          <div class="tile tile--compact stat inference-stat" style="--tone: var(--data-2)">
            <div class="lbl">{{ t('stats.usage.tile.today') }}</div>
            <div class="num">{{ totalToday }}</div>
            <div :data-tip="t('stats.usage.tile.today.note')" class="stat-note tip">{{
                t('stats.usage.tile.today.note')
              }}
            </div>
            <GridGrip/>
          </div>
        </div>
      </div>

      <div class="grid-stack-item" gs-auto-position="true" gs-id="kpi-week" gs-w="4" gs-h="7" gs-min-w="2">
        <div class="grid-stack-item-content">
          <div class="tile tile--compact stat inference-stat" style="--tone: var(--data-3)">
            <div class="lbl">{{ t('stats.usage.tile.week') }}</div>
            <div class="num">{{ totalWeek }}</div>
            <div :data-tip="t('stats.usage.tile.week.note')" class="stat-note tip">{{
                t('stats.usage.tile.week.note')
              }}
            </div>
            <GridGrip/>
          </div>
        </div>
      </div>

      <div class="grid-stack-item" gs-auto-position="true" gs-id="kpi-month" gs-w="4" gs-h="7" gs-min-w="2">
        <div class="grid-stack-item-content">
          <div class="tile tile--compact stat inference-stat" style="--tone: var(--data-4)">
            <div class="lbl">{{ t('stats.usage.tile.month') }}</div>
            <div class="num">{{ totalMonth }}</div>
            <div :data-tip="t('stats.usage.tile.month.note')" class="stat-note tip">{{
                t('stats.usage.tile.month.note')
              }}
            </div>
            <GridGrip/>
          </div>
        </div>
      </div>

      <div class="grid-stack-item" gs-auto-position="true" gs-id="kpi-captures" gs-w="4" gs-h="7" gs-min-w="2">
        <div class="grid-stack-item-content">
          <div class="tile tile--compact stat inference-stat" style="--tone: var(--data-6)">
            <div class="lbl">{{ t('stats.usage.captures') }}</div>
            <div class="num">{{ data.captures?.today || 0 }}</div>
            <div :data-tip="t('stats.usage.captures.note', {
                done: data.captures?.today_done || 0,
                failed: data.captures?.today_failed || 0
              })" class="stat-note tip">{{
                t('stats.usage.captures.note', {
                  done: data.captures?.today_done || 0,
                  failed: data.captures?.today_failed || 0
                })
              }}
            </div>
            <GridGrip/>
          </div>
        </div>
      </div>

      <!-- Left: granular breakdown by type -->
      <div class="grid-stack-item" gs-auto-position="true" gs-id="by-type" gs-w="12" gs-h="18" gs-min-w="6"
           gs-size-to-content="false">
        <div class="grid-stack-item-content">
          <div class="tile tile--flush inference-card gs-chart gs-fixed">
            <div class="tile-head tile-head--start inference-card-head">
              <div class="inference-head-text">
                <div class="chart-title">{{ t('stats.usage.by_type') }}</div>
                <div class="inference-sub">{{ t('stats.usage.by_type.subtitle') }}</div>
              </div>
            </div>
            <div class="tile-body inference-card-body">
              <template v-if="typeRows.length">
                <div class="pie-body">
                  <DonutChart class="pie-chart" :slices="pieSlices.map(slice => ({...slice, color: colorValue(slice.color)}))"
                              :center-value="String(totalEntries)" :center-label="t('stats.usage.pie.total')"/>
                  <div class="pie-legend">
                    <div v-for="slice in pieSlices" :key="slice.kind" class="pie-legend-row">
                      <span class="legend-swatch" :style="{ background: slice.color }"></span>
                      <span class="name">{{ slice.label }}</span>
                      <span class="share">{{ slice.value }} <span class="pct">· {{ shareLabel(slice.value, totalEntries) }}</span></span>
                    </div>
                  </div>
                </div>
              </template>
              <div v-else class="inference-sub">{{ t('stats.usage.by_type.none') }}</div>
            </div>
            <GridGrip/>
          </div>
        </div>
      </div>

      <!-- Right: weighting by top categories -->
      <div class="grid-stack-item" gs-auto-position="true" gs-id="by-category" gs-w="8" gs-h="8" gs-min-w="6">
        <div class="grid-stack-item-content">
          <div class="tile tile--flush inference-card">
            <div class="tile-head tile-head--start inference-card-head">
              <div class="inference-head-text">
                <div class="chart-title">{{ t('stats.usage.by_category') }}</div>
                <div class="inference-sub">{{ t('stats.usage.by_category.subtitle') }}</div>
              </div>
            </div>
            <div class="tile-body inference-card-body">
              <template v-if="usage.top_categories.length">
                <div class="category-list">
                  <div v-for="(row, index) in usage.top_categories" :key="row.category + row.type" class="type-bar-row">
                    <div class="type-bar-head">
                      <span :data-tip="row.category" class="name tip">{{ row.category }}</span>
                      <span class="share">{{ row.count }} <span class="pct">· {{ typeLabel(row.type) }}</span></span>
                    </div>
                    <div class="type-bar">
                      <span
                          :style="{ width: Math.max(2, percent(row.count, maxCategoryCount)) + '%', background: categoryColor(index) }"></span>
                    </div>
                  </div>
                </div>
              </template>
              <div v-else class="inference-sub">{{ t('stats.usage.by_category.none') }}</div>
              <div v-if="usage.uncategorised" class="type-bar-row uncategorised">
                <div class="type-bar-head">
                  <span class="name">{{ t('stats.usage.uncategorised') }}</span>
                  <span class="share">{{ usage.uncategorised }}</span>
                </div>
              </div>
            </div>
            <GridGrip/>
          </div>
        </div>
      </div>
    </GridBoard>

    <!-- ============================================================ -->
    <!-- Dashboard 2: AI infrastructure & performance               -->
    <!-- ============================================================ -->
    <GridBoard v-else
               ref="board"
               class="stats-kpis"
               storage-key="guppi.stats.infrastructure"
               :defaults="INFRA_LAYOUT">
      <!-- --- Finance & budget (top) ------------------------------- -->
      <div class="grid-stack-item" gs-auto-position="true" gs-id="credits" gs-w="10" gs-h="8" gs-min-w="6">
        <div class="grid-stack-item-content">
          <div class="tile tile--flush inference-card credits-card">
            <div class="tile-head tile-head--start inference-card-head">
              <div class="inference-head-text">
                <div class="chart-title">{{ t('stats.credits.title') }}</div>
                <div class="inference-sub">{{ creditsLabel }}<span v-if="creditsNote"> — {{ creditsNote }}</span></div>
              </div>
              <button :disabled="creditsBusy" class="btn btn-ghost credits-refresh" @click="refreshCredits">
                {{ creditsBusy ? t('stats.credits.refreshing') : t('stats.credits.refresh') }}
              </button>
            </div>
            <div class="tile-body inference-card-body">
              <template v-if="credits.state === 'ok'">
                <div class="credits-body">
                  <div class="credit-ring">
                    <svg aria-hidden="true" viewBox="0 0 120 120">
                      <circle class="ring-track" cx="60" cy="60" pathLength="100" r="52"/>
                      <circle :class="{ low: creditsPercent !== null && creditsPercent < 10 }" :stroke-dasharray="ringDash" class="ring-value" cx="60" cy="60" pathLength="100"
                              r="52"/>
                    </svg>
                    <div class="ring-center">
                      <div :class="{ warn: creditsPercent !== null && creditsPercent < 10 }" class="ring-num">
                        {{ creditsPercent !== null ? creditsPercent + ' %' : '–' }}
                      </div>
                      <div class="ring-label">{{ t('stats.credits.ring') }}</div>
                    </div>
                  </div>
                  <div class="credits-figures">
                    <div class="credits-figure">
                      <div class="lbl">{{ t('stats.credits.remaining') }}</div>
                      <div :class="{ warn: creditsPercent !== null && creditsPercent < 10 }" class="num">
                        {{ money(credits.remaining) }}
                      </div>
                    </div>
                    <div class="credits-figure">
                      <div class="lbl">{{ t('stats.credits.used') }}</div>
                      <div class="num">{{ money(credits.used) }}</div>
                    </div>
                    <div class="credits-figure">
                      <div class="lbl">{{ t('stats.credits.total') }}</div>
                      <div class="num">{{ money(credits.total) }}</div>
                    </div>
                  </div>
                </div>
              </template>
              <div v-else class="inference-sub">{{ creditsNote || creditsLabel }}</div>
              <div v-if="creditsCheckedAt" class="credits-updated">
                {{ t('stats.credits.last', {when: dateTimeShort(creditsCheckedAt.toISOString())}) }}
              </div>
            </div>
            <GridGrip/>
          </div>
        </div>
      </div>

      <div class="grid-stack-item" gs-auto-position="true" gs-id="budget" gs-w="10" gs-h="8" gs-min-w="6">
        <div class="grid-stack-item-content">
          <div class="tile tile--flush inference-card budget-card">
            <div class="tile-head tile-head--start inference-card-head">
              <div class="inference-head-text">
                <div class="chart-title">{{ t('stats.budget.title') }}</div>
                <div class="inference-sub">{{ t('stats.budget.subtitle') }}</div>
              </div>
            </div>
            <div class="tile-body inference-card-body">
              <div class="budget-figures">
                <div class="budget-figure" style="--tone: var(--data-3)">
                  <div class="lbl">{{ t('stats.budget.month') }}</div>
                  <div class="num">{{ money(budget.month_cost) }}</div>
                  <div class="stat-note">{{ t('stats.budget.month.note', {calls: budget.month_calls || 0}) }}</div>
                </div>
                <div class="budget-figure" style="--tone: var(--data-4)">
                  <div class="lbl">{{ t('stats.budget.total') }}</div>
                  <div class="num">{{ money(budget.total_cost) }}</div>
                  <div class="stat-note">{{ t('stats.budget.total.note', {calls: budget.total_calls || 0}) }}</div>
                </div>
                <div class="budget-figure" style="--tone: var(--data-1)">
                  <div class="lbl">{{ t('stats.budget.per_call') }}</div>
                  <div class="num">{{ money(budget.cost_per_call) }}</div>
                  <div class="stat-note">{{ t('stats.budget.per_call.note') }}</div>
                </div>
                <div class="budget-figure" style="--tone: var(--data-6)">
                  <div class="lbl">{{ t('stats.budget.tokens') }}</div>
                  <div class="num">{{ numberShort(budget.total_tokens || 0) }}</div>
                  <div class="stat-note">{{ t('stats.budget.tokens.note') }}</div>
                </div>
              </div>
            </div>
            <GridGrip/>
          </div>
        </div>
      </div>

      <!-- --- Live performance (middle) ---------------------------- -->
      <div class="grid-stack-item" gs-auto-position="true" gs-id="kpi-calls" gs-w="4" gs-h="7" gs-min-w="2">
        <div class="grid-stack-item-content">
          <div class="tile tile--compact stat inference-stat" style="--tone: var(--data-1)">
            <div class="lbl">{{ t('inference.tile.calls') }}</div>
            <div class="num">{{ performance.today.calls }}</div>
            <div :data-tip="t('inference.tile.calls.note', {delta: `${performance.today.calls_delta >= 0 ? '+' : ''}${performance.today.calls_delta}`})"
                 class="stat-note tip">
              {{
                t('inference.tile.calls.note', {delta: `${performance.today.calls_delta >= 0 ? '+' : ''}${performance.today.calls_delta}`})
              }}
            </div>
            <GridGrip/>
          </div>
        </div>
      </div>

      <div class="grid-stack-item" gs-auto-position="true" gs-id="kpi-latency" gs-w="4" gs-h="7" gs-min-w="2">
        <div class="grid-stack-item-content">
          <div class="tile tile--compact stat inference-stat" style="--tone: var(--data-5)">
            <div class="lbl">{{ t('inference.tile.latency') }}</div>
            <div :class="{ warn: latencyWarn }" class="num">{{ inferenceSeconds(performance.today.avg_ms) }}</div>
            <div :data-tip="t('inference.tile.latency.note')" class="stat-note tip">{{
                t('inference.tile.latency.note')
              }}
            </div>
            <GridGrip/>
          </div>
        </div>
      </div>

      <div class="grid-stack-item" gs-auto-position="true" gs-id="kpi-throughput" gs-w="4" gs-h="7" gs-min-w="2">
        <div class="grid-stack-item-content">
          <div class="tile tile--compact stat inference-stat" style="--tone: var(--data-2)">
            <div class="lbl">{{ t('inference.tile.throughput') }}</div>
            <div class="num">{{ avgTps }}</div>
            <div :data-tip="t('inference.tile.throughput.note')" class="stat-note tip">
              {{ t('inference.tile.throughput.note') }}
            </div>
            <GridGrip/>
          </div>
        </div>
      </div>

      <div class="grid-stack-item" gs-auto-position="true" gs-id="kpi-retries" gs-w="4" gs-h="7" gs-min-w="2">
        <div class="grid-stack-item-content">
          <div class="tile tile--compact stat inference-stat" style="--tone: var(--data-7)">
            <div class="lbl">{{ t('inference.tile.retries') }}</div>
            <div :class="{ warn: performance.today.retries > 0 }" class="num">{{ performance.today.retries }}</div>
            <div :data-tip="t('inference.tile.retries.note')" class="stat-note tip">{{
                t('inference.tile.retries.note')
              }}
            </div>
            <GridGrip/>
          </div>
        </div>
      </div>

      <div class="grid-stack-item" gs-auto-position="true" gs-id="kpi-models" gs-w="4" gs-h="7" gs-min-w="2">
        <div class="grid-stack-item-content">
          <div class="tile tile--compact stat inference-stat" style="--tone: var(--data-8)">
            <div class="lbl">{{ t('inference.tile.models') }}</div>
            <div class="num">{{ performance.today.models }}</div>
            <div :data-tip="t('inference.tile.models.note')" class="stat-note tip">{{
                t('inference.tile.models.note')
              }}
            </div>
            <GridGrip/>
          </div>
        </div>
      </div>

      <!-- History: tokens and costs per day -->
      <div class="grid-stack-item" gs-auto-position="true" gs-id="tokens-chart" gs-w="12" gs-h="15" gs-min-w="6"
           gs-size-to-content="false">
        <div class="grid-stack-item-content">
          <div class="tile tile--flush inference-card gs-chart gs-fixed">
            <div class="tile-head tile-head--start inference-card-head">
              <div class="inference-head-text">
                <div class="chart-title">{{ t('stats.tokens.chart.title') }}</div>
                <div class="inference-sub">{{ t('stats.tokens.chart.window') }}</div>
              </div>
              <div class="chart-legend">
                <span class="legend-swatch" style="background: var(--data-1)"></span><span>{{
                  t('stats.tokens.input')
                }}</span>
                <span class="legend-swatch" style="background: var(--data-2)"></span><span>{{
                  t('stats.tokens.output')
                }}</span>
                <span class="legend-line" style="background: var(--data-3)"></span><span>{{
                  t('stats.tokens.cost')
                }}</span>
              </div>
            </div>
            <div class="tile-body inference-card-body">
              <div v-if="tokenHistory.length && maxDayTokens > 1" class="token-chart-plot">
                <div class="chart-y token-chart-y">
                  <span>{{ numberShort(maxDayTokens) }}</span>
                  <span>{{ numberShort(Math.round(maxDayTokens / 2)) }}</span>
                  <span>0</span>
                </div>
                <div class="chart-plot">
                  <div aria-hidden="true" class="chart-grid"><span v-for="line in 4" :key="line"></span></div>
                  <div class="bars-wrap token-bars">
                    <div v-for="row in tokenHistory" :key="row.day"
                         :data-tip="t('stats.tokens.chart.tooltip', { day: row.day, tokens: numberShort(row.prompt_tokens + row.output_tokens), cost: money(row.cost) })"
                         class="token-bar tip">
                      <span :style="{ height: outputHeight(row) + '%' }" class="out"></span>
                      <span :style="{ height: inputHeight(row) + '%' }" class="in"></span>
                    </div>
                  </div>
                  <svg aria-hidden="true" class="latency-line" preserveAspectRatio="none" viewBox="0 0 100 100">
                    <polyline :points="costPoints()" vector-effect="non-scaling-stroke"/>
                  </svg>
                </div>
              </div>

              <div v-else class="inference-sub">{{ t('stats.tokens.chart.empty') }}</div>
              <div v-if="tokenHistory.length" class="chart-labels token-labels">
                <span v-for="(row, index) in tokenHistory" :key="row.day">{{
                    index % 7 === 0 || index === tokenHistory.length - 1 ? row.day.slice(5) : ''
                  }}</span>
              </div>
            </div>
            <GridGrip/>
          </div>
        </div>
      </div>

      <!-- Requests of the last 24 hours -->
      <div class="grid-stack-item" gs-auto-position="true" gs-id="calls-chart" gs-w="8" gs-h="15" gs-min-w="6"
           gs-size-to-content="false">
        <div class="grid-stack-item-content">
          <div class="tile tile--flush inference-card gs-chart gs-fixed">
            <div class="tile-head tile-head--start inference-card-head">
              <div class="inference-head-text">
                <div class="chart-title">{{ t('inference.chart.title') }}</div>
                <div class="inference-sub">{{ t('inference.chart.window') }}</div>
              </div>
              <div class="chart-legend">
                <span class="legend-swatch"
                      style="background: var(--data-1)"></span><span>{{ t('inference.chart.calls_legend') }}</span>
                <span class="legend-line"
                      style="background: var(--data-5)"></span><span>{{ t('inference.chart.latency_legend') }}</span>
              </div>
            </div>
            <div class="tile-body inference-card-body">
              <div class="chart-body calls-chart-body">
                <div class="chart-y">
                  <span v-for="(tick, index) in callTicks" :key="index">{{ tick }}</span>
                </div>
                <div class="chart-plot">
                  <div aria-hidden="true" class="chart-grid"><span v-for="line in 4" :key="line"></span></div>
                  <div class="bars-wrap">
                    <div v-for="(row, index) in performance.hourly" :key="row.hour" :class="{ now: index === performance.hourly.length - 1 }"
                         :style="{ height: Math.max(1, row.calls / maxCalls * 100) + '%' }"
                         :data-tip="t('inference.chart.tooltip', { hour: row.hour, calls: row.calls, latency: inferenceSeconds(row.avg_ms) })"
                         class="bar tip"></div>
                  </div>
                  <svg aria-hidden="true" class="latency-line" preserveAspectRatio="none" viewBox="0 0 100 100">
                    <polyline :points="latencyPoints" vector-effect="non-scaling-stroke"/>
                  </svg>
                </div>
              </div>
              <div class="chart-labels">
                <span v-for="(row, index) in performance.hourly" :key="row.hour">{{
                    index % 6 === 0 || index === performance.hourly.length - 1 ? row.hour.slice(11, 13) : ''
                  }}</span>
              </div>
            </div>
            <GridGrip/>
          </div>
        </div>
      </div>

      <!-- --- Model matrix & history (bottom) ---------------------- -->
      <div class="grid-stack-item" gs-auto-position="true" gs-id="model-matrix" gs-w="20" gs-min-w="10">
        <div class="grid-stack-item-content">
          <div class="tile tile--flush inference-card">
            <div class="tile-head tile-head--start inference-card-head">
              <div class="inference-head-text">
                <div class="chart-title">{{ t('stats.models.title') }}</div>
                <div class="inference-sub">{{ t('stats.models.subtitle') }}</div>
              </div>
            </div>
            <div class="tile-body inference-card-body table-wrap">
              <table class="list model-matrix">
                <thead>
                <tr>
                  <th>{{ t('stats.tokens.models.col.model') }}</th>
                  <th class="num">{{ t('stats.tokens.models.col.calls') }}</th>
                  <th class="num">{{ t('stats.tokens.models.col.tokens') }}</th>
                  <th class="num">{{ t('stats.tokens.models.col.input') }}</th>
                  <th class="num">{{ t('stats.tokens.models.col.output') }}</th>
                  <th class="num">{{ t('stats.tokens.models.col.cost') }}</th>
                  <th class="num">{{ t('inference.avg_duration') }}</th>
                  <th class="num">{{ t('inference.throughput') }}</th>
                  <th class="num">{{ t('stats.models.col.retries') }}</th>
                </tr>
                </thead>
                <tbody>
                <tr v-for="(row, index) in models" :key="row.model">
                  <td class="model-cell">
                    <div class="model-name">
                      <span :style="{ background: modelColor(index) }" class="model-dot"></span>
                      <span :data-tip="row.model" class="tip">{{ row.display }}</span>
                    </div>
                    <div :data-tip="row.features.join(', ')" class="features tip">{{ row.provider }} ·
                      {{ row.features.slice(0, 2).join(', ') }}
                    </div>
                  </td>
                  <td class="num-cell">{{ row.calls }}</td>
                  <td class="num-cell">
                    <div>{{ numberShort(row.total_tokens) }}</div>
                    <div class="mini-bar"><span
                        :style="{ width: Math.max(2, Math.round(row.total_tokens / maxModelTokens * 100)) + '%', background: modelColor(index) }"></span>
                    </div>
                  </td>
                  <td class="num-cell">{{ numberShort(row.prompt_tokens) }}</td>
                  <td class="num-cell">{{ numberShort(row.output_tokens) }}</td>
                  <td class="num-cell">{{ costLabel(row) }}</td>
                  <td class="num-cell">
                    <div>{{ inferenceSeconds(row.avg_ms) }}</div>
                    <div class="mini-bar"><span
                        :style="{ width: Math.max(2, Math.round(row.avg_ms / maxModelDuration * 100)) + '%' }"></span></div>
                  </td>
                  <td class="num-cell">
                    <div>{{ row.tokens_per_second ? Math.round(row.tokens_per_second) : '–' }}</div>
                    <div class="mini-bar tps"><span
                        :style="{ width: Math.max(2, Math.round((row.tokens_per_second || 0) / maxModelThroughput * 100)) + '%' }"></span>
                    </div>
                  </td>
                  <td class="num-cell">
                    <span :class="{ warn: row.retries > 0 }" class="retry-value">{{ row.retries }}</span>
                    <span v-if="row.calls" class="retry-rate">{{ Math.round(row.retry_rate * 100) }} %</span>
                  </td>
                </tr>
                <tr v-if="!models.length">
                  <td class="inference-sub" colspan="9">{{ t('stats.tokens.models.empty') }}</td>
                </tr>
                </tbody>
              </table>
            </div>
            <GridGrip/>
          </div>
        </div>
      </div>

      <!-- Recent calls -->
      <div class="grid-stack-item" gs-auto-position="true" gs-id="recent" gs-w="12" gs-min-w="6">
        <div class="grid-stack-item-content">
          <div class="tile tile--flush inference-card inference-recent">
            <div class="tile-head tile-head--start inference-card-head">
              <div class="chart-title">{{ t('inference.recent') }}</div>
              <div class="inference-live"><span class="model-dot"></span>{{ t('inference.recent.live') }}</div>
            </div>
            <div class="tile-body inference-card-body">
              <div class="recent-head"><span>{{ t('inference.time') }}</span><span>{{
                  t('inference.feature')
                }}</span><span>{{ t('inference.model') }}</span><span>{{ t('inference.status') }}</span><span class="num">{{
                  t('inference.avg_duration')
                }}</span></div>
              <div class="recent-list">
                <div v-for="row in recent.slice(0,12)" :key="row.created_at + row.feature" class="recent-row">
                  <span class="time">{{ dateTimeShort(row.created_at) }}</span>
                  <span :data-tip="row.feature" class="feature tip">{{ row.feature }}</span>
                  <span :data-tip="row.model" class="model tip">{{ row.model }}</span>
                  <span :class="{ retry: row.validation_retries }" :data-tip="recentStatus(row)"
                        class="call-status tip"></span>
                  <span :class="row.validation_retries ? 'retry' : 'ok'" :data-tip="recentStatus(row)"
                        class="duration tip">{{ inferenceSeconds(row.duration_ms) }}</span>
                </div>
              </div>
            </div>
            <GridGrip/>
          </div>
        </div>
      </div>

      <!-- Hardware: compact at the edge -->
      <div class="grid-stack-item" gs-auto-position="true" gs-id="memory" gs-w="8" gs-h="6" gs-min-w="5">
        <div class="grid-stack-item-content">
          <div class="tile tile--flush inference-card inference-memory-card">
            <div class="tile-head tile-head--start inference-card-head">
              <div class="inference-head-text">
                <div class="chart-title">{{ t('inference.memory') }}</div>
                <div class="inference-sub">{{
                    data.gpu ? t('inference.memory.gpu', {
                      name: data.gpu.name,
                      vram: formatSize(data.gpu.vram)
                    }) : t('inference.memory.no_gpu')
                  }}
                </div>
              </div>
            </div>
            <div class="tile-body inference-card-body">
              <template v-if="memoryRows.length">
                <div v-for="row in memoryRows" :key="row.name" class="memory-row-block">
                  <div class="memory-row-head">
                    <span :data-tip="row.name" class="name tip">{{ row.name }}</span>
                    <span :class="{ bad: row.on_cpu }" class="share">{{
                        t('inference.memory.share', {share: Math.round(row.gpu_share * 100)})
                      }}</span>
                  </div>
                  <div class="memory-bar"><span :class="{ bad: row.on_cpu }"
                                                :style="{ width: Math.max(1, Math.round(row.gpu_share * 100)) + '%', background: row.on_cpu ? '' : row.color }"></span>
                  </div>
                  <div class="memory-size">{{
                      t('inference.memory.size', {
                        vram: formatSize(row.size_vram),
                        size: formatSize(row.size),
                        context: row.context || '–'
                      })
                    }}
                  </div>
                  <div v-if="row.on_cpu" class="memory-warning">{{ t('inference.memory.cpu') }}</div>
                </div>
              </template>
              <div v-else class="inference-sub">{{ t('inference.memory.none') }}</div>
            </div>
            <GridGrip/>
          </div>
        </div>
      </div>
    </GridBoard>
  </div>
</template>
