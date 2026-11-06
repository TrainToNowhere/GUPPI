export async function api(path, options = {}) {
    const response = await fetch(path, {
        headers: {'Content-Type': 'application/json', ...(options.headers || {})},
        ...options,
    })
    if (!response.ok) {
        let detail = response.statusText
        try {
            detail = (await response.json()).detail || detail
        } catch (_) { /* plain */
        }
        throw new Error(detail)
    }
    if (response.status === 204) return null
    return response.json()
}
