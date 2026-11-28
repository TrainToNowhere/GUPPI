// A stored width as the panel may use it now: clamped to the maximum and to
// the room the window has, 0 (= the default width) for garbage.
export function clampStoredWidth(stored, {min, max, limit}) {
    if (!Number.isFinite(stored) || stored < min) return 0
    return Math.min(stored, max, Math.max(min, limit))
}
