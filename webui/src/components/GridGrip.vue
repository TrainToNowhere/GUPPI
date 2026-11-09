<script setup>
import {t} from '../store'
import Icon from './Icon.vue'
</script>

<template>
  <!-- The grip: it moves the tile. It always sits top right so that
       the controls look the same everywhere and nothing is in the way. -->
  <span :title="t('stats.layout.drag')" aria-hidden="true" class="gs-grip">
    <Icon name="grip" :size="14"/>
  </span>
</template>
