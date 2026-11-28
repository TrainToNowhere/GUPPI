<script setup>
import {t} from '../../store'
import {ICON_SIZE} from '../../icons'
import Icon from '../ui/Icon.vue'

// The shell of the bars at the bottom of the planner: the fields (default
// slot), extra buttons (actions slot) and the close button. `label` names the
// region.
defineProps({label: {type: String, required: true}})
const emit = defineEmits(['close'])
</script>

<template>
  <section :aria-label="label" class="plan-bar">
    <slot/>
    <div class="plan-bar-actions">
      <slot name="actions"/>
      <button :aria-label="t('action.close')" :data-tip="t('action.close')"
              class="icon-btn icon-btn--toolbar tip tip--up" type="button" @click="emit('close')">
        <Icon :size="ICON_SIZE.toolbar" name="x"/>
      </button>
    </div>
  </section>
</template>
