<script setup>
import {ref, watch} from 'vue'

// A text field that saves when it is left or Enter is pressed. `value` is the
// saved text; `parse(text)` returns what to save, or null to refuse (the field
// then goes back to the saved text). `commit` fires with the parsed value when
// it differs from the saved one. A new saved `value` replaces what is typed.
// Other attributes (type, maxlength, disabled, …) go to the input.
const props = defineProps({
  value: {type: String, default: ''},
  parse: {type: Function, default: text => text.trim() || null},
})
const emit = defineEmits(['commit'])

const text = ref(props.value)
watch(() => props.value, value => {
  text.value = value
})

function commit() {
  const parsed = props.parse(text.value)
  if (parsed === null) {
    text.value = props.value
    return
  }
  if (String(parsed) !== props.value) emit('commit', parsed)
}
</script>

<template>
  <input v-model="text" class="field-input" @blur="commit" @keydown.enter.prevent="$event.target.blur()">
</template>
