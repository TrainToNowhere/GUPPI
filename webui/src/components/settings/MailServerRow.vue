<script setup>
import DropdownSelect from '../ui/DropdownSelect.vue'
import SettingRow from './SettingRow.vue'
import {t} from '../../store'

// The host / port / security row of one mail server (SMTP or IMAP). `server`
// names the three setting keys and the placeholders; `bind` is the parent's
// text-input binding (draft handling); the new security is emitted.
defineProps({
  server: {type: Object, required: true},
  host: {type: Object, required: true},
  port: {type: Object, default: null},
  security: {type: Object, default: null},
  bind: {type: Function, required: true},
})
const emit = defineEmits(['security'])
</script>

<template>
  <SettingRow :hint="t('settings.mail.server.hint')" :label="t('settings.mail.host')">
    <div class="server-fields">
      <input :aria-label="t('settings.mail.host')" :placeholder="server.hostPlaceholder" class="field-input"
             v-bind="bind(server.host, host.value)">
      <input :aria-label="t('settings.mail.port')" :placeholder="server.portPlaceholder" class="field-input"
             inputmode="numeric" v-bind="bind(server.port, port?.value)">
      <DropdownSelect :aria-label="t('settings.mail.security')" :model-value="security?.value"
                      :options="security?.options || []" @change="emit('security', $event)"/>
    </div>
  </SettingRow>
</template>
