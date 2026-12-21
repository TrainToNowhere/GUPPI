// The row order of a plan card: first the appointments of the plan period
// (read-only context, when the plan shows them), then the plan entries
// (depth-first, as the backend sends them), then the AI suggestions in the
// order the model picked them.
//
// A row is {kind: 'appointment' | 'entry' | 'suggestion', key, id, depth, item};
// depth 1 is a direct child of the plan. Suggestions are flat: each points at
// an existing entry, so they carry no tree of their own. A recurring series
// contributes one appointment row per occurrence, all with the same id — the
// key therefore includes the start.
//
// A year plan with a daily series would produce hundreds of appointment rows:
// at most MAX_APPOINTMENT_ROWS are shown, the rest collapses into ONE final
// row {kind: 'more', key: 'more', id: null, depth: 1, count}. It occupies one
// row of the card.

const MAX_APPOINTMENT_ROWS = 30

function orderSuggestions(suggestions) {
    return [...(suggestions || [])]
        .sort((a, b) => (a.position ?? 0) - (b.position ?? 0))
        .map(item => ({kind: 'suggestion', key: `s-${item.id}`, id: item.id, depth: 1, item}))
}

function orderAppointments(appointments) {
    const all = appointments || []
    const rows = all.slice(0, MAX_APPOINTMENT_ROWS)
        .map(item => ({kind: 'appointment', key: `a-${item.id}-${item.start_at}`, id: item.id, depth: 1, item}))
    if (all.length > MAX_APPOINTMENT_ROWS) {
        rows.push({kind: 'more', key: 'more', id: null, depth: 1, count: all.length - MAX_APPOINTMENT_ROWS})
    }
    return rows
}

export function planRows(entries, suggestions, appointments) {
    const rows = (entries || []).map(item => ({
        kind: 'entry',
        key: `e-${item.id}`,
        id: item.id,
        depth: item.depth || 1,
        item
    }))
    return orderAppointments(appointments).concat(rows, orderSuggestions(suggestions))
}

// The categories the appointments of a plan have, by name, '' (none) last.
export function appointmentCategories(appointments) {
    const names = new Set((appointments || []).map(item => item.category || ''))
    return [...names].sort((a, b) => (a === '') - (b === '') || a.localeCompare(b))
}

export function visibleAppointments(appointments, hidden) {
    return (appointments || []).filter(item => !(hidden || []).includes(item.category || ''))
}
