<script setup>
// An entry attached to a chat message: in the input, where the x takes it off
// again, and in the sent bubble. Clicking the name opens the entry in its list
// and in the editor; an entry deleted since stays named, struck through, and
// is no longer a link.
import {t} from '../store'
import Icon from './Icon.vue'

defineProps({
  entry: {type: Object, required: true},
  removable: {type: Boolean, default: false},
})
const emit = defineEmits(['open', 'remove'])
</script>

<template>
  <span :class="{ gone: entry.gone }" class="context-badge">
    <span v-if="entry.gone" :title="t('chat.context.gone')" class="context-badge-name">{{ entry.title }}</span>
    <button v-else :title="t('chat.context.open')" class="context-badge-name" type="button"
            @click.stop="emit('open', entry)">{{ entry.title }}
    </button>
    <button v-if="removable" :aria-label="t('chat.context.remove')" :title="t('chat.context.remove')"
            class="context-badge-remove" type="button" @click.stop="emit('remove', entry)">
      <Icon :size="12" name="x"/>
    </button>
  </span>
</template>
