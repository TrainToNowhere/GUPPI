import {api} from './api'
import {refreshData, store} from './store'

export async function loadCategories() {
    store.categories = (await api('/api/categories')).categories
}

// Put a category on the list; resolves to its spelling there (an existing
// one when only the case differs).
export async function addCategory(name) {
    const {category} = await api('/api/categories', {method: 'POST', body: JSON.stringify({name})})
    await loadCategories()
    return category
}

// Take a category off the list. Entries filed under it lose it on the
// backend, so open lists reload.
export async function deleteCategory(name) {
    await api(`/api/categories/${encodeURIComponent(name)}`, {method: 'DELETE'})
    await loadCategories()
    refreshData()
}
