<script setup>
import {store, t} from '../../store'
import FloatingWindow from '../layout/FloatingWindow.vue'
import SearchPanel from '../search/SearchPanel.vue'
</script>

<template>
  <FloatingWindow :title="t('search.title')" icon="search" storage-key="guppi.window.search"
                  @close="store.searchOpen = false">
    <SearchPanel/>
  </FloatingWindow>
</template>
