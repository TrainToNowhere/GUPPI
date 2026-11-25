<script setup>
import {computed} from 'vue'
import {t} from '../../store'
import {dateTimeShort} from '../../format'
import {cost, costPrecise, num, perSecond, rate, seconds} from '../../statsFormat'
import {ICON_SIZE} from '../../icons'
import {useBucketChart} from '../../composables/useBucketChart'
import Icon from '../ui/Icon.vue'
import StatCard from './StatCard.vue'
import StatKpi from './StatKpi.vue'
import StatBarChart from './StatBarChart.vue'

// Tab "KI-Nutzung": what the models did and cost in the period. Costs are the
// exact `cost_usd` of OpenRouter or unknown (a dash); nothing is estimated.
const props = defineProps({
  ai: {type: Object, required: true},
  period: {type: String, required: true},
  creditsBusy: {type: Boolean, default: false},
})
const emit = defineEmits(['refresh-credits'])

const DATA_COLORS = 11

const kpis = computed(() => props.ai.kpis)
const credits = computed(() => props.ai.credits)
const tokens = computed(() => kpis.value.prompt_tokens + kpis.value.output_tokens)
const perCall = computed(() => (kpis.value.calls ? tokens.value / kpis.value.calls : null))
const hasCalls = computed(() => kpis.value.calls > 0)
const {buckets, labels, grid, dense} = useBucketChart(props, 'ai')

// The line in each tile: the same figure per bucket. The tooltip names the
// bucket by its full label, also where the axis below the charts leaves it out.
function trend(key, format) {
  return buckets.value.map((bucket) => ({
    value: bucket[key] ?? null,
    tip: t('stats.ai.trend.tip', {label: bucket.label, value: format(bucket[key] ?? null)}),
  }))
}
const trends = computed(() => ({
  cost: trend('cost', cost),
  calls: trend('calls', (value) => num(value)),
  tokens: trend('tokens', (value) => num(value)),
  time: trend('avg_ms', seconds),
}))

// A model keeps its color across the legend, the bars and the table.
const colors = computed(() => Object.fromEntries(
    props.ai.models.map((row, index) => [row.model, `var(--data-${(index % DATA_COLORS) + 1})`])))
const bars = computed(() => {
  const totals = buckets.value.map((b) => Object.values(b.by_model).reduce((sum, n) => sum + n, 0))
  const peak = Math.max(1, ...totals)
  return buckets.value.map((bucket, index) => ({
    key: bucket.start,
    total: totals[index],
    height: totals[index] / peak,
    parts: props.ai.models
        .filter((row) => bucket.by_model[row.model])
        .map((row) => ({model: row.model, calls: bucket.by_model[row.model]})),
    tip: Object.entries(bucket.by_model).map(([model, calls]) => `${model}: ${num(calls)}`).join(' · '),
  }))
})

// Cost per bucket, stacked by model like the requests above; only known costs.
const costBars = computed(() => {
  const totals = buckets.value.map((b) => Object.values(b.cost_by_model || {}).reduce((sum, n) => sum + n, 0))
  const peak = Math.max(...totals, 0) || 1
  return buckets.value.map((bucket, index) => {
    const spent = bucket.cost_by_model || {}
    return {
      key: bucket.start,
      total: totals[index],
      height: totals[index] / peak,
      parts: props.ai.models
          .filter((row) => spent[row.model])
          .map((row) => ({model: row.model, cost: spent[row.model]})),
      tip: Object.entries(spent).map(([model, value]) => `${model}: ${costPrecise(value)}`).join(' · '),
    }
  })
})
const hasCosts = computed(() => props.ai.costs.length > 0)

// One bar per request with a known cost, oldest first; its height is the cost.
const callBars = computed(() => {
  const peak = Math.max(...props.ai.costs.map((c) => c.cost), 0) || 1
  return props.ai.costs.map((row, index) => ({
    key: index,
    model: row.model,
    height: row.cost / peak,
    tip: `${dateTimeShort(row.at)} · ${featureLabel(row.feature)} · ${row.model} · ${costPrecise(row.cost)}`,
  }))
})
const callGrid = computed(() => ({'--buckets': Math.max(1, callBars.value.length)}))

// " · pp 512 · tg 15,6" where the phases were measured (Ollama, colibri);
// nothing where they were not, rather than two dashes on every cloud row.
function phases(row) {
  if (row.prompt_per_s == null && row.generation_per_s == null) return ''
  return ` · ${t('stats.ai.phases', {pp: rate(row.prompt_per_s), tg: rate(row.generation_per_s)})}`
}

function featureLabel(feature) {
  const key = `stats.feature.${feature}`
  const text = t(key)
  return text === key ? feature : text
}

function featureColor(index) {
  return `var(--data-${(index % DATA_COLORS) + 1})`
}

