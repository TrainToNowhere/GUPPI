import {computed, ref} from 'vue'
import {readStored, writeStored} from '../storage.js'
import {VIEW_NAMES, viewRange} from '../gantt.js'

const VIEW_STORAGE = 'guppi.planner.view'
const OPEN_STORAGE = 'guppi.plan.open.'
const EVENTS_STORAGE = 'guppi.plan.events.'

// The planner's remembered state: the view (day | week | month | year; every
// card reads it) and, per plan id, whether the card is open and whether its
// appointments are drawn. All of it lives in localStorage.
export function usePlannerState() {
    // A remembered view that no longer exists (the old quarter view) falls back to month.
    const savedView = readStored(VIEW_STORAGE, 'month')
    const view = ref(VIEW_NAMES.includes(savedView) ? savedView : 'month')
    const range = computed(() => viewRange(view.value))
    const openMap = ref({})
    const eventsMap = ref({})

    function setView(name) {
        view.value = name
        writeStored(VIEW_STORAGE, name)
    }

    const isOpen = plan => openMap.value[plan.id] ?? true
    const eventsOn = plan => eventsMap.value[plan.id] ?? false

    // Read each plan's remembered state once, when the plan first shows up.
    function restoreStates(plans) {
        for (const plan of plans) {
            if (!(plan.id in openMap.value)) {
                openMap.value = {...openMap.value, [plan.id]: readStored(OPEN_STORAGE + plan.id, '1') !== '0'}
            }
            if (!(plan.id in eventsMap.value)) {
                eventsMap.value = {...eventsMap.value, [plan.id]: readStored(EVENTS_STORAGE + plan.id, '0') === '1'}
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

    return {view, range, setView, isOpen, eventsOn, restoreStates, setOpen, setEvents}
}
