import {computed, ref} from 'vue'

// Counts the tasks that are still running — reading the screen, a file, an image
// from the clipboard — so one control can say "busy" until the last one is done,
// however it ends (journal E120, GUPPI entry 1421).
export function createBusyCounter() {
    const running = ref(0)

    async function track(task) {
        running.value += 1
        try {
            return await task()
        } finally {
            running.value -= 1
        }
    }

    return {busy: computed(() => running.value > 0), track}
}
