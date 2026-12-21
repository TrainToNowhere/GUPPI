import {ref} from 'vue'
import {readJson, readStored, writeJson, writeStored} from '../storage.js'
import {VIEW_NAMES} from '../gantt.js'

const VIEW_STORAGE = 'guppi.planner.view'
const OPEN_STORAGE = 'guppi.plan.open.'
const EVENTS_STORAGE = 'guppi.plan.events.'
const HIDDEN_STORAGE = 'guppi.plan.events.hidden.'
const NAMES_STORAGE = 'guppi.planner.names'

// The planner's remembered state: the view (day | week | month | year; every
// card reads it) and, per plan id, whether the card is open, whether its
// appointments are drawn and which of their categories are not (task 1844; the
// hidden ones are kept, so a new category shows up by itself). All of it lives in localStorage.
export function usePlannerState() {
    // A remembered view that no longer exists (the old quarter view) falls back to month.
    const savedView = readStored(VIEW_STORAGE, 'month')
    const view = ref(VIEW_NAMES.includes(savedView) ? savedView : 'month')
    const openMap = ref({})
    const eventsMap = ref({})
    const hiddenMap = ref({})
    // The task column beside the timeline folds away (the user, 2026-12-12): on a phone the timeline needs the
    // width more than the names.
    const namesHidden = ref(readStored(NAMES_STORAGE, '0') === '1')

    function toggleNames() {
        namesHidden.value = !namesHidden.value
        writeStored(NAMES_STORAGE, namesHidden.value ? '1' : '0')
    }

    function setView(name) {
        view.value = name
        writeStored(VIEW_STORAGE, name)
    }

    const isOpen = plan => openMap.value[plan.id] ?? true
    const eventsOn = plan => eventsMap.value[plan.id] ?? false
    const hiddenCategories = plan => hiddenMap.value[plan.id] ?? []

    // Read each plan's remembered state once, when the plan first shows up.
    function restoreStates(plans) {
        for (const plan of plans) {
            if (!(plan.id in openMap.value)) {
                openMap.value = {...openMap.value, [plan.id]: readStored(OPEN_STORAGE + plan.id, '1') !== '0'}
            }
            if (!(plan.id in eventsMap.value)) {
                eventsMap.value = {...eventsMap.value, [plan.id]: readStored(EVENTS_STORAGE + plan.id, '0') === '1'}
            }
            if (!(plan.id in hiddenMap.value)) {
                const stored = readJson(HIDDEN_STORAGE + plan.id, [])
                hiddenMap.value = {...hiddenMap.value, [plan.id]: Array.isArray(stored) ? stored : []}
            }
        }
    }

    function setOpen(id, value) {
        openMap.value = {...openMap.value, [id]: value}
        writeStored(OPEN_STORAGE + id, value ? '1' : '0')
    }

    function setEvents(id, value) {
        eventsMap.value = {...eventsMap.value, [id]: value}
        writeStored(EVENTS_STORAGE + id, value ? '1' : '0')
    }

    // `category` is '' for appointments without one.
    function toggleCategory(id, category) {
        const hidden = hiddenMap.value[id] ?? []
        const next = hidden.includes(category) ? hidden.filter(name => name !== category) : [...hidden, category]
        hiddenMap.value = {...hiddenMap.value, [id]: next}
        writeJson(HIDDEN_STORAGE + id, next)
    }

    return {view, setView, isOpen, eventsOn, restoreStates, setOpen, setEvents, hiddenCategories, toggleCategory,
        namesHidden, toggleNames}
}
