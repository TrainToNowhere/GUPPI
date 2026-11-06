<script setup>
import {onMounted, ref} from 'vue'
import {setPage, t} from '../store'
import {api} from '../api'
import MarkdownContent from '../components/MarkdownContent.vue'

const props = defineProps({embedded: {type: Boolean, default: false}})
const data = ref(null)

async function load() {
  data.value = await api('/api/guide')
  if (!props.embedded) setPage({title: t('nav.guide'), subtitle: data.value.subtitle})
}

onMounted(load)
</script>

<template>
  <div v-if="data" class="page-wide guide-page">
    <template v-for="section in data.sections" :key="section.key">
      <div class="section-title">{{ section.title }}</div>
      <div class="tile tile--frameless guide-block">
        <MarkdownContent :source="section.body"/>
      </div>
    </template>
  </div>
</template>
