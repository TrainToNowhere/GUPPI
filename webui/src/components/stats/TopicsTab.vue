<script setup>
import {computed, onMounted, ref} from 'vue'
import {openSearchFor, openSearchInArea, refreshData, store, t} from '../../store'
import {loadCategories} from '../../categories'
import {api} from '../../api'
import {notify} from '../../notify'
import {num, trend} from '../../statsFormat'
import {useConfirm} from '../../composables/useConfirm'
import {letGoTopic} from '../../topicActions'
import {ICON_SIZE} from '../../icons'
import Icon from '../ui/Icon.vue'
import StatCard from './StatCard.vue'
import TopicFlow from './TopicFlow.vue'
import StatKpi from './StatKpi.vue'

// Tab "Themen": the tags seen as topics (services/topics.py). A landscape of
// the active topics — the size is the activity, pointing at one lights up the
// topics it is used together with —, how they moved against the period before,
// and the topics that fell asleep with open entries. Every topic searches for
// its tag on click.
const props = defineProps({
  topics: {type: Object, required: true},
  // The lens of the whole tab (StatsView's toolbar): 'categories' or 'topics'.
  lens: {type: String, default: 'categories'},
})
const lens = computed(() => props.lens)

// The card scrolls (.stat-rows): every topic that moved, up to this many (GUPPI entry 1412).
const MOVER_LIMIT = 40

// The areas are coloured by their place in the category list, which is
// loaded on demand elsewhere — make sure it is there.
onMounted(() => {
  if (!store.categories.length) loadCategories().catch(() => {
  })
})

const kpis = computed(() => props.topics.kpis)
// The line in each tile, per bucket; "dormant" counts today's sleepers that
// already slept at the bucket's end (services/topics.py says why) — so that
// line can only rise; it is not a history of how many slept on each day.
const trends = computed(() => ({
  active: trend(props.topics.buckets, 'active', (value) => num(value)),
  new: trend(props.topics.buckets, 'new', (value) => num(value)),
  dormant: trend(props.topics.buckets, 'dormant', (value) => t('stats.topics.dormant.trend', {count: num(value)})),
}))
const active = computed(() => props.topics.active)
const dormant = computed(() => props.topics.dormant)
const variants = computed(() => props.topics.variants || [])
const aliases = computed(() => props.topics.aliases || [])

// A remembered spelling can be forgotten; the undo puts the alias back and
// touches no entry (review 2026-11-23).
async function forgetAlias(alias) {
  try {
    await api(`/api/tags/aliases/${encodeURIComponent(alias.variant)}`, {method: 'DELETE'})
    refreshData()
    notify(t('stats.aliases.forgotten', {variant: alias.variant}), 'ok', t('action.undo'), async () => {
      await api('/api/tags/aliases', {method: 'POST', body: JSON.stringify(alias)})
      refreshData()
    })
  } catch (error) {
    notify(error.message, 'error')
  }
}

const confirm = useConfirm()
const merging = ref('')

// The landscape in alphabetical order, so a topic keeps its place while the
// period changes; the size carries the ranking.
const landscape = computed(() => {
  const peak = Math.max(1, ...active.value.map(activity))
  return [...active.value]
      .sort((a, b) => a.tag.localeCompare(b.tag))
      .map((row) => ({...row, weight: activity(row) / peak}))
})

// How long intentions wait per topic: median days to done, median age of
// what is open — on one shared scale so the topics compare.
// It follows the flow's lens: by area (default) or by topic.
const waiting = computed(() => (lens.value === 'categories' ? props.topics.waiting_categories : props.topics.waiting) || [])
const peakWait = computed(() => Math.max(1, ...waiting.value.flatMap((r) => [r.done_days || 0, r.open_days || 0])))

function waitLine(row) {
  const parts = []
  if (row.done_days !== null) parts.push(t('stats.topics.wait.done', {
    days: num(row.done_days),
    n: num(row.done_count)
  }))
  if (row.open_days !== null) parts.push(t('stats.topics.wait.open', {
    days: num(row.open_days),
    n: num(row.open_count)
  }))
  return parts.join(' · ')
}

