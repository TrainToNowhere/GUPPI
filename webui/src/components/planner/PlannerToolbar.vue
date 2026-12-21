<script setup>
import {computed} from 'vue'
import {t} from '../../store'
import {VIEW_NAMES} from '../../gantt'
import {ICON_SIZE} from '../../icons'
import Icon from '../ui/Icon.vue'

// The bar above the cards: the hint, the view (the scale of every plan's
// timeline; each card shows its whole plan, task 1843) and the new-plan button.
defineProps({view: {type: String, required: true}, namesHidden: {type: Boolean, default: false}})
defineEmits(['view', 'new', 'toggleNames'])

const viewOptions = computed(() => VIEW_NAMES.map(name => ({value: name, label: t(`planner.view.${name}`)})))
</script>

<template>
  <div class="planner-toolbar on-bg">
    <span class="planner-hint">{{ t('planner.hint') }}</span>
    <div :aria-label="t('planner.view')" class="segmented segmented--text" role="group">
      <button v-for="option in viewOptions" :key="option.value" :aria-pressed="view === option.value"
              :class="{ 'is-active': view === option.value }" class="segment" type="button"
              @click="$emit('view', option.value)">{{ option.label }}
      </button>
    </div>
    <button class="btn btn--outlined" type="button" @click="$emit('new')">
      <Icon :size="ICON_SIZE.button" name="plus"/>
      {{ t('planner.new') }}
    </button>
    <button :aria-label="t(namesHidden ? 'planner.names.show' : 'planner.names.hide')"
            :aria-pressed="!namesHidden" :class="{'is-active': !namesHidden}"
            :data-tip="t(namesHidden ? 'planner.names.show' : 'planner.names.hide')"
            class="icon-btn icon-btn--toolbar tip" type="button" @click="$emit('toggleNames')">
      <Icon :size="ICON_SIZE.toolbar" name="tasks"/>
    </button>
  </div>
</template>
