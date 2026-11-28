// The text of an error answer. FastAPI sends a string for its own errors and
// a list of {loc, msg, ...} objects for a rejected request body (422).
export function errorText(detail, fallback = '') {
    if (typeof detail === 'string') return detail || fallback
    if (Array.isArray(detail)) {
        const messages = detail
            .map((entry) => (typeof entry === 'string' ? entry : entry?.msg))
            .filter(Boolean)
        return messages.length ? messages.join('; ') : fallback
    }
    if (detail && typeof detail.msg === 'string') return detail.msg
    return fallback
}

export async function api(path, options = {}) {
    const response = await fetch(path, {
        headers: {'Content-Type': 'application/json', ...(options.headers || {})},
        ...options,
    })
    if (!response.ok) {
        let detail = response.statusText
        try {
            detail = errorText((await response.json()).detail, detail)
        } catch (_) { /* plain */
        }
        const error = new Error(detail)
        // A conflict (409) is not a failure (503): callers tell them apart.
        error.status = response.status
        throw error
    }
    if (response.status === 204) return null
    return response.json()
}
