<script setup>
import {computed} from 'vue'
import {store, t} from '../store'
import {appointmentTimeParts} from '../format'
import Icon from './Icon.vue'

// One appointment as a row: start and end time on the left, title and
// category on the right. The calendar and the overview's "today" card show
// appointments the same way; the row only reports what was clicked.
const props = defineProps({
  item: {type: Object, required: true},
  // The calendar offers deleting on hover; the overview does not.
  deletable: {type: Boolean, default: false},
})
const emit = defineEmits(['edit', 'delete'])

const time = computed(() => props.item.all_day
    ? {start: t('appointments.all_day'), end: ''}
    : appointmentTimeParts(props.item))
</script>

<template>
  <div :class="{ focused: store.focusItemId === item.id }" :data-item-id="item.id" class="agenda-item"
       @click="emit('edit', item, $event)">
    <span class="agenda-time">
      <span>{{ time.start }}</span>
      <span v-if="time.end" class="agenda-time-end">{{ time.end }}</span>
    </span>
    <div class="agenda-body">
      <div class="atitle">{{ item.title }}</div>
      <div v-if="item.category" class="asub">{{ item.category }}</div>
    </div>
    <span v-if="item.recurrence" class="recurrence-badge"><Icon :size="12" name="refresh"/></span>
    <button v-if="deletable" :aria-label="t('appointments.delete')" :data-tip="t('appointments.delete')"
            class="icon-btn row-delete tip tip--right" @click.stop="emit('delete', item)">
      <Icon :size="15" name="x"/>
    </button>
  </div>
</template>
