<script setup>
import {computed, ref} from 'vue'
import {t} from '../store'
import {asDate, locale} from '../format'
import {planRows} from '../planOrder'
import Icon from './Icon.vue'

// The left column of the planner: one single-line row per plan entry, then the
// AI suggestions. Every row has the height --planner-row, so the chart next to
// the list can draw its bars in the same rows (see planOrder.js for the order).
const props = defineProps({
  entries: {type: Array, default: () => []},
  suggestions: {type: Array, default: () => []},
  planId: {type: Number, default: null},
})
const emit = defineEmits(['add', 'detach', 'accept', 'reject', 'open'])

const rows = computed(() => planRows(props.entries, props.suggestions))
const newTitle = ref('')

function short(iso) {
  const date = asDate(iso)
  return date ? new Intl.DateTimeFormat(locale(), {day: '2-digit', month: '2-digit'}).format(date) : ''
}

// "03.11.–14.11.", or one date when start and due fall on the same day or only
// a due date is set; empty without a due date.
function range(item) {
  if (!item.due_at) return ''
  const due = short(item.due_at)
  const start = item.start_at ? short(item.start_at) : ''
  return start && start !== due ? `${start}–${due}` : due
}

function indent(row) {
  return {'--depth': Math.max(0, row.depth - 1)}
}

function add() {
  const title = newTitle.value.trim()
  if (!title) return
  emit('add', {title, parent_id: null})
  newTitle.value = ''
}
</script>

<template>
  <div :aria-label="t('planner.list')" class="plan-list" role="list">
    <div class="plan-list-head">{{ t('planner.plan') }}</div>
    <template v-for="row in rows" :key="row.kind + row.id">
      <div v-if="row.kind === 'entry'" :class="{ done: row.item.done }" :data-row-id="row.id" :style="indent(row)"
           class="planner-row plan-row" role="listitem">
        <span :class="{ milestone: row.item.is_milestone }"
              :title="row.item.is_milestone ? t('planner.milestone') : null"
              class="plan-marker"></span>
        <button class="plan-title" type="button" @click="emit('open', row.id)">{{ row.item.title }}</button>
        <span v-if="range(row.item)" class="plan-range">{{ range(row.item) }}</span>
        <span v-else class="plan-range plan-range--none">{{ t('planner.no_period') }}</span>
        <span :data-tip="t('planner.remove')" class="tip tip--right plan-action">
          <button :aria-label="t('planner.remove')" class="icon-btn" type="button" @click="emit('detach', row.id)">
            <Icon :size="16" name="x"/>
          </button>
        </span>
      </div>
      <div v-else :data-suggestion-id="row.id" :style="indent(row)" class="planner-row plan-row plan-row--suggestion"
           role="listitem">
        <span :class="{ milestone: row.item.is_milestone }" class="plan-marker"></span>
        <span :title="row.item.title" class="plan-title plan-title--static">{{ row.item.title }}</span>
        <span class="plan-tag">{{ t('planner.suggestion') }}</span>
        <button class="btn primary small" type="button" @click="emit('accept', row.id)">{{
            t('planner.accept')
          }}
        </button>
        <button class="btn ghost small" type="button" @click="emit('reject', row.id)">{{ t('planner.reject') }}</button>
      </div>
    </template>
    <div v-if="!rows.length" class="plan-empty">{{ t('planner.empty') }}</div>
    <div class="planner-row plan-row plan-row--add">
      <input v-model="newTitle" :aria-label="t('planner.add.placeholder')" :placeholder="t('planner.add.placeholder')"
             maxlength="500"
             class="plan-add-input" type="text" @keydown.enter.prevent="add">
    </div>
  </div>
</template>
