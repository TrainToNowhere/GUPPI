<script setup>
import {computed} from 'vue'
import {t} from '../../store'
import {locale} from '../../format'
import {activateOnKey} from '../../dom'
import {appointmentMeta} from '../../ganttGeometry'
import {ICON_SIZE} from '../../icons'
import Icon from '../ui/Icon.vue'

// An appointment row of a plan card: context, not a step. `row.geo` is its
// place on the range (ganttGeometry); `wide` says the day cells are wide enough
// to print the time beside the bar.
const props = defineProps({
  row: {type: Object, required: true},
  wide: {type: Boolean, default: false},
})
const emit = defineEmits(['open'])

const indent = computed(() => ({'--depth': Math.max(0, (props.row.depth || 1) - 1)}))
const meta = computed(() => appointmentMeta(props.row.item, locale()))
</script>

<template>
  <div :data-appointment-id="row.id" class="gt-row gt-row--event" @click="emit('open', row.id)">
    <div :style="indent" class="gt-left">
      <span class="gt-icon gt-icon--event"><Icon :size="ICON_SIZE.row" name="calendar"/></span>
      <div class="gt-name">
        <span :data-tip="row.item.title" class="gt-title truncate tip">{{ row.item.title }}</span>
        <span class="gt-meta truncate">{{ meta }}</span>
      </div>
    </div>
    <div class="gt-time">
      <template v-if="row.geo?.visible">
        <span :aria-label="`${t('planner.appointment')}: ${row.geo.tip}`" :data-tip="row.geo.tip"
              :style="{ '--x': row.geo.x, '--n': row.geo.n }"
              class="gt-event tip" role="button"
              tabindex="0" @click.stop="emit('open', row.id)"
              @keydown="activateOnKey($event, () => emit('open', row.id))"></span>
        <span v-if="row.geo.time && wide" :style="{ '--x': row.geo.x + row.geo.n }"
              class="gt-side gt-side--muted">{{ row.geo.time }}</span>
      </template>
    </div>
  </div>
</template>
