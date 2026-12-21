<script setup>
import {computed, onMounted, reactive, ref, watch} from 'vue'
import {loadBootstrap, refreshData, store, t, updateCounts} from '../store'
import {notify} from '../notify'
import {api} from '../api'
import {readStored, writeStored} from '../storage'
import {useConfirm} from '../composables/useConfirm'
import {ICON_SIZE} from '../icons'
import Icon from '../components/ui/Icon.vue'
import FaqSection from '../components/settings/FaqSection.vue'
import DropdownSelect from '../components/ui/DropdownSelect.vue'
import ToggleSwitch from '../components/ui/ToggleSwitch.vue'
import SettingRow from '../components/settings/SettingRow.vue'
import SettingActionRow from '../components/settings/SettingActionRow.vue'
import SettingsNav from '../components/settings/SettingsNav.vue'
import MailServerRow from '../components/settings/MailServerRow.vue'
import CalendarSubscriptions from '../components/settings/CalendarSubscriptions.vue'
import LoadError from '../components/ui/LoadError.vue'

const confirm = useConfirm()
const schema = ref(null)
const loadError = ref('')
// What the user has typed into a text field and not yet saved, by setting key.
// The background reload replaces the schema; a field with a draft keeps its
// text instead of being overwritten by the server's value.
const drafts = reactive({})
const GROUP_STORAGE = 'guppi.settings.category' // storage key kept so the last group survives
const FAQ_KEY = 'faq'

// The group stays selected across visits; the FAQ was stored as 'guide' before.
const storedGroup = readStored(GROUP_STORAGE)
const activeKey = ref(storedGroup === 'guide' ? FAQ_KEY : storedGroup || null)
const secrets = reactive({})
const busy = reactive({})
const fileInput = ref(null)
// The import field sits inside the v-for over the fields, where a plain ref
// would collect an array; a function ref keeps the one element.
function setFileInput(el) {
  if (el) fileInput.value = el
}
// The state of the login entry: whether the desktop session starts the app.
const autostartState = ref({supported: false, enabled: false, path: ''})

// The mail servers shown as one host / port / security row each, keyed by the
// setting that starts the row (the host).
const MAIL_SERVERS = ['smtp', 'imap'].map((name) => ({
  host: `mail_sync_${name}_host`,
  port: `mail_sync_${name}_port`,
  security: `mail_sync_${name}_security`,
  hostPlaceholder: name === 'smtp' ? 'smtp.example.org' : 'imap.example.com',
  portPlaceholder: name === 'smtp' ? '587' : '993',
}))
const MAIL_SERVER_BY_HOST = Object.fromEntries(MAIL_SERVERS.map((server) => [server.host, server]))
const serverParts = new Set(MAIL_SERVERS.flatMap((server) => [server.host, server.port, server.security]))

const showingFaq = computed(() => activeKey.value === FAQ_KEY)
const activeGroup = computed(() => {
  if (showingFaq.value) return null
  const groups = schema.value?.groups || []
  return groups.find((group) => group.key === activeKey.value) || groups[0] || null
})
const settingBlocks = computed(() => {
  const fields = activeGroup.value?.fields || []
  const blocks = []
  for (const field of fields) {
    const title = field.section || (blocks.length ? blocks[blocks.length - 1].title : '')
    let block = blocks[blocks.length - 1]
    if (!block || (field.section && block.title !== title)) {
      block = {title, fields: []}
      blocks.push(block)
    }
    block.fields.push(field)
  }
  return blocks
})

function fieldByKey(key) {
  return schema.value?.groups.flatMap((group) => group.fields).find((field) => field.key === key)
}

async function load() {
  try {
    schema.value = await api('/api/settings')
  } catch (error) {
    // A failed background reload leaves the page as it is; only a page that
    // has nothing to show yet reports the error (with a retry).
    if (!schema.value) loadError.value = error.message || String(error)
    return
  }
  loadError.value = ''
  const groups = schema.value.groups || []
  if (activeKey.value !== FAQ_KEY && !groups.some((group) => group.key === activeKey.value)) activeKey.value = groups[0]?.key || null
  await loadAutostart()
}

// The attributes of a text input: it shows the draft while there is one, else
// the stored value; typing keeps a draft, leaving the field saves it. A secret
// is never shown: the server sends none (only whether one is set), and an
// empty field leaves the stored secret as it is.
function textBind(key, stored, secret = false) {
  return {
    value: key in drafts ? drafts[key] : (secret ? '' : (stored || '')),
    onInput: (event) => {
      drafts[key] = event.target.value
    },
    onChange: (event) => commit(key, event.target.value, secret),
  }
}