const movers = computed(() => active.value
    .filter((row) => row.trend !== 'steady')
    .sort((a, b) => Math.abs(b.created - b.created_prev) - Math.abs(a.created - a.created_prev)
        || a.tag.localeCompare(b.tag))
    .slice(0, MOVER_LIMIT))
const peakMove = computed(() => Math.max(1, ...movers.value.flatMap((row) => [row.created, row.created_prev])))

// The topic pointed at, and the ones it is used together with.
const focused = ref(null)
const near = computed(() => {
  const row = active.value.find((entry) => entry.tag === focused.value)
  return new Set(row ? row.neighbours : [])
})

function activity(row) {
  return row.created + row.closed
}

function chipState(row) {
  if (!focused.value) return {}
  return {
    'is-focus': row.tag === focused.value,
    'is-near': near.value.has(row.tag),
    'is-dim': row.tag !== focused.value && !near.value.has(row.tag),
  }
}

function tip(row) {
  const parts = [t('stats.topics.tip', {created: num(row.created), closed: num(row.closed), open: num(row.open)})]
  if (row.neighbours.length) parts.push(t('stats.topics.tip.with', {names: row.neighbours.join(', ')}))
  return parts.join(' · ')
}

function sleepTip(row) {
  return row.neighbours.length ? t('stats.topics.tip.with', {names: row.neighbours.join(', ')}) : null
}

// A topic is a tag: "#tag" finds the entries carrying it, not every text
// that contains the letters (measured: text search found a median 2.1 times
// the tagged entries). An area opens the search narrowed to the category.
function search(row) {
  openSearchFor(`#${row.search}`)
}

function searchLensed(row) {
  if (lens.value === 'categories') openSearchInArea(row.search)
  else search(row)
}

// Spellings of one tag (services/tag_variants.py): one click writes the most
// used one everywhere and folds the others onto it from then on.
async function merge(group) {
  const names = group.variants.map((variant) => variant.tag)
  const entries = group.variants.reduce((sum, variant) => sum + variant.count, 0)
  const ok = await confirm({
    title: t('stats.variants.confirm.title', {target: group.target}),
    body: t(`stats.variants.confirm.body.${entries === 1 ? 'one' : 'other'}`, {
      names: names.join(', '),
      target: group.target,
      n: entries
    }),
    confirmLabel: t('stats.variants.merge'),
  })
  if (!ok) return
  merging.value = group.target
  try {
    const result = await api('/api/tags/merge', {
      method: 'POST',
      body: JSON.stringify({target: group.target, variants: names}),
    })
    notify(t(`stats.variants.done.${result.changed === 1 ? 'one' : 'other'}`, {
      n: result.changed,
      target: group.target
    }))
    refreshData()
  } catch (error) {
    notify(error.message, 'error')
  } finally {
    merging.value = ''
  }
}

// "These are different words" (GUPPI entry 1411): the suggestion goes and is
// not offered again; no entry changes, and the notice takes it back.
async function decline(group) {
  const tags = [group.target, ...group.variants.map((variant) => variant.tag)]
  try {
    await api('/api/tags/variants/decline', {method: 'POST', body: JSON.stringify({tags})})
    refreshData()
    notify(t('stats.variants.declined', {names: tags.join(', ')}), 'ok', t('action.undo'), async () => {
      try {
        await api('/api/tags/variants/undecline', {method: 'POST', body: JSON.stringify({tags})})
      } catch (error) {
        notify(error.message, 'error')
      }
      refreshData()
    })
  } catch (error) {
    notify(error.message, 'error')
  }
}

// Letting go of a topic that fell asleep (topicActions.js).
const letting = ref('')

async function letGo(row) {
  letting.value = row.tag
  try {
    await letGoTopic(row)
  } finally {
    letting.value = ''
  }
}

// The landscape marks a trend with a sign, not a word: sixteen "new" labels
// drown the names. Steady topics carry none.
const TREND_SIGNS = {new: '•', rising: '↑', falling: '↓'}
</script>

