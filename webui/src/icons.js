export const ICONS = {
    chat: '<path d="M4 5h16v11H9l-5 4z"/>',
    today: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M19.1 4.9l-1.4 1.4M6.3 17.7l-1.4 1.4"/>',
    overview: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
    appointments: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 9h18M8 3v4M16 3v4"/>',
    tasks: '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="m7 12 3 3 7-7"/>',
    // The two halves of a tick box: the search filters for open and done.
    checkbox: '<rect x="3" y="3" width="18" height="18" rx="3"/>',
    checkboxChecked: '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="m7 12 3 3 7-7"/>',
    shopping: '<path d="M5 9h14l-1.5 11h-11z"/><path d="M8 9V7a4 4 0 0 1 8 0v2"/>',
    ideas: '<path d="M9 18h6M10 21h4M8.5 14.5a6 6 0 1 1 7 0c-.8.7-1.5 1.6-1.5 2.5h-4c0-.9-.7-1.8-1.5-2.5Z"/>',
    goals: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/>',
    wiki: '<path d="M5 4h11a3 3 0 0 1 3 3v13H7a2 2 0 0 1-2-2z"/><path d="M8 8h8M8 12h8M8 16h5"/>',
    // Nested list (Lucide list-tree): the Entries entry that holds the five lists.
    entries: '<path d="M21 12h-8M21 6H8M21 18h-8M3 6v4c0 1.1.9 2 2 2h3M3 10v6c0 1.1.9 2 2 2h3"/>',
    inference: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4M7 10l2-2 2 3 3-4 3 3"/>',
    // The statistics page: bars of different height — the dashboard the user
    // opens to count things, not to watch a model run.
    stats: '<path d="M4 20V4M4 20h16"/><rect x="7" y="12" width="3.5" height="5" rx="1"/><rect x="13" y="8" width="3.5" height="9" rx="1"/><rect x="18" y="14" width="3" height="3" rx="1"/>',
    faq: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 4 2c-.9.7-1.5 1.3-1.5 2.5M12 17h.01"/>',
    settings: '<path d="M4 7h16M4 12h16M4 17h16"/><circle cx="8" cy="7" r="2" fill="var(--ui-panel)"/><circle cx="16" cy="12" r="2" fill="var(--ui-panel)"/><circle cx="10" cy="17" r="2" fill="var(--ui-panel)"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    wheelbarrow: '<path d="M3 5h3l2.6 10h11.4"/><path d="M8.6 8h10.5l-2.7 6.2H10.3"/><circle cx="8" cy="19" r="2"/><path d="M20 15h1.5"/>',
    chevron: '<path d="m7 10 5 5 5-5"/>',
    chevronLeft: '<path d="m15 18-6-6 6-6"/>',
    chevronRight: '<path d="m9 18 6-6-6-6"/>',
    copy: '<rect x="8" y="8" width="11" height="11" rx="2"/><path d="M16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h3"/>',
    trash: '<path d="M5 7h14M9 7V5h6v2M7 7l1 13h8l1-13M10 11v6M14 11v6"/>',
    edit: '<path d="m4 20 4-1 11-11-3-3L5 16z"/><path d="m13 7 3 3"/>',
    archive: '<rect x="3" y="4" width="18" height="5" rx="1"/><path d="M5 9v11h14V9M9 13h6"/>',
    refresh: '<path d="M20 12a8 8 0 1 1-2.3-5.7M20 4v5h-5"/>',
    // The Atlassian mark, for tasks that came from Jira or Confluence. A filled
    // logo in Atlassian blue, not a line icon: it keeps its own fill instead of
    // inheriting the row's text color.
    atlassian: '<path fill="#2684FF" stroke="none" d="M7.12 11.084a.683.683 0 0 0-1.16.126L.075 22.974a.703.703 0 0 0 .63 1.018h8.19a.678.678 0 0 0 .63-.39c1.767-3.65.696-9.203-2.406-12.52zM11.434.386a15.515 15.515 0 0 0-.906 15.317l3.95 7.9a.703.703 0 0 0 .628.388h8.19a.703.703 0 0 0 .63-1.017L12.63.38a.664.664 0 0 0-1.196.006z"/>', // color-literal-ok: Atlassian brand logo fill
    undo: '<path d="M9 7 4 12l5 5M4 12h9a6 6 0 0 1 0 12"/>',
    screen: '<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8M12 17v4"/>',
    mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
    image: '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/>',
    paperclip: '<path d="m21 11-8.6 8.6a5 5 0 0 1-7-7l8.5-8.6a3.3 3.3 0 0 1 4.7 4.7l-8.6 8.6a1.7 1.7 0 0 1-2.3-2.3l7.9-7.9"/>',
    eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
    eyeOff: '<path d="m3 3 18 18M10.6 10.6a2 2 0 0 0 2.8 2.8M9.9 5.2A11 11 0 0 1 12 5c6.5 0 10 7 10 7a18 18 0 0 1-3 4M6.2 6.2A18 18 0 0 0 2 12s3.5 7 10 7a10 10 0 0 0 4-.8"/>',
    send: '<path d="m4 20 17-8L4 4l3 8-3 8z"/>',
    check: '<path d="m5 12 4 4L19 6"/>',
    search: '<circle cx="11" cy="11" r="6"/><path d="m16 16 4 4"/>',
    tag: '<path d="M20 13 13 20 4 11V4h7z"/><circle cx="8.5" cy="8.5" r="1.5"/>',
    bell: '<path d="M6 16V11a6 6 0 0 1 12 0v5l2 2H4z"/><path d="M10 20a2 2 0 0 0 4 0"/>',
    history: '<path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v5h5"/><path d="M12 8v4l3 2"/>',
    warning: '<path d="M12 4 2.5 20h19z"/><path d="M12 9v5M12 17h.01"/>',
    // The GUPPI mark: a golden-ratio spiral of four quarter-circle arcs (every
    // radius is 1.618 times the next one, the whole spiral tilted by 25 degrees
    // to fill the square) winding in to a filled four-pointed star. The star sits
    // in the largest free space of the curl, so it is big and keeps a visible gap
    // to the innermost arc. Same stroke width as every other icon.
    logo: '<path d="M2.57 22.49A15.13 15.13 0 0 1 9.88 2.39A9.35 9.35 0 0 1 22.31 6.91A5.78 5.78 0 0 1 19.51 14.59A3.57 3.57 0 0 1 14.77 12.86"/><path fill="currentColor" stroke="none" d="M18.20 7.16Q19.12 9.29 21.25 10.20Q19.12 11.11 18.20 13.25Q17.29 11.11 15.16 10.20Q17.29 9.29 18.20 7.16Z"/>',
    // The sparkle mark of the AI action: the button asks for a draft, not for
    // a written label.
    ai: '<path d="m12 3-1.9 4.6a2 2 0 0 1-1.1 1.1L4.4 10.6a2 2 0 0 0 0 3.8l4.6 1.9a2 2 0 0 1 1.1 1.1L12 22l1.9-4.6a2 2 0 0 1 1.1-1.1l4.6-1.9a2 2 0 0 0 0-3.8l-4.6-1.9a2 2 0 0 1-1.1-1.1z"/><path d="M5 3v4M3 5h4M19 17v4M17 19h4"/>',
    // The planner: offset horizontal bars, a Gantt chart.
    planner: '<path d="M4 4v16"/><rect x="7" y="5" width="8" height="3.5" rx="1"/><rect x="10" y="10.25" width="9" height="3.5" rx="1"/><rect x="8" y="15.5" width="6" height="3.5" rx="1"/>',
    plan: '<path d="M4 6h16M4 12h10M4 18h7"/><circle cx="18" cy="18" r="3"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 9h18M8 3v4M16 3v4"/>',
    // The calendar's holiday marks (GUPPI entry 1509): a star for a public holiday, a beach umbrella for school holidays.
    holiday: '<path d="m12 3 2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z"/>',
    // A beach umbrella, not a rain umbrella (the user, 2026-12-02): a straight pole, slightly tilted to the left.
    vacation: '<g transform="rotate(-20 12 12)"><path d="M3 12a9 9 0 0 1 18 0z"/><path d="M12 12v9"/></g>',
    folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    save: '<path d="M5 4h11l3 3v13H5z"/><path d="M8 4v5h7V4"/><path d="M8 20v-6h8v6"/>',
    priorityNone: '<circle cx="12" cy="12" r="8"/>',
    priorityLow: '<path d="M5 12h5"/><path d="M14 12h5"/>',
    priorityMedium: '<path d="M5 12h7"/><path d="M16 12h3"/>',
    priorityHigh: '<path d="M5 12h14"/><path d="M12 5v14"/>',
    capture: '<path d="M12 3v9"/><path d="m8 8 4 4 4-4"/><path d="M4 15v3a3 3 0 0 0 3 3h10a3 3 0 0 0 3-3v-3"/>',
    ask: '<circle cx="12" cy="12" r="9"/><path d="M9.4 9.2a2.7 2.7 0 1 1 4.3 2.2c-.9.7-1.7 1.3-1.7 2.6M12 17.2h.01"/>',
    review: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    research: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.6 3.8 5.6 3.8 9S14.5 18.4 12 21c-2.5-2.6-3.8-5.6-3.8-9S9.5 5.6 12 3Z"/>',
    meeting: '<path d="M16 20v-1.5a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4V20"/><circle cx="9" cy="7.5" r="3.5"/><path d="M22 20v-1.5a4 4 0 0 0-3-3.8M16.5 4.2a3.5 3.5 0 0 1 0 6.6"/>',
    x: '<path d="M6 6l12 12M18 6 6 18"/>',
    // Der Griff zum Verschieben einer Kachel im Raster.
    grip: '<path d="M9 5h.01M15 5h.01M9 12h.01M15 12h.01M9 19h.01M15 19h.01"/>',
}

// Icon sizes in px by role, so the same kind of icon looks the same everywhere.
export const ICON_SIZE = {
    badge: 12,     // inside a small badge or chip
    row: 14,       // in a list row, a picker, a chevron, a gantt bar
    button: 14,    // next to the text of a button
    control: 16,   // in a field, a menu, a card or tile head, a search box
    toolbar: 18,   // an icon button
    modal: 20,     // the close button of a modal
    rail: 20,      // the left rail
    composer: 20,  // the chat composer buttons
    dock: 22,      // the floating dock
    logo: 24,
    hero: 28,      // the empty state of the detail pane
}
