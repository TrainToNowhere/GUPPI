<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { store, t, setPage, openItemDialog, showDetail, closeDetail, updateCounts } from '../store'
import { api } from '../api'
import { dateTime, hasTextSelection, isLinkClick } from '../format'
import Icon from '../components/Icon.vue'
import ItemEditor from '../components/ItemEditor.vue'
import ItemDetail from '../components/ItemDetail.vue'

const items = ref([])
const inlineEditor = computed(() => Boolean(store.dialog?.inline))
const editorKey = computed(() => `${store.dialog?.item?.id ?? 'new'}:${store.dialog?.defaultType || ''}:${store.dialog?.occurrenceAt || ''}`)
const filter = computed(() => store.filters.SHOPPING_ITEM || 'open')
const counts = computed(() => ({
  open: items.value.filter(i => !i.done).length,
  done: items.value.filter(i => i.done).length,
  all: items.value.length,
}))
// The header badge counts the open purchases — what's left to buy.
const openCount = computed(() => counts.value.open)
const groups = computed(() => {
  const visible = items.value.filter(item => filter.value === 'all' || (filter.value === 'open' ? !item.done : item.done))
  const map = new Map()
  for (const item of visible) {
    const key = (item.category || '').trim() || t('shopping.default_list')
    if (!map.has(key)) map.set(key, [])
    map.get(key).push(item)
  }
  return [...map.entries()].sort((a, b) => a[0].localeCompare(b[0]))
})
async function load() {
  const data = await api(`/api/items?type=SHOPPING_ITEM&filter=all&query=${encodeURIComponent(store.search)}`)
  items.value = data.items
  setPage({
    title: t('nav.shopping'),
    subtitle: t('shopping.subtitle', { lists: groups.value.length, open: counts.value.open }),
    searchable: true,
    onSearch: () => load(),
    count: openCount.value,
    action: { label: t('shopping.new'), icon: 'plus', onClick: () => openNew() },
  })
  store.searchHandler = () => load()
  if (store.focusItemId) {
    await nextTick()
    document.querySelector(`.shopping-row[data-item-id="${store.focusItemId}"]`)?.scrollIntoView({ block: 'center', behavior: 'smooth' })
  }
}
function setFilter(key) { store.filters.SHOPPING_ITEM = key }
function toggleGroup(name) {
  if (store.shoppingCollapsed.has(name)) store.shoppingCollapsed.delete(name)
  else store.shoppingCollapsed.add(name)
}
async function open(item, event) {
  if (hasTextSelection(event) || isLinkClick(event)) return
  // Clicking the open row again closes the detail — there is no X button,
  // the toggle is the way out.
  if (store.detail?.id === item.id) { closeDetail(); return }
  await showDetail(item)
}
function openNew() {
  store.detail = null
  openItemDialog(null, 'SHOPPING_ITEM', { inline: true })
}
async function toggleDone(item, done) {
  await api(`/api/items/${item.id}/done`, { method: 'POST', body: JSON.stringify({ done }) })
  await updateCounts(); await load()
}
onMounted(load)
// The backend can change on its own — reload when it says so.
watch(() => store.dataTick, load)
</script>

<template>
  <div class="page-fill">
    <div class="split-page">
      <section class="split-list">
        <div class="filters">
          <button v-for="key in ['open','done','all']" :key="key" class="chip" :class="{ active: filter === key }" @click="setFilter(key)">{{ t(`shopping.filter.${key}`, { n: counts[key] }) }}</button>
        </div>
        <div v-if="!groups.length" class="empty"><div class="empty-illust">○</div>{{ store.search ? t('list.empty.search', { query: store.search }) : t('shopping.empty') }}</div>
        <div v-else class="shopping-groups">
          <div v-for="[name, list] in groups" :key="name" class="shopping-list">
            <div class="shopping-head" @click="toggleGroup(name)">
              <h3>{{ name }}</h3><span class="muted">{{ t('shopping.open_count', { n: list.filter(i => !i.done).length }) }}</span>
              <span class="chevron" :style="{ transform: store.shoppingCollapsed.has(name) ? '' : 'rotate(180deg)' }"><Icon name="chevron" :size="18" /></span>
            </div>
            <template v-if="!store.shoppingCollapsed.has(name)">
              <div class="shopping-items">
                <div v-for="item in list" :key="item.id" class="shopping-row" :class="{ focused: store.focusItemId === item.id, selected: store.detail?.id === item.id }" :data-item-id="item.id" @click="open(item, $event)">
                  <input class="checkbox" type="checkbox" :checked="item.done" :aria-label="t('item.done')" @click.stop @change="toggleDone(item, $event.target.checked)">
                  <div class="shopping-row-body">
                    <div class="shopping-row-title">
                      <span class="item-title" :class="{ done: item.done }">{{ item.title }}</span>
                      <span v-if="item.priority" class="priority" :class="item.priority"><span class="dot"></span>{{ t(`item.priority.${item.priority}`) }}</span>
                    </div>
                    <div v-if="item.due_at" class="item-meta">
                      <span v-if="item.due_at" class="shopping-row-meta-item"><Icon name="calendar" :size="13" />{{ dateTime(item.due_at) }}</span>
                    </div>
                  </div>
                </div>
              </div>
            </template>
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
