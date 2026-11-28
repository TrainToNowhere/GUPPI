<script setup>
import {computed} from 'vue'
import {store, t} from '../../store'
import {isEntriesKey} from '../../nav'
import {usePanelResize} from '../../panelResize'
import EntryListHead from './EntryListHead.vue'
import EntryGroupList from './EntryGroupList.vue'

// The entries list as a panel of the workspace: search, type chooser, status
// segments and the groups of one of the five lists (tasks, ideas, goals,
// shopping, wiki). On the entries page it is the left column next to the
// detail pane; inPlanner the planner its rows are dragged into a plan from here.
const typeByKey = {
  'nav.tasks': 'TASK',
  'nav.shopping': 'SHOPPING_ITEM',
  'nav.ideas': 'IDEA',
  'nav.goals': 'GOAL',
  'nav.wiki': 'NOTE',
}
// An entries page names its list itself; next to another page (the planner)
// the panel shows the list it showed last.
const inPlanner = computed(() => !isEntriesKey(store.currentKey))
const key = computed(() => (inPlanner.value ? store.entriesKey : store.currentKey))
const type = computed(() => typeByKey[key.value] || typeByKey['nav.tasks'])

// The panel stands on the left, so its handle is on the right edge: drag
// right to widen. Both pages share the width; it is kept in the store and in
// the local storage.
const {onPointerDown: onResize} = usePanelResize({
  key: 'panelWidth', storage: 'guppi.panelWidth', edge: 'right', min: 340,
})
</script>

<template>
  <section class="entries-panel">
    <div :data-tip="t('panel.resize')" class="panel-resizer panel-resizer--right tip tip--right"
         @mousedown="onResize"></div>
    <EntryListHead :inPlanner="inPlanner"/>
    <div class="entries-scroll">
      <EntryGroupList :key="key + ':' + store.viewTick" :status="store.entryStatus" :type="type"/>
    </div>
  </section>
</template>
