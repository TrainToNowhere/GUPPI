<script setup>
import {t} from '../store'
import {dateTime, itemTags} from '../format'

// One row of the entries list: checkbox, title, the stamp line (when it was
// captured, then the tags) and the priority pill. Tasks, ideas, goals, notes
// and shopping items all look the same; the view around it decides the groups
// and handles the events.
// An archived row shows its checkbox but does not act on it: ticking it off
// must not silently bring the entry back. The status field in the detail
// pane is the way to restore it.
defineProps({
  item: {type: Object, required: true},
  selected: {type: Boolean, default: false},
  focused: {type: Boolean, default: false},
  // Notes are read, not ticked off.
  checkable: {type: Boolean, default: true},
  archived: {type: Boolean, default: false},
})
const emit = defineEmits(['open', 'toggle', 'dragstart', 'dragend'])
</script>

<template>
  <div :class="{ selected, focused }" :data-item-id="item.id" class="entry-row" draggable="true"
       @click="emit('open', $event)" @dragend="emit('dragend', $event)" @dragstart="emit('dragstart', $event)">
    <input v-if="checkable" :aria-label="t('item.done')" :checked="item.done" :disabled="archived" class="checkbox"
           type="checkbox" @change="emit('toggle', $event.target.checked)" @click.stop>
    <div class="entry-row-body">
      <div class="entry-row-head">
        <span :class="{ done: item.done }" class="entry-row-title">{{ item.title }}</span>
        <span v-if="item.plan_kind" class="plan-badge">{{ t('planner.badge') }}</span>
        <span v-else-if="item.parent_id != null" class="plan-badge">{{ t('planner.badge.planned') }}</span>
      </div>
      <div class="entry-row-meta">
        <span class="entry-row-stamp">{{ dateTime(item.created_at) }}</span>
        <span v-if="item.tags?.length" class="entry-row-tags">{{ itemTags(item) }}</span>
      </div>
    </div>
    <span v-if="item.priority" :class="{ 'pill--high': item.priority === 'HIGH' }" class="pill entry-row-prio">{{
        t(`item.priority.${item.priority}`)
      }}</span>
  </div>
</template>
