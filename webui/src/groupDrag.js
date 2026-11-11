// Drag a list row onto another category group to move it there. Shared by the
// grouped list views (ItemsView, ShoppingView): each says which group an entry
// sits in and which groups take a drop; moving is a PATCH of the category,
// the same write as saving it in the editor. No notice and no undo — dragging
// the row back is the way back.

import {ref} from 'vue'
import {api} from './api'
import {notify, refreshCurrent} from './store'

// The drag format of a list entry; the chat input takes it as an attachment.
export const ENTRY_MIME = 'application/x-guppi-entry'

export function useGroupDrag({groupOf, accepts, categoryFor = name => name || null}) {
    const dragged = ref(null)
    const target = ref(null)

    function canDrop(name) {
        return dragged.value !== null && name !== groupOf(dragged.value) && accepts(name)
    }

    function start(item, event) {
        dragged.value = item
        // Move onto another group, or copy into the chat input as context.
        event.dataTransfer.effectAllowed = 'copyMove'
        event.dataTransfer.setData('text/plain', String(item.id))
        event.dataTransfer.setData(ENTRY_MIME, JSON.stringify({id: item.id, type: item.type, title: item.title}))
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
        refreshCurrent()
    }

    return {dragged, target, start, end, over, leave, drop}
}