// The balance lives in the line below the cost; without a key the line keeps
// saying where the costs come from.
function creditsText() {
  if (!credits.value) return t('stats.ai.cost.sub')
  const state = credits.value.state
  if (state === 'ok') {
    return credits.value.remaining === null
        ? t('stats.credits.unknown')
        : t('stats.credits.line', {value: cost(credits.value.remaining)})
  }
  if (state === 'error') return credits.value.error || t('stats.credits.state.error')
  return t('stats.credits.state.off')
}
</script>

<template>
  <div class="stat-kpis">
    <StatKpi :label="t('stats.ai.cost')" :sub="creditsText()" :trend="trends.cost" :value="cost(kpis.cost)">
      <template v-if="credits" #action>
        <button :aria-label="creditsBusy ? t('stats.credits.refreshing') : t('stats.credits.refresh')"
                :data-tip="creditsBusy ? t('stats.credits.refreshing') : t('stats.credits.refresh')"
                :disabled="creditsBusy" class="icon-btn icon-btn--row stat-kpi-action tip" type="button"
                @click="emit('refresh-credits')">
          <Icon :class="{'spin': creditsBusy}" :size="ICON_SIZE.button" name="refresh"/>
        </button>
      </template>
    </StatKpi>
    <StatKpi :label="t('stats.ai.calls')"
             :sub="`${t('stats.ai.calls.sub', {count: num(props.ai.models.length)})} · ${t('stats.ai.calls.retries', {count: num(kpis.retries)})}`"
             :trend="trends.calls" :value="num(kpis.calls)"/>
    <StatKpi :label="t('stats.ai.tokens')"
             :sub="t('stats.ai.tokens.sub', {in: num(kpis.prompt_tokens), out: num(kpis.output_tokens)})"
             :trend="trends.tokens" :value="num(tokens)"/>
    <StatKpi :label="t('stats.ai.avg')" :sub="t('stats.ai.avg.sub', {tokens: num(perCall, 0)})"
             :trend="trends.time" :value="seconds(kpis.avg_ms)"/>
  </div>

  <div class="stat-grid">
    <StatCard :empty="hasCalls ? '' : t('stats.empty.ai')" :title="t('stats.ai.by_model')" class="stat-card--fixed"
              icon="stats" wide>
      <template #head>
        <span v-for="row in props.ai.models" :key="row.model" class="stat-legend">
          <i :style="{background: colors[row.model]}" class="stat-swatch"/>{{ row.model }}
        </span>
      </template>
      <StatBarChart :dense="dense" :grid="grid" :labels="labels" variant="ai">
        <div v-for="bar in bars" :key="bar.key" :data-tip="bar.tip" class="stat-bar-single tip">
          <span class="stat-bar-value">{{ !dense && bar.total ? num(bar.total) : '' }}</span>
          <div :style="{'--p': bar.height}" class="stat-stack">
            <i v-for="part in bar.parts" :key="part.model"
               :style="{flex: `${part.calls} 0 0`, background: colors[part.model]}"/>
          </div>
        </div>
      </StatBarChart>
    </StatCard>

    <StatCard :empty="hasCalls ? '' : t('stats.empty.ai')" :title="t('stats.ai.features')" class="stat-card--fixed"
              icon="ai">
      <div class="stat-body stat-body--scroll">
        <div class="stat-split">
          <i v-for="(row, index) in props.ai.features" :key="row.feature"
             :style="{flex: `${row.calls} 0 0`, background: featureColor(index)}"
             :data-tip="featureLabel(row.feature)" class="stat-split-part tip"/>
        </div>
        <div v-for="(row, index) in props.ai.features" :key="row.feature" class="stat-feature">
          <span class="stat-name"><i :style="{background: featureColor(index)}"
                                     class="stat-dot"/>{{ featureLabel(row.feature) }}</span>
          <span class="stat-muted stat-num">{{ num(row.calls) }}</span>
          <span class="stat-strong stat-num stat-feature-cost">{{ cost(row.cost) }}</span>
          <span :data-tip="t('stats.ai.tps.tip')" class="stat-muted stat-feature-detail tip">{{
              t('stats.ai.features.detail', {
                in: num(row.prompt_tokens), out: num(row.output_tokens), time: seconds(row.avg_ms),
                tps: perSecond(row.tokens_per_s)
              })
            }}{{ phases(row) }}</span>
        </div>
      </div>
    </StatCard>

    <StatCard :empty="hasCosts ? '' : t('stats.empty.cost')" :title="t('stats.ai.cost_per_call')" icon="ai" wide>
      <div class="stat-chart stat-chart--scroll">
        <div :style="callGrid" class="stat-bars stat-bars--ai stat-bars--calls">
          <div v-for="bar in callBars" :key="bar.key" :data-tip="bar.tip" class="stat-bar-single tip">
            <div :style="{'--p': bar.height}" class="stat-stack">
              <i :style="{flex: '1 0 0', background: colors[bar.model]}"/>
            </div>
          </div>
        </div>
      </div>
      <div v-if="props.ai.costs_truncated" class="muted">{{ t('stats.ai.cost_truncated') }}</div>
    </StatCard>

    <StatCard :empty="hasCosts ? '' : t('stats.empty.cost')" :title="t('stats.ai.cost_by_period')" icon="stats">
      <StatBarChart :dense="dense" :grid="grid" :labels="labels" variant="ai">
        <div v-for="bar in costBars" :key="bar.key" :data-tip="bar.tip" class="stat-bar-single tip">
          <span class="stat-bar-value">{{ !dense && bar.total ? cost(bar.total) : '' }}</span>
          <div :style="{'--p': bar.height}" class="stat-stack">
            <i v-for="part in bar.parts" :key="part.model"
               :style="{flex: `${part.cost} 0 0`, background: colors[part.model]}"/>
          </div>
        </div>
      </StatBarChart>
    </StatCard>

    <StatCard :empty="hasCalls ? '' : t('stats.empty.ai')" :title="t('stats.ai.models')" icon="entries" wide>
      <div class="stat-scroll-x">
        <div class="stat-table stat-table--models">
          <span class="stat-th">{{ t('stats.ai.models.model') }}</span>
          <span class="stat-th stat-num">{{ t('stats.ai.models.calls') }}</span>
          <span class="stat-th stat-num">{{ t('stats.ai.models.in') }}</span>
          <span class="stat-th stat-num">{{ t('stats.ai.models.out') }}</span>
          <span class="stat-th stat-num">{{ t('stats.ai.models.time') }}</span>
          <span :data-tip="t('stats.ai.tps.tip')" class="stat-th stat-num tip">{{ t('stats.ai.models.tps') }}</span>
          <span :data-tip="t('stats.ai.pp.tip')" class="stat-th stat-num tip">{{ t('stats.ai.models.pp') }}</span>
          <span :data-tip="t('stats.ai.tg.tip')" class="stat-th stat-num tip">{{ t('stats.ai.models.tg') }}</span>
          <span class="stat-th stat-num">{{ t('stats.ai.models.cost') }}</span>
          <span class="stat-th">{{ t('stats.ai.models.share') }}</span>
          <template v-for="row in props.ai.models" :key="row.model">
            <span class="stat-td stat-name"><i :style="{background: colors[row.model]}" class="stat-dot"/><span
                class="stat-ellipsis truncate">{{ row.model }}</span></span>
            <span class="stat-td stat-num">{{ num(row.calls) }}</span>
            <span class="stat-td stat-num stat-muted">{{ num(row.prompt_tokens) }}</span>
            <span class="stat-td stat-num stat-muted">{{ num(row.output_tokens) }}</span>
            <span class="stat-td stat-num stat-muted">{{ seconds(row.avg_ms) }}</span>
            <span class="stat-td stat-num stat-muted">{{ num(row.tokens_per_s, 1) }}</span>
            <span class="stat-td stat-num stat-muted">{{ rate(row.prompt_per_s) }}</span>
            <span class="stat-td stat-num stat-muted">{{ rate(row.generation_per_s) }}</span>
            <span class="stat-td stat-num stat-strong">{{ cost(row.cost) }}</span>
            <span class="stat-td stat-share">
              <span class="stat-share-track"><i
                  :style="{width: `${row.share * 100}%`, background: colors[row.model]}"/></span>
              <span class="stat-muted stat-share-value">{{ num(row.share * 100) }} %</span>
            </span>
          </template>
        </div>
      </div>
    </StatCard>

    <StatCard :empty="props.ai.recent.length ? '' : t('stats.empty.ai')" :title="t('stats.ai.recent')" icon="clock">
      <div class="stat-rows">
        <div v-for="(row, index) in props.ai.recent" :key="index" class="stat-row stat-row--recent">
          <span class="stat-time">{{ dateTimeShort(row.at) }}</span>
          <span class="stat-recent-text">
            <span class="stat-ellipsis truncate">{{ featureLabel(row.feature) }}</span>
            <span class="stat-muted stat-ellipsis truncate">
              <i :style="{background: colors[row.model]}" class="stat-dot"/>{{
                row.model
              }} · {{
                t('stats.ai.recent.detail', {
                  in: num(row.prompt_tokens), out: num(row.output_tokens), time: seconds(row.duration_ms),
                  tps: perSecond(row.tokens_per_s)
                })
              }}{{ phases(row) }}
            </span>
          </span>
          <span class="stat-strong">{{ cost(row.cost) }}</span>
        </div>
      </div>
    </StatCard>
  </div>
</template>
