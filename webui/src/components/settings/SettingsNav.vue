<script setup>
import {t} from '../../store'

// The category column of the settings page: one entry per group plus the FAQ.
defineProps({
  groups: {type: Array, required: true},
  activeKey: {type: String, default: null},
  showingFaq: {type: Boolean, default: false},
})
const emit = defineEmits(['select', 'faq'])
</script>

<template>
  <nav :aria-label="t('settings.categories')" class="settings-nav">
    <div class="settings-nav-head">{{ t('settings.categories') }}</div>
    <button v-for="group in groups" :key="group.key"
            :class="{ 'is-active': !showingFaq && group.key === activeKey }" class="settings-nav-item"
            type="button" @click="emit('select', group.key)">{{ group.label }}
    </button>
    <div class="settings-nav-divider"></div>
    <button :class="{ 'is-active': showingFaq }" class="settings-nav-item" type="button"
            @click="emit('faq')">{{ t('nav.faq') }}
    </button>
  </nav>
</template>
