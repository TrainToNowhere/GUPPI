<script setup>
import {computed} from 'vue'
import {t} from '../../store'
import {typeIcon} from '../../nav'
import {activateOnKey} from '../../dom'
import {ICON_SIZE} from '../../icons'
import Icon from '../ui/Icon.vue'

// A step row of a plan card: an entry of the plan with its bar (or diamond for
// a milestone). `row.geo` is its place on the range (ganttGeometry), `row.meta`
// its dates. The bar's pointer and key handling lives in the card
// (useBarDrag): the row passes the events up.
const props = defineProps({
  row: {type: Object, required: true},
  selected: {type: Boolean, default: false},
})
const emit = defineEmits(['select', 'toggleDone', 'barDown', 'barKey'])

const indent = computed(() => ({'--depth': Math.max(0, (props.row.depth || 1) - 1)}))
const icon = computed(() => props.row.item.is_milestone ? 'goals' : typeIcon(props.row.item.type))
</script>

<template>
  <div :class="{ 'is-done': row.item.done, 'is-selected': selected }" :data-row-id="row.id" class="gt-row gt-row--step">
    <div :aria-pressed="selected" :style="indent" class="gt-left" role="button"
         tabindex="0" @click="emit('select', row.id)"
         @keydown="activateOnKey($event, () => emit('select', row.id))">
      <button :aria-label="t('item.done')" :aria-pressed="row.item.done" :data-tip="t('item.done')"
              class="gt-icon gt-icon--toggle tip" type="button"
              @click.stop="emit('toggleDone', { id: row.id, done: !row.item.done })">
        <Icon :name="row.item.done ? 'check' : icon" :size="ICON_SIZE.row"/>
      </button>
      <div class="gt-name">
        <span :data-tip="row.item.title" class="gt-title truncate tip">{{ row.item.title }}</span>
        <span class="gt-meta truncate">{{ row.meta }}</span>
      </div>
    </div>
    <div class="gt-time">
      <template v-if="row.geo?.visible">
        <span v-if="row.geo.milestone"
              :aria-label="row.item.title" :class="{ 'is-dragging': row.geo.dragging }"
              :style="{ '--x': row.geo.x }" class="gt-milestone" role="button" tabindex="0"
              @keydown="emit('barKey', $event)" @pointerdown="emit('barDown', $event, 'move')"></span>
        <span v-else :aria-label="`${row.item.title}, ${row.meta}`" :class="{ 'is-dragging': row.geo.dragging }"
              :style="{ '--x': row.geo.x, '--n': row.geo.n }" class="gt-bar" role="button" tabindex="0"
              @keydown="emit('barKey', $event)" @pointerdown="emit('barDown', $event, 'move')">
          <Icon v-if="row.item.done" :size="ICON_SIZE.badge" class="gt-bar-check" name="check"/>
          <span :data-tip="t('planner.handle')" aria-hidden="true" class="gt-handle tip"
                @pointerdown.stop.prevent="emit('barDown', $event, 'resize')"><i></i></span>
        </span>
        <span v-if="row.geo.milestone" :class="{ 'is-dragging': row.geo.dragging }" :style="{ '--x': row.geo.x + 0.5 }"
              class="gt-side gt-side--milestone">{{ row.geo.label || row.item.title }}</span>
        <span v-else-if="row.geo.label" :style="{ '--x': row.geo.x + row.geo.n }"
              class="gt-side is-dragging">{{ row.geo.label }}</span>
      </template>
    </div>
  </div>
</template>
