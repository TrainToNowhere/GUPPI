import {api} from './api.js'

// The chat input got the focus: a capture is coming. colibri sleeps after 15
// idle minutes (task 1733) and needs about 15 s to wake; asked now, it is up by
// the time the sentence is typed (task 1739). Once a minute is enough — the
// server keeps an awake colibri awake and starts a sleeping one only once.
export const WAKE_EVERY_MS = 60_000

let last = -Infinity

export function wakeModel(now = Date.now()) {
    if (now - last < WAKE_EVERY_MS) return false
    last = now
    api('/api/colibri/wake', {method: 'POST'}).catch(() => {})  // a hint only; the capture wakes it anyway
    return true
}
