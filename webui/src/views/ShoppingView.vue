<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { store, t, setPage, openItemDialog, updateCounts } from '../store'
import { api } from '../api'
import { dateTime, hasTextSelection, isLinkClick } from '../format'
import Icon from '../components/Icon.vue'
import ItemEditor from '../components/ItemEditor.vue'

const items = ref([])
const inlineEditor = computed(() => Boolean(store.dialog?.inline))
const editorKey = computed(() => `${store.dialog?.item?.id ?? 'new'}:${store.dialog?.defaultType || ''}:${store.dialog?.occurrenceAt || ''}`)
const filter = computed(() => store.filters.SHOPPING_ITEM || 'open')
const counts = computed(() => ({
  open: items.value.filter(i => !i.done).length,
  done: items.value.filter(i => i.done).length,
  all: items.value.length,
}))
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
    action: { label: t('shopping.new'), icon: 'plus', onClick: () => openItemDialog(null, 'SHOPPING_ITEM', { inline: true }) },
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
async function openShoppingItem(item, event) {
  if (hasTextSelection(event) || isLinkClick(event)) return
  // The list can be older than the backend — the editor opens with fresh data.
  const fresh = await api(`/api/items/${item.id}`).catch(() => item)
  openItemDialog(fresh, 'SHOPPING_ITEM', { inline: true })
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
    <div class="split-page" :class="{ 'with-editor': inlineEditor }">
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
              <div class="hairline" style="margin:0"></div>
              <template v-for="(item, index) in list" :key="item.id">
                <div class="shopping-row" :class="{ focused: store.focusItemId === item.id, selected: inlineEditor && store.dialog?.item?.id === item.id }" :data-item-id="item.id" @click="openShoppingItem(item, $event)">
                  <input class="checkbox" type="checkbox" :checked="item.done" @click.stop @change="toggleDone(item, $event.target.checked)">
                  <div style="flex:1;min-width:0">
                    <div class="item-title" :class="{ done: item.done }">{{ item.title }}</div>
                    <div v-if="!inlineEditor && (item.notes || item.due_at)" class="item-meta">{{ [item.due_at ? dateTime(item.due_at) : '', item.notes || ''].filter(Boolean).join(' · ') }}</div>
                  </div>
                  <span v-if="item.priority" class="priority" :class="item.priority"><span class="dot"></span>{{ t(`item.priority.${item.priority}`) }}</span>
                </div>
                <div v-if="index < list.length - 1" class="hairline" style="margin:0"></div>
              </template>
            </template>
          </div>
        </div>
      </section>
      <section v-if="inlineEditor" class="split-editor">
        <ItemEditor inline :key="editorKey" />
      </section>
    </div>
  </div>
</template>
