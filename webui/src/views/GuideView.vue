<script setup>
import {onMounted, ref} from 'vue'
import {api} from '../api'
import MarkdownContent from '../components/MarkdownContent.vue'

// The guide, shown inside the settings page: one card per section.
const data = ref(null)

onMounted(async () => {
  data.value = await api('/api/guide')
})
</script>

<template>
  <template v-if="data">
    <section v-for="section in data.sections" :key="section.key" class="settings-card guide-card">
      <h2 class="settings-card-title">{{ section.title }}</h2>
      <MarkdownContent :source="section.body"/>
    </section>
  </template>
</template>
