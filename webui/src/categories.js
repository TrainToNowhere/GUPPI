import {api} from './api'
import {refreshData, store} from './store'

// Both lists: tasks, ideas, goals and notes, and appointments.
export async function loadCategories() {
    const lists = await api('/api/categories')
    store.categories = lists.categories
    store.appointmentCategories = lists.appointment_categories || []
    store.appointmentColors = lists.appointment_colors || {}
}

// The list a kind of entry picks from (entryMeta.categoryKind).
export function categoryList(kind) {
    return kind === 'appointment' ? store.appointmentCategories : store.categories
}

// Put a category on the list; resolves to its spelling there (an existing
// one when only the case differs).
export async function addCategory(name, kind = 'entry') {
    const {category} = await api('/api/categories', {method: 'POST', body: JSON.stringify({name, kind})})
    await loadCategories()
    return category
}

// Take a category off the list. Entries filed under it lose it on the
// backend, so open lists reload.
export async function deleteCategory(name, kind = 'entry') {
    await api(`/api/categories/${encodeURIComponent(name)}?kind=${kind}`, {method: 'DELETE'})
    await loadCategories()
    refreshData()
}
