<script setup>
import {ref, watch} from 'vue'
import {t} from '../store'
import Icon from './Icon.vue'
import DropdownSelect from './DropdownSelect.vue'
import ToggleSwitch from './ToggleSwitch.vue'

// The bar at the bottom of the planner while a plan is being edited: name, kind (changing it keeps the period),
// whether the appointments of the period are drawn, and archiving (with a
// question first). The name is saved when the field is left.
const props = defineProps({
  plan: {type: Object, required: true},
  kindOptions: {type: Array, required: true},
  showEvents: {type: Boolean, default: false},
})
const emit = defineEmits(['close', 'rename', 'kind', 'update:showEvents', 'archive'])

const name = ref(props.plan.title)
const confirming = ref(false)

// An array of getters, compared one by one: a getter returning a new array
// fires on every reload (a new copy of the plan) and would wipe what is being
// typed.
watch([() => props.plan.id, () => props.plan.title], () => {
  name.value = props.plan.title
  confirming.value = false
})

function commit() {
  const title = name.value.trim()
  if (!title) {
    name.value = props.plan.title
    return
  }
  if (title !== props.plan.title) emit('rename', title)
}
</script>

<template>
  <section :aria-label="t('planner.edit')" class="edit-bar">
    <label class="field edit-field edit-field--grow">
      <span class="field-label">{{ t('planner.field.name') }}</span>
      <input v-model="name" class="field-input" maxlength="500" type="text" @blur="commit"
             @keydown.enter.prevent="$event.target.blur()">
    </label>
    <div class="field edit-field">
      <span class="field-label">{{ t('planner.field.kind') }}</span>
      <DropdownSelect :aria-label="t('planner.field.kind')" :model-value="plan.plan_kind" :options="kindOptions" up
                      @update:model-value="emit('kind', $event)"/>
    </div>
    <div class="field edit-field">
      <span class="field-label">{{ t('planner.show_events') }}</span>
      <ToggleSwitch :label="t('planner.show_events')" :model-value="showEvents"
                    @update:model-value="emit('update:showEvents', $event)"/>
    </div>
    <div class="edit-actions">
      <template v-if="confirming">
        <span class="edit-confirm" role="alert">{{ t('planner.archive.text') }}</span>
        <button class="btn outlined" type="button" @click="confirming = false">{{ t('action.cancel') }}</button>
        <button class="btn primary" type="button" @click="emit('archive')">{{ t('planner.archive.confirm') }}</button>
      </template>
      <button v-else class="btn outlined edit-danger" type="button" @click="confirming = true">
        {{ t('planner.archive') }}
      </button>
      <button :aria-label="t('action.close')" :data-tip="t('action.close')"
              class="icon-btn icon-btn--toolbar tip tip--up" type="button" @click="emit('close')">
        <Icon :size="18" name="x"/>
      </button>
    </div>
  </section>
</template>
