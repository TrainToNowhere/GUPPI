<script setup>
import {computed, onMounted, reactive, ref, watch} from 'vue'
import {loadBootstrap, notify, refreshCurrent, store, t, updateCounts} from '../store'
import {api} from '../api'
import Icon from '../components/Icon.vue'
import GuideView from './GuideView.vue'
import DropdownSelect from '../components/DropdownSelect.vue'
import ToggleSwitch from '../components/ToggleSwitch.vue'
import SettingRow from '../components/settings/SettingRow.vue'

const schema = ref(null)
const loadError = ref('')
// What the user has typed into a text field and not yet saved, by setting key.
// The background reload replaces the schema; a field with a draft keeps its
// text instead of being overwritten by the server's value.
const drafts = reactive({})
const CATEGORY_KEY = 'guppi.settings.category'

// The category stays selected across visits; storage can be blocked.
function rememberedCategory() {
  try {
    return localStorage.getItem(CATEGORY_KEY) || null
  } catch (_) {
    return null
  }
}

const activeKey = ref(rememberedCategory())
const secrets = reactive({})
const busy = reactive({})
const fileInput = ref(null)
// The state of the login entry: whether the desktop session starts the app.
const autostartState = ref({supported: false, enabled: false, path: ''})

const serverParts = new Set([
  'mail_sync_smtp_host', 'mail_sync_smtp_port', 'mail_sync_smtp_security',
  'mail_sync_imap_host', 'mail_sync_imap_port', 'mail_sync_imap_security',
])

