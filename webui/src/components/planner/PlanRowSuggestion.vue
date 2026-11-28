<script setup>
import {computed} from 'vue'
import {t} from '../../store'
import {ICON_SIZE} from '../../icons'
import Icon from '../ui/Icon.vue'

// A suggestion of the AI draft: a ghost row with its bar, accept or dismiss.
const props = defineProps({row: {type: Object, required: true}})
const emit = defineEmits(['accept', 'reject'])

const indent = computed(() => ({'--depth': Math.max(0, (props.row.depth || 1) - 1)}))
</script>

<template>
  <div :data-suggestion-id="row.id" class="gt-row gt-row--ghost">
    <div :style="indent" class="gt-left">
      <span class="gt-icon gt-icon--ghost"><Icon :size="ICON_SIZE.row" name="ai"/></span>
      <div class="gt-name">
        <span :data-tip="row.item.title" class="gt-title truncate tip">{{ row.item.title }}</span>
        <span class="gt-meta truncate">{{ t('planner.suggestion') }}<template v-if="row.meta"> · {{
            row.meta
          }}</template></span>
      </div>
      <button :aria-label="t('planner.accept')" :data-tip="t('planner.accept')" class="gt-btn gt-btn--accept tip"
              type="button" @click="emit('accept', row.id)">
        <Icon :size="ICON_SIZE.row" name="check"/>
      </button>
      <button :aria-label="t('planner.reject')" :data-tip="t('planner.reject')" class="gt-btn tip"
              type="button" @click="emit('reject', row.id)">
        <Icon :size="ICON_SIZE.row" name="x"/>
      </button>
    </div>
    <div class="gt-time">
      <template v-if="row.geo?.visible">
        <span v-if="row.geo.milestone" :style="{ '--x': row.geo.x }"
              class="gt-milestone gt-milestone--ghost"></span>
        <span v-else :style="{ '--x': row.geo.x, '--n': row.geo.n }" class="gt-bar gt-bar--ghost"></span>
      </template>
    </div>
  </div>
</template>
