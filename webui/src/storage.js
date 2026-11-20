// The browser's local storage, never throwing: it can be blocked (private
// window, site data off) or full. A read then gives the fallback, a write or
// removal is silently skipped — what is kept is a convenience, not state.

export function readStored(key, fallback = null) {
    try {
        return window.localStorage.getItem(key) ?? fallback
    } catch {
        return fallback
    }
}

export function writeStored(key, value) {
    try {
        window.localStorage.setItem(key, String(value))
    } catch {
        // Not remembered — the next start uses the default.
    }
}

export function removeStored(key) {
    try {
        window.localStorage.removeItem(key)
    } catch {
        // Nothing to clean up.
    }
}

// A JSON value; the fallback for a missing key, invalid JSON or blocked storage.
export function readJson(key, fallback = null) {
    const raw = readStored(key)
    if (raw === null) return fallback
    try {
        return JSON.parse(raw)
    } catch {
        return fallback
    }
}

export function writeJson(key, value) {
    writeStored(key, JSON.stringify(value))
}
