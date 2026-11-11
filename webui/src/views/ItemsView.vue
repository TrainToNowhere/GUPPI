<script setup>
import {computed, nextTick, onMounted, ref, watch} from 'vue'
import {
  closeEditor,
  isCollapsed,
  loadCategories,
  openEditor,
  openGroup,
  setPage,
  store,
  t,
  toggleCollapsed,
  updateCounts
} from '../store'
import {api} from '../api'
import {badgeCount, hasTextSelection, isLinkClick, itemFacts, itemTags, itemTime} from '../format'
import Icon from '../components/Icon.vue'
import {useGroupDrag} from '../groupDrag'

const props = defineProps({kind: {type: String, required: true}})
const items = ref([])
const counts = ref({open: 0, today: 0, done: 0, all: 0})
const info = computed(() => ({
  TASK: {subtitle: 'tasks.subtitle', newKey: 'tasks.new', nav: 'nav.tasks'},
  IDEA: {subtitle: 'ideas.subtitle', newKey: 'ideas.new', nav: 'nav.ideas'},
  GOAL: {subtitle: 'goals.subtitle', newKey: 'goals.new', nav: 'nav.goals'},
  NOTE: {subtitle: 'wiki.subtitle', newKey: 'wiki.new', nav: 'nav.wiki'},
}[props.kind]))

const filterKeys = computed(() => props.kind === 'NOTE' ? [] : ['open', 'today', 'done', 'all'])
const filter = computed(() => store.filters[props.kind] || 'open')
// The header badge counts the open entries in this view — the number that
// still needs attention, not every entry ever created.
const openCount = computed(() => counts.value.open ?? items.value.filter(item => !item.done).length)

// Category groups, alphabetical, with the unsorted entries last. An entry
// without a category is grouped under '' and labelled "Unsortiert"; a
// category that is not on the list (an Android import) gets a group of its own
// rather than disappearing.
const groups = computed(() => {
  const map = new Map()
  for (const item of items.value) {
    const key = (item.category || '').trim()
    if (!map.has(key)) map.set(key, [])
    map.get(key).push(item)
  }
  return [...map.entries()].sort(([a], [b]) => (a === '') - (b === '') || a.localeCompare(b))
})

// A row moves to "Unsortiert" or to a category on the list. A group of a
// category that is not on the list (an Android import) takes no drop: the
// backend would refuse the value, and the list must not grow behind the
// user's back.
const drag = useGroupDrag({
  groupOf: item => (item.category || '').trim(),
  accepts: name => name === '' || store.categories.includes(name),
})

function groupLabel(name) {
  return name || t('taxonomy.category.none')
}

function groupCount(list) {
  // Notes are never done, so their groups count entries rather than open ones.
  return badgeCount(props.kind === 'NOTE' ? list.length : list.filter(item => !item.done).length)
}

async function load() {
  const params = new URLSearchParams({type: props.kind, filter: filter.value})
  const data = await api(`/api/items?${params}`)
  items.value = data.items
  counts.value = data.counts
  setPage({
    title: t(info.value.nav),
    subtitle: t(info.value.subtitle),
    count: openCount.value,
  })
  if (store.focusItemId) {
    // An entry jumped to must not sit in a folded group.
    const focused = items.value.find(item => item.id === store.focusItemId)
    if (focused) openGroup(props.kind, (focused.category || '').trim())
    await nextTick()
    document.querySelector(`.linear-row[data-item-id="${store.focusItemId}"]`)?.scrollIntoView({
      block: 'center',
      behavior: 'smooth'
    })
  }
}

function setFilter(key) {
  store.filters[props.kind] = key;
  load()
}

async function toggleDone(item, done) {
  await api(`/api/items/${item.id}/done`, {method: 'POST', body: JSON.stringify({done})})
  await updateCounts();
  await load()
}

async function open(item, event) {
  if (hasTextSelection(event) || isLinkClick(event)) return
  // Clicking the same row that is already open closes the editor — there is
  // no X button, the toggle is the way out.
  if (store.editor?.open && store.editor.item?.id === item.id) {
    closeEditor();
    return
  }
  await openEditor(item)
}

onMounted(() => {
  load()
  // The drop targets are the categories on the list.
  if (!store.categories.length) loadCategories().catch(() => {
  })
})
// The backend can change on its own — reload when it says so.
watch(() => store.dataTick, load)
</script>

<template>
  <div class="page-fill list-page">
    <div v-if="filterKeys.length" class="filters">
      <button v-for="key in filterKeys" :key="key" :class="{ active: filter === key }" class="chip"
              @click="setFilter(key)">{{ t(`tasks.filter.${key}`, {n: counts[key] ?? 0}) }}
      </button>
    </div>
    <section class="list-pane">
      <div v-if="!items.length" class="empty">
        <div class="empty-illust">○</div>
        {{ t('list.empty') }}
      </div>
      <div v-else class="category-groups">
        <div v-for="[name, list] in groups" :key="name" :class="{ 'drop-target': drag.target.value === name }"
             class="group-list" @dragleave="drag.leave(name, $event)" @dragover="drag.over(name, $event)"
             @drop="drag.drop(name, $event)">
          <div :class="{ open: !isCollapsed(kind, name) }" class="group-head" @click="toggleCollapsed(kind, name)">
            <h3>{{ groupLabel(name) }}</h3><span class="group-badge">{{ groupCount(list) }}</span>
            <span :style="{ transform: isCollapsed(kind, name) ? '' : 'rotate(180deg)' }" class="chevron"><Icon
                :size="18" name="chevron"/></span>
          </div>
          <div v-if="!isCollapsed(kind, name)" class="linear-list">
            <div v-for="item in list" :key="item.id"
                 :class="{ focused: store.focusItemId === item.id, selected: store.editor?.open && store.editor.item?.id === item.id, 'no-checkbox': item.type === 'NOTE' }"
                 :data-item-id="item.id" class="linear-row" draggable="true" @click="open(item, $event)"
                 @dragend="drag.end" @dragstart="drag.start(item, $event)">
              <input :aria-label="t('item.done')" :checked="item.done" :disabled="item.type === 'NOTE'" class="checkbox"
                     type="checkbox" @change="toggleDone(item, $event.target.checked)" @click.stop>
              <div class="linear-row-body">
                <div class="linear-row-title">
                  <span :class="{ done: item.done }" class="row-title">{{ item.title }}</span>
                  <span v-if="item.priority && item.type !== 'IDEA' && item.type !== 'NOTE'" :class="item.priority"
                        class="priority"><span class="dot"></span>{{ t(`item.priority.${item.priority}`) }}</span>
                </div>
                <div v-if="itemTime(item) || itemFacts(item).length || itemTags(item)" class="linear-row-meta">
                  <span v-if="itemTime(item)" class="linear-row-meta-item time"><Icon :size="13" name="calendar"/>{{
                      itemTime(item)
                    }}</span>
                  <span v-for="fact in itemFacts(item)" :key="fact.icon" :title="fact.title"
                        class="linear-row-meta-item">
                    <Icon :name="fact.icon" :size="13"/>
                    <span v-if="fact.text">{{ fact.text }}</span>
                  </span>
                  <span v-if="itemTags(item)" class="linear-row-meta-item tags">{{ itemTags(item) }}</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  </div>
</template>
