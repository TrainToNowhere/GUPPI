<script setup>
import {onMounted, ref} from 'vue'
import {api} from '../../api'
import {ICON_SIZE} from '../../icons'
import Icon from '../ui/Icon.vue'
import MarkdownContent from '../ui/MarkdownContent.vue'

// The FAQ, shown inside the settings page: one card per group, every group and
// every question a native <details> that starts collapsed.
const data = ref(null)

onMounted(async () => {
  data.value = await api('/api/faq')
})
</script>

<template>
  <template v-if="data">
    <p v-if="data.subtitle" class="faq-lead">{{ data.subtitle }}</p>
    <details v-for="group in data.groups" :key="group.key" class="faq-group settings-card">
      <summary class="faq-group-head">
        <span class="faq-group-title">{{ group.title }}</span>
        <Icon :size="ICON_SIZE.row" class="faq-chevron" name="chevron"/>
      </summary>
      <details v-for="item in group.items" :key="item.key" class="faq-item">
        <summary class="faq-question">
          <span class="faq-question-text">{{ item.question }}</span>
          <Icon :size="ICON_SIZE.row" class="faq-chevron" name="chevron"/>
        </summary>
        <MarkdownContent :source="item.answer" class="faq-answer"/>
      </details>
    </details>
  </template>
</template>
