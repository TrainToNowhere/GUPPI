import {ref} from 'vue'

// The phone layout: windows narrower than bp-window-narrow (css/phone.css) — the
// Android app and a narrow desktop window alike. One query for CSS and script.
export const PHONE_QUERY = '(max-width: 760px)'

const media = typeof window !== 'undefined' && window.matchMedia ? window.matchMedia(PHONE_QUERY) : null

// True while the phone layout applies; follows a resized window.
export const phone = ref(Boolean(media?.matches))
media?.addEventListener?.('change', (event) => {
    phone.value = event.matches
})
