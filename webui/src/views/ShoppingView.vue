<script setup>
import {computed, nextTick, onMounted, ref, watch} from 'vue'
import {
  closeEditor,
  isCollapsed,
  openEditor,
  openGroup,
  setBacklogPage,
  store,
  t,
  toggleCollapsed,
  updateCounts
} from '../store'
import {api} from '../api'
import {badgeCount, dateTime, hasTextSelection, isLinkClick} from '../format'
import Icon from '../components/Icon.vue'
import {SHOPPING_LIST_MIME, useGroupDrag} from '../groupDrag'

const items = ref([])
const counts = ref({open: 0, today: 0, done: 0, all: 0})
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
  const data = await api(`/api/items?${params}`)
  items.value = data.items
  counts.value = data.counts
  setBacklogPage({
    title: t('nav.shopping'),
    subtitle: t('shopping.subtitle', {lists: groups.value.length, open: counts.value.open}),
    count: openCount.value,
  })
  if (store.focusItemId) {
    // An entry jumped to must not sit in a folded list.
    const focused = items.value.find(item => item.id === store.focusItemId)
    if (focused) openGroup('SHOPPING_ITEM', (focused.category || '').trim() || t('shopping.default_list'))
    await nextTick()
    document.querySelector(`.shopping-row[data-item-id="${store.focusItemId}"]`)?.scrollIntoView({
      block: 'center',
      behavior: 'smooth'
    })
  }
}

// The list name is free text, so every list takes a drop.
const drag = useGroupDrag({
  groupOf: item => (item.category || '').trim() || t('shopping.default_list'),
  accepts: () => true,
})

// The group header is the whole list: dragging it into the planner puts one
// step named after the list (its category) there.
function startList(name, event) {
  event.dataTransfer.effectAllowed = 'copy'
  event.dataTransfer.setData('text/plain', name)
  event.dataTransfer.setData(SHOPPING_LIST_MIME, JSON.stringify({title: name}))
}

function setFilter(key) {
  store.filters.SHOPPING_ITEM = key
}

function toggleGroup(name) {
  toggleCollapsed('SHOPPING_ITEM', name)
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
      <div v-if="!groups.length" class="empty">
        <div class="empty-illust">○</div>
        {{ t('shopping.empty') }}
      </div>
      <div v-else class="category-groups">
        <div v-for="[name, list] in groups" :key="name" :class="{ 'drop-target': drag.target.value === name }"
             class="group-list" @dragleave="drag.leave(name, $event)" @dragover="drag.over(name, $event)"
             @drop="drag.drop(name, $event)">
          <div :class="{ open: !isCollapsed('SHOPPING_ITEM', name) }" class="group-head" draggable="true"
               @click="toggleGroup(name)" @dragstart="startList(name, $event)">
            <h3>{{ name }}</h3><span class="group-badge">{{ badgeCount(list.filter(i => !i.done).length) }}</span>
            <span :style="{ transform: isCollapsed('SHOPPING_ITEM', name) ? '' : 'rotate(180deg)' }" class="chevron"><Icon
                :size="18" name="chevron"/></span>
          </div>
          <template v-if="!isCollapsed('SHOPPING_ITEM', name)">
            <div class="group-items">
              <div v-for="item in list" :key="item.id" :class="{ focused: store.focusItemId === item.id, selected: store.editor?.open && store.editor.item?.id === item.id }"
                   :data-item-id="item.id" class="shopping-row" draggable="true" @click="open(item, $event)"
                   @dragend="drag.end" @dragstart="drag.start(item, $event)">
                <input :aria-label="t('item.done')" :checked="item.done" class="checkbox" type="checkbox" @change="toggleDone(item, $event.target.checked)"
                       @click.stop>
                <div class="shopping-row-body">
                  <div class="shopping-row-title">
                    <span :class="{ done: item.done }" class="item-title">{{ item.title }}</span>
                    <span v-if="item.parent_id != null" class="plan-badge">{{ t('planner.badge.planned') }}</span>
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