async function commit(key, value, secret = false) {
  if (secret && !value) {
    delete drafts[key]
    return
  }
  if (await save(key, value)) delete drafts[key]
}

function secretPlaceholder(field) {
  return field.is_set ? t('settings.secret.is_set') : t('settings.secret.not_set')
}

// The login entry of the desktop session: the switch and the button are the
// same setting, the button only says what it did and where the file is.
async function loadAutostart() {
  try {
    autostartState.value = await api('/api/autostart')
  } catch (_) {
    autostartState.value = {supported: false, enabled: false, path: ''}
  }
}

// Runs `fn` once at a time per `key` while busy[key] is set (a second call
// while it runs is ignored); a failure is reported by `onError`.
async function runBusy(key, fn, onError = (error) => notify(error.message, 'error')) {
  if (busy[key]) return
  busy[key] = true
  try {
    await fn()
  } catch (error) {
    onError(error)
  } finally {
    busy[key] = false
  }
}

async function toggleAutostart() {
  await runBusy('autostart', async () => {
    const result = await api('/api/autostart', {
      method: 'POST',
      body: JSON.stringify({enabled: !autostartState.value.enabled})
    })
    await loadAutostart()
    notify(result.enabled ? t('settings.autostart.on') : t('settings.autostart.off'), 'ok')
    await load()
  }, (error) => notify(t('settings.autostart.failed', {error: error.message}), 'error'))
}

function selectGroup(key) {
  activeKey.value = key
  writeStored(GROUP_STORAGE, key)
}

// Saves one setting; resolves to true when the server took it.
async function save(key, value) {
  try {
    schema.value = await api('/api/settings', {method: 'PATCH', body: JSON.stringify({key, value})})
    const field = fieldByKey(key)
    // A secret never goes back into the schema (the server reports only is_set).
    // A list (the calendars) comes back from the server as it was stored, not as the string sent.
    if (field && field.kind !== 'password' && field.kind !== 'calendars') field.value = value
    if (key === 'language') {
      await loadBootstrap()
      refreshData()
    }
    return true
  } catch (error) {
    notify(error.message, 'error')
    return false
  }
}

// Removes a stored secret: an empty field only keeps it, so this is the one way
// to delete it. The server accepts `clear` for secrets only.
async function clearSecret(field) {
  if (!await confirm({
    title: t('settings.secret.clear.title'),
    body: t('settings.secret.clear.body', {label: field.label}),
    confirmLabel: t('settings.secret.clear.confirm')
  })) return
  await runBusy(`clear:${field.key}`, async () => {
    schema.value = await api('/api/settings', {method: 'PATCH', body: JSON.stringify({key: field.key, clear: true})})
    delete drafts[field.key]
    notify(t('settings.secret.cleared'), 'ok')
  })
}

function toggleSecret(key) {
  secrets[key] = !secrets[key]
}

// The switch moves at once and goes back when the server refuses.
async function switchValue(field) {
  const before = field.value
  field.value = before === '1' ? '0' : '1'
  if (!(await save(field.key, field.value))) field.value = before
}

function modelBusy(key) {
  return Boolean(busy[`model:${key}`])
}

async function reloadModels(key) {
  // Only the cloud models are chosen from a list; the local server holds one.
  await runBusy(`model:${key}`, async () => {
    const result = await api('/api/openrouter/models?refresh=true')
    if (key === 'openrouter_model') {
      const field = fieldByKey('openrouter_model')
      if (field) field.options = result.options
    } else {
      schema.value = await api('/api/settings')
    }
    notify(t('settings.cloud.model.reloaded', {n: result.options.length}), 'ok')
  })
}

const testCloud = () => runBusy('cloud', async () => {
  const result = await api('/api/openrouter/test', {method: 'POST', body: '{}'})
  notify(result.message, result.ok ? 'ok' : 'error')
})

const exportNow = () => runBusy('exportNow', async () => {
  const result = await api('/api/export', {method: 'POST'})
  notify(t('settings.export.backup', {path: result.path}), 'ok')
}, (error) => notify(t('settings.export.failed', {error: error.message}), 'error'))

// A click on the backup folder shows it in the file manager of the system.
async function openFolder(path) {
  if (!path) return
  try {
    await api('/api/open-folder', {method: 'POST', body: JSON.stringify({path})})
  } catch (error) {
    notify(error.message, 'error')
  }
}

// The folder icon opens the dialog of the system — the folder picked there
// is written into the field.
async function pickFolder(field) {
  try {
    const result = await api('/api/pick-folder', {method: 'POST', body: JSON.stringify({title: field.label})})
    if (result.path) save(field.key, result.path)
  } catch (error) {
    notify(error.message, 'error')
  }
}