<template>
  <div class="stat-kpis">
    <StatKpi :label="t('stats.topics.active')" :sub="t('stats.topics.active.sub')" :trend="trends.active"
             :value="num(kpis.active)"/>
    <StatKpi :label="t('stats.topics.new')" :sub="t('stats.topics.new.sub')" :trend="trends.new"
             :value="num(kpis.new)"/>
    <StatKpi :label="t('stats.topics.dormant')" :sub="t('stats.topics.dormant.sub')" :trend="trends.dormant"
             :value="num(kpis.dormant)"
             danger/>
  </div>

  <!-- Three questions instead of eight cards: what moves, what waits, what
       can be tidied. The section titles carry the order. -->
  <h2 class="stat-section">{{ t('stats.topics.section.moves') }}</h2>
  <div class="stat-grid">
    <StatCard :title="t(lens === 'categories' ? 'stats.topics.flow.areas' : 'stats.topics.flow')" icon="stats"
              wide>
      <template #head>
        <span class="stat-legend stat-muted">{{ t('stats.topics.flow.hint') }}</span>
      </template>
      <TopicFlow :flow="lens === 'categories' ? props.topics.flow_categories : props.topics.flow" :lens="lens"
                 @search="searchLensed"/>
    </StatCard>

    <StatCard :empty="active.length ? '' : t('stats.empty.topics')" :title="t('stats.topics.map')" icon="tag">
      <template #head>
        <span class="stat-legend"><b class="topic-sign--new">•</b> {{ t('stats.topics.trend.new') }}</span>
        <span class="stat-legend"><b class="topic-sign--rising">↑</b> {{ t('stats.topics.trend.rising') }}</span>
        <span class="stat-legend"><b>↓</b> {{ t('stats.topics.trend.falling') }}</span>
        <span class="stat-legend stat-muted">{{ t('stats.topics.map.hint') }}</span>
      </template>
      <div class="topic-map" @mouseleave="focused = null">
        <button v-for="row in landscape" :key="row.tag" :class="[`topic-chip--${row.trend}`, chipState(row)]"
                :data-tip="tip(row)" :style="{'--w': row.weight}" class="topic-chip tip" type="button"
                @blur="focused = null" @click="search(row)" @focus="focused = row.tag"
                @mouseenter="focused = row.tag">
          <span class="topic-chip-name">{{ row.tag }}</span>
          <span v-if="TREND_SIGNS[row.trend]" :aria-label="t(`stats.topics.trend.${row.trend}`)"
                class="topic-chip-trend" role="img">{{ TREND_SIGNS[row.trend] }}</span>
        </button>
      </div>
    </StatCard>

    <StatCard :empty="movers.length ? '' : t('stats.empty.moves')" :title="t('stats.topics.moves')"
              class="stat-card--full" icon="stats"
              wide>
      <template #head>
        <span class="stat-legend"><i class="stat-swatch topic-bar-before"/>{{ t('stats.topics.moves.before') }}</span>
        <span class="stat-legend"><i class="stat-swatch stat-swatch--accent"/>{{ t('stats.topics.moves.now') }}</span>
      </template>
      <div class="stat-rows">
        <button v-for="row in movers" :key="row.tag" class="stat-row stat-row--link topic-move" type="button"
                @click="search(row)">
          <span class="truncate"><strong>{{ row.tag }}</strong></span>
          <span class="topic-move-bars">
            <span class="stat-share-track"><i :style="{width: `${row.created_prev / peakMove * 100}%`}"
                                              class="topic-bar-before"/></span>
            <span class="stat-share-track"><i :style="{width: `${row.created / peakMove * 100}%`}"
                                              class="topic-bar-now"/></span>
          </span>
          <span class="topic-move-count">{{ num(row.created_prev) }} → <strong>{{ num(row.created) }}</strong></span>
          <span :class="`topic-trend--${row.trend}`" class="topic-trend">
            {{ t(`stats.topics.trend.${row.trend}`) }}
          </span>
        </button>
      </div>
    </StatCard>
  </div>

  <h2 class="stat-section">{{ t('stats.topics.section.waits') }}</h2>
  <div class="stat-grid">
    <StatCard :empty="waiting.length ? '' : t(lens === 'categories' ? 'stats.empty.wait.areas' : 'stats.empty.wait')"
              :title="t(lens === 'categories' ? 'stats.topics.wait.areas' : 'stats.topics.wait')" icon="clock" wide>
      <template #head>
        <span class="stat-legend"><i class="stat-swatch stat-swatch--accent"/>{{
            t('stats.topics.wait.legend.done')
          }}</span>
        <span class="stat-legend"><i class="stat-swatch topic-bar-before"/>{{
            t('stats.topics.wait.legend.open')
          }}</span>
      </template>
      <div class="stat-rows">
        <button v-for="row in waiting" :key="row.tag" class="stat-row stat-row--link topic-wait" type="button"
                @click="searchLensed(row)">
          <span class="truncate"><strong>{{ row.tag }}</strong></span>
          <span class="topic-move-bars">
            <span class="stat-share-track"><i :style="{width: `${(row.done_days || 0) / peakWait * 100}%`}"
                                              class="topic-bar-now"/></span>
            <span class="stat-share-track"><i :style="{width: `${(row.open_days || 0) / peakWait * 100}%`}"
                                              class="topic-bar-before"/></span>
          </span>
          <span class="topic-wait-text">{{ waitLine(row) }}</span>
        </button>
      </div>
    </StatCard>

    <StatCard :empty="dormant.length ? '' : t('stats.empty.sleep')" :title="t('stats.topics.sleep')" icon="clock">
      <div class="stat-rows">
        <div v-for="row in dormant" :key="row.tag" class="stat-row topic-sleep">
          <button :class="{tip: sleepTip(row)}" :data-tip="sleepTip(row)" class="topic-sleep-main" type="button"
                  @click="search(row)">
            <span class="truncate"><strong>{{ row.tag }}</strong></span>
            <span class="stat-muted">{{ t('stats.topics.sleep.quiet', {days: num(row.quiet_days)}) }}</span>
            <span class="topic-open">{{ t('stats.topics.sleep.open', {count: num(row.open)}) }}</span>
          </button>
          <button :aria-label="t('stats.topics.letgo')" :data-tip="t('stats.topics.letgo')"
                  :disabled="letting === row.tag" class="icon-btn icon-btn--row tip" type="button"
                  @click="letGo(row)">
            <Icon :size="ICON_SIZE.row" name="archive"/>
          </button>
        </div>
      </div>
    </StatCard>
  </div>

  <template v-if="variants.length || aliases.length">
    <h2 class="stat-section">{{ t('stats.topics.section.tidy') }}</h2>
    <div class="stat-grid">
      <StatCard v-if="variants.length" :title="t('stats.variants')" icon="tag">
        <div class="stat-rows">
          <div v-for="group in variants" :key="group.target" class="stat-row topic-variant">
            <span class="truncate">
              <strong>{{ group.target }}</strong> <span class="stat-muted">({{ num(group.count) }})</span>
              ← <template v-for="(variant, index) in group.variants" :key="variant.tag">{{ index ? ', ' : '' }}{{
                variant.tag
              }} <span class="stat-muted">({{ num(variant.count) }})</span></template>
            </span>
            <button :disabled="merging === group.target" class="btn btn--small btn--ghost" type="button"
                    @click="decline(group)">{{ t('stats.variants.decline') }}
            </button>
            <button :disabled="merging === group.target" class="btn btn--small btn--outlined" type="button"
                    @click="merge(group)">{{ t('stats.variants.merge') }}
            </button>
          </div>
        </div>
      </StatCard>

      <StatCard v-if="aliases.length" :title="t('stats.aliases')" icon="tag">
        <div class="stat-rows">
          <div v-for="alias in aliases" :key="alias.variant" class="stat-row topic-variant">
            <span class="truncate">{{ alias.variant }} → <strong>{{ alias.target }}</strong></span>
            <button :aria-label="t('stats.aliases.forget')" :data-tip="t('stats.aliases.forget')"
                    class="icon-btn icon-btn--row tip" type="button" @click="forgetAlias(alias)">
              <Icon :size="ICON_SIZE.row" name="x"/>
            </button>
          </div>
        </div>
      </StatCard>
    </div>
  </template>
</template>
