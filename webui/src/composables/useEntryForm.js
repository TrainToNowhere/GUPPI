import {computed, reactive, ref, watch} from 'vue'
import {refreshData, store, t, updateCounts} from '../store'
import {notify} from '../notify'
import {openEditor} from '../editor'
import {addCategory, categoryList} from '../categories'
import {showItemIn} from '../navigation'
import {api} from '../api'
import {toDateKey, toTimeKey} from '../dates'
import {categoryKind, NEW_CATEGORY} from '../entryMeta'
import {spanFromItem, spanToPayload} from '../wholeDays'

function moment(date, time) {
    return date ? `${date}T${time || '00:00'}` : null
}

// The edit form of an entry: its state, filling it from the item and saving it.
// `editing`/`notesEditing` are the component's edit-mode refs (saving ends
// them), `refresh` refetches the entry from the server.
export function useEntryForm(props, {editing, notesEditing, refresh}) {
    const saving = ref(false)
    const keepDuration = ref(false)
    const newCategory = ref('')

    // The entry as it is being edited (the item prop is the one on the server).
    const form = reactive({
        type: 'TASK',
        title: '',
        notes: '',
        category: '',
        tags: '',
        due_date: '',
        due_time: '',
        end_date: '',
        end_time: '',
        // Whole days, no times: a vacation, a trade fair (wholeDays.js).
        all_day: false,
        priority: '',
        recurrence: '',
    })

    const formIsAppointment = computed(() => form.type === 'APPOINTMENT')
    // The list the category is picked from, or null for free text.
    const formCategoryKind = computed(() => categoryKind(form.type))
    // Switching to a type with a free category must not carry the "new
    // category" marker along into the text field; switching to another list
    // drops a name that is not on it (a note's "KI" is no appointment category).
    watch(() => form.type, (type, before) => {
        const kind = formCategoryKind.value
        if (!kind && form.category === NEW_CATEGORY) form.category = ''
        else if (kind && kind !== categoryKind(before) && form.category && form.category !== NEW_CATEGORY
            && !categoryList(kind).includes(form.category)) form.category = ''
    })
    // One date of a series, opened from the calendar with "only this date": the
    // form shows that date, and saving changes it alone, not the series.
    const occurrence = computed(() => store.editor?.occurrence || null)

    let originalDuration = 0

    function fillForm(item) {
        if (!item) return
        form.type = item.type || 'TASK'
        form.title = item.title || ''
        form.notes = item.notes || ''
        form.category = item.category || ''
        newCategory.value = ''
        form.tags = (item.tags || []).join(', ')
        Object.assign(form, spanFromItem(item))
        form.priority = item.priority || ''
        form.recurrence = item.recurrence || ''
        const single = occurrence.value
        if (single) Object.assign(form, spanFromItem({...single, all_day: item.all_day}))
        const start = form.due_date ? new Date(moment(form.due_date, form.due_time)) : null
        const end = form.end_date ? new Date(moment(form.end_date, form.end_time)) : null
        originalDuration = start && end ? end.getTime() - start.getTime() : 0
        keepDuration.value = originalDuration > 0
    }

    // Moving the start of an appointment carries the end along.
    watch(() => [form.due_date, form.due_time], () => {
        if (!editing.value || !keepDuration.value || originalDuration <= 0 || !form.due_date) return
        const moved = new Date(moment(form.due_date, form.due_time))
        if (Number.isNaN(moved.getTime())) return
        const end = new Date(moved.getTime() + originalDuration)
        form.end_date = toDateKey(end)
        form.end_time = toTimeKey(end)
    })

    // Resolves to true when the entry was saved.
    async function save() {
        if (saving.value) return false
        if (!form.title.trim()) {
            notify(t('item.title.required'), 'error')
            return false
        }
        let category = form.category.trim() || null
        if (formCategoryKind.value && form.category === NEW_CATEGORY) {
            if (!newCategory.value.trim()) {
                notify(t('item.category.new.required'), 'error')
                return false
            }
            try {
                category = await addCategory(newCategory.value, formCategoryKind.value)
            } catch (error) {
                notify(error.message, 'error')
                return false
            }
            form.category = category
            newCategory.value = ''
        }
        const payload = {
            type: form.type,
            title: form.title.trim(),
            notes: form.notes.trim() || null,
            category,
            tags: form.tags.split(',').map(tag => tag.trim().replace(/^#+/, '').trim()).filter(Boolean),
            ...spanToPayload(form, formIsAppointment.value),
            priority: form.priority || null,
            recurrence: formIsAppointment.value && !occurrence.value ? (form.recurrence || null) : null,
        }
        if (payload.due_at && payload.end_at && new Date(payload.end_at) <= new Date(payload.due_at)) {
            notify(t('item.end.invalid'), 'error')
            return false
        }
        saving.value = true
        try {
            const saved = occurrence.value
                ? await api(`/api/items/${props.item.id}/occurrence`, {
                    method: 'POST',
                    body: JSON.stringify({...payload, occurrence_at: occurrence.value.occurrence_at})
                })
                : await api(`/api/items/${props.item.id}`, {method: 'PATCH', body: JSON.stringify(payload)})
            editing.value = false
            notesEditing.value = false
            notify(t('item.saved'), 'ok')
            await updateCounts()
            // A changed date of a series is an entry of its own from now on: the
            // editor carries on with it, not with the series.
            if (occurrence.value && saved?.id) {
                await openEditor(saved)
                refreshData()
            }
            // A changed type moves the entry: it now belongs to another list.
            else if (payload.type !== props.item.type) showItemIn(payload.type, saved?.id ?? props.item.id)
            else {
                await refresh()
                refreshData()
            }
            return true
        } catch (error) {
            notify(error.message, 'error')
            return false
        } finally {
            saving.value = false
        }
    }

    return {form, newCategory, occurrence, formIsAppointment, formCategoryKind, saving, fillForm, save}
}
