<script setup>
import {computed} from 'vue'
import {store, t} from '../store'
import {isBacklogKey} from '../nav'
import {usePanelResize} from '../panelResize'
import EntryListHead from './EntryListHead.vue'
import ItemsView from '../views/ItemsView.vue'
import ShoppingView from '../views/ShoppingView.vue'

// The entries list as a panel of the workspace: search, type chooser, status
// segments and the groups of one of the five lists (tasks, ideas, goals,
// shopping, wiki). On the entries page it is the left column next to the
// detail pane; beside the planner it shows the open entries and its rows are
// dragged into a plan from here.
const viewByKey = {
  'nav.tasks': {component: ItemsView, props: {kind: 'TASK'}},
  'nav.shopping': {component: ShoppingView, props: {}},
  'nav.ideas': {component: ItemsView, props: {kind: 'IDEA'}},
  'nav.goals': {component: ItemsView, props: {kind: 'GOAL'}},
  'nav.wiki': {component: ItemsView, props: {kind: 'NOTE'}},
}
// An entries page names its list itself; next to another page (the planner)
// the panel shows the list it showed last.
const beside = computed(() => !isBacklogKey(store.currentKey))
const key = computed(() => (beside.value ? store.backlogKey : store.currentKey))
const current = computed(() => viewByKey[key.value] || viewByKey['nav.tasks'])
const status = computed(() => (beside.value ? 'open' : store.entryStatus))

// The panel stands on the left, so its handle is on the right edge: drag
// right to widen. Only beside the planner — on the entries page the column
// has its fixed width. The width is kept in the store and in the local storage.
const {onPointerDown: onResize} = usePanelResize({
  key: 'panelWidth', storage: 'guppi.panelWidth', edge: 'right', min: 340,
})
</script>

<template>
  <section class="entries-panel">
    <div v-if="beside" :data-tip="t('panel.resize')" class="panel-resizer panel-resizer--right tip tip--right"
         @mousedown="onResize"></div>
    <EntryListHead :beside="beside"/>
    <div class="entries-scroll">
      <component :is="current.component" :key="key + ':' + store.viewTick" :status="status" v-bind="current.props"/>
    </div>
  </section>
</template>
