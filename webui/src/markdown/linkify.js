// Turns links into real anchors: "[label](https://…)" and bare "https://…".
// The text is escaped before, so the href only contains safe characters.
export function linkify(html) {
    const anchor = (label, url) => `<a class="ext-link" href="${url}" target="_blank" rel="noopener noreferrer">${label}</a>`
    // One pass: a "[label](url)" is consumed whole, so a URL inside its label is
    // not linked a second time (nested anchors).
    return html.replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)|(^|[\s(*])(https?:\/\/[^\s<]+)/g,
        (match, label, labelUrl, lead, bare) => {
            if (labelUrl) return anchor(label, labelUrl)
            const trimmed = bare.replace(/[.,;:!?)*\]}]+$/, '')
            const tail = bare.slice(trimmed.length)
            if (!trimmed) return match
            return `${lead}${anchor(trimmed, trimmed)}${tail}`
        })
}

// Only web links are ever put into an href: a "javascript:" or "data:" address
// in a source list must show as text.
export function isHttpUrl(value) {
    return /^https?:\/\//i.test(String(value || '').trim())
}