const showingGuide = computed(() => activeKey.value === 'guide')
const activeGroup = computed(() => {
  if (showingGuide.value) return null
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
  if (activeKey.value !== 'guide' && !groups.some((group) => group.key === activeKey.value)) activeKey.value = groups[0]?.key || null
  store.settings = schema.value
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

async function toggleAutostart() {
  if (busy.autostart) return
  busy.autostart = true
  try {
    const result = await api('/api/autostart', {
      method: 'POST',
      body: JSON.stringify({enabled: !autostartState.value.enabled})
    })
    await loadAutostart()
    notify(result.enabled ? t('settings.autostart.on') : t('settings.autostart.off'), 'ok')
    await load()
  } catch (error) {
    notify(t('settings.autostart.failed', {error: error.message}), 'error')
  } finally {
    busy.autostart = false
  }
}

function selectGroup(key) {
  activeKey.value = key
  try {
    localStorage.setItem(CATEGORY_KEY, key)
  } catch (_) { /* the choice is just not remembered */
  }
}

// Saves one setting; resolves to true when the server took it.
async function save(key, value) {
  try {
    schema.value = await api('/api/settings', {method: 'PATCH', body: JSON.stringify({key, value})})
    store.settings = schema.value
    const field = fieldByKey(key)
    // A secret never goes back into the schema (the server reports only is_set).
    if (field && field.kind !== 'password') field.value = value
    if (key === 'language') {
      await loadBootstrap()
      refreshCurrent()
    }
    return true
  } catch (error) {
    notify(error.message, 'error')
    return false
  }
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
  const busyKey = `model:${key}`
  if (busy[busyKey]) return
  busy[busyKey] = true
  try {
    if (key === 'openrouter_model' || key === 'research_model') {
      const result = await api('/api/openrouter/models?refresh=true')
      if (key === 'openrouter_model') {
        const field = fieldByKey('openrouter_model')
        if (field) field.options = result.options
      } else {
        schema.value = await api('/api/settings')
        store.settings = schema.value
      }
      notify(t('settings.cloud.model.reloaded', {n: result.options.length}), 'ok')
      return
    }
    schema.value = await api('/api/settings')
    store.settings = schema.value
    notify(t('settings.models.reloaded'), 'ok')
  } catch (error) {
    notify(error.message, 'error')
  } finally {
    busy[`model:${key}`] = false
  }
}

async function testCloud() {
  if (busy.cloud) return
  busy.cloud = true
  try {
    const result = await api('/api/openrouter/test', {method: 'POST', body: '{}'})
    notify(result.message, result.ok ? 'ok' : 'error')
  } catch (error) {
    notify(error.message, 'error')
  } finally {
    busy.cloud = false
  }
}

async function exportNow() {
  if (busy.exportNow) return
  busy.exportNow = true
  try {
    const result = await api('/api/export', {method: 'POST'})
    notify(t('settings.export.backup', {path: result.path}), 'ok')
  } catch (error) {
    notify(t('settings.export.failed', {error: error.message}), 'error')
  } finally {
    busy.exportNow = false
  }
}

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

function exportJson() {
  if (busy.export) return
  busy.export = true
  try {
    const link = document.createElement('a')
    link.href = '/api/export/json';
    link.download = 'guppi-export.json'
    document.body.appendChild(link);
    link.click();
    link.remove()
    notify(t('settings.export.downloaded'), 'ok')
  } finally {
    busy.export = false
  }
}

async function importFile(event) {
  const file = event.target.files?.[0]
  if (!file) return
  busy.import = true
  try {
    const result = await api('/api/import', {method: 'POST', body: await file.text()})
    notify(`${result.items} ${t('settings.import')}`, 'ok')
    await updateCounts()
    await load()
  } catch (error) {
    notify(error.message, 'error')
  } finally {
    busy.import = false
    event.target.value = ''
  }
}

async function syncIcs() {
  if (busy.ics) return
  busy.ics = true
  try {
    const result = await api('/api/ics/sync', {method: 'POST'})
    notify(result.ok ? t('settings.ics.report', result) : t('settings.ics.failed', {error: result.error || '?'}), result.ok ? 'ok' : 'error')
    await updateCounts()
    await load()
  } catch (error) {
    notify(error.message, 'error')
  } finally {
    busy.ics = false
  }
}

async function syncAtlassian() {
  if (busy.atlassian) return
  busy.atlassian = true
  try {
    const result = await api('/api/atlassian/sync', {method: 'POST'})
    notify(result.ok ? t('settings.atlassian.report', result) : t('settings.atlassian.failed', {error: result.error || '?'}), result.ok ? 'ok' : 'error')
    await updateCounts()
    await load()
  } catch (error) {
    notify(error.message, 'error')
  } finally {
    busy.atlassian = false
  }
}

async function syncMail() {
  if (busy.mail) return
  busy.mail = true
  try {
    const result = await api('/api/mail/sync', {method: 'POST'})
    notify(result.error ? t('settings.mail.failed', {error: result.error}) : `${result.sent} ↑ / ${result.received} ↓`, result.error ? 'error' : 'ok')
    await updateCounts()
    await load()
  } catch (error) {
    notify(error.message, 'error')
  } finally {
    busy.mail = false
  }
}

onMounted(load)
// The backend can change on its own — reload when it says so.
watch(() => store.dataTick, load)
</script>

<template>
  <div v-if="!schema && loadError" class="empty" role="alert">
    {{ t('error.load', {error: loadError}) }}
    <div>
      <button class="btn outlined" type="button" @click="load">{{ t('action.retry') }}</button>
    </div>
  </div>
  <div v-else-if="schema" class="settings-page">
    <div class="settings-scroll">
      <GuideView v-if="showingGuide"/>

      <section v-for="(block, blockIndex) in (showingGuide ? [] : settingBlocks)" :key="blockIndex"
               class="settings-card">
        <h2 class="settings-card-title">{{ block.title }}</h2>
        <template v-for="field in block.fields" :key="field.key">
          <SettingRow v-if="field.key === 'mail_sync_smtp_host'" :hint="t('settings.mail.server.hint')"
                      :label="t('settings.mail.host')">
            <div class="server-fields">
              <input :aria-label="t('settings.mail.host')" class="field-input"
                     placeholder="smtp.example.org" v-bind="textBind(field.key, field.value)">
              <input :aria-label="t('settings.mail.port')" class="field-input" inputmode="numeric" placeholder="587"
                     v-bind="textBind('mail_sync_smtp_port', fieldByKey('mail_sync_smtp_port')?.value)">
              <DropdownSelect :aria-label="t('settings.mail.security')"
                              :model-value="fieldByKey('mail_sync_smtp_security')?.value"
                              :options="fieldByKey('mail_sync_smtp_security')?.options || []"
                              @change="save('mail_sync_smtp_security', $event)"/>
            </div>
          </SettingRow>

          <SettingRow v-else-if="field.key === 'mail_sync_imap_host'" :hint="t('settings.mail.server.hint')"
                      :label="t('settings.mail.host')">
            <div class="server-fields">
              <input :aria-label="t('settings.mail.host')" class="field-input"
                     placeholder="imap.example.com" v-bind="textBind(field.key, field.value)">
              <input :aria-label="t('settings.mail.port')" class="field-input" inputmode="numeric" placeholder="993"
                     v-bind="textBind('mail_sync_imap_port', fieldByKey('mail_sync_imap_port')?.value)">
              <DropdownSelect :aria-label="t('settings.mail.security')"
                              :model-value="fieldByKey('mail_sync_imap_security')?.value"
                              :options="fieldByKey('mail_sync_imap_security')?.options || []"
                              @change="save('mail_sync_imap_security', $event)"/>
            </div>
          </SettingRow>

          <!-- A click on the row shows the backup folder in the file manager. -->
          <SettingRow v-else-if="field.key === 'export_dir'" :for-id="`setting-${field.key}`" :hint="field.hint"
                      :label="field.label" class="setting-openable" @click="openFolder(field.value)">
            <div class="field-line">
              <input :id="`setting-${field.key}`" :placeholder="field.placeholder || ''" class="field-input"
                     type="text" v-bind="textBind(field.key, field.value)" @click.stop>
              <button :aria-label="t('settings.export_dir.pick')" :data-tip="t('settings.export_dir.pick')"
                      class="icon-btn icon-btn--row tip tip--left" type="button" @click.stop="pickFolder(field)">
                <Icon :size="18" name="folder"/>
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

          <SettingRow v-else-if="!serverParts.has(field.key)"
                      :for-id="field.kind === 'switch' ? '' : `setting-${field.key}`"
                      :hint="field.hint" :label="field.label">
            <ToggleSwitch v-if="field.kind === 'switch'" :disabled="field.disabled" :label="field.label"
                          :model-value="field.value === '1'" @update:model-value="switchValue(field)"/>
            <div v-else-if="field.kind === 'select'" class="field-line">
              <DropdownSelect :id="`setting-${field.key}`" :model-value="field.value"
                              :options="field.options || []" @change="save(field.key, $event)"/>
              <button v-if="field.reloadable" :aria-label="t('settings.model.reload')"
                      :data-tip="t('settings.model.reload')" :disabled="modelBusy(field.key)"
                      class="icon-btn icon-btn--row tip tip--left" type="button" @click="reloadModels(field.key)">
                <span v-if="modelBusy(field.key)" class="spinner"></span>
                <Icon v-else :size="18" name="refresh"/>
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
                      class="icon-btn icon-btn--row tip tip--left" type="button" @click="toggleSecret(field.key)">
                <Icon :name="secrets[field.key] ? 'eyeOff' : 'eye'" :size="18"/>
              </button>
            </div>
          </SettingRow>

          <SettingRow v-if="field.key === 'openrouter_min_chars'" :label="t('settings.cloud.test')">
            <div class="settings-actions">
              <button :disabled="busy.cloud" class="btn outlined" type="button" @click="testCloud">
                <span v-if="busy.cloud" class="spinner"></span>
                {{ t('settings.cloud.test') }}
              </button>
            </div>
            <template #note>{{ schema.status.cloud }}</template>
          </SettingRow>

          <SettingRow v-if="field.key === 'export_keep'" :hint="t('settings.transfer.hint')"
                      :label="t('settings.export_auto')">
            <div class="settings-actions">
              <button :disabled="busy.export" class="btn outlined" type="button" @click="exportJson">
                <span v-if="busy.export" class="spinner"></span>
                <Icon v-else :size="17" name="copy"/>
                {{ t('settings.export') }}
              </button>
              <button :disabled="busy.import" class="btn outlined" type="button" @click="fileInput?.click()">
                <span v-if="busy.import" class="spinner"></span>
                <Icon v-else :size="17" name="archive"/>
                {{ t('settings.import') }}
              </button>
              <button :disabled="busy.exportNow" class="btn outlined" type="button" @click="exportNow">
                <span v-if="busy.exportNow" class="spinner"></span>
                {{ t('settings.export_now') }}
              </button>
              <input ref="fileInput" accept="application/json,.json" class="hidden" type="file" @change="importFile">
            </div>
            <template #note>{{ schema.status.export }}</template>
          </SettingRow>

          <SettingRow v-if="field.key === 'ics_url'" :label="t('settings.ics')">
            <div class="settings-actions">
              <button :disabled="busy.ics" class="btn outlined" type="button" @click="syncIcs">
                <span v-if="busy.ics" class="spinner"></span>
                {{ t('settings.ics.sync') }}
              </button>
            </div>
            <template #note>{{ schema.status.ics }}</template>
          </SettingRow>

          <SettingRow v-if="field.key === 'atlassian_sync_minutes'" :label="t('settings.atlassian')">
            <div class="settings-actions">
              <button :disabled="busy.atlassian" class="btn outlined" type="button" @click="syncAtlassian">
                <span v-if="busy.atlassian" class="spinner"></span>
                {{ t('settings.atlassian.sync') }}
              </button>
            </div>
            <template #note>{{ schema.status.atlassian }}</template>
          </SettingRow>

          <SettingRow v-if="field.key === 'mail_sync_secret'" :label="t('settings.mail.now')">
            <div class="settings-actions">
              <button :disabled="busy.mail" class="btn outlined" type="button" @click="syncMail">
                <span v-if="busy.mail" class="spinner"></span>
                {{ t('settings.mail.now') }}
              </button>
            </div>
            <template #note>{{ schema.status.mail }}</template>
          </SettingRow>
        </template>
      </section>
    </div>

    <nav :aria-label="t('settings.categories')" class="settings-nav">
      <div class="settings-nav-head">{{ t('settings.categories') }}</div>
      <button v-for="group in schema.groups" :key="group.key"
              :class="{ active: !showingGuide && group.key === activeGroup?.key }" class="settings-nav-item"
              type="button" @click="selectGroup(group.key)">{{ group.label }}
      </button>
      <div class="settings-nav-divider"></div>
      <button :class="{ active: showingGuide }" class="settings-nav-item" type="button"
              @click="selectGroup('guide')">{{ t('nav.guide') }}
      </button>
    </nav>
  </div>
</template>
