<script setup>
import {computed} from 'vue'
import {t} from '../../store'
import {dateTime, dueLabel, itemTags} from '../../format'
import {isOverdue} from '../../dates'
import {phone} from '../../viewport'

// One row of the entries list: checkbox, title, the stamp line (when it is
// due, when it was captured, then the tags) and the priority pill. The due
// label is the one the search and the chat bubbles show — the list was the one
// view of an entry that did not say when it is due (lived in, E64). Tasks, ideas, goals, notes
// and shopping items all look the same; the view around it decides the groups
// and handles the events.
// An archived row shows its checkbox but does not act on it: ticking it off
// must not silently bring the entry back. The status field in the detail
// pane is the way to restore it.
// A shopping item on the phone (task 1735: the list is used in the shop): the
// box sits in a thumb-wide tap area the height of the row, and the capture
// date, which says nothing while shopping, is left out.
const props = defineProps({
  item: {type: Object, required: true},
  selected: {type: Boolean, default: false},
  focused: {type: Boolean, default: false},
  // Notes are read, not ticked off.
  checkable: {type: Boolean, default: true},
  archived: {type: Boolean, default: false},
})
const emit = defineEmits(['open', 'toggle', 'dragstart', 'dragend'])

const shopping = computed(() => props.item.type === 'SHOPPING_ITEM')
const showStamp = computed(() => !(shopping.value && phone.value))
const showDue = computed(() => Boolean(props.item.due_at && !props.item.done))
const hasMeta = computed(() => showStamp.value || showDue.value || Boolean(props.item.tags?.length))

// The checkbox is not bound to the item (the list reloads after the request):
// a failed request calls `revert` to put the box back.
function onToggle(event) {
  const box = event.target
  emit('toggle', box.checked, () => {
    box.checked = !box.checked
  })
}

// The row opens with Enter or Space — but only when the row itself has the
// focus, so Space on the checkbox still ticks it.
function onKey(event) {
  if (event.target !== event.currentTarget) return
  if (event.key !== 'Enter' && event.key !== ' ') return
  event.preventDefault()
  emit('open', event)
}
</script>

<template>
  <div :aria-pressed="selected"
       :class="{ 'is-selected': selected, 'is-focused': focused, 'entry-row--shopping': shopping }" :data-item-id="item.id"
       class="entry-row"
       draggable="true" role="button" tabindex="0"
       @click="emit('open', $event)" @dragend="emit('dragend', $event)" @dragstart="emit('dragstart', $event)"
       @keydown="onKey">
    <label v-if="checkable" class="entry-row-tick" @click.stop>
      <input :aria-label="t('item.done')" :checked="item.done" :disabled="archived" class="checkbox"
             type="checkbox" @change="onToggle" @click.stop>
    </label>
    <div class="entry-row-body">
      <div class="entry-row-head">
        <span :class="{ 'is-done': item.done }" class="entry-row-title truncate">{{ item.title }}</span>
        <span v-if="item.plan_kind" class="plan-badge">{{ t('planner.badge') }}</span>
        <span v-else-if="item.parent_id != null" class="plan-badge">{{ t('planner.badge.planned') }}</span>
      </div>
      <div v-if="hasMeta" class="entry-row-meta truncate">
        <span v-if="showDue" :class="{ 'is-overdue': isOverdue(item.due_at, new Date()) }"
              class="entry-row-due">{{ dueLabel(item.due_at) }}</span>
        <span v-if="showStamp" class="entry-row-stamp">{{ dateTime(item.created_at) }}</span>
        <span v-if="item.tags?.length" class="entry-row-tags">{{ itemTags(item) }}</span>
      </div>
    </div>
    <span v-if="item.priority" :class="{ 'pill--high': item.priority === 'HIGH' }" class="pill entry-row-prio">{{
        t(`item.priority.${item.priority}`)
      }}</span>
  </div>
</template>
