import {t} from './store'
import {typeIcon} from './nav'
import {ruleLabel} from './recurrenceRule'

// The option tables of the entry fields (type, priority, status, recurrence).
// Each builder returns [{value, label, icon?}] for DropdownSelect; call it
// inside a computed so the labels follow the language.

const TYPES = ['TASK', 'IDEA', 'GOAL', 'SHOPPING_ITEM', 'NOTE', 'APPOINTMENT']
const PRIORITIES = ['', 'LOW', 'MEDIUM', 'HIGH']
const STATUSES = ['open', 'done', 'archived']
const PRIORITY_ICONS = {'': 'priorityNone', LOW: 'priorityLow', MEDIUM: 'priorityMedium', HIGH: 'priorityHigh'}
const RECURRENCE_ICONS = {
    '': 'x', 'daily:1': 'refresh', 'weekly:1': 'today', 'weekly:2': 'today', 'weekly:4': 'today',
    monthly_date: 'appointments', monthly_weekday: 'appointments',
}
const RECURRENCES = [
    ['', 'item.recurrence.none'], ['daily:1', 'item.recurrence.daily'], ['weekly:1', 'item.recurrence.weekly'],
    ['weekly:2', 'item.recurrence.weekly2'], ['weekly:4', 'item.recurrence.weekly4'],
    ['monthly_date', 'item.recurrence.monthly_date'], ['monthly_weekday', 'item.recurrence.monthly_weekday'],
]

// Tasks, ideas, goals and notes pick from the category list, appointments from
// a list of their own (the user, 2026-12-02); a shopping item's list name stays
// free text.
export const CATEGORIZED_TYPES = ['TASK', 'IDEA', 'GOAL', 'NOTE']

// Which list an entry type picks its category from: 'entry', 'appointment',
// or null for free text (the `kind` of /api/categories).
export function categoryKind(type) {
    if (CATEGORIZED_TYPES.includes(type)) return 'entry'
    return type === 'APPOINTMENT' ? 'appointment' : null
}
// The marker value of the "new category" option of the category dropdown.
export const NEW_CATEGORY = '\u0000new'

export const typeOptions = () => TYPES.map((value) => ({
    value,
    icon: typeIcon(value),
    label: t(`item.type.${value}`)
}))

export const priorityOptions = () => PRIORITIES.map((value) => ({
    value,
    icon: PRIORITY_ICONS[value],
    label: value ? t(`item.priority.${value}`) : t('item.priority.none'),
}))

export const statusOptions = () => STATUSES.map((value) => ({value, label: t(`item.status.${value}`)}))

// `current`: the entry's own rule. One the list does not offer — a series from
// the phone, "monthly_weekday:3" — is shown as an option of its own, so the field
// says what the entry does instead of standing empty (E111).
export const recurrenceOptions = (current = '') => {
    const options = RECURRENCES.map(([value, key]) => ({
        value,
        icon: RECURRENCE_ICONS[value] || 'refresh',
        label: t(key)
    }))
    const label = current && !options.some((option) => option.value === current) ? ruleLabel(current) : null
    if (label) options.push({value: current, icon: 'appointments', label: t(label.key, label.params)})
    return options
}
