<script setup>
// One row of a settings card: the label and its muted description on the left,
// the control (default slot) and an optional note below it on the right.
defineProps({
  label: {type: String, required: true},
  hint: {type: String, default: ''},
  forId: {type: String, default: ''},
})
</script>

<template>
  <div class="setting">
    <div class="setting-context">
      <label v-if="forId" :for="forId" class="setting-label">{{ label }}</label>
      <div v-else class="setting-label">{{ label }}</div>
      <div v-if="hint" class="setting-hint">{{ hint }}</div>
    </div>
    <div class="setting-control">
      <slot/>
      <div v-if="$slots.note" class="setting-note">
        <slot name="note"/>
      </div>
    </div>
  </div>
</template>
