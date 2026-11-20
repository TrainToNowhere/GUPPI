<script setup>
import {computed, nextTick, onMounted, ref, watch} from 'vue'
import {
  isCollapsed,
  leaveEditor,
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
import {SHOPPING_LIST_MIME, useGroupDrag} from '../groupDrag'

// The shopping lists: every list (the category of its items) is a group, and
// the group head is the whole list. `status` is the segment.
const props = defineProps({status: {type: String, default: 'open'}})
const items = ref([])

const listOf = item => (item.category || '').trim() || t('shopping.default_list')

const groups = computed(() => {
  const map = new Map()
  const newestFirst = [...items.value].sort((a, b) => (b.created_at || '').localeCompare(a.created_at || ''))
  for (const item of newestFirst) {
    const key = listOf(item)
    if (!map.has(key)) map.set(key, [])
    map.get(key).push(item)
  }
  return [...map.entries()].sort((a, b) => a[0].localeCompare(b[0]))
})

// Only the newest request counts, and the entry jumped to is revealed once
// (see ItemsView).
let loadSeq = 0
let revealedId = null

async function load() {
  const seq = ++loadSeq
  const params = new URLSearchParams({type: 'SHOPPING_ITEM', filter: props.status})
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
    // An entry jumped to must not sit in a folded list.
    const focused = items.value.find(item => item.id === focusId)
    if (!focused) return
    revealedId = focusId
    openGroup('SHOPPING_ITEM', listOf(focused))
    await nextTick()
    document.querySelector(`.entry-row[data-item-id="${focusId}"]`)?.scrollIntoView({
      block: 'center',
      behavior: 'smooth'
    })
  }
}

// The list name is free text, so every list takes a drop.
const drag = useGroupDrag({
  groupOf: listOf,
  accepts: () => true,
})

// The group header is the whole list: dragging it into the planner puts one
// step named after the list (its category) there. Only the open list can be
// dragged.
function startList(name, event) {
  event.dataTransfer.effectAllowed = 'copy'
  event.dataTransfer.setData('text/plain', name)
  event.dataTransfer.setData(SHOPPING_LIST_MIME, JSON.stringify({title: name}))
}

async function open(item, event) {
  if (hasTextSelection(event) || isLinkClick(event)) return
  // Clicking the open row again closes the detail — there is no X button,
  // the toggle is the way out.
  if (store.editor?.open && store.editor.item?.id === item.id) {
    await leaveEditor()
    return
  }
  await openEditor(item)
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

onMounted(load)
// The backend can change on its own, the segment and the search move the list.
watch(() => [store.dataTick, props.status, store.entryQuery], load)
</script>

<template>
  <div v-if="!groups.length" class="entries-empty">{{ t('entries.empty') }}</div>
  <template v-else>
    <div v-for="[name, list] in groups" :key="name" :class="{ 'drop-target': drag.target.value === name }"
         class="entry-group" @dragleave="drag.leave(name, $event)" @dragover="drag.over(name, $event)"
         @drop="drag.drop(name, $event)">
      <div :class="{ open: !isCollapsed('SHOPPING_ITEM', name) }" :draggable="status === 'open'"
           class="entry-group-head"
           @click="toggleCollapsed('SHOPPING_ITEM', name)" @dragstart="startList(name, $event)">
        <h3>{{ name }}</h3>
        <span class="pill">{{ badgeCount(list.length) }}</span>
        <Icon :size="15" class="entry-group-chevron" name="chevron"/>
      </div>
      <template v-if="!isCollapsed('SHOPPING_ITEM', name)">
        <EntryRow v-for="item in list" :key="item.id" :archived="status === 'archived'"
                  :focused="store.focusItemId === item.id" :item="item"
                  :selected="store.editor?.open && store.editor.item?.id === item.id"
                  @dragend="drag.end" @dragstart="drag.start(item, $event)" @open="open(item, $event)"
                  @toggle="(done, revert) => toggleDone(item, done, revert)"/>
      </template>
    </div>
  </template>
</template>
