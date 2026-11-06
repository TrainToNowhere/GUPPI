<script setup>
import {computed, onMounted, ref, watch} from 'vue'
import {navigate, notify, openEditor, openItemDialog, setPage, showItemIn, store, t, updateCounts} from '../store'
import {api} from '../api'
import {dateOnly, hasTextSelection, isLinkClick, localIso, longDate, timeOnly, weekdayLong} from '../format'
import Icon from '../components/Icon.vue'
import WeekAgenda from '../components/WeekAgenda.vue'
import MarkdownContent from '../components/MarkdownContent.vue'

const data = ref({
  appointments: [],
  tasks: [],
  history: [],
  resurface: [],
  selection: [],
  counts: {appointments: 0, tasks: 0}
})
const briefingBusy = ref(false)
const planBusy = ref(false)

async function load() {
  try {
    const [today, selection] = await Promise.all([api('/api/today'), api('/api/selection')])
    data.value = {...today, selection: selection.items || []}
    setPage({
      title: t('nav.today'),
      subtitle: longDate(),
      // The calendar lives here now, so a new appointment is created here too.
      action: {label: t('appointments.new'), icon: 'plus', onClick: () => openEditor(null, {type: 'APPOINTMENT'})},
    })
  } catch (error) {
    notify(error.message, 'error')
  }
}

const todayKey = localIso(new Date()).slice(0, 10)
const navFor = {
  TASK: 'nav.tasks', IDEA: 'nav.ideas', GOAL: 'nav.goals', NOTE: 'nav.wiki',
  SHOPPING_ITEM: 'nav.shopping', APPOINTMENT: 'nav.today',
}
// Everything that is due today and still open.
const dueTodayTasks = computed(() => (data.value.tasks || []).filter(item => {
  if (item.done || !item.due_at) return false
  return String(item.due_at).slice(0, 10) === todayKey
}))
// Everything that was due before today and is still open.
const overdueItems = computed(() => [...(data.value.appointments || []), ...(data.value.tasks || [])]
    .filter(item => !item.done && item.due_at && String(item.due_at).slice(0, 10) < todayKey)
    .sort((a, b) => String(a.due_at).localeCompare(String(b.due_at))))
const recentHistory = computed(() => (data.value.history || []).slice(0, 3))

function taskTime(item) {
  const raw = item.due_at ? String(item.due_at).slice(11, 16) : ''
  return raw && raw !== '00:00' ? timeOnly(item.due_at) : ''
}

function taskMeta(item) {
  return [item.category || '', item.priority ? t(`item.priority.${item.priority}`) : ''].filter(Boolean).join(' · ')
}

function overdueMeta(item) {
  return [t(`item.type.${item.type}`), item.category || ''].filter(Boolean).join(' · ')
}

function shortDate(iso) {
  return dateOnly(iso).slice(0, 5)
}

function toggleBriefing() {
  const open = !(store.briefingOpen && store.planOpen)
  store.briefingOpen = open
  store.planOpen = open
}

function togglePlan() {
  toggleBriefing()
}

async function regenerateBriefing() {
  if (briefingBusy.value) return
  briefingBusy.value = true
  try {
    await api('/api/today/briefing', {method: 'POST'})
    store.briefingOpen = true
    store.planOpen = true
    await load()
    notify(t('today.briefing.ready'), 'ok')
  } catch (error) {
    notify(error.message, 'error')
  } finally {
    briefingBusy.value = false
  }
}

async function generatePlan() {
  if (planBusy.value) return
  planBusy.value = true
  try {
    await api('/api/today/plan', {method: 'POST'})
    store.planOpen = true
    store.briefingOpen = true
    await load()
    notify(t('today.plan.ready'), 'ok')
  } catch (error) {
    notify(error.message, 'error')
  } finally {
    planBusy.value = false
  }
}

async function toggleDone(item, done) {
  await api(`/api/items/${item.id}/done`, {method: 'POST', body: JSON.stringify({done})})
  await updateCounts();
  await load()
}

async function edit(itemId, event) {
  if (hasTextSelection(event) || isLinkClick(event)) return
  const item = await api(`/api/items/${itemId}`)
  openItemDialog(item)
}

async function resurface(itemId, action) {
  await api(`/api/resurface/${itemId}/${action}`, {method: 'POST'})
  await updateCounts();
  await load()
}

// The three answers of the selection: done, later, archived.
async function selectionAction(itemId, action) {
  await api(`/api/selection/${itemId}/${action}`, {method: 'POST'})
  await updateCounts();
  await load()
}

async function openEntry(item, event) {
  if (hasTextSelection(event) || isLinkClick(event)) return
  const full = await api(`/api/items/${item.id}`).catch(() => item)
  showItemIn(item.type, item.id)
  await openEditor(full)
}

