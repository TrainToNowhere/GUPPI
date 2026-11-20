<script setup>
import {computed} from 'vue'
import {store, t} from '../../store'
import {notify} from '../../notify'
import {deleteCategory} from '../../categories'
import {NEW_CATEGORY} from '../../entryMeta'
import {useConfirm} from '../../composables/useConfirm'
import DropdownSelect from '../ui/DropdownSelect.vue'

// The category field of an entry: a dropdown over the category list (with
// "new category" and delete) for the categorized types, free text otherwise.
const props = defineProps({
  // The category the entry has on the server; kept selectable even when it
  // is not on the list.
  current: {type: String, default: ''},
  categorized: {type: Boolean, default: false},
})
const category = defineModel({type: String, default: ''})
const newName = defineModel('newName', {type: String, default: ''})

const confirm = useConfirm()

const categoryOptions = computed(() => {
  const names = [...store.categories]
  // A category from elsewhere (an Android import) stays selectable, so
  // opening the entry does not throw it away.
  const current = (props.current || '').trim()
  if (current && !names.includes(current)) names.push(current)
  return [
    {value: '', label: t('taxonomy.category.none')},
    ...names.map(name => ({value: name, label: name, deletable: store.categories.includes(name)})),
    {value: NEW_CATEGORY, label: t('item.category.new')},
  ]
})

async function removeCategory(name) {
  if (!await confirm({title: t('category.delete.confirm', {name}), confirmLabel: t('category.delete')})) return
  try {
    await deleteCategory(name)
  } catch (error) {
    notify(error.message, 'error')
    return
  }
  if (category.value === name) category.value = ''
  notify(t('category.deleted', {name}))
}
</script>

<template>
  <div class="field">
    <span class="field-label">{{ t('item.category') }}</span>
    <template v-if="categorized">
      <DropdownSelect v-model="category" :aria-label="t('item.category')" :delete-label="t('category.delete')"
                      :options="categoryOptions" @delete="removeCategory"/>
      <input v-if="category === NEW_CATEGORY" v-model="newName" :aria-label="t('item.category.new')"
             :placeholder="t('item.category.new.placeholder')" class="field-input" maxlength="200">
    </template>
    <input v-else v-model="category" :aria-label="t('item.category')" class="field-input">
  </div>
</template>
