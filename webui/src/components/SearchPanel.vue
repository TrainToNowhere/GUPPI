<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { store, t, navigate } from '../store'
import { api } from '../api'
import { appointmentSpan, itemMeta } from '../format'
import Icon from './Icon.vue'

const query = ref('')
const results = ref([])
const loading = ref(false)
const inputEl = ref(null)
let timer = null
let requestId = 0

const typeOrder = ['APPOINTMENT', 'TASK', 'SHOPPING_ITEM', 'IDEA', 'GOAL', 'NOTE']
const navFor = {
  TASK: 'nav.tasks',
  IDEA: 'nav.ideas',
  GOAL: 'nav.goals',
  NOTE: 'nav.wiki',
  SHOPPING_ITEM: 'nav.shopping',
  APPOINTMENT: 'nav.today',
}
const groups = computed(() => typeOrder
  .map(type => ({ type, items: results.value.filter(item => item.type === type) }))
  .filter(group => group.items.length))
const total = computed(() => results.value.length)

async function runSearch() {
  const needle = query.value.trim()
  const current = ++requestId
  clearTimeout(timer)
  if (!needle) {
    results.value = []
    loading.value = false
    return
  }
  loading.value = true
  try {
    const data = await api(`/api/search?query=${encodeURIComponent(needle)}`)
    if (current === requestId) results.value = data.items || []
  } catch (_) {
    if (current === requestId) results.value = []
  } finally {
    if (current === requestId) loading.value = false
  }
}

watch(query, () => {
  clearTimeout(timer)
  timer = setTimeout(runSearch, 180)
})

function clearQuery() {
  clearTimeout(timer)
  requestId += 1
  query.value = ''
  results.value = []
  loading.value = false
  inputEl.value?.focus()
}

function resultMeta(item) {
  return item.type === 'APPOINTMENT' ? appointmentSpan(item) : itemMeta(item, { created: false })
}

function choose(item) {
  if (item.type === 'APPOINTMENT' && item.due_at) {
    const due = new Date(item.due_at)
    if (!Number.isNaN(due.getTime())) {
      const monday = new Date(due.getFullYear(), due.getMonth(), due.getDate())
      monday.setDate(monday.getDate() - ((monday.getDay() + 6) % 7))
      store.weekStart = monday
    }
  } else if (item.type === 'NOTE') {
    store.expanded.add(item.id)
  } else if (item.type === 'SHOPPING_ITEM') {
    store.shoppingCollapsed.clear()
    store.filters.SHOPPING_ITEM = item.done ? 'done' : 'open'
  } else if (store.filters[item.type] !== undefined) {
    store.filters[item.type] = item.done ? 'done' : 'open'
  }
  navigate(navFor[item.type] || 'nav.today')
  store.focusItemId = item.id
}

onMounted(() => {
  inputEl.value?.focus()
})

onUnmounted(() => clearTimeout(timer))
</script>

<template>
  <section class="chat-panel search-panel">
    <div class="chat-panel-head">
      <span class="page-title-icon"><Icon name="search" :size="22" /></span>
      <h2 class="chat-panel-title">{{ t('search.title') }}</h2>
      <span v-if="query.trim()" class="count-badge">{{ t('search.results', { n: total }) }}</span>
      <button class="icon-btn" :title="t('action.close')" @click="store.searchOpen = false">
        <Icon name="x" :size="19" />
      </button>
    </div>
    <div class="chat-panel-body search-panel-body">
      <label class="search-field">
        <Icon name="search" :size="19" />
        <input ref="inputEl" v-model="query" type="search" :placeholder="t('search.placeholder')" @keydown.esc="store.searchOpen = false">
        <button v-if="query" class="icon-btn search-clear" type="button" :title="t('search.clear')" @click="clearQuery">
          <Icon name="x" :size="16" />
        </button>
      </label>
      <div class="search-results">
        <div v-if="!query.trim()" class="empty search-empty">{{ t('search.hint') }}</div>
        <div v-else-if="loading" class="empty search-empty">{{ t('search.loading') }}</div>
        <div v-else-if="!results.length" class="empty search-empty">{{ t('list.empty.search', { query }) }}</div>
        <template v-for="group in groups" :key="group.type">
          <div class="search-group-label">{{ t(`item.type.${group.type}`) }}</div>
          <div v-for="item in group.items" :key="item.id" class="search-result" @click="choose(item)">
            <span class="type-dot" :class="`type-${item.type}`"></span>
            <div class="search-result-main">
              <div class="search-result-title" :class="{ done: item.done }">{{ item.title }}</div>
              <div v-if="resultMeta(item)" class="search-result-meta">{{ resultMeta(item) }}</div>
            </div>
          </div>
        </template>
      </div>
    </div>
  </section>
</template>
