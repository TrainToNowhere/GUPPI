// Drag a list row onto another category group to move it there. Shared by the
// grouped list views (EntryGroupList): each says which group an entry
// sits in and which groups take a drop; moving is a PATCH of the category,
// the same write as saving it in the editor. No notice and no undo — dragging
// the row back is the way back.

import {ref} from 'vue'
import {api} from './api'
import {refreshData} from './store'
import {notify} from './notify'

// The drag format of a list entry; the chat input takes it as an attachment.
export const ENTRY_MIME = 'application/x-guppi-entry'
// Set on top for an entry no plan can take: one that is in a plan already, a
// plan itself, a done or archived entry, a wiki note. A drop target can only read the
// types of a drag while it hovers, not its data — so this is a type.
export const UNPLANNABLE_MIME = 'application/x-guppi-unplannable'
// A whole shopping list, dragged by its group header: only the list name
// travels, the plan gets one step named after it.
export const SHOPPING_LIST_MIME = 'application/x-guppi-shopping-list'

export function isPlannable(item) {
    return item.type !== 'NOTE' && !item.done && !item.archived_at && item.parent_id == null && !item.plan_kind
}

function dragTypes(event) {
    return Array.from(event.dataTransfer?.types || [])
}

// True while a list entry is dragged over a target (the data itself can only
// be read on drop).
export function carriesEntry(event) {
    return dragTypes(event).includes(ENTRY_MIME)
}

// An entry that a plan can take.
export function carriesPlannableEntry(event) {
    const types = dragTypes(event)
    return types.includes(ENTRY_MIME) && !types.includes(UNPLANNABLE_MIME)
}

export function carriesShoppingList(event) {
    return dragTypes(event).includes(SHOPPING_LIST_MIME)
}

// The payload of a drop: {id, type, title} of an entry, {title} of a shopping
// list (mime). null when it is missing or unreadable — a drag from another
// window carries nothing readable here.
export function readDroppedEntry(event, mime = ENTRY_MIME) {
    try {
        return JSON.parse(event.dataTransfer.getData(mime))
    } catch {
        return null
    }
}

// Start dragging an entry: it moves onto another category group, copies into
// the chat input as context, or into a plan.
export function startEntryDrag(item, event) {
    event.dataTransfer.effectAllowed = 'copyMove'
    event.dataTransfer.setData('text/plain', String(item.id))
    event.dataTransfer.setData(ENTRY_MIME, JSON.stringify({id: item.id, type: item.type, title: item.title}))
    if (!isPlannable(item)) event.dataTransfer.setData(UNPLANNABLE_MIME, '1')
}

export function useGroupDrag({groupOf, accepts, categoryFor = name => name || null}) {
    const dragged = ref(null)
    const target = ref(null)

    function canDrop(name) {
        return dragged.value !== null && name !== groupOf(dragged.value) && accepts(name)
    }

    function start(item, event) {
        dragged.value = item
        startEntryDrag(item, event)
    }

    function end() {
        dragged.value = null
        target.value = null
    }

    function over(name, event) {
        if (!canDrop(name)) return
        event.preventDefault() // marks the group as a drop target
        event.dataTransfer.dropEffect = 'move'
        target.value = name
    }

    function leave(name, event) {
        // Moving between the children of a group fires leave on the group too.
        if (target.value === name && !event.currentTarget.contains(event.relatedTarget)) target.value = null
    }

    async function drop(name, event) {
        event.preventDefault()
        const item = dragged.value
        const allowed = canDrop(name)
        end()
        if (!item || !allowed) return
        try {
            await api(`/api/items/${item.id}`, {
                method: 'PATCH',
                body: JSON.stringify({category: categoryFor(name)}),
            })
        } catch (error) {
            notify(error.message, 'error')
            return
        }
        refreshData()
    }

    return {dragged, target, start, end, over, leave, drop}
}
