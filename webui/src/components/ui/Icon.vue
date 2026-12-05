<script setup>
import {ICON_SIZE, ICONS} from '../../icons'

defineProps({name: {type: String, required: true}, size: {type: [Number, String], default: ICON_SIZE.control}})
</script>

<template>
  <svg :height="size" :width="size" aria-hidden="true" class="ui-icon" fill="none" stroke="currentColor"
       stroke-linecap="round" stroke-linejoin="round" stroke-width="1.7" viewBox="0 0 24 24"
       v-html="ICONS[name] || ICONS.faq"/>
</template>
