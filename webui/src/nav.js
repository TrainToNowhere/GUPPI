import {readStored, writeStored} from './storage'

// The icon of every page, in the left rail and the entry list switcher.
const NAV_ICONS = {
    'nav.today': 'overview',
    'nav.entries': 'entries',
    'nav.tasks': 'tasks',
    'nav.shopping': 'shopping',
    'nav.ideas': 'ideas',
    'nav.goals': 'goals',
    'nav.planner': 'planner',
    'nav.wiki': 'wiki',
    'nav.statistics': 'stats',
    'nav.settings': 'settings',
}

export function navIcon(key, fallback = 'overview') {
    return NAV_ICONS[key] || fallback
}

// The five lists behind the single "Entries" entry of the left rail, in the
// order of the switcher in their page header.
const ENTRY_LIST_KEYS = ['nav.tasks', 'nav.shopping', 'nav.ideas', 'nav.goals', 'nav.wiki']
const LAST_ENTRIES_STORAGE = 'guppi.lastEntries'
const LEGACY_ENTRIES_STORAGE = 'guppi.lastBacklog'

export function isEntriesKey(key) {
    return ENTRY_LIST_KEYS.includes(key)
}

// The Entries entry opens the list used last. Storage can be blocked (private
// window), so the tasks are the fallback.
export function lastEntriesKey() {
    const key = readStored(LAST_ENTRIES_STORAGE) || readStored(LEGACY_ENTRIES_STORAGE)
    return isEntriesKey(key) ? key : ENTRY_LIST_KEYS[0]
}

export function rememberEntriesKey(key) {
    writeStored(LAST_ENTRIES_STORAGE, key)
}

// Where an entry of this type lives. A changed type moves the entry there.
export const NAV_BY_TYPE = {
    TASK: 'nav.tasks',
    IDEA: 'nav.ideas',
    GOAL: 'nav.goals',
    NOTE: 'nav.wiki',
    SHOPPING_ITEM: 'nav.shopping',
    APPOINTMENT: 'nav.calendar',
}

// The icon of every entry type: on rows, in the editor, in the chat bubbles.
export const TYPE_ICONS = {
    TASK: 'tasks',
    IDEA: 'ideas',
    GOAL: 'goals',
    SHOPPING_ITEM: 'shopping',
    NOTE: 'wiki',
    APPOINTMENT: 'appointments',
}

export function typeIcon(type, fallback = 'tasks') {
    return TYPE_ICONS[type] || fallback
}

// The class suffix of an entry type: SHOPPING_ITEM -> shopping-item.
export function typeClass(type) {
    return String(type).toLowerCase().replace(/_/g, '-')
}
