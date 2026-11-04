<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { store, t, setPage, openItemDialog, notify, updateCounts } from '../store'
import { api } from '../api'
import { itemTime, itemFacts, itemTags, markdown, hasTextSelection, isLinkClick } from '../format'
import Icon from '../components/Icon.vue'
import ItemEditor from '../components/ItemEditor.vue'

const props = defineProps({ kind: { type: String, required: true } })
const items = ref([])
const counts = ref({ open: 0, today: 0, done: 0, all: 0 })
const info = computed(() => ({
  TASK: { subtitle: 'tasks.subtitle', newKey: 'tasks.new', nav: 'nav.tasks' },
  IDEA: { subtitle: 'ideas.subtitle', newKey: 'ideas.new', nav: 'nav.ideas' },
  GOAL: { subtitle: 'goals.subtitle', newKey: 'goals.new', nav: 'nav.goals' },
  NOTE: { subtitle: 'wiki.subtitle', newKey: 'wiki.new', nav: 'nav.wiki' },
}[props.kind]))

const filterKeys = computed(() => props.kind === 'NOTE' ? [] : ['open', 'today', 'done', 'all'])
const filter = computed(() => store.filters[props.kind] || 'open')
const inlineEditor = computed(() => Boolean(store.dialog?.inline))
const editorKey = computed(() => `${store.dialog?.item?.id ?? 'new'}:${store.dialog?.defaultType || ''}:${store.dialog?.occurrenceAt || ''}`)

async function load() {
  const data = await api(`/api/items?type=${props.kind}&filter=${filter.value}&query=${encodeURIComponent(store.search)}`)
  items.value = data.items
  counts.value = data.counts
  setPage({
    title: t(info.value.nav),
    subtitle: t(info.value.subtitle),
    searchable: true,
    onSearch: () => load(),
    action: { label: t(info.value.newKey), icon: 'plus', onClick: () => openItemDialog(null, props.kind, { inline: true }) },
  })
  store.searchHandler = () => load()
  if (store.focusItemId) {
    await nextTick()
    document.querySelector(`.linear-row[data-item-id="${store.focusItemId}"]`)?.scrollIntoView({ block: 'center', behavior: 'smooth' })
  }
}
function setFilter(key) { store.filters[props.kind] = key; load() }
function toggle(item) {
  if (store.expanded.has(item.id)) store.expanded.delete(item.id)
  else store.expanded.add(item.id)
}
async function toggleDone(item, done) {
  await api(`/api/items/${item.id}/done`, { method: 'POST', body: JSON.stringify({ done }) })
  await updateCounts(); await load()
}
async function edit(item, event) {
  if (hasTextSelection(event) || isLinkClick(event)) return
  // The list can be older than the backend — the editor opens with fresh data.
  const fresh = await api(`/api/items/${item.id}`).catch(() => item)
  openItemDialog(fresh, props.kind, { inline: true })
}
async function convert(item) {
  await api(`/api/items/${item.id}/convert`, { method: 'POST' })
  notify(t('ideas.converted'), 'ok'); await updateCounts(); await load()
}
onMounted(load)
// The backend can change on its own — reload when it says so.
watch(() => store.dataTick, load)
</script>

<template>
  <div class="page-fill">
    <div class="split-page" :class="{ 'with-editor': inlineEditor }">
      <section class="split-list">
        <div v-if="filterKeys.length" class="filters">
          <button v-for="key in filterKeys" :key="key" class="chip" :class="{ active: filter === key }" @click="setFilter(key)">{{ t(`tasks.filter.${key}`, { n: counts[key] ?? 0 }) }}</button>
        </div>
        <div v-if="!items.length" class="empty"><div class="empty-illust">○</div>{{ store.search ? t('list.empty.search', { query: store.search }) : t('list.empty') }}</div>
        <div v-else class="linear-list">
          <template v-for="item in items" :key="item.id">
            <div class="linear-row" :class="{ focused: store.focusItemId === item.id, selected: inlineEditor && store.dialog?.item?.id === item.id }" :data-item-id="item.id" @click="edit(item, $event)">
              <span class="type-dot" :class="`type-${item.type}`"></span>
              <input v-if="item.type !== 'NOTE'" class="checkbox" type="checkbox" :checked="item.done" @click.stop @change="toggleDone(item, $event.target.checked)">
              <span class="row-title" :class="{ done: item.done }">{{ item.title }}</span>
              <span v-if="!inlineEditor && itemTime(item)" class="row-time"><Icon name="clock" :size="12" />{{ itemTime(item) }}</span>
              <span v-if="!inlineEditor && itemFacts(item).length" class="row-facts">
                <span v-for="fact in itemFacts(item)" :key="fact.icon" class="row-fact" :title="fact.title">
                  <Icon :name="fact.icon" :size="13" />
                  <span v-if="fact.text" class="row-fact-text">{{ fact.text }}</span>
                </span>
              </span>
              <span v-if="!inlineEditor && itemTags(item)" class="row-tags">{{ itemTags(item) }}</span>
              <span v-if="!inlineEditor && item.category" class="tag">{{ item.category }}</span>
              <span v-if="item.priority && item.type !== 'IDEA' && item.type !== 'NOTE'" class="priority" :class="item.priority"><span class="dot"></span>{{ t(`item.priority.${item.priority}`) }}</span>
              <button class="icon-btn" :title="t('today.briefing.expand')" @click.stop="toggle(item)"><span class="chevron" :style="{ transform: store.expanded.has(item.id) ? 'rotate(180deg)' : '' }"><Icon name="chevron" :size="17" /></span></button>
            </div>
            <div v-if="store.expanded.has(item.id)" style="padding:4px 12px 12px 34px;border-bottom:1px solid var(--border-soft)" @click.stop>
              <div v-if="item.notes" v-html="markdown(item.notes)"></div>
              <div v-else class="muted">{{ item.type === 'NOTE' ? t('wiki.empty_note') : t('item.no_notes') }}</div>
              <div v-if="item.type === 'IDEA'" class="row-actions" style="margin-top:8px">
                <button class="btn ghost small" @click="convert(item)">→ {{ t('ideas.to_task') }}</button>
              </div>
            </div>
          </template>
        </div>
      </section>
      <section v-if="inlineEditor" class="split-editor">
        <ItemEditor inline :key="editorKey" />
      </section>
    </div>
  </div>
</template>
