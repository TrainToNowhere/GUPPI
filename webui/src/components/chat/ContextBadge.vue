<script setup>
// An entry attached to a chat message: in the input, where the x takes it off
// again, and in the sent bubble. Clicking the name opens the entry in its list
// and in the editor; an entry deleted since stays named, struck through, and
// is no longer a link.
import {t} from '../../store'
import {ICON_SIZE} from '../../icons'
import Icon from '../ui/Icon.vue'

defineProps({
  entry: {type: Object, required: true},
  removable: {type: Boolean, default: false},
})
const emit = defineEmits(['open', 'remove'])
</script>

<template>
  <span :class="{ 'is-gone': entry.gone }" class="context-badge">
    <span v-if="entry.gone" :data-tip="t('chat.context.gone')" class="context-badge-name tip">{{ entry.title }}</span>
    <button v-else :data-tip="t('chat.context.open')" class="context-badge-name tip" type="button"
            @click.stop="emit('open', entry)">{{ entry.title }}
    </button>
    <button v-if="removable" :aria-label="t('chat.context.remove')" :data-tip="t('chat.context.remove')"
            class="context-badge-remove tip tip--right" type="button" @click.stop="emit('remove', entry)">
      <Icon :size="ICON_SIZE.badge" name="x"/>
    </button>
  </span>
</template>
