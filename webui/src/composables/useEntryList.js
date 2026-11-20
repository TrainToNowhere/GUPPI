import {computed, nextTick, onMounted, ref, watch} from 'vue'
import {openGroup, setDone, store} from '../store'
import {notify} from '../notify'
import {toggleEditor} from '../editor'
import {loadCategories} from '../categories'
import {api} from '../api'
import {hasTextSelection, isLinkClick} from '../dom'
import {useGroupDrag} from '../groupDrag'

// The data side of EntryGroupList: loads the entries of one type and status
// (plus the search text from the store), files them into groups, and owns the
// drag between groups, the focus reveal and the row actions.
//   type, status    getters, read on every load
//   groupOf(item)   the group name of an entry
//   orderGroups     sorts the [name, entries] pairs
//   accepts(name)   whether a group takes a dropped row
//   loadDropTargets load the category list on mount (the groups that take drops)
export function useEntryList({type, status, groupOf, orderGroups, accepts, loadDropTargets = false}) {
    const items = ref([])

    // Newest entries first.
    const groups = computed(() => {
        const map = new Map()
        const newestFirst = [...items.value].sort((a, b) => (b.created_at || '').localeCompare(a.created_at || ''))
        for (const item of newestFirst) {
            const key = groupOf(item)
            if (!map.has(key)) map.set(key, [])
            map.get(key).push(item)
        }
        return orderGroups([...map.entries()])
    })

    const drag = useGroupDrag({groupOf, accepts})

    // Only the newest request counts: a slower answer for an older segment or
    // search text must not overwrite the list.
    let loadSeq = 0
    // The entry jumped to is revealed once (its group opened, scrolled into view);
    // later reloads must not reopen a group the user folded or scroll away.
    let revealedId = null

    async function load() {
        const seq = ++loadSeq
        const params = new URLSearchParams({type: type(), filter: status()})
        if (store.entryQuery) params.set('query', store.entryQuery)
        let data
        try {
            data = await api(`/api/items?${params}`)
        } catch (error) {
            if (seq === loadSeq) notify(error.message, 'error')
            return
        }
        if (seq !== loadSeq) return
        items.value = data.items
        store.entryHits = data.items.length
        const focusId = store.focusItemId
        if (focusId && focusId !== revealedId) {
            // An entry jumped to must not sit in a folded group.
            const focused = items.value.find(item => item.id === focusId)
            if (!focused) return
            revealedId = focusId
            openGroup(type(), groupOf(focused))
            await nextTick()
            document.querySelector(`.entry-row[data-item-id="${focusId}"]`)?.scrollIntoView({
                block: 'center',
                behavior: 'smooth'
            })
        }
    }

    async function toggleDone(item, done, revert) {
        try {
            await setDone(item, done)
        } catch (error) {
            revert?.()
            notify(error.message, 'error')
        }
    }

    async function open(item, event) {
        if (hasTextSelection(event) || isLinkClick(event)) return
        // Clicking the row that is already open closes the detail.
        await toggleEditor(item)
    }

    onMounted(() => {
        load()
        if (loadDropTargets && !store.categories.length) loadCategories().catch(() => {
        })
    })
    // The backend can change on its own, the segment and the search move the list.
    watch(() => [store.dataTick, status(), store.entryQuery], load)

    return {groups, drag, toggleDone, open}
}
