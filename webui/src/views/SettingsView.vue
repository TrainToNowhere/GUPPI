<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { store, t, setPage, loadBootstrap, refreshCurrent, notify, updateCounts } from '../store'
import { api } from '../api'
import Icon from '../components/Icon.vue'
import GuideView from './GuideView.vue'
import DropdownSelect from '../components/DropdownSelect.vue'

const schema = ref(null)
const activeKey = ref(null)
const secrets = reactive({})
const busy = reactive({})
const fileInput = ref(null)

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
      block = { title, fields: [] }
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
  schema.value = await api('/api/settings')
  const groups = schema.value.groups || []
  if (activeKey.value !== 'guide' && !groups.some((group) => group.key === activeKey.value)) activeKey.value = groups[0]?.key || null
  store.settings = schema.value
  setPage({ title: t('nav.settings'), subtitle: t('settings.subtitle'), searchable: false })
}

function selectGroup(key) { activeKey.value = key }

async function save(key, value) {
  try {
    schema.value = await api('/api/settings', { method: 'PATCH', body: JSON.stringify({ key, value }) })
    store.settings = schema.value
    const field = fieldByKey(key)
    if (field) field.value = value
    if (key === 'language') {
      await loadBootstrap()
      refreshCurrent()
    }
  } catch (error) { notify(error.message, 'error') }
}
function toggleSecret(key) { secrets[key] = !secrets[key] }
function switchValue(field) {
  save(field.key, field.value === '1' ? '0' : '1')
  field.value = field.value === '1' ? '0' : '1'
}
function modelBusy(key) { return Boolean(busy[`model:${key}`]) }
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
      notify(t('settings.cloud.model.reloaded', { n: result.options.length }), 'ok')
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
    const result = await api('/api/openrouter/test', { method: 'POST', body: '{}' })
    notify(result.message, result.ok ? 'ok' : 'error')
  } catch (error) { notify(error.message, 'error') }
  finally { busy.cloud = false }
}
async function exportNow() {
  if (busy.exportNow) return
  busy.exportNow = true
  try {
    const result = await api('/api/export', { method: 'POST' })
    notify(t('settings.export.backup', { path: result.path }), 'ok')
  } catch (error) { notify(t('settings.export.failed', { error: error.message }), 'error') }
  finally { busy.exportNow = false }
}
// A click on the backup folder shows it in the file manager of the system.
async function openFolder(path) {
  if (!path) return
  try {
    await api('/api/open-folder', { method: 'POST', body: JSON.stringify({ path }) })
  } catch (error) { notify(error.message, 'error') }
}
// The folder icon opens the dialog of the system — the folder picked there
// is written into the field.
async function pickFolder(field) {
  try {
    const result = await api('/api/pick-folder', { method: 'POST', body: JSON.stringify({ title: field.label }) })
    if (result.path) save(field.key, result.path)
  } catch (error) { notify(error.message, 'error') }
}
function exportJson() {
  if (busy.export) return
  busy.export = true
  try {
    const link = document.createElement('a')
    link.href = '/api/export/json'; link.download = 'mindunload-export.json'
    document.body.appendChild(link); link.click(); link.remove()
    notify(t('settings.export.downloaded'), 'ok')
  } finally { busy.export = false }
}
async function importFile(event) {
  const file = event.target.files?.[0]
  if (!file) return
  busy.import = true
  try {
    const result = await api('/api/import', { method: 'POST', body: await file.text() })
    notify(`${result.items} ${t('settings.import')}`, 'ok')
    await updateCounts()
    await load()
  } catch (error) { notify(error.message, 'error') }
  finally {
    busy.import = false
    event.target.value = ''
  }
}
async function syncIcs() {
  if (busy.ics) return
  busy.ics = true
  try {
    const result = await api('/api/ics/sync', { method: 'POST' })
    notify(result.ok ? t('settings.ics.report', result) : t('settings.ics.failed', { error: result.error || '?' }), result.ok ? 'ok' : 'error')
    await updateCounts()
    await load()
  } catch (error) { notify(error.message, 'error') }
  finally { busy.ics = false }
}
async function syncMail() {
  if (busy.mail) return
  busy.mail = true
  try {
    const result = await api('/api/mail/sync', { method: 'POST' })
    notify(result.error ? t('settings.mail.failed', { error: result.error }) : `${result.sent} ↑ / ${result.received} ↓`, result.error ? 'error' : 'ok')
    await updateCounts()
    await load()
  } catch (error) { notify(error.message, 'error') }
  finally { busy.mail = false }
}
onMounted(load)
// The backend can change on its own — reload when it says so.
watch(() => store.dataTick, load)
</script>

