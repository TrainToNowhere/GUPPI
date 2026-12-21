<script setup>
import {computed, onMounted, onUnmounted, ref, watch} from 'vue'
import {store, t} from '../../store'
import {openEditor} from '../../editor'
import {api} from '../../api'
import {SEARCH_DELAY_MS} from '../../timing'
import {typeClass} from '../../nav'
import {appointmentSpan, itemMeta} from '../../format'
import {hasTextSelection, isLinkClick} from '../../dom'
import {ICON_SIZE} from '../../icons'
import Icon from '../ui/Icon.vue'
import EmptyState from '../ui/EmptyState.vue'
import DropdownSelect from '../ui/DropdownSelect.vue'
import {loadCategories} from '../../categories'

const query = ref('')
const results = ref([])
const loading = ref(false)
const inputEl = ref(null)
// The archive is hidden everywhere else, so it has to be reachable here.
const filter = ref('open')
// An area (category) the search is narrowed to, shown as a removable chip:
// a category is a filter, not a word — searched as text, a category name
// found up to 5.5 times its entries on a real database.
const area = ref('')
// The category list, plus whatever area a click handed over that is not on
// it (Kalender, a shopping list), so the field can show it.
const areaOptions = computed(() => {
  const names = [...store.categories]
  if (area.value && !names.includes(area.value)) names.push(area.value)
  return [{value: '', label: t('search.area.all')}, ...names.map((name) => ({value: name, label: name}))]
})
let timer = null
let requestId = 0

// The status filter as icons: an empty box, a ticked box
// and the archive. The label is the tooltip.
const filters = [
  {key: 'open', label: 'search.filter.open', icon: 'checkbox'},
  {key: 'done', label: 'search.filter.done', icon: 'checkboxChecked'},
  {key: 'archived', label: 'search.filter.archived', icon: 'archive'},
]

const typeOrder = ['APPOINTMENT', 'TASK', 'SHOPPING_ITEM', 'IDEA', 'GOAL', 'NOTE']
const groups = computed(() => typeOrder
    .map(type => ({type, items: results.value.filter(item => item.type === type)}))
    .filter(group => group.items.length))
const total = computed(() => results.value.length)
// Groups the user folded away (task 1723). Only offered when there is more
// than one group; the folded state outlives a new query while the panel is
// open, and the count stays in the header, so a folded group never hides
// that it has hits.
const folded = ref(new Set())
const foldable = computed(() => groups.value.length > 1)
const isFolded = (type) => foldable.value && folded.value.has(type)

function toggleGroup(type) {
  const next = new Set(folded.value)
  if (next.has(type)) next.delete(type)
  else next.add(type)
  folded.value = next
}

async function runSearch() {
  const needle = query.value.trim()
  const current = ++requestId
  clearTimeout(timer)
  if (!needle && !area.value) {
    results.value = []
    loading.value = false
    return
  }
  loading.value = true
  try {
    const areaParam = area.value ? `&category=${encodeURIComponent(area.value)}` : ''
    const data = await api(`/api/search?query=${encodeURIComponent(needle)}&filter=${filter.value}${areaParam}`)
    if (current === requestId) results.value = data.items || []
  } catch (_) {
    if (current === requestId) results.value = []
  } finally {
    if (current === requestId) loading.value = false
  }
}

watch(query, () => {
  clearTimeout(timer)
  timer = setTimeout(runSearch, SEARCH_DELAY_MS)
})

watch(filter, runSearch)
watch(area, runSearch)

// A text handed over from elsewhere (openSearchFor) replaces the query.
function takeSeed() {
  const seed = store.searchSeed
  if (!seed) return
  store.searchSeed = ''
  if (typeof seed === 'object') {
    // An area: the chip carries it, the text field starts empty.
    query.value = ''
    area.value = seed.category || ''
    runSearch()
  } else {
    area.value = ''
    query.value = seed
  }
}

