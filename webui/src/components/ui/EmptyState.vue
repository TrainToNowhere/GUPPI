<script setup>
// A centered "nothing here" note: the text (default slot), an optional
// illustration glyph and an optional action below.
defineProps({illustration: {type: String, default: ''}})
</script>

<template>
  <div class="empty">
    <div v-if="illustration" class="empty-illust">{{ illustration }}</div>
    <slot/>
    <div v-if="$slots.action" class="empty-action">
      <slot name="action"/>
    </div>
  </div>
</template>
