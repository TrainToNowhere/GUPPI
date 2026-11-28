// Delays, intervals and limits that more than one place has to agree on. No
// imports: node tests load this module through gantt.js.

// How often the app asks the backend what changed (reminders, a capture that
// landed, a calendar that synced).
export const EVENT_POLL_MS = 10000
// How often the planner reloads its plans while something may still change.
export const PLAN_POLL_MS = 3000
// The overview's clock: "now" moves on every minute.
export const CLOCK_TICK_MS = 60000

// Typing in a search field pauses this long before the list follows.
export const SEARCH_DELAY_MS = 200

// How long a plan bar stays marked after a drag or a key press.
export const HOLD_MS = 1500

// The interval of the automatic screen snapshots while no other is set.
export const DEFAULT_SCREEN_SECONDS = 60

// At most this many notices are on screen; the oldest ones leave first.
export const NOTICE_LIMIT = 3

// The planner's day view and the time picker move in steps of 15 minutes.
export const QUARTER_MINUTES = 15
