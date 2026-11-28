<script setup>
import {computed} from 'vue'
import {t} from '../../store'
import {openEditor} from '../../editor'
import {typeClass, typeIcon} from '../../nav'
import {dateTimeShort} from '../../format'
import {change, days, num, trend} from '../../statsFormat'
import {ICON_SIZE} from '../../icons'
import {useBucketChart} from '../../composables/useBucketChart'
import Icon from '../ui/Icon.vue'
import StatCard from './StatCard.vue'
import StatKpi from './StatKpi.vue'
import StatBarChart from './StatBarChart.vue'
import ActivityHeatmap from './ActivityHeatmap.vue'

// Tab "Einträge": what the user did with their entries in the period.
const props = defineProps({
  entries: {type: Object, required: true},
  period: {type: String, required: true},
})

const LOG_KINDS = ['changed', 'sync_mail', 'sync_ics', 'sync_atlassian']

const kpis = computed(() => props.entries.kpis)
const {buckets, labels, grid, dense} = useBucketChart(props, 'entries')
// The line in each tile: the same figure per bucket.
const trends = computed(() => ({
  created: trend(buckets.value, 'created', (value) => num(value)),
  closed: trend(buckets.value, 'closed', (value) => num(value)),
  lead: trend(buckets.value, 'lead_days', days),
  overdue: trend(buckets.value, 'overdue', (value) => num(value)),
}))

const createdSub = computed(() => {
  if (props.period === 'year') return t('stats.entries.created.year')
  const delta = change(kpis.value.created, kpis.value.created_prev)
  return delta === null ? t('stats.entries.created.noprev') : t('stats.entries.created.delta', {percent: delta})
})

const hasData = computed(() => props.entries.types.some((row) => row.total > 0)
    || buckets.value.some((b) => b.created || b.closed) || props.entries.log.length > 0)
const peakFlow = computed(() => Math.max(1, ...buckets.value.flatMap((b) => [b.created, b.closed])))
const peakOverdue = computed(() => Math.max(1, ...buckets.value.map((b) => b.overdue)))
const hasOverdue = computed(() => buckets.value.some((b) => b.overdue > 0))
// What became of what was meant: per bucket the closable entries captured
// then, stacked by their fate since.
const fate = computed(() => props.entries.fate || {buckets: [], kept: null})
const peakFate = computed(() => Math.max(1, ...fate.value.buckets.map((b) => b.done + b.open + b.let_go)))
const hasFate = computed(() => fate.value.buckets.some((b) => b.done + b.open + b.let_go > 0))
const FATES = ['done', 'open', 'let_go']

function fateTip(bucket) {
  return t('stats.fate.tip', {done: bucket.done, open: bucket.open, let_go: bucket.let_go})
}

// Time bound in appointments per bucket (series expanded, all-day left out).
const time = computed(() => props.entries.appointment_hours || [])
const peakTime = computed(() => Math.max(1, ...time.value.map((b) => b.hours)))
const hasTime = computed(() => time.value.some((b) => b.hours > 0))
const totalTime = computed(() => time.value.reduce((sum, b) => sum + b.hours, 0))

function hours(value) {
  return t('stats.time.hours', {value: num(value, value % 1 ? 1 : 0)})
}

const typeRows = computed(() => props.entries.types.filter((row) => row.total > 0))
const hasHeat = computed(() => props.entries.heatmap.some((day) => day.count > 0))

function typeLabel(type) {
  return t(`item.type.${type}`)
}

function logLabel(kind) {
  return LOG_KINDS.includes(kind) ? t(`stats.log.${kind}`) : kind
}

// A title that already starts with the kind label stands alone.
function repeatsLabel(row) {
  return (row.title || '').toLowerCase().startsWith(logLabel(row.kind).toLowerCase())
}
</script>

