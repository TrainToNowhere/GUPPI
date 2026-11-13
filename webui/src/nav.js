// The icon of every page. The backend sends the icons for the left rail, but
// the right rail (chat, search, inference, settings) lives in the frontend —
// the header and the rail must show the same symbol for the same page.
export const NAV_ICONS = {
    'nav.today': 'overview',
    'nav.tasks': 'tasks',
    'nav.shopping': 'shopping',
    'nav.ideas': 'ideas',
    'nav.goals': 'goals',
    'nav.planner': 'planner',
    'nav.wiki': 'wiki',
    'nav.chat': 'chat',
    'nav.search': 'search',
    'nav.statistics': 'stats',
    'nav.settings': 'settings',
}

export function navIcon(key, fallback = 'overview') {
    return NAV_ICONS[key] || fallback
}

// Every page has its own color — the ring around its icon in the header and
// the tiles. The numbers pick one of the data colors (.icon-ring--N).
export const NAV_COLORS = {
    'nav.today': 1,
    'nav.calendar': 2,
    'nav.tasks': 3,
    'nav.shopping': 4,
    'nav.ideas': 5,
    'nav.goals': 6,
    'nav.planner': 3,
    'nav.wiki': 7,
    'nav.chat': 8,
    'nav.search': 1,
    'nav.statistics': 2,
    'nav.settings': 6,
}

export function navColor(key, fallback = 1) {
    return NAV_COLORS[key] || fallback
}

// The five lists behind the single "Backlog" entry of the left rail, in the
// order of the switcher in their page header.
export const BACKLOG_KEYS = ['nav.tasks', 'nav.shopping', 'nav.ideas', 'nav.goals', 'nav.wiki']
const LAST_BACKLOG_STORAGE = 'guppi.lastBacklog'

export function isBacklogKey(key) {
    return BACKLOG_KEYS.includes(key)
}

// The Backlog entry opens the list used last. Storage can be blocked (private
// window), so every access falls back to the tasks.
export function lastBacklogKey() {
    try {
        const key = localStorage.getItem(LAST_BACKLOG_STORAGE)
        if (isBacklogKey(key)) return key
    } catch {
        // Storage not available — the default applies.
    }
    return BACKLOG_KEYS[0]
}

export function rememberBacklogKey(key) {
    try {
        localStorage.setItem(LAST_BACKLOG_STORAGE, key)
    } catch {
        // Not remembered — the next start opens the tasks.
    }
}
