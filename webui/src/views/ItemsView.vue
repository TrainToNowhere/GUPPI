<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { store, t, setPage, showDetail, closeDetail, updateCounts, openItemDialog } from '../store'
import { api } from '../api'
import { itemTime, itemFacts, itemTags, hasTextSelection, isLinkClick } from '../format'
import Icon from '../components/Icon.vue'
import ItemEditor from '../components/ItemEditor.vue'
import ItemDetail from '../components/ItemDetail.vue'

const props = defineProps({ kind: { type: String, required: true } })
const items = ref([])
const counts = ref({ open: 0, today: 0, done: 0, all: 0 })
const info = computed(() => ({
  TASK: { subtitle: 'tasks.subtitle', newKey: 'tasks.new', nav: 'nav.tasks' },
  IDEA: { subtitle: 'ideas.subtitle', newKey: 'ideas.new', nav: 'nav.ideas' },
  GOAL: { subtitle: 'goals.subtitle', newKey: 'goals.new', nav: 'nav.goals' },
  NOTE: { subtitle: 'wiki.subtitle', newKey: 'wiki.new', nav: 'nav.wiki' },
}[props.kind]))

const filterKeys = computed(() => props.kind === 'NOTE' ? [] : ['open', 'today', 'done', 'all'])
const filter = computed(() => store.filters[props.kind] || 'open')
const inlineEditor = computed(() => Boolean(store.dialog?.inline))
const editorKey = computed(() => `${store.dialog?.item?.id ?? 'new'}:${store.dialog?.defaultType || ''}:${store.dialog?.occurrenceAt || ''}`)
// The header badge counts the open entries in this view — the number that
// still needs attention, not every entry ever created.
const openCount = computed(() => counts.value.open ?? items.value.filter(item => !item.done).length)

async function load() {
  const data = await api(`/api/items?type=${props.kind}&filter=${filter.value}&query=${encodeURIComponent(store.search)}`)
  items.value = data.items
  counts.value = data.counts
  setPage({
    title: t(info.value.nav),
    subtitle: t(info.value.subtitle),
    searchable: true,
    onSearch: () => load(),
    count: openCount.value,
    action: { label: t(info.value.newKey), icon: 'plus', onClick: () => openNew() },
  })
  store.searchHandler = () => load()
  if (store.focusItemId) {
    await nextTick()
    document.querySelector(`.linear-row[data-item-id="${store.focusItemId}"]`)?.scrollIntoView({ block: 'center', behavior: 'smooth' })
  }
}
function setFilter(key) { store.filters[props.kind] = key; load() }
async function toggleDone(item, done) {
  await api(`/api/items/${item.id}/done`, { method: 'POST', body: JSON.stringify({ done }) })
  await updateCounts(); await load()
}
async function open(item, event) {
  if (hasTextSelection(event) || isLinkClick(event)) return
  // Clicking the same row that is already open closes the detail — there
  // is no X button, the toggle is the way out.
  if (store.detail?.id === item.id) { closeDetail(); return }
  await showDetail(item)
}
function openNew() {
  // A click in the list still produces a detail; the "+" opens the editor.
  store.detail = null
  openItemDialog(null, props.kind, { inline: true })
}
onMounted(load)
// The backend can change on its own — reload when it says so.
watch(() => store.dataTick, load)
// When the detail panel closes, the list should not show a stale selection.
watch(() => store.detail, () => { /* nothing — focus comes via focusItemId */ })
</script>

<template>
  <div class="page-fill">
    <div class="split-page">
      <section class="split-list">
        <div v-if="filterKeys.length" class="filters">
          <button v-for="key in filterKeys" :key="key" class="chip" :class="{ active: filter === key }" @click="setFilter(key)">{{ t(`tasks.filter.${key}`, { n: counts[key] ?? 0 }) }}</button>
        </div>
        <div v-if="!items.length" class="empty"><div class="empty-illust">○</div>{{ store.search ? t('list.empty.search', { query: store.search }) : t('list.empty') }}</div>
        <div v-else class="linear-list">
          <div v-for="item in items" :key="item.id" class="linear-row" :class="{ focused: store.focusItemId === item.id, selected: store.detail?.id === item.id, 'no-checkbox': item.type === 'NOTE' }" :data-item-id="item.id" @click="open(item, $event)">
            <input class="checkbox" type="checkbox" :checked="item.done" :aria-label="t('item.done')" :disabled="item.type === 'NOTE'" @click.stop @change="toggleDone(item, $event.target.checked)">
            <div class="linear-row-body">
              <div class="linear-row-title">
                <span class="row-title" :class="{ done: item.done }">{{ item.title }}</span>
                <span v-if="item.priority && item.type !== 'IDEA' && item.type !== 'NOTE'" class="priority" :class="item.priority"><span class="dot"></span>{{ t(`item.priority.${item.priority}`) }}</span>
              </div>
              <div v-if="itemTime(item) || itemFacts(item).length || item.category || itemTags(item)" class="linear-row-meta">
                <span v-if="itemTime(item)" class="linear-row-meta-item time"><Icon name="calendar" :size="13" />{{ itemTime(item) }}</span>
                <span v-for="fact in itemFacts(item)" :key="fact.icon" class="linear-row-meta-item" :title="fact.title">
                  <Icon :name="fact.icon" :size="13" />
                  <span v-if="fact.text">{{ fact.text }}</span>
                </span>
                <span v-if="item.category" class="linear-row-meta-item category">{{ item.category }}</span>
                <span v-if="itemTags(item)" class="linear-row-meta-item tags">{{ itemTags(item) }}</span>
              </div>
            </div>
          </div>
        </div>
      </section>
      <section class="split-editor">
        <ItemEditor v-if="inlineEditor" inline :key="editorKey" />
        <ItemDetail v-else-if="store.detail" :item="store.detail" />
        <div v-else class="item-detail-placeholder">{{ t('list.detail.placeholder') }}</div>
      </section>
    </div>
  </div>
</template>
