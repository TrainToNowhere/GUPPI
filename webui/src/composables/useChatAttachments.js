import {computed, ref, watch} from 'vue'
import {CHAT_CONTEXT_MODES, store, t} from '../store'
import {notify} from '../notify'
import {openEditor} from '../editor'
import {api} from '../api'
import {carriesEntry, readDroppedEntry} from '../groupDrag'

// Entries dragged from a list into the input go along with the message as
// context (services/capture.context_snapshot). The backend has the same limits;
// they are checked here too, so a drop that would be refused is not accepted.
const MAX_CONTEXT = 5

export function useChatAttachments(mode) {
    const attachments = ref([])
    const dropActive = ref(false)
    const takesContext = computed(() => CHAT_CONTEXT_MODES.includes(mode.value))

    function onContextDragOver(event) {
        if (!carriesEntry(event) || !takesContext.value) return
        event.preventDefault()
        event.dataTransfer.dropEffect = 'copy'
        dropActive.value = true
    }

    function onContextDragLeave(event) {
        if (!event.currentTarget.contains(event.relatedTarget)) dropActive.value = false
    }

    function onContextDrop(event) {
        if (!carriesEntry(event)) return
        // Always: over the textarea the browser would otherwise type the id in.
        event.preventDefault()
        dropActive.value = false
        if (!takesContext.value) {
            notify(t('chat.context.mode'), 'info')
            return
        }
        // The chat window takes drops on its other parts too; this one is done.
        event.stopPropagation()
        const entry = readDroppedEntry(event)
        if (entry) addAttachment(entry)
    }

    function addAttachment(entry) {
        if (!entry?.id || attachments.value.some(existing => existing.id === entry.id)) return
        if (attachments.value.length >= MAX_CONTEXT) {
            notify(t('chat.context.limit', {n: MAX_CONTEXT}), 'error')
            return
        }
        attachments.value.push({id: entry.id, type: entry.type, title: entry.title})
    }

    // Entries dropped on the chat button or the chat window wait in the store.
    watch(() => store.chatContext.length, () => {
        for (const entry of store.chatContext.splice(0)) addAttachment(entry)
    }, {immediate: true})

    function removeAttachment(entry) {
        attachments.value = attachments.value.filter(existing => existing.id !== entry.id)
    }

    // An attached entry opens in the editor dialog.
    async function openAttached(entry) {
        try {
            const item = await api(`/api/items/${entry.id}`)
            await openEditor(item)
        } catch (error) {
            notify(error.message, 'error')
        }
    }

    return {
        attachments, dropActive, takesContext,
        onContextDragOver, onContextDragLeave, onContextDrop, removeAttachment, openAttached,
    }
}
