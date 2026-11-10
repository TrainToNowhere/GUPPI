<script setup>
import {computed, onMounted, onUnmounted, ref, watch} from 'vue'
import {expandGroups, navigate, openEditor, store, t} from '../store.js'
import {api} from '../api.js'
import {appointmentSpan, hasTextSelection, isLinkClick, itemMeta} from '../format.js'
import Icon from '../components/Icon.vue'

const query = ref('')
const results = ref([])
const loading = ref(false)
const inputEl = ref(null)
// The three states an entry can be in. The archive is hidden everywhere
// else, so it has to be reachable here.
const filter = ref('open')
let timer = null
let requestId = 0

const filters = [
  {key: 'open', label: 'search.filter.open'},
  {key: 'done', label: 'search.filter.done'},
  {key: 'archived', label: 'search.filter.archived'},
]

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
    .map(type => ({type, items: results.value.filter(item => item.type === type)}))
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
    const data = await api(`/api/search?query=${encodeURIComponent(needle)}&filter=${filter.value}`)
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

watch(filter, runSearch)

function clearQuery() {
  clearTimeout(timer)
  requestId += 1
  query.value = ''
  results.value = []
  loading.value = false
  inputEl.value?.focus()
}

function resultMeta(item) {
  return item.type === 'APPOINTMENT' ? appointmentSpan(item) : itemMeta(item, {created: false})
}

function choose(item, event) {
  if (hasTextSelection(event) || isLinkClick(event)) return
  // The entry is shown with its text: the editor opens next to the list, so
  // the search leads to the entry itself and not only to its title.
  if (item.type === 'APPOINTMENT' && item.due_at) {
    const due = new Date(item.due_at)
    if (!Number.isNaN(due.getTime())) {
      const monday = new Date(due.getFullYear(), due.getMonth(), due.getDate())
      monday.setDate(monday.getDate() - ((monday.getDay() + 6) % 7))
      store.weekStart = monday
    }
  } else if (item.type === 'NOTE') {
    expandGroups('NOTE')
    store.expanded.add(item.id)
  } else if (item.type === 'SHOPPING_ITEM') {
    expandGroups('SHOPPING_ITEM')
    store.filters.SHOPPING_ITEM = item.done ? 'done' : 'open'
  } else if (store.filters[item.type] !== undefined) {
    expandGroups(item.type)
    store.filters[item.type] = item.done ? 'done' : 'open'
  }
  navigate(navFor[item.type] || 'nav.today')
  store.focusItemId = item.id
  openEditor(item)
}

onMounted(() => {
  inputEl.value?.focus()
})

onUnmounted(() => clearTimeout(timer))
</script>

<template>
  <section class="tile tile--shell chat-panel search-panel">
    <div class="tile-head chat-panel-head search-panel-head">
      <!-- The field belongs to the header: the title says what this is, the
           field says what is searched in it. -->
      <label class="search-field search-field-head">
        <Icon :size="18" name="search"/>
        <input ref="inputEl" v-model="query" :placeholder="t('search.placeholder')" type="search"
               @keydown.esc="store.searchOpen = false">
        <button v-if="query" :title="t('search.clear')" class="icon-btn search-clear" type="button" @click="clearQuery">
          <Icon :size="16" name="x"/>
        </button>
      </label>
      <span class="count-badge">{{ t('search.results', {n: total}) }}</span>
    </div>
    <div class="tile-body chat-panel-body search-panel-body">
      <div class="filters search-filters">
        <button v-for="entry in filters" :key="entry.key" :class="{ active: filter === entry.key }" class="chip"
                @click="filter = entry.key">
          {{ t(entry.label) }}
        </button>
      </div>
      <div class="search-results">
        <div v-if="!query.trim()" class="empty search-empty">{{ t('search.hint') }}</div>
        <div v-else-if="loading" class="empty search-empty">{{ t('search.loading') }}</div>
        <div v-else-if="!results.length" class="empty search-empty">{{ t('list.empty.search', {query}) }}</div>
        <template v-for="group in groups" :key="group.type">
          <div class="search-group-label">{{ t(`item.type.${group.type}`) }}</div>
          <!-- The hits look like the list they come from: the same rows, the
               same spacing, the same type dot. -->
          <div v-for="item in group.items" :key="item.id" class="linear-row search-result"
               @click="choose(item, $event)">
            <span :class="`type-${item.type}`" class="type-dot search-type-dot"></span>
            <div class="linear-row-body">
              <div class="linear-row-title">
                <span :class="{ done: item.done }" class="row-title">{{ item.title }}</span>
              </div>
              <div v-if="resultMeta(item)" class="linear-row-meta">
                <span class="linear-row-meta-item">{{ resultMeta(item) }}</span>
              </div>
            </div>
          </div>
        </template>
      </div>
    </div>
  </section>
</template>