const exportJson = () => runBusy('export', () => {
  const link = document.createElement('a')
  link.href = '/api/export/json'
  link.download = 'guppi-export.json'
  document.body.appendChild(link)
  link.click()
  link.remove()
  notify(t('settings.export.downloaded'), 'ok')
})

async function importFile(event) {
  const file = event.target.files?.[0]
  if (!file) return
  try {
    await runBusy('import', async () => {
      const result = await api('/api/import', {method: 'POST', body: await file.text()})
      notify(t('settings.import.report', result), 'ok')
      await updateCounts()
      await load()
    })
  } finally {
    event.target.value = ''
  }
}

const syncIcs = () => runBusy('ics', async () => {
  const result = await api('/api/ics/sync', {method: 'POST'})
  notify(result.ok ? t('settings.ics.report', result) : t('settings.ics.failed', {error: result.error || '?'}), result.ok ? 'ok' : 'error')
  await updateCounts()
  await load()
})

const syncAtlassian = () => runBusy('atlassian', async () => {
  const result = await api('/api/atlassian/sync', {method: 'POST'})
  notify(result.ok ? t('settings.atlassian.report', result) : t('settings.atlassian.failed', {error: result.error || '?'}), result.ok ? 'ok' : 'error')
  await updateCounts()
  await load()
})

const syncMail = () => runBusy('mail', async () => {
  const result = await api('/api/mail/sync', {method: 'POST'})
  notify(result.error ? t('settings.mail.failed', {error: result.error}) : `${result.sent} ↑ / ${result.received} ↓`, result.error ? 'error' : 'ok')
  await updateCounts()
  await load()
})

onMounted(load)
// The backend can change on its own — reload when it says so.
watch(() => store.dataTick, load)
</script>

