<script setup>
import {computed} from 'vue'
import {isCollapsed, store, t, toggleCollapsed} from '../store'
import {badgeCount, itemFacts, itemTags, itemTime} from '../format'
import {ENTRY_MIME} from '../groupDrag'
import Icon from './Icon.vue'

// The left column of the planner: the open entries that sit in no plan yet,
// grouped by type. A row is dragged onto a plan (the parent handles the drop);
// a click opens the entry. The order inside a group is the order of the API.
const props = defineProps({
  items: {type: Array, default: () => []},
})
const emit = defineEmits(['open'])

const GROUPS = [
  {type: 'TASK', label: 'nav.tasks'},
  {type: 'SHOPPING_ITEM', label: 'nav.shopping'},
  {type: 'IDEA', label: 'nav.ideas'},
  {type: 'GOAL', label: 'nav.goals'},
]

const groups = computed(() => GROUPS
    .map((group) => ({...group, list: props.items.filter((item) => item.type === group.type)}))
    .filter((group) => group.list.length))

const kind = (type) => `PLANNER_${type}`

// Same payload as groupDrag.js: the id as text, the entry for the drop target.
function dragStart(item, event) {
  event.dataTransfer.effectAllowed = 'copyMove'
  event.dataTransfer.setData('text/plain', String(item.id))
  event.dataTransfer.setData(ENTRY_MIME, JSON.stringify({id: item.id, type: item.type, title: item.title}))
}

function isSelected(item) {
  return Boolean(store.editor?.open && store.editor.item?.id === item.id)
}
</script>

<template>
  <div class="plan-backlog">
    <div class="plan-backlog-head">{{ t('planner.backlog.title') }}</div>
    <div :aria-label="t('planner.backlog.list')" class="plan-backlog-body" role="list">
      <div v-for="group in groups" :key="group.type" class="group-list" role="listitem">
        <div :aria-expanded="!isCollapsed(kind(group.type), group.type)"
             :class="{ open: !isCollapsed(kind(group.type), group.type) }"
             class="group-head" role="button" tabindex="0"
             @click="toggleCollapsed(kind(group.type), group.type)"
             @keydown.enter.prevent="toggleCollapsed(kind(group.type), group.type)"
             @keydown.space.prevent="toggleCollapsed(kind(group.type), group.type)">
          <h3>{{ t(group.label) }}</h3><span class="group-badge">{{ badgeCount(group.list.length) }}</span>
          <span :style="{ transform: isCollapsed(kind(group.type), group.type) ? '' : 'rotate(180deg)' }"
                class="chevron"><Icon :size="18" name="chevron"/></span>
        </div>
        <div v-if="!isCollapsed(kind(group.type), group.type)" class="linear-list">
          <div v-for="item in group.list" :key="item.id" :class="{ selected: isSelected(item) }"
               :data-item-id="item.id" class="linear-row no-checkbox" draggable="true" tabindex="0"
               @click="emit('open', item)" @dragstart="dragStart(item, $event)"
               @keydown.enter.self.prevent="emit('open', item)">
            <div class="linear-row-body">
              <div class="linear-row-title">
                <span class="row-title">{{ item.title }}</span>
                <span v-if="item.priority && item.type !== 'IDEA'" :class="item.priority" class="priority"><span
                    class="dot"></span>{{ t(`item.priority.${item.priority}`) }}</span>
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
      <div v-if="!groups.length" class="plan-empty">{{ t('planner.backlog.empty') }}</div>
    </div>
  </div>
</template>