<template>
  <div class="stat-kpis">
    <StatKpi :label="t('stats.entries.created')" :sub="createdSub" :trend="trends.created"
             :value="num(kpis.created)"/>
    <StatKpi :label="t('stats.entries.closed')" :sub="t('stats.entries.closed.sub')" :trend="trends.closed"
             :value="num(kpis.closed)"/>
    <StatKpi :label="t('stats.entries.lead')" :sub="t('stats.entries.lead.sub')" :trend="trends.lead"
             :value="days(kpis.lead_days)"/>
    <StatKpi :label="t('stats.entries.overdue')" :sub="t('stats.entries.overdue.sub', {open: num(kpis.open)})"
             :trend="trends.overdue" :value="num(kpis.overdue)" danger/>
  </div>

  <div class="stat-grid">
    <StatCard :empty="hasData ? '' : t('stats.empty.entries')" :title="t('stats.entries.flow')" icon="stats" wide>
      <template #head>
        <span class="stat-legend"><i class="stat-swatch stat-swatch--bar"/>{{ t('stats.entries.flow.created') }}</span>
        <span class="stat-legend"><i class="stat-swatch stat-swatch--accent"/>{{
            t('stats.entries.flow.closed')
          }}</span>
      </template>
      <StatBarChart :dense="dense" :grid="grid" :labels="labels" variant="flow">
        <div v-for="bucket in buckets" :key="bucket.start" class="stat-bar-pair">
          <i :style="{'--p': bucket.created / peakFlow}"
             :data-tip="t('stats.entries.flow.created.tip', {count: bucket.created})"
             class="stat-bar stat-bar--created tip"/>
          <i :style="{'--p': bucket.closed / peakFlow}"
             :data-tip="t('stats.entries.flow.closed.tip', {count: bucket.closed})"
             class="stat-bar stat-bar--closed tip"/>
        </div>
      </StatBarChart>
    </StatCard>

    <StatCard :empty="hasOverdue ? '' : t('stats.empty.overdue')" :title="t('stats.entries.overdue.trend')" danger
              icon="warning">
      <StatBarChart :dense="dense" :grid="grid" :labels="labels" variant="overdue">
        <div v-for="(bucket, index) in buckets" :key="bucket.start" class="stat-bar-single">
          <span :class="{'stat-bar-value--danger': index === buckets.length - 1}" class="stat-bar-value">
            {{ !dense || index === buckets.length - 1 ? bucket.overdue : '' }}
          </span>
          <i :class="{'stat-bar--danger': index === buckets.length - 1}"
             :style="{'--p': bucket.overdue / peakOverdue}"
             :data-tip="t('stats.entries.overdue.tip', {count: bucket.overdue})"
             class="stat-bar stat-bar--overdue tip"/>
        </div>
      </StatBarChart>
    </StatCard>

    <StatCard :empty="hasFate ? '' : t('stats.empty.fate')" :title="t('stats.fate')" icon="checkbox" wide>
      <template #head>
        <span v-for="key in FATES" :key="key" class="stat-legend"><i :class="`stat-fate--${key}`"
                                                                     class="stat-swatch"/>{{
            t(`stats.fate.${key}`)
          }}</span>
        <span v-if="fate.kept !== null" class="stat-legend stat-strong">{{
            t('stats.fate.kept', {percent: num(fate.kept * 100)})
          }}</span>
      </template>
      <StatBarChart :dense="dense" :grid="grid" :labels="labels" variant="fate">
        <div v-for="bucket in fate.buckets" :key="bucket.start" :data-tip="fateTip(bucket)" class="stat-fate tip">
          <i v-for="key in FATES" :key="key" :class="`stat-fate--${key}`"
             :style="{'--p': bucket[key] / peakFate}" class="stat-fate-part"/>
        </div>
      </StatBarChart>
    </StatCard>

    <StatCard :empty="hasTime ? '' : t('stats.empty.time')" :title="t('stats.time')" icon="calendar">
      <template #head>
        <span v-if="hasTime" class="stat-legend stat-strong">{{
            t('stats.time.total', {value: hours(totalTime)})
          }}</span>
      </template>
      <StatBarChart :dense="dense" :grid="grid" :labels="labels" variant="time">
        <div v-for="(bucket, index) in time" :key="bucket.start" class="stat-bar-single">
          <span class="stat-bar-value">{{
              !dense || index === time.length - 1 ? (bucket.hours ? num(bucket.hours, 0) : '') : ''
            }}</span>
          <i :data-tip="hours(bucket.hours)" :style="{'--p': bucket.hours / peakTime}"
             class="stat-bar stat-bar--time tip"/>
        </div>
      </StatBarChart>
    </StatCard>

    <StatCard :empty="typeRows.length ? '' : t('stats.empty.types')" :title="t('stats.entries.types')" icon="entries">
      <div class="stat-body">
        <div class="stat-split">
          <i v-for="row in typeRows" :key="row.type" :class="`stat-type--${typeClass(row.type)}`"
             :style="{flex: `${row.total} 0 0`}"
             :data-tip="typeLabel(row.type)" class="stat-split-part tip"/>
        </div>
        <div class="stat-table stat-table--types">
          <span class="stat-th">{{ t('stats.entries.types.type') }}</span>
          <span class="stat-th stat-num">{{ t('stats.entries.types.total') }}</span>
          <span class="stat-th stat-num">{{ t('stats.entries.types.open') }}</span>
          <span class="stat-th stat-num">{{ t('stats.entries.types.lead') }}</span>
          <template v-for="row in props.entries.types" :key="row.type">
            <span class="stat-td stat-name"><i :class="`stat-type--${typeClass(row.type)}`"
                                               class="stat-dot"/>{{ typeLabel(row.type) }}</span>
            <span class="stat-td stat-num">{{ num(row.total) }}</span>
            <span class="stat-td stat-num stat-muted">{{ num(row.open) }}</span>
            <span class="stat-td stat-num stat-strong">{{ days(row.lead_days) }}</span>
          </template>
        </div>
      </div>
    </StatCard>

    <StatCard :empty="hasHeat ? '' : t('stats.empty.heatmap')" :title="t('stats.entries.heatmap')" icon="calendar">
      <ActivityHeatmap :days="props.entries.heatmap"/>
    </StatCard>

    <StatCard :empty="props.entries.log.length ? '' : t('stats.empty.log')" :title="t('stats.entries.log')"
              icon="clock">
      <div class="stat-rows">
        <component :is="row.item_id ? 'button' : 'div'" v-for="(row, index) in props.entries.log" :key="index"
                   :class="{'stat-row--link': row.item_id}" :type="row.item_id ? 'button' : null"
                   class="stat-row stat-row--log" @click="row.item_id && openEditor({id: row.item_id})">
          <span class="stat-time">{{ dateTimeShort(row.at) }}</span>
          <span :class="row.type ? `stat-type--${typeClass(row.type)}` : ''" class="stat-log-icon">
            <Icon :name="typeIcon(row.type, 'history')" :size="ICON_SIZE.row"/>
          </span>
          <span class="stat-ellipsis truncate">
            <template v-if="repeatsLabel(row)"><strong>{{ row.title }}</strong></template>
            <template v-else><strong>{{ logLabel(row.kind) }}</strong> · {{ row.title }}</template>
          </span>
        </component>
      </div>
    </StatCard>
  </div>
</template>
