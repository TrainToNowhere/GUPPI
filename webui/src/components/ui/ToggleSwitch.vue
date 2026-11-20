<script setup>
import {t} from '../../store'

// An on/off switch: a pill with a knob and the word "On" or "Off" beside it.
const props = defineProps({
  modelValue: {type: Boolean, default: false},
  label: {type: String, default: ''},
  disabled: {type: Boolean, default: false},
})
const emit = defineEmits(['update:modelValue'])

function toggle() {
  if (!props.disabled) emit('update:modelValue', !props.modelValue)
}
</script>

<template>
  <button :aria-checked="modelValue" :aria-label="label || undefined" :class="{ 'is-on': modelValue }"
          :disabled="disabled" class="toggle-switch" role="switch" type="button" @click="toggle">
    <span class="toggle-track"><span class="toggle-knob"></span></span>
    <span class="toggle-text">{{ modelValue ? t('toggle.on') : t('toggle.off') }}</span>
  </button>
</template>