function dayLabel(iso) {
  const d = new Date(`${iso}T00:00`)
  const now = new Date()
  const diff = Math.round((d - new Date(now.getFullYear(), now.getMonth(), now.getDate())) / 86400000)
  if (diff === 0) return t('today.history.today')
  if (diff === -1) return t('today.history.yesterday')
  return weekdayLong(d)
}

function historyTime(entry, kind) {
  if (!entry.type) return entry.at ? timeOnly(entry.at) : ''
  if (entry.type === 'APPOINTMENT') {
    if (!entry.due_at) return ''
    if (entry.all_day) return t('appointments.all_day')
    return entry.end_at ? `${timeOnly(entry.due_at)}–${timeOnly(entry.end_at)}` : timeOnly(entry.due_at)
  }
  const iso = kind === 'done' ? (entry.done_at || entry.updated_at) : kind === 'created' ? entry.created_at : entry.updated_at
  return iso ? timeOnly(iso) : ''
}

function isAutomatic(entry) {
  return String(entry.kind || '').startsWith('sync')
}

function canJumpEntry(entry) {
  return Boolean(entry?.type || entry?.item_id)
}

function historyAt(item) {
  return item.created_at || item.updated_at || ''
}

function historyChangeAt(item) {
  return item.done_at || item.updated_at || ''
}

function historyGroups(day) {
  const newestFirst = (rows) => rows.sort((a, b) => String(b.at).localeCompare(String(a.at)))
  const groups = []
  const created = newestFirst((day.created || []).map(entry => ({
    key: `created-${entry.id}`, entry, at: historyAt(entry), clickable: true, time: historyTime(entry, 'created'),
  })))
  const done = newestFirst((day.done || []).map(entry => ({
    key: `done-${entry.id}`, entry, at: historyChangeAt(entry), clickable: true, time: historyTime(entry, 'done'),
  })))
  const changed = newestFirst((day.changed || []).filter(entry => !isAutomatic(entry)).map(entry => ({
    key: `changed-${entry.id}`,
    entry,
    at: entry.at || '',
    clickable: canJumpEntry(entry),
    time: entry.at ? timeOnly(entry.at) : '',
  })))
  const automatic = newestFirst((day.changed || []).filter(isAutomatic).map(entry => ({
    key: `automatic-${entry.id}`, entry, at: entry.at || '', clickable: false, time: entry.at ? timeOnly(entry.at) : '',
  })))
  for (const [kind, label, icon, entries] of [
    ['created', 'today.history.added', 'plus', created],
    ['done', 'today.history.done', 'check', done],
    ['changed', 'today.history.changed', 'edit', changed],
    ['automatic', 'today.history.automatic', 'refresh', automatic],
  ]) {
    if (entries.length) groups.push({kind, label: t(label), icon, entries})
  }
  // Keep the blocks, but put the block whose newest activity is the most recent
  // first. That preserves the reverse-chronological reading between blocks.
  return groups.sort((a, b) => String(b.entries[0].at).localeCompare(String(a.entries[0].at)))
}

function jumpHistory(row) {
  if (row.clickable) jumpToEntry(row.entry)
}

async function jumpToEntry(entry) {
  if (!canJumpEntry(entry)) return
  let item = entry
  if (!item.type && item.item_id) {
    try {
      item = await api(`/api/items/${item.item_id}`)
    } catch (_) {
      return
    }
  }
  if (!item?.type) return
  if (item.type === 'APPOINTMENT' && item.due_at) {
    const due = new Date(item.due_at)
    if (!Number.isNaN(due.getTime())) {
      const monday = new Date(due.getFullYear(), due.getMonth(), due.getDate())
      monday.setDate(monday.getDate() - ((monday.getDay() + 6) % 7))
      store.weekStart = monday
    }
  } else if (item.type === 'NOTE') {
    store.expanded.add(item.id)
  } else if (item.type === 'SHOPPING_ITEM') {
    store.shoppingCollapsed.clear()
    store.filters.SHOPPING_ITEM = item.done ? 'done' : 'open'
  } else if (store.filters[item.type] !== undefined) {
    store.filters[item.type] = item.done ? 'done' : 'open'
  }
  navigate(navFor[item.type] || 'nav.today')
  store.focusItemId = item.id
}

onMounted(load)
// The backend can change on its own — reload when it says so.
watch(() => store.dataTick, load)
</script>

