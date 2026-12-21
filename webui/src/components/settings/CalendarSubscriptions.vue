<script setup>
import {ref, watch} from 'vue'
import DropdownSelect from '../ui/DropdownSelect.vue'
import Icon from '../ui/Icon.vue'
import {ICON_SIZE} from '../../icons'
import {useConfirm} from '../../composables/useConfirm'
import {t} from '../../store'

// The subscribed calendars (services/ics_sync.py): one row per calendar, its
// address and the category its appointments go into. Every change sends the
// whole list; the server gives new rows their id. A row added here stays a
// draft until it has an address — the server drops rows without one.
const props = defineProps({
  field: {type: Object, required: true},
})
const emit = defineEmits(['save'])
const confirm = useConfirm()

const rows = ref([])

watch(() => props.field.value, (stored) => {
  const drafts = rows.value.filter((row) => !row.id && !row.url.trim())
  rows.value = [...(stored || []).map((row) => ({...row})), ...drafts]
}, {immediate: true})

function send() {
  emit('save', rows.value.filter((row) => row.url.trim()).map(({id, url, category}) => ({id, url, category})))
}

function add() {
  rows.value.push({id: '', url: '', category: ''})
}

function setCategory(row, value) {
  row.category = value
  if (row.url.trim()) send()
}

async function remove(index) {
  const row = rows.value[index]
  // A saved calendar takes its appointments along (archived): say so first.
  if (row.id && !await confirm({
    title: t('settings.ics_subscriptions.remove.title'),
    body: t('settings.ics_subscriptions.remove.body'),
    confirmLabel: t('settings.ics_subscriptions.remove'),
  })) return
  rows.value.splice(index, 1)
  if (row.id) send()
}
</script>

<template>
  <div class="calendar-subscriptions">
    <div v-for="(row, index) in rows" :key="row.id || `draft-${index}`" class="calendar-subscription">
      <input v-model="row.url" :aria-label="t('settings.ics_subscriptions.url')" autocomplete="off"
             class="field-input" placeholder="https://…/calendar.ics" spellcheck="false" type="text"
             @change="send">
      <DropdownSelect :aria-label="t('settings.ics_subscriptions.category')" :model-value="row.category"
                      :options="field.options || []" @change="setCategory(row, $event)"/>
      <button :aria-label="t('settings.ics_subscriptions.remove')" :data-tip="t('settings.ics_subscriptions.remove')"
              class="icon-btn icon-btn--row tip" type="button" @click="remove(index)">
        <Icon :size="ICON_SIZE.toolbar" name="trash"/>
      </button>
    </div>
    <button class="btn btn--outlined btn--small calendar-subscriptions-add" type="button" @click="add">
      <Icon :size="ICON_SIZE.toolbar" name="plus"/>
      {{ t('settings.ics_subscriptions.add') }}
    </button>
  </div>
</template>
