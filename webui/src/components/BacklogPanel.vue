<script setup>
import {computed} from 'vue'
import {store, t} from '../store'
import {isBacklogKey} from '../nav'
import {usePanelResize} from '../panelResize'
import PageHeader from './PageHeader.vue'
import ItemsView from '../views/ItemsView.vue'
import ShoppingView from '../views/ShoppingView.vue'

// The backlog as a tile of the workspace: the five lists (tasks, shopping,
// ideas, goals, wiki) behind one header that switches between them. On a
// backlog page it is the list next to the editor; on the planner it stands
// left of the plans, and its rows are dragged into a plan from here.
const viewByKey = {
  'nav.tasks': {component: ItemsView, props: {kind: 'TASK'}},
  'nav.shopping': {component: ShoppingView, props: {}},
  'nav.ideas': {component: ItemsView, props: {kind: 'IDEA'}},
  'nav.goals': {component: ItemsView, props: {kind: 'GOAL'}},
  'nav.wiki': {component: ItemsView, props: {kind: 'NOTE'}},
}
// A backlog page names its list itself; next to another page (the planner)
// the panel shows the list it showed last.
const key = computed(() => (isBacklogKey(store.currentKey) ? store.currentKey : store.backlogKey))
const current = computed(() => viewByKey[key.value] || viewByKey['nav.tasks'])

// The backlog stands on the left, so its handle is on the right edge: drag
// right to widen. The width is kept in the store and in the local storage.
const {onPointerDown: onResize} = usePanelResize({
  key: 'panelWidth', storage: 'guppi.panelWidth', edge: 'right', min: 340,
})
</script>

<template>
  <section class="tile tile--shell page-tile backlog-panel">
    <div :data-tip="t('panel.resize')" class="panel-resizer panel-resizer--right tip tip--right"
         @mousedown="onResize"></div>
    <PageHeader backlog/>
    <div class="content-scroll list-scroll">
      <component :is="current.component" :key="key + ':' + store.viewTick" v-bind="current.props"/>
    </div>
  </section>
</template>
