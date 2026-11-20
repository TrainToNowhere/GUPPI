<script setup>
import {t} from '../../store'

// The category column of the settings page: one entry per group plus the guide.
defineProps({
  groups: {type: Array, required: true},
  activeKey: {type: String, default: null},
  showingGuide: {type: Boolean, default: false},
})
const emit = defineEmits(['select', 'guide'])
</script>

<template>
  <nav :aria-label="t('settings.categories')" class="settings-nav">
    <div class="settings-nav-head">{{ t('settings.categories') }}</div>
    <button v-for="group in groups" :key="group.key"
            :class="{ 'is-active': !showingGuide && group.key === activeKey }" class="settings-nav-item"
            type="button" @click="emit('select', group.key)">{{ group.label }}
    </button>
    <div class="settings-nav-divider"></div>
    <button :class="{ 'is-active': showingGuide }" class="settings-nav-item" type="button"
            @click="emit('guide')">{{ t('nav.guide') }}
    </button>
  </nav>
</template>