watch(() => store.searchSeed, takeSeed)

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
  // The entry opens in the editor dialog, so the search leads to the entry
  // itself and not only to its title.
  openEditor(item)
}

onMounted(() => {
  if (!store.categories.length) loadCategories().catch(() => {
  })
  takeSeed()
  inputEl.value?.focus()
})

onUnmounted(() => clearTimeout(timer))
</script>

<template>
  <div class="search-view">
    <div class="search-toolbar">
      <div :aria-label="t('search.filter.label')" class="segmented search-filters" role="group">
        <button v-for="entry in filters" :key="entry.key" :aria-label="t(entry.label)"
                :aria-pressed="filter === entry.key" :class="{ 'is-active': filter === entry.key }"
                :data-tip="t(entry.label)" class="segment tip" type="button" @click="filter = entry.key">
          <Icon :name="entry.icon" :size="ICON_SIZE.control"/>
        </button>
      </div>
      <label class="search-field">
        <Icon :size="ICON_SIZE.control" name="search"/>
        <input ref="inputEl" v-model="query" :placeholder="t('search.placeholder')" type="search"
               @keydown.esc="store.searchOpen = false">
        <button v-if="query" :aria-label="t('search.clear')" :data-tip="t('search.clear')"
                class="icon-btn search-clear tip" type="button" @click="clearQuery">
          <Icon :size="ICON_SIZE.row" name="x"/>
        </button>
      </label>
      <span class="count-badge">{{ t('search.results', {n: total}) }}</span>
    </div>
    <!-- The area filter: one control for the click from the statistics and
         for choosing here (a category is a filter, not a word). -->
    <div class="search-area-row">
      <DropdownSelect v-model="area" :aria-label="t('search.area.label')" :options="areaOptions"
                      class="search-area-select"/>
    </div>
    <div class="search-rows">
      <EmptyState v-if="!query.trim() && !area" class="search-empty">{{ t('search.hint') }}</EmptyState>
      <EmptyState v-else-if="loading" class="search-empty">{{ t('search.loading') }}</EmptyState>
      <EmptyState v-else-if="!results.length" class="search-empty">{{ t('list.empty.search', {query}) }}</EmptyState>
      <template v-for="group in groups" :key="group.type">
        <button v-if="foldable" :aria-expanded="!isFolded(group.type)"
                :aria-label="t(isFolded(group.type) ? 'search.group.expand' : 'search.group.collapse',
                               {type: t(`item.type.${group.type}`)})"
                :class="{ 'is-folded': isFolded(group.type) }" class="search-group-label search-group-toggle"
                type="button" @click="toggleGroup(group.type)">
          <Icon :size="ICON_SIZE.row" class="search-group-chevron" name="chevron"/>
          <span>{{ t(`item.type.${group.type}`) }}</span>
          <span class="search-group-count">{{ group.items.length }}</span>
        </button>
        <div v-else class="search-group-label">{{ t(`item.type.${group.type}`) }}</div>
        <!-- The hits look like the list they come from: the same rows, the
             same spacing, the same type dot. -->
        <div v-for="item in (isFolded(group.type) ? [] : group.items)" :key="item.id" class="search-row"
             @click="choose(item, $event)">
          <span :class="`type--${typeClass(item.type)}`" class="type-dot search-type-dot"></span>
          <div class="search-row-body">
            <div class="search-row-head">
              <span :class="{ 'is-done': item.done }" class="search-row-title truncate">{{ item.title }}</span>
            </div>
            <div v-if="resultMeta(item)" class="search-row-meta">
              <span class="search-row-meta-item truncate">{{ resultMeta(item) }}</span>
            </div>
            <!-- A long note's summary (task 1536): what the note says, before opening it. Written before the last
                 change, it says so (task 1671). -->
            <div v-if="item.summary" class="search-row-summary">{{ item.summary }}</div>
            <span v-if="item.summary_stale" class="summary-stale">{{ t('item.summary.stale') }}</span>
          </div>
        </div>
      </template>
    </div>
  </div>
</template>
