<script setup>
import {t} from '../store'
import Icon from './Icon.vue'
</script>

<template>
  <!-- Der Griff: er verschiebt die Kachel. Er sitzt immer oben rechts, damit
       die Bedienung überall gleich aussieht und nichts im Weg ist. -->
  <span :title="t('stats.layout.drag')" aria-hidden="true" class="gs-grip">
    <Icon name="grip" :size="14"/>
  </span>
</template>
