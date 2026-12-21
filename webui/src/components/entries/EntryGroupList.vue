<script setup>
import {isCollapsed, store, t, toggleCollapsed} from '../../store'
import {badgeCount} from '../../format'
import {ICON_SIZE} from '../../icons'
import {useEntryList} from '../../composables/useEntryList'
import {notify} from '../../notify'
import {SHOPPING_LIST_MIME} from '../../groupDrag'
import Icon from '../ui/Icon.vue'
import EntryRow from './EntryRow.vue'
import ShoppingExtras from './ShoppingExtras.vue'

// The entries of one type in groups. `status` is the segment (open, done,
// archived, all); the search text comes from the store.
// - Tasks, ideas, goals and notes: filed by category. Groups follow the
//   category list; a category that is not on the list (an Android import) gets
//   a group of its own behind them rather than disappearing, and the unsorted
//   entries come last. A row can be dropped on "Unsortiert" or on a category
//   on the list.
// - Shopping lists: every list (the category of its items) is a group, sorted
//   by name, and the group head is the whole list. The list name is free text,
//   so every list takes a drop.
const props = defineProps({
  type: {type: String, required: true},
  status: {type: String, default: 'open'},
})

const shopping = props.type === 'SHOPPING_ITEM'
const category = item => (item.category || '').trim()

const {groups, drag, toggleDone, open} = useEntryList(shopping
    ? {
      type: () => props.type,
      status: () => props.status,
      groupOf: item => category(item) || t('shopping.default_list'),
      orderGroups: entries => entries.sort((a, b) => a[0].localeCompare(b[0])),
      accepts: () => true,
    }
    : {
      type: () => props.type,
      status: () => props.status,
      groupOf: category,
      orderGroups(entries) {
        const known = store.categories
        const rank = name => (name === '' ? 2 : known.includes(name) ? 0 : 1)
        return entries.sort(([a], [b]) => rank(a) - rank(b)
            || (rank(a) === 0 ? known.indexOf(a) - known.indexOf(b) : a.localeCompare(b)))
      },
      // A group of a category that is not on the list takes no drop: the
      // backend would refuse the value, and the list must not grow behind the
      // user's back.
      accepts: name => name === '' || store.categories.includes(name),
      // The drop targets are the categories on the list.
      loadDropTargets: true,
    })

function groupLabel(name) {
  return name || t('taxonomy.category.none')
}

// The group header of a shopping list is the whole list: dragging it into the
// planner puts one step named after the list (its category) there. Only the
// open list can be dragged.

// A shopping item ticked off leaves the open list at once; in the shop a thumb
// that missed must be able to take it back (task 1735).
async function tick(item, done, revert) {
  if (!await toggleDone(item, done, revert) || !shopping || !done) return
  notify(t('shopping.ticked', {title: item.title}), 'ok', t('action.undo'), () => toggleDone(item, false))
}
function startList(name, event) {
  event.dataTransfer.effectAllowed = 'copy'
  event.dataTransfer.setData('text/plain', name)
  event.dataTransfer.setData(SHOPPING_LIST_MIME, JSON.stringify({title: name}))
}
</script>

<template>
  <ShoppingExtras v-if="shopping && status === 'open'"/>
  <div v-if="!groups.length" class="entries-empty">{{ t('entries.empty') }}</div>
  <template v-else>
    <div v-for="[name, list] in groups" :key="name" :class="{ 'is-drop-target': drag.target.value === name }"
         class="entry-group" @dragleave="drag.leave(name, $event)" @dragover="drag.over(name, $event)"
         @drop="drag.drop(name, $event)">
      <div :class="{ 'is-open': !isCollapsed(type, name) }" :draggable="shopping ? status === 'open' : undefined"
           class="entry-group-head" @click="toggleCollapsed(type, name)"
           @dragstart="shopping && startList(name, $event)">
        <h3 class="truncate">{{ groupLabel(name) }}</h3>
        <span class="pill">{{ badgeCount(list.length) }}</span>
        <Icon :size="ICON_SIZE.row" class="entry-group-chevron" name="chevron"/>
      </div>
      <template v-if="!isCollapsed(type, name)">
        <EntryRow v-for="item in list" :key="item.id" :archived="status === 'archived'"
                  :checkable="item.type !== 'NOTE'" :focused="store.focusItemId === item.id" :item="item"
                  :selected="store.editor?.open && store.editor.item?.id === item.id"
                  @dragend="drag.end" @dragstart="drag.start(item, $event)" @open="open(item, $event)"
                  @toggle="(done, revert) => tick(item, done, revert)"/>
      </template>
    </div>
  </template>
</template>
