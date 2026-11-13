// The row order of a plan, shared by the plan list and the chart so that both
// show the same rows in the same order: first the plan entries (depth-first, as
// the backend sends them), then the AI suggestions, parents before children.
//
// A row is {kind: 'entry' | 'suggestion', id, depth, item}; depth 1 is a direct
// child of the plan (or a suggestion without a parent).

// Suggestions in tree order. A suggestion whose parent is missing counts as a
// root, so nothing disappears when a parent was dismissed.
export function orderSuggestions(suggestions) {
    const list = [...(suggestions || [])].sort((a, b) => (a.position ?? 0) - (b.position ?? 0))
    const ids = new Set(list.map(item => item.id))
    const children = new Map()
    for (const item of list) {
        const parent = ids.has(item.parent_suggestion_id) ? item.parent_suggestion_id : null
        if (!children.has(parent)) children.set(parent, [])
        children.get(parent).push(item)
    }
    const rows = []
    const seen = new Set()
    const walk = (parent, depth) => {
        for (const item of children.get(parent) || []) {
            if (seen.has(item.id)) continue
            seen.add(item.id)
            rows.push({kind: 'suggestion', id: item.id, depth, item})
            walk(item.id, depth + 1)
        }
    }
    walk(null, 1)
    return rows
}

export function planRows(entries, suggestions) {
    const rows = (entries || []).map(item => ({kind: 'entry', id: item.id, depth: item.depth || 1, item}))
    return rows.concat(orderSuggestions(suggestions))
}
