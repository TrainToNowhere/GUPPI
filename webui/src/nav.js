// The icon of every page. The backend sends the icons for the left rail, but
// the right rail (chat, search, inference, settings) lives in the frontend —
// the header and the rail must show the same symbol for the same page.
export const NAV_ICONS = {
    'nav.today': 'overview',
    'nav.tasks': 'tasks',
    'nav.shopping': 'shopping',
    'nav.ideas': 'ideas',
    'nav.goals': 'goals',
    'nav.wiki': 'wiki',
    'nav.chat': 'chat',
    'nav.search': 'search',
    'nav.statistics': 'stats',
    'nav.settings': 'settings',
}

export function navIcon(key, fallback = 'overview') {
    return NAV_ICONS[key] || fallback
}
