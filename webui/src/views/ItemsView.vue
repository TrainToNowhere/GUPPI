<script setup>
import {computed, nextTick, onMounted, ref, watch} from 'vue'
import {
  isCollapsed,
  leaveEditor,
  loadCategories,
  notify,
  openEditor,
  openGroup,
  store,
  t,
  toggleCollapsed,
  updateCounts
} from '../store'
import {api} from '../api'
import {badgeCount, hasTextSelection, isLinkClick} from '../format'
import Icon from '../components/Icon.vue'
import EntryRow from '../components/EntryRow.vue'
import {useGroupDrag} from '../groupDrag'

// Tasks, ideas, goals and notes: the entries of one type, filed by category.
// `status` is the segment (open, done, archived, all); the search text comes
// from the store.
const props = defineProps({
  kind: {type: String, required: true},
  status: {type: String, default: 'open'},
})
const items = ref([])

// Category groups in the order of the category list; a category that is not
// on the list (an Android import) gets a group of its own behind them rather
// than disappearing, and the unsorted entries come last. Newest entries first.
const groups = computed(() => {
  const known = store.categories
  const map = new Map()
  const newestFirst = [...items.value].sort((a, b) => (b.created_at || '').localeCompare(a.created_at || ''))
  for (const item of newestFirst) {
    const key = (item.category || '').trim()
    if (!map.has(key)) map.set(key, [])
    map.get(key).push(item)
  }
  const rank = name => (name === '' ? 2 : known.includes(name) ? 0 : 1)
  return [...map.entries()].sort(([a], [b]) => rank(a) - rank(b)
      || (rank(a) === 0 ? known.indexOf(a) - known.indexOf(b) : a.localeCompare(b)))
})

// A row moves to "Unsortiert" or to a category on the list. A group of a
// category that is not on the list takes no drop: the backend would refuse the
// value, and the list must not grow behind the user's back.
const drag = useGroupDrag({
  groupOf: item => (item.category || '').trim(),
  accepts: name => name === '' || store.categories.includes(name),
})

function groupLabel(name) {
  return name || t('taxonomy.category.none')
}

// Only the newest request counts: a slower answer for an older segment or
// search text must not overwrite the list.
let loadSeq = 0
// The entry jumped to is revealed once (its group opened, scrolled into view);
// later reloads must not reopen a group the user folded or scroll away.
let revealedId = null

async function load() {
  const seq = ++loadSeq
  const params = new URLSearchParams({type: props.kind, filter: props.status})
  if (store.entryQuery) params.set('query', store.entryQuery)
  let data
  try {
    data = await api(`/api/items?${params}`)
  } catch (error) {
    if (seq === loadSeq) notify(error.message, 'error')
    return
  }
  if (seq !== loadSeq) return
  items.value = data.items
  store.entryHits = data.items.length
  const focusId = store.focusItemId
  if (focusId && focusId !== revealedId) {
    // An entry jumped to must not sit in a folded group.
    const focused = items.value.find(item => item.id === focusId)
    if (!focused) return
    revealedId = focusId
    openGroup(props.kind, (focused.category || '').trim())
    await nextTick()
    document.querySelector(`.entry-row[data-item-id="${focusId}"]`)?.scrollIntoView({
      block: 'center',
      behavior: 'smooth'
    })
  }
}

async function toggleDone(item, done, revert) {
  try {
    await api(`/api/items/${item.id}/done`, {method: 'POST', body: JSON.stringify({done})})
  } catch (error) {
    revert?.()
    notify(error.message, 'error')
    return
  }
  await updateCounts()
  await load()
}

async function open(item, event) {
  if (hasTextSelection(event) || isLinkClick(event)) return
  // Clicking the row that is already open closes the detail — there is no X
  // button, the toggle is the way out.
  if (store.editor?.open && store.editor.item?.id === item.id) {
    await leaveEditor()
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
// The backend can change on its own, the segment and the search move the list.
watch(() => [store.dataTick, props.status, store.entryQuery], load)
</script>

<template>
  <div v-if="!groups.length" class="entries-empty">{{ t('entries.empty') }}</div>
  <template v-else>
    <div v-for="[name, list] in groups" :key="name" :class="{ 'drop-target': drag.target.value === name }"
         class="entry-group" @dragleave="drag.leave(name, $event)" @dragover="drag.over(name, $event)"
         @drop="drag.drop(name, $event)">
      <div :class="{ open: !isCollapsed(kind, name) }" class="entry-group-head" @click="toggleCollapsed(kind, name)">
        <h3>{{ groupLabel(name) }}</h3>
        <span class="pill">{{ badgeCount(list.length) }}</span>
        <Icon :size="15" class="entry-group-chevron" name="chevron"/>
      </div>
      <template v-if="!isCollapsed(kind, name)">
        <EntryRow v-for="item in list" :key="item.id" :archived="status === 'archived'"
                  :checkable="item.type !== 'NOTE'" :focused="store.focusItemId === item.id" :item="item"
                  :selected="store.editor?.open && store.editor.item?.id === item.id"
                  @dragend="drag.end" @dragstart="drag.start(item, $event)" @open="open(item, $event)"
                  @toggle="(done, revert) => toggleDone(item, done, revert)"/>
      </template>
    </div>
  </template>
</template>
