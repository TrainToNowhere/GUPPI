// What the chat does when the server would not start a meeting recording
// (spec 2026-11-27, review finding 2). Pure, so it can be tested without a page.
//
// 'running' — a meeting already records here (another click, another tab):
//             the page shows it and can stop it.
// 'browser' — this page cannot have the server record (no device, or opened
//             elsewhere): from the next click the browser records.
// 'recheck' — the answer did not say (no connection, a server error): ask the
//             server for its state before deciding anything.
export function afterNativeStartFailed(error) {
    const status = error?.status
    if (status === 409) return 'running'
    if (status === 403 || status === 503) return 'browser'
    return 'recheck'
}
