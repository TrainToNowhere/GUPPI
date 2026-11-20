<script setup>
import Icon from '../ui/Icon.vue'
import SettingRow from './SettingRow.vue'
import {ICON_SIZE} from '../../icons'

// A settings row of outlined action buttons with a status note below them.
// Each action is {label, busy, run, icon?}; a busy action shows a spinner
// instead of its icon. The default slot follows the buttons (e.g. a hidden
// file input).
defineProps({
  label: {type: String, required: true},
  hint: {type: String, default: ''},
  note: {type: String, default: ''},
  actions: {type: Array, required: true},
})
</script>

<template>
  <SettingRow :hint="hint" :label="label">
    <div class="settings-actions">
      <button v-for="action in actions" :key="action.label" :disabled="action.busy" class="btn btn--outlined"
              type="button" @click="action.run">
        <span v-if="action.busy" class="spinner"></span>
        <Icon v-else-if="action.icon" :name="action.icon" :size="ICON_SIZE.button"/>
        {{ action.label }}
      </button>
      <slot/>
    </div>
    <template #note>{{ note }}</template>
  </SettingRow>
</template>