<template>
  <div class="today-page">
    <section class="tile tile--flush tile--bare today-card overview-calendar">
      <WeekAgenda/>
    </section>

    <div class="tile-grid today-cards with-reminder">
      <section class="tile tile--flush today-card">
        <header class="tile-head today-card-head">
          <span class="tile-icon"><Icon :size="18" name="tasks"/></span>
          <span class="tile-title today-card-title">{{ t('today.tasks') }}</span>
          <span class="count-badge">{{ dueTodayTasks.length }}</span>
        </header>
        <div class="tile-body">
        <div v-if="dueTodayTasks.length" class="today-card-list">
          <div v-for="item in dueTodayTasks" :key="item.id" class="today-card-item" @click="edit(item.id, $event)">
            <input :checked="item.done" class="checkbox" type="checkbox" @change="toggleDone(item, $event.target.checked)"
                   @click.stop>
            <div class="today-card-body">
              <div class="today-card-item-title">{{ item.title }}</div>
              <div v-if="taskMeta(item)" class="today-card-item-meta">{{ taskMeta(item) }}</div>
            </div>
            <span class="today-card-time">{{ taskTime(item) }}</span>
          </div>
        </div>
        <div v-else class="today-card-empty">{{ t('today.card.empty') }}</div>
        </div>
      </section>

      <section :class="{ 'tile--alert': overdueItems.length }" class="tile tile--flush today-card">
        <header class="tile-head today-card-head">
          <span class="tile-icon"><Icon :size="18" name="warning"/></span>
          <span class="tile-title today-card-title">{{ t('today.overdue') }}</span>
          <span class="count-badge">{{ overdueItems.length }}</span>
        </header>
        <div class="tile-body">
        <div v-if="overdueItems.length" class="today-card-list">
          <div v-for="item in overdueItems" :key="item.id" class="today-card-item" @click="edit(item.id, $event)">
            <div class="today-card-body">
              <div class="today-card-item-title">{{ item.title }}</div>
              <div v-if="overdueMeta(item)" class="today-card-item-meta">{{ overdueMeta(item) }}</div>
            </div>
            <span class="today-card-time">{{ shortDate(item.due_at) }}</span>
          </div>
        </div>
        <div v-else class="today-card-empty">{{ t('today.card.empty') }}</div>
        </div>
      </section>

    <!-- Die Auswahl: ein paar offene Aufgaben, Ideen und Ziele. Sie dreht
         sich in regelmäßigen Abständen weiter — ein zweiter Blick auf das,
         was offen ist, ohne dass man darum bitten muss. -->
    <section class="tile tile--flush today-card selection-card">
      <header class="tile-head today-card-head">
        <span class="tile-icon"><Icon :size="18" name="bell"/></span>
        <span class="tile-title today-card-title">{{ t('selection.title') }}</span>
        <span class="count-badge">{{ data.selection.length }}</span>
      </header>
      <div class="tile-body">
      <div class="today-card-list">
        <template v-if="data.selection?.length">
          <div v-for="item in data.selection" :key="item.id" class="today-card-item selection-item"
               @click="openEntry(item, $event)">
            <div class="today-card-body">
              <div class="today-card-item-title selection-title">{{ item.title }}</div>
              <div v-if="item.category || item.tags?.length" class="today-card-item-meta">
                {{ [item.category, ...(item.tags || []).map(tag => `#${tag}`)].filter(Boolean).join(' · ') }}
              </div>
            </div>
            <div class="selection-actions" @click.stop>
              <button :title="t('selection.done')" class="btn ghost small" @click="selectionAction(item.id, 'done')">
                {{ t('selection.done') }}
              </button>
              <button :title="t('selection.later')" class="btn ghost small" @click="selectionAction(item.id, 'later')">
                {{ t('selection.later') }}
              </button>
              <button :title="t('selection.archive')" class="btn ghost small"
                      @click="selectionAction(item.id, 'archive')">{{ t('selection.archive') }}
              </button>
            </div>
          </div>
        </template>
        <div v-else class="today-card-empty">{{ t('selection.empty') }}</div>
      </div>
      </div>
    </section>

    </div>

    <div class="tile-grid today-panels">
      <section :class="{ 'is-open': store.briefingOpen }" class="tile tile--flush tile--reveal today-panel briefing-card">
        <div class="tile-head today-panel-head">
          <div class="briefing-toggle" @click="toggleBriefing">
            <span class="tile-icon"><Icon :size="18" name="today"/></span>
            <div class="tile-title today-panel-title">{{ t('chat.kind.briefing') }}</div>
            <span v-if="data.briefing" class="chevron"><Icon :size="17" name="chevron"/></span>
          </div>
          <div class="today-panel-actions">
            <span v-if="data.briefing" class="today-panel-sub">{{ timeOnly(data.briefing.created_at) }}</span>
            <button :disabled="briefingBusy" class="btn ghost small" @click="regenerateBriefing">
              <span v-if="briefingBusy" class="spinner"></span>
              <Icon v-else :size="15" name="refresh"/>
              {{ t('today.briefing.new') }}
            </button>
          </div>
        </div>
        <div v-if="data.briefing && store.briefingOpen" class="tile-body"><MarkdownContent :source="data.briefing.text"/></div>
        <div v-else-if="!data.briefing" class="tile-body"><div class="today-card-empty">{{ t('today.briefing.empty') }}</div></div>
      </section>

      <section :class="{ 'is-open': store.planOpen }" class="tile tile--flush tile--reveal today-panel">
        <div class="tile-head today-panel-head">
          <div class="briefing-toggle" @click="togglePlan">
            <span class="tile-icon"><Icon :size="18" name="plan"/></span>
            <div class="tile-title today-panel-title">{{ t('today.plan') }}</div>
            <span v-if="data.plan" class="chevron"><Icon :size="17" name="chevron"/></span>
          </div>
          <div class="today-panel-actions">
            <span class="today-panel-sub">{{
                data.plan ? timeOnly(data.plan.created_at) : t('today.plan.subtitle')
              }}</span>
            <button :disabled="planBusy" class="btn ghost small" @click="generatePlan">
              <span v-if="planBusy" class="spinner"></span>
              <Icon v-else :size="15" name="refresh"/>
              {{ t('today.plan.create') }}
            </button>
          </div>
        </div>
        <div v-if="data.plan && store.planOpen" class="tile-body"><MarkdownContent :source="data.plan.text"/></div>
        <div v-else-if="!data.plan" class="tile-body"><div class="today-card-empty">{{ t('today.plan.empty') }}</div></div>
      </section>
    </div>

    <template v-if="data.resurface?.length">
      <div class="section-title"><span class="tile-icon"><Icon :size="18" name="refresh"/></span>{{ t('resurface.title') }}</div>
      <div class="linear-list">
        <div v-for="item in data.resurface" :key="item.id" class="linear-row" style="cursor:default">
          <span :class="`type-${item.type}`" class="type-dot"></span>
          <span class="row-title">{{ item.title }}</span>
          <span class="row-actions" style="display:flex">
            <button class="btn ghost small" @click="resurface(item.id, 'done')">{{ t('resurface.done') }}</button>
            <button class="btn ghost small" @click="resurface(item.id, 'later')">{{ t('resurface.later') }}</button>
            <button class="btn ghost small" @click="resurface(item.id, 'discard')">{{ t('resurface.discard') }}</button>
          </span>
        </div>
      </div>
    </template>

    <section v-if="data.history?.length" :class="{ 'is-open': store.historyOpen }" class="tile tile--flush tile--reveal today-card history-card">
      <header class="tile-head today-card-head history-toggle" @click="store.historyOpen = !store.historyOpen">
        <span class="tile-icon"><Icon :size="18" name="history"/></span>
        <span class="tile-title today-card-title">{{ t('today.history') }}</span>
        <span class="count-badge">{{ data.history.length }}</span>
        <button class="btn ghost small" @click.stop="store.historyOpen = !store.historyOpen">
          {{ t(store.historyOpen ? 'today.history.hide' : 'today.history.show') }}
        </button>
        <span :style="{ transform: store.historyOpen ? 'rotate(180deg)' : '' }" class="chevron"><Icon :size="17"
                                                                                                      name="chevron"/></span>
      </header>
      <template v-if="store.historyOpen">
        <div class="tile-body history-body">
          <template v-for="(day, index) in recentHistory" :key="day.day">
            <div class="history-day">
              <div class="history-dirs">
                <div v-for="group in historyGroups(day)" :key="group.kind" class="history-direction">
                  <div :class="{ neutral: group.kind === 'changed' || group.kind === 'automatic' }"
                       class="history-head">
                    <Icon :name="group.icon" :size="15"/>
                    <span>{{ group.label.toUpperCase() }}</span><span class="count-badge">{{
                      group.entries.length
                    }}</span>
                  </div>
                  <div v-for="row in group.entries" :key="row.key" :class="{ clickable: row.clickable }"
                       class="history-entry" @click="jumpHistory(row)">
                    <div class="history-time">{{ row.time }}</div>
                    <div class="history-content">
                      <div class="history-title">{{ row.entry.title }}</div>
                    </div>
                  </div>
                </div>
              </div>
              <div class="date-box">
                <div class="faint">{{ dayLabel(day.day) }}</div>
                <div class="date-strong">{{ dateOnly(day.day) }}</div>
              </div>
            </div>
            <div v-if="index < recentHistory.length - 1" class="hairline"></div>
          </template>
        </div>
      </template>
    </section>
  </div>
</template>
