<script setup>
import {onMounted, ref, watch} from 'vue'
import {api} from '../../api'
import {notify} from '../../notify'
import {refreshData, store, t} from '../../store'
import {ICON_SIZE} from '../../icons'
import Icon from '../ui/Icon.vue'

// What the shopping list itself knows (services/shopping.py, task 1742):
// the articles bought often — one tap and they are on the list again — and
// open items that mean the same thing. Both are offers only; nothing merges
// or reappears on its own.
const data = ref({frequent: [], duplicates: []})
const busy = ref(false)

async function load() {
    try {
        data.value = await api('/api/shopping/insights')
    } catch (_) {
        // The list is the important thing; the extras stay quiet on an error.
    }
}

onMounted(load)
watch(() => store.dataTick, load)

async function readd(entry) {
    if (busy.value) return
    busy.value = true
    try {
        await api('/api/items', {
            method: 'POST',
            body: JSON.stringify({type: 'SHOPPING_ITEM', title: entry.title, category: entry.list || null}),
        })
        notify(t('shopping.frequent.added', {title: entry.title}), 'ok')
        refreshData()
    } catch (error) {
        notify(error.message, 'error')
    } finally {
        busy.value = false
    }
}

// The X on a suggestion (task 1848): it stays away, the notice brings it back.
async function hide(entry) {
    const set = hidden => api('/api/shopping/frequent/hidden', {
        method: 'POST',
        body: JSON.stringify({core: entry.core, hidden}),
    })
    try {
        await set(true)
        notify(t('shopping.frequent.hidden', {title: entry.title}), 'ok', t('action.undo'), async () => {
            await set(false)
            await load()
        })
        await load()
    } catch (error) {
        notify(error.message, 'error')
    }
}

async function merge(group) {
    if (busy.value) return
    const keep = group.items[0]
    const drop = group.items.slice(1)
    busy.value = true
    try {
        for (const item of drop) await api(`/api/items/${item.id}/archive`, {method: 'POST'})
        notify(t('shopping.duplicates.merged', {keep: keep.title, n: drop.length}), 'ok', t('action.undo'), async () => {
            await api('/api/items/restore', {method: 'POST', body: JSON.stringify({ids: drop.map(item => item.id)})})
            refreshData()
        })
        refreshData()
    } catch (error) {
        notify(error.message, 'error')
    } finally {
        busy.value = false
    }
}
</script>

<template>
  <div v-if="data.frequent.length || data.duplicates.length" class="shop-extras">
    <section v-if="data.frequent.length" class="shop-extra">
      <h3 class="shop-extra-title">{{ t('shopping.frequent.title') }}</h3>
      <div class="shop-chips">
        <span v-for="entry in data.frequent" :key="entry.core" class="shop-chip">
          <button :data-tip="t('shopping.frequent.add', {title: entry.title})" class="shop-chip-add tip" type="button"
                  @click="readd(entry)">
            {{ entry.title }}<span class="shop-chip-count">{{ entry.count }}×</span>
          </button>
          <button :aria-label="t('shopping.frequent.hide', {title: entry.title})"
                  :data-tip="t('shopping.frequent.hide', {title: entry.title})" class="shop-chip-hide tip"
                  type="button" @click="hide(entry)">
            <Icon :size="ICON_SIZE.badge" name="x"/>
          </button>
        </span>
      </div>
    </section>
    <section v-if="data.duplicates.length" class="shop-extra">
      <h3 class="shop-extra-title">{{ t('shopping.duplicates.title') }}</h3>
      <div v-for="group in data.duplicates" :key="group.core" class="shop-dupe">
        <span class="shop-dupe-names">{{ group.items.map(item => item.title).join(' · ') }}</span>
        <button class="btn btn--outlined shop-dupe-merge" type="button" @click="merge(group)">
          {{ t('shopping.duplicates.merge') }}
        </button>
      </div>
    </section>
  </div>
</template>
