<script setup>
import {computed} from 'vue'
import {openEditor, t} from '../../store'
import {dateTimeShort} from '../../format'
import {bucketLabels, change, days, num} from '../../stats-format'
import Icon from '../Icon.vue'
import StatCard from './StatCard.vue'
import StatKpi from './StatKpi.vue'
import BarAxis from './BarAxis.vue'
import ActivityHeatmap from './ActivityHeatmap.vue'

// Tab "Einträge": what the user did with their entries in the period.
const props = defineProps({
  entries: {type: Object, required: true},
  period: {type: String, required: true},
})

const TYPE_ICONS = {
  TASK: 'tasks',
  NOTE: 'wiki',
  IDEA: 'ideas',
  GOAL: 'goals',
  APPOINTMENT: 'appointments',
  SHOPPING_ITEM: 'shopping',
}
const LOG_KINDS = ['changed', 'sync_mail', 'sync_ics', 'sync_atlassian']

const kpis = computed(() => props.entries.kpis)
const buckets = computed(() => props.entries.buckets)
const labels = computed(() => bucketLabels(buckets.value, props.period))
const grid = computed(() => ({'--buckets': buckets.value.length}))
const dense = computed(() => buckets.value.length > 20)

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
const typeTotal = computed(() => props.entries.types.reduce((sum, row) => sum + row.total, 0))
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
    <StatKpi :label="t('stats.entries.created')" :sub="createdSub" :value="num(kpis.created)"/>
    <StatKpi :label="t('stats.entries.closed')" :sub="t('stats.entries.closed.sub')" :value="num(kpis.closed)"/>
    <StatKpi :label="t('stats.entries.lead')" :sub="t('stats.entries.lead.sub')" :value="days(kpis.lead_days)"/>
    <StatKpi :label="t('stats.entries.overdue')" :sub="t('stats.entries.overdue.sub', {open: num(kpis.open)})"
             :value="num(kpis.overdue)" danger/>
  </div>

  <div class="stat-grid">
    <StatCard :empty="hasData ? '' : t('stats.empty.entries')" :title="t('stats.entries.flow')" icon="stats" wide>
      <template #head>
        <span class="stat-legend"><i class="stat-swatch stat-swatch--bar"/>{{ t('stats.entries.flow.created') }}</span>
        <span class="stat-legend"><i class="stat-swatch stat-swatch--accent"/>{{
            t('stats.entries.flow.closed')
          }}</span>
      </template>
      <div class="stat-chart">
        <div :class="{'stat-bars--dense': dense}" :style="grid" class="stat-bars stat-bars--flow">
          <div v-for="bucket in buckets" :key="bucket.start" class="stat-bar-pair">
            <i :style="{'--p': bucket.created / peakFlow}"
               :title="t('stats.entries.flow.created.tip', {count: bucket.created})"
               class="stat-bar stat-bar--created"/>
            <i :style="{'--p': bucket.closed / peakFlow}"
               :title="t('stats.entries.flow.closed.tip', {count: bucket.closed})"
               class="stat-bar stat-bar--closed"/>
          </div>
        </div>
        <BarAxis :class="{'stat-bars--dense': dense}" :labels="labels" :style="grid"/>
      </div>
    </StatCard>

    <StatCard :empty="hasOverdue ? '' : t('stats.empty.overdue')" :title="t('stats.entries.overdue.trend')" danger
              icon="warning">
      <div class="stat-chart">
        <div :class="{'stat-bars--dense': dense}" :style="grid" class="stat-bars stat-bars--overdue">
          <div v-for="(bucket, index) in buckets" :key="bucket.start" class="stat-bar-single">
            <span :class="{'stat-bar-value--danger': index === buckets.length - 1}" class="stat-bar-value">
              {{ !dense || index === buckets.length - 1 ? bucket.overdue : '' }}
            </span>
            <i :class="{'stat-bar--danger': index === buckets.length - 1}"
               :style="{'--p': bucket.overdue / peakOverdue}"
               :title="t('stats.entries.overdue.tip', {count: bucket.overdue})" class="stat-bar stat-bar--overdue"/>
          </div>
        </div>
        <BarAxis :class="{'stat-bars--dense': dense}" :labels="labels" :style="grid"/>
      </div>
    </StatCard>

    <StatCard :empty="typeRows.length ? '' : t('stats.empty.types')" :title="t('stats.entries.types')" icon="backlog">
      <div class="stat-body">
        <div class="stat-split">
          <i v-for="row in typeRows" :key="row.type" :class="`stat-type--${row.type}`" :style="{flex: `${row.total} 0 0`}"
             :title="typeLabel(row.type)" class="stat-split-part"/>
        </div>
        <div class="stat-table stat-table--types">
          <span class="stat-th">{{ t('stats.entries.types.type') }}</span>
          <span class="stat-th stat-num">{{ t('stats.entries.types.total') }}</span>
          <span class="stat-th stat-num">{{ t('stats.entries.types.open') }}</span>
          <span class="stat-th stat-num">{{ t('stats.entries.types.lead') }}</span>
          <template v-for="row in props.entries.types" :key="row.type">
            <span class="stat-td stat-name"><i :class="`stat-type--${row.type}`"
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
          <span :class="row.type ? `stat-type--${row.type}` : ''" class="stat-log-icon">
            <Icon :name="TYPE_ICONS[row.type] || 'history'" :size="14"/>
          </span>
          <span class="stat-ellipsis">
            <template v-if="repeatsLabel(row)"><strong>{{ row.title }}</strong></template>
            <template v-else><strong>{{ logLabel(row.kind) }}</strong> · {{ row.title }}</template>
          </span>
        </component>
      </div>
    </StatCard>
  </div>
</template>