<template>
  <div v-if="schema" class="settings-page">
    <div class="settings-layout">
      <aside class="settings-sidebar">
        <div class="settings-sidebar-inner">
          <div class="settings-sidebar-head">{{ t('settings.categories') }}</div>
          <nav class="settings-nav">
            <button
              v-for="group in schema.groups"
              :key="group.key"
              class="settings-nav-item"
              :class="{ active: group.key === activeKey }"
              @click="selectGroup(group.key)"
            >{{ group.label }}</button>
          </nav>
          <div class="settings-nav-divider"></div>
          <button
            class="settings-nav-item settings-nav-guide"
            :class="{ active: showingGuide }"
            @click="selectGroup('guide')"
          >{{ t('nav.guide') }}</button>
        </div>
      </aside>

      <section v-if="showingGuide" class="settings-content settings-guide">
        <GuideView embedded />
      </section>

      <section v-else-if="activeGroup" class="settings-content">
        <div v-for="(block, blockIndex) in settingBlocks" :key="blockIndex" class="settings-block">
          <div class="settings-block-title">{{ block.title }}</div>
          <template v-for="field in block.fields" :key="field.key">
            <div v-if="field.key === 'mail_sync_smtp_host'" class="setting">
              <div class="setting-context">
                <div class="setting-label">{{ t('settings.mail.host') }}</div>
                <div class="hint">{{ t('settings.mail.server.hint') }}</div>
              </div>
              <div class="setting-control server-fields">
                <input :value="field.value || ''" :aria-label="t('settings.mail.host')" placeholder="smtp.example.org" @change="save(field.key, $event.target.value)">
                <input :value="fieldByKey('mail_sync_smtp_port')?.value || ''" :aria-label="t('settings.mail.port')" inputmode="numeric" placeholder="587" @change="save('mail_sync_smtp_port', $event.target.value)">
                <DropdownSelect :model-value="fieldByKey('mail_sync_smtp_security')?.value" :options="fieldByKey('mail_sync_smtp_security')?.options || []" :aria-label="t('settings.mail.security')" @change="save('mail_sync_smtp_security', $event)" />
              </div>
            </div>

            <div v-else-if="field.key === 'mail_sync_imap_host'" class="setting">
              <div class="setting-context">
                <div class="setting-label">{{ t('settings.mail.host') }}</div>
                <div class="hint">{{ t('settings.mail.server.hint') }}</div>
              </div>
              <div class="setting-control server-fields">
                <input :value="field.value || ''" :aria-label="t('settings.mail.host')" placeholder="imap.example.com" @change="save(field.key, $event.target.value)">
                <input :value="fieldByKey('mail_sync_imap_port').value || ''" :aria-label="t('settings.mail.port')" inputmode="numeric" placeholder="993" @change="save('mail_sync_imap_port', $event.target.value)">
                <DropdownSelect :model-value="fieldByKey('mail_sync_imap_security').value" :options="fieldByKey('mail_sync_imap_security').options || []" :aria-label="t('settings.mail.security')" @change="save('mail_sync_imap_security', $event)" />
              </div>
            </div>

            <div v-else-if="field.key === 'export_dir'" class="setting setting-openable" @click="openFolder(field.value)">
              <div class="setting-context">
                <label class="setting-label" :for="`setting-${field.key}`">{{ field.label }}</label>
                <div v-if="field.hint" class="hint">{{ field.hint }}</div>
              </div>
              <div class="setting-control">
                <div class="field-wrap">
                  <input :id="`setting-${field.key}`" type="text" :value="field.value || ''" :placeholder="field.placeholder || ''" @click.stop @change="save(field.key, $event.target.value)">
                  <button class="field-icon" :title="t('settings.export_dir.pick')" @click.stop="pickFolder(field)"><Icon name="folder" :size="18" /></button>
                </div>
              </div>
            </div>

            <div v-else-if="!serverParts.has(field.key)" class="setting">
              <div class="setting-context">
                <label class="setting-label" :for="`setting-${field.key}`">{{ field.label }}</label>
                <div v-if="field.hint" class="hint">{{ field.hint }}</div>
              </div>
              <div class="setting-control">
                <div v-if="field.kind === 'switch'" class="switch-control">
                  <button :id="`setting-${field.key}`" class="switch" :class="{ on: field.value === '1' }" :disabled="field.disabled" @click="switchValue(field)"></button>
                  <span class="switch-state">{{ t(field.value === '1' ? 'settings.toggle.on' : 'settings.toggle.off') }}</span>
                </div>
                <div v-else-if="field.kind === 'select'" class="setting-row">
                  <div class="field-wrap boxed">
                    <DropdownSelect :id="`setting-${field.key}`" :model-value="field.value" :options="field.options || []" @change="save(field.key, $event)" />
                    <button v-if="field.reloadable" class="field-icon" :disabled="modelBusy(field.key)" :title="t('settings.model.reload')" @click="reloadModels(field.key)">
                      <span v-if="modelBusy(field.key)" class="spinner"></span>
                      <Icon v-else name="refresh" :size="18" />
                    </button>
                  </div>
                </div>
                <div v-else class="setting-row">
                  <div class="field-wrap">
                    <input :id="`setting-${field.key}`" :type="field.kind === 'password' && !secrets[field.key] ? 'password' : 'text'" :value="field.value || ''" :placeholder="field.placeholder || ''" :disabled="field.disabled" @change="save(field.key, $event.target.value)">
                    <button v-if="field.kind === 'password'" class="field-icon" :title="secrets[field.key] ? t('settings.secret.hide') : t('settings.secret.show')" @click="toggleSecret(field.key)"><Icon :name="secrets[field.key] ? 'eyeOff' : 'eye'" :size="18" /></button>
                  </div>
                </div>
              </div>
            </div>

            <div v-if="field.key === 'openrouter_min_chars'" class="setting setting-action">
              <div class="setting-context">
                <div class="setting-label">{{ t('settings.cloud.test') }}</div>
              </div>
              <div class="setting-control">
                <div class="settings-actions">
                  <button class="btn secondary" :disabled="busy.cloud" @click="testCloud">
                    <span v-if="busy.cloud" class="spinner"></span>
                    {{ t('settings.cloud.test') }}
                  </button>
                </div>
                <div class="status-line">{{ schema.status.cloud }}</div>
              </div>
            </div>

            <div v-if="field.key === 'export_keep'" class="setting setting-action">
              <div class="setting-context">
                <div class="setting-label">{{ t('settings.export_auto') }}</div>
                <div class="hint">{{ t('settings.transfer.hint') }}</div>
              </div>
              <div class="setting-control">
                <div class="settings-actions">
                  <button class="btn secondary" :disabled="busy.export" @click="exportJson">
                    <span v-if="busy.export" class="spinner"></span>
                    <Icon v-else name="copy" :size="17" />
                    {{ t('settings.export') }}
                  </button>
                  <button class="btn secondary" :disabled="busy.import" @click="fileInput?.click()">
                    <span v-if="busy.import" class="spinner"></span>
                    <Icon v-else name="archive" :size="17" />
                    {{ t('settings.import') }}
                  </button>
                  <button class="btn secondary" :disabled="busy.exportNow" @click="exportNow">
                    <span v-if="busy.exportNow" class="spinner"></span>
                    {{ t('settings.export_now') }}
                  </button>
                  <input ref="fileInput" type="file" accept="application/json,.json" class="hidden" @change="importFile">
                </div>
                <div class="status-line">{{ schema.status.export }}</div>
              </div>
            </div>

            <div v-if="field.key === 'ics_url'" class="setting setting-action">
              <div class="setting-context">
                <div class="setting-label">{{ t('settings.ics') }}</div>
              </div>
              <div class="setting-control">
                <div class="settings-actions">
                  <button class="btn secondary" :disabled="busy.ics" @click="syncIcs">
                    <span v-if="busy.ics" class="spinner"></span>
                    {{ t('settings.ics.sync') }}
                  </button>
                </div>
                <div class="status-line">{{ schema.status.ics }}</div>
              </div>
            </div>

            <div v-if="field.key === 'mail_sync_secret'" class="setting setting-action">
              <div class="setting-context">
                <div class="setting-label">{{ t('settings.mail.now') }}</div>
              </div>
              <div class="setting-control">
                <div class="settings-actions">
                  <button class="btn secondary" :disabled="busy.mail" @click="syncMail">
                    <span v-if="busy.mail" class="spinner"></span>
                    {{ t('settings.mail.now') }}
                  </button>
                </div>
                <div class="status-line">{{ schema.status.mail }}</div>
              </div>
            </div>
          </template>
        </div>
      </section>
    </div>
  </div>
</template>
