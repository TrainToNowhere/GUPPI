import {api} from './api'
import {postDone} from './store'

// The planner's requests, one function per endpoint.
const post = (path, body) => api(path, {method: 'POST', ...(body === undefined ? {} : {body: JSON.stringify(body)})})

export const fetchTrees = () => api('/api/plans/trees')
export const fetchItem = id => api(`/api/items/${id}`)
export const createPlan = fields => post('/api/plans', fields)
export const requestDraft = (id, body = {}) => post(`/api/plans/${id}/draft`, body)
export const acceptAllSuggestions = id => post(`/api/plans/${id}/suggestions/accept-all`)
export const archivePlan = id => post(`/api/plans/${id}/archive`)
export const patchItem = (id, fields) => api(`/api/items/${id}`, {method: 'PATCH', body: JSON.stringify(fields)})
export const attachItem = (planId, itemId) => post(`/api/plans/${planId}/attach`, {item_id: itemId})
export const attachList = (planId, title) => post(`/api/plans/${planId}/attach-list`, {title})
export const detachItem = id => post(`/api/items/${id}/detach`)
export const setItemDone = (id, done) => postDone(id, done)
// A 409 on accept means the suggestion is gone (its entry is no longer available).
export const acceptSuggestion = id => post(`/api/plan-suggestions/${id}/accept`)
export const rejectSuggestion = id => api(`/api/plan-suggestions/${id}`, {method: 'DELETE'})
