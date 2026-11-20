import {store} from './store'
import {NOTICE_LIMIT} from './timing'

let noticeId = 0

// Every notice disappears on its own after thirty seconds — a reminder from
// the backend, a confirmation, an error. Nothing stays on the screen longer
// than a glance needs.
const NOTICE_LIFETIME = 30000

export function notify(message, kind = 'info', actionLabel = '', action = null) {
    if (!message) return
    pushNotice({id: ++noticeId, message, kind, actionLabel, action})
}

// A notice from the backend (a reminder, "mailbox synced") goes the same way
// as one the app itself raises.
export function pushNotice(entry) {
    store.notices.push(entry)
    store.notices = store.notices.slice(-NOTICE_LIMIT)
    setTimeout(() => dismissNotice(entry.id), NOTICE_LIFETIME)
}

export function dismissNotice(id) {
    store.notices = store.notices.filter((item) => item.id !== id)
}
