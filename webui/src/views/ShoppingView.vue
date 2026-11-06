<script setup>
import {computed, nextTick, onMounted, ref, watch} from 'vue'
import {closeEditor, openEditor, setPage, store, t, updateCounts} from '../store'
import {api} from '../api'
import {dateTime, hasTextSelection, isLinkClick} from '../format'
import Icon from '../components/Icon.vue'
import FacetSelect from '../components/FacetSelect.vue'

const items = ref([])
const counts = ref({open: 0, today: 0, done: 0, all: 0})
const facets = ref({categories: [], tags: []})
const filter = computed(() => store.filters.SHOPPING_ITEM || 'open')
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
  const params = new URLSearchParams({type: 'SHOPPING_ITEM', filter: 'all'})
  if (store.facet.category) params.set('category', store.facet.category)
  if (store.facet.tag) params.set('tag', store.facet.tag)
  const data = await api(`/api/items?${params}`)
  items.value = data.items
  counts.value = data.counts
  facets.value = data.facets || {categories: [], tags: []}
  setPage({
    title: t('nav.shopping'),
    subtitle: t('shopping.subtitle', {lists: groups.value.length, open: counts.value.open}),
    count: openCount.value,
  })
  if (store.focusItemId) {
    await nextTick()
    document.querySelector(`.shopping-row[data-item-id="${store.focusItemId}"]`)?.scrollIntoView({
      block: 'center',
      behavior: 'smooth'
    })
  }
}

function setFilter(key) {
  store.filters.SHOPPING_ITEM = key
}

function setFacet(facet) {
  store.facet = facet
  load()
}

function toggleGroup(name) {
  if (store.shoppingCollapsed.has(name)) store.shoppingCollapsed.delete(name)
  else store.shoppingCollapsed.add(name)
}

async function open(item, event) {
  if (hasTextSelection(event) || isLinkClick(event)) return
  // Clicking the open row again closes the editor — there is no X button,
  // the toggle is the way out.
  if (store.editor?.open && store.editor.item?.id === item.id) {
    closeEditor();
    return
  }
  await openEditor(item)
}

async function toggleDone(item, done) {
  await api(`/api/items/${item.id}/done`, {method: 'POST', body: JSON.stringify({done})})
  await updateCounts();
  await load()
}

onMounted(load)
// The backend can change on its own — reload when it says so.
watch(() => store.dataTick, load)
</script>

<template>
  <div class="page-fill list-page">
    <section class="list-pane">
      <div class="filters">
        <button v-for="key in ['open','done','all']" :key="key" :class="{ active: filter === key }" class="chip"
                @click="setFilter(key)">{{ t(`shopping.filter.${key}`, {n: counts[key]}) }}
        </button>
        <FacetSelect :facets="facets" :model-value="store.facet" @update:model-value="setFacet"/>
      </div>
      <div v-if="!groups.length" class="empty">
        <div class="empty-illust">○</div>
        {{ store.facet.category || store.facet.tag ? t('list.empty.filter') : t('shopping.empty') }}
      </div>
      <div v-else class="shopping-groups">
        <div v-for="[name, list] in groups" :key="name" class="shopping-list">
          <div class="shopping-head" @click="toggleGroup(name)">
            <h3>{{ name }}</h3><span class="muted">{{
              t('shopping.open_count', {n: list.filter(i => !i.done).length})
            }}</span>
            <span :style="{ transform: store.shoppingCollapsed.has(name) ? '' : 'rotate(180deg)' }" class="chevron"><Icon
                :size="18" name="chevron"/></span>
          </div>
          <template v-if="!store.shoppingCollapsed.has(name)">
            <div class="shopping-items">
              <div v-for="item in list" :key="item.id" :class="{ focused: store.focusItemId === item.id, selected: store.editor?.open && store.editor.item?.id === item.id }"
                   :data-item-id="item.id"
                   class="shopping-row" @click="open(item, $event)">
                <input :aria-label="t('item.done')" :checked="item.done" class="checkbox" type="checkbox" @change="toggleDone(item, $event.target.checked)"
                       @click.stop>
                <div class="shopping-row-body">
                  <div class="shopping-row-title">
                    <span :class="{ done: item.done }" class="item-title">{{ item.title }}</span>
                    <span v-if="item.priority" :class="item.priority" class="priority"><span
                        class="dot"></span>{{ t(`item.priority.${item.priority}`) }}</span>
                  </div>
                  <div v-if="item.due_at" class="item-meta">
                    <span v-if="item.due_at" class="shopping-row-meta-item"><Icon :size="13" name="calendar"/>{{
                        dateTime(item.due_at)
                      }}</span>
                  </div>
                </div>
              </div>
            </div>
          </template>
        </div>
      </div>
    </section>
  </div>
</template>
