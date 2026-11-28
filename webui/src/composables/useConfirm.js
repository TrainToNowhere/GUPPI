import {ref} from 'vue'

// Promise-based confirmation: `const confirm = useConfirm()` and
// `if (!await confirm({title, body, confirmLabel})) return`. The one
// ConfirmDialog mounted in App.vue shows the pending request.
export const pendingConfirm = ref(null)

// Settles the open request; a still older one is answered "no".
export function settleConfirm(answer) {
    const request = pendingConfirm.value
    pendingConfirm.value = null
    request?.resolve(answer)
}

function ask({title, body = '', confirmLabel}) {
    settleConfirm(false)
    return new Promise((resolve) => {
        pendingConfirm.value = {title, body, confirmLabel, resolve}
    })
}

export function useConfirm() {
    return ask
}
