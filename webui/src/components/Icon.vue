<script setup>
import { ICONS } from '../icons'
const props = defineProps({ name: { type: String, required: true }, size: { type: [Number, String], default: 21 } })
</script>

<template>
  <svg :width="size" :height="size" viewBox="0 0 24 24" fill="none" stroke="currentColor"
       stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"
       v-html="ICONS[name] || ICONS.guide" />
</template>
