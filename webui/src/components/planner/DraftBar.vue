<script setup>
import {computed, ref, watch} from 'vue'
import {t} from '../../store'
import EditBar from './EditBar.vue'
import ToggleSwitch from '../ui/ToggleSwitch.vue'

// The bar at the bottom of the planner for the AI draft of one plan (task 1639:
// the drafts were "nicht gut genug"). It belongs to a draft that was started in
// the new-plan dialog (task 1841). While one runs or after it failed: what should
// go in (the wish), and trying again. With open suggestions: take them all, or say what to change (a
// "Nachtrag" the AI revises the draft with). The cloud model is an exception
// the user switches on per draft, offered only when one is set up.
const props = defineProps({
  tree: {type: Object, required: true},
  busy: {type: Boolean, default: false},
})
const emit = defineEmits(['close', 'draft', 'revise', 'accept-all'])

const wish = ref(props.tree.draft?.wish?.split('\n')[0] || '')
const change = ref('')
const cloud = ref(false)

const drafting = computed(() => props.busy || ['PENDING', 'RUNNING'].includes(props.tree.draft?.status))
const open = computed(() => (props.tree.suggestions || []).length)

// A revision sent: the field empties for the next one.
watch(drafting, (now, before) => {
  if (before && !now) change.value = ''
})

function draft() {
  if (!drafting.value) emit('draft', {wish: wish.value.trim(), cloud: cloud.value})
}

function revise() {
  if (!drafting.value && change.value.trim()) emit('revise', {revise: change.value.trim(), cloud: cloud.value})
}
</script>

<template>
  <EditBar :label="t('planner.draft.bar')" @close="emit('close')">
    <label v-if="!open" class="field plan-bar-field plan-bar-field--grow">
      <span class="field-label">{{ t('planner.draft.wish') }}</span>
      <input v-model="wish" :disabled="drafting" :placeholder="t('planner.draft.wish.hint')" class="field-input"
             maxlength="2000" type="text" @keydown.enter.prevent="draft">
    </label>
    <label v-else class="field plan-bar-field plan-bar-field--grow">
      <span class="field-label">{{ t('planner.draft.revise') }}</span>
      <input v-model="change" :disabled="drafting" :placeholder="t('planner.draft.revise.hint')" class="field-input"
             maxlength="2000" type="text" @keydown.enter.prevent="revise">
    </label>
    <div v-if="tree.cloud_available" class="field plan-bar-field">
      <span class="field-label">{{ t('planner.draft.cloud') }}</span>
      <ToggleSwitch v-model="cloud" :label="t('planner.draft.cloud')"/>
    </div>
    <template #actions>
      <span v-if="drafting" aria-live="polite" class="gt-meta" role="status">{{ t('planner.draft.running') }}</span>
      <template v-else-if="open">
        <button :disabled="!change.trim()" class="btn btn--outlined" type="button" @click="revise">
          {{ t('planner.draft.revise.send') }}
        </button>
        <button class="btn btn--primary" type="button" @click="emit('accept-all')">
          {{ t('planner.draft.accept_all', {count: open}) }}
        </button>
      </template>
      <button v-else class="btn btn--primary" type="button" @click="draft">{{ t('planner.draft.retry') }}</button>
    </template>
  </EditBar>
</template>
