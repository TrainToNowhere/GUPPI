<script setup>
import {computed} from 'vue'
import {t} from '../../store'
import DropdownSelect from '../ui/DropdownSelect.vue'

// The project field of an entry: the plan it sits under. Hidden for a plan
// root (it is the project itself), for an unknown project and when there are
// no plans. Picking acts on the entry at once (emits `select` with the plan id,
// '' for none).
const props = defineProps({
  item: {type: Object, required: true},
  plans: {type: Array, required: true},
})
const emit = defineEmits(['select'])

const isPlan = computed(() => Boolean(props.item?.plan_kind))
const projectId = computed(() => props.item?.parent_id ?? '')
const projectKnown = computed(() => !projectId.value || props.plans.some((plan) => plan.id === projectId.value))
const projectOptions = computed(() => [
  {value: '', label: t('item.project.none')},
  ...props.plans.filter((plan) => plan.id !== props.item?.id).map((plan) => ({value: plan.id, label: plan.title})),
])
</script>

<template>
  <div v-if="!isPlan && projectKnown && plans.length" class="field" @focusin.stop>
    <span class="field-label">{{ t('item.project') }}</span>
    <DropdownSelect :aria-label="t('item.project')" :model-value="projectId" :options="projectOptions"
                    search @update:model-value="emit('select', $event)"/>
  </div>
</template>