<template>
  <LoadError v-if="!schema && loadError" :error="loadError" @retry="load"/>
  <div v-else-if="schema" class="settings-page">
    <div class="settings-scroll">
      <FaqSection v-if="showingFaq"/>

      <section v-for="(block, blockIndex) in (showingFaq ? [] : settingBlocks)" :key="blockIndex"
               class="settings-card">
        <h2 class="settings-card-title">{{ block.title }}</h2>
        <template v-for="field in block.fields" :key="field.key">
          <MailServerRow v-if="MAIL_SERVER_BY_HOST[field.key]" :bind="textBind" :host="field"
                         :port="fieldByKey(MAIL_SERVER_BY_HOST[field.key].port)"
                         :security="fieldByKey(MAIL_SERVER_BY_HOST[field.key].security)"
                         :server="MAIL_SERVER_BY_HOST[field.key]"
                         @security="save(MAIL_SERVER_BY_HOST[field.key].security, $event)"/>

          <!-- A click on the row shows the backup folder in the file manager. -->
          <SettingRow v-else-if="field.key === 'export_dir'" :for-id="`setting-${field.key}`" :hint="field.hint"
                      :label="field.label" class="setting-openable" @click="openFolder(field.value)">
            <div class="field-line">
              <input :id="`setting-${field.key}`" :placeholder="field.placeholder || ''" class="field-input"
                     type="text" v-bind="textBind(field.key, field.value)" @click.stop>
              <button :aria-label="t('settings.export_dir.pick')" :data-tip="t('settings.export_dir.pick')"
                      class="icon-btn icon-btn--row tip" type="button" @click.stop="pickFolder(field)">
                <Icon :size="ICON_SIZE.toolbar" name="folder"/>
              </button>
            </div>
          </SettingRow>

          <!-- Autostart writes or removes the startup entry and then says where it is. -->
          <SettingRow v-else-if="field.key === 'autostart'" :hint="field.hint" :label="field.label">
            <ToggleSwitch :disabled="busy.autostart || !autostartState.supported" :label="field.label"
                          :model-value="autostartState.enabled" @update:model-value="toggleAutostart"/>
            <template #note>
              {{ autostartState.enabled ? t('settings.autostart.on') : t('settings.autostart.off') }}
              <template v-if="autostartState.path"> — {{
                  t('settings.autostart.path', {path: autostartState.path})
                }}
              </template>
            </template>
          </SettingRow>

          <SettingRow v-else-if="field.kind === 'calendars'" :hint="field.hint" :label="field.label">
            <CalendarSubscriptions :field="field" @save="save(field.key, JSON.stringify($event))"/>
          </SettingRow>

          <SettingRow v-else-if="!serverParts.has(field.key) && field.kind !== 'actions'"
                      :for-id="field.kind === 'switch' ? '' : `setting-${field.key}`"
                      :hint="field.hint" :label="field.label">
            <ToggleSwitch v-if="field.kind === 'switch'" :disabled="field.disabled" :label="field.label"
                          :model-value="field.value === '1'" @update:model-value="switchValue(field)"/>
            <div v-else-if="field.kind === 'select'" class="field-line">
              <DropdownSelect :id="`setting-${field.key}`" :model-value="field.value"
                              :options="field.options || []"
                              @change="save(field.key, $event)"/>
              <button v-if="field.reloadable" :aria-label="t('settings.model.reload')"
                      :data-tip="t('settings.model.reload')" :disabled="modelBusy(field.key)"
                      class="icon-btn icon-btn--row tip" type="button" @click="reloadModels(field.key)">
                <span v-if="modelBusy(field.key)" class="spinner"></span>
                <Icon v-else :size="ICON_SIZE.toolbar" name="refresh"/>
              </button>
            </div>
            <div v-else class="field-line">
              <input :id="`setting-${field.key}`" :autocomplete="field.kind === 'password' ? 'new-password' : null"
                     :disabled="field.disabled"
                     :placeholder="field.kind === 'password' ? secretPlaceholder(field) : (field.placeholder || '')"
                     :type="field.kind === 'password' && !secrets[field.key] ? 'password' : 'text'"
                     class="field-input" v-bind="textBind(field.key, field.value, field.kind === 'password')">
              <button v-if="field.kind === 'password'"
                      :aria-label="secrets[field.key] ? t('settings.secret.hide') : t('settings.secret.show')"
                      :data-tip="secrets[field.key] ? t('settings.secret.hide') : t('settings.secret.show')"
                      class="icon-btn icon-btn--row tip" type="button" @click="toggleSecret(field.key)">
                <Icon :name="secrets[field.key] ? 'eyeOff' : 'eye'" :size="ICON_SIZE.toolbar"/>
              </button>
              <button v-if="field.kind === 'password' && field.is_set"
                      :aria-label="t('settings.secret.clear')" :data-tip="t('settings.secret.clear')"
                      :disabled="busy[`clear:${field.key}`]"
                      class="icon-btn icon-btn--row tip" type="button" @click="clearSecret(field)">
                <Icon :size="ICON_SIZE.toolbar" name="trash"/>
              </button>
            </div>
          </SettingRow>

          <!-- The phone has no length threshold (every input goes to the cloud): the test follows the model. -->
          <SettingActionRow v-if="field.key === (schema.phone ? 'openrouter_model' : 'openrouter_min_chars')" :actions="[
                              {label: t('settings.cloud.test'), busy: busy.cloud, run: testCloud}]"
                            :label="t('settings.cloud.test')" :note="schema.status.cloud"/>

          <!-- The phone has no backup folder: its row (`transfer`) only exports and imports. -->
          <SettingActionRow v-if="field.key === 'export_keep' || field.key === 'transfer'" :actions="[
                              {label: t('settings.export'), busy: busy.export, run: exportJson, icon: 'copy'},
                              {label: t('settings.import'), busy: busy.import, run: () => fileInput?.click(), icon: 'archive'},
                              ...(schema.phone ? [] : [{label: t('settings.export_now'), busy: busy.exportNow, run: exportNow}])]"
                            :hint="t('settings.transfer.hint')"
                            :label="schema.phone ? field.label : t('settings.export_auto')"
                            :note="schema.phone ? '' : schema.status.export">
            <input :ref="setFileInput" accept="application/json,.json" class="hidden" type="file" @change="importFile">
          </SettingActionRow>

          <SettingActionRow v-if="field.key === 'ics_subscriptions'" :actions="[
                              {label: t('settings.ics.sync'), busy: busy.ics, run: syncIcs}]"
                            :label="t('settings.ics')" :note="schema.status.ics"/>

          <SettingActionRow v-if="field.key === 'atlassian_sync_minutes'" :actions="[
                              {label: t('settings.atlassian.sync'), busy: busy.atlassian, run: syncAtlassian}]"
                            :label="t('settings.atlassian')" :note="schema.status.atlassian"/>

          <SettingActionRow v-if="field.key === 'mail_sync_secret'" :actions="[
                              {label: t('settings.mail.now'), busy: busy.mail, run: syncMail}]"
                            :label="t('settings.mail.now')" :note="schema.status.mail"/>
        </template>
      </section>
    </div>

    <SettingsNav :active-key="activeGroup?.key" :groups="schema.groups" :showing-faq="showingFaq"
                 @faq="selectGroup(FAQ_KEY)" @select="selectGroup"/>
  </div>
</template>
