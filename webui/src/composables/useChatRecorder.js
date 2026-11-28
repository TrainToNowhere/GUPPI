import {ref} from 'vue'
import {store, t, updateCounts} from '../store'
import {notify} from '../notify'
import {api, errorText} from '../api'
import {locale} from '../format'
import {DEFAULT_SCREEN_SECONDS} from '../timing'
import {afterNativeStartFailed} from '../meetingStart'

// Voice recording of the chat, with the optional screen share and its
// periodic snapshots (meeting mode). `mode` is the chat mode ref; `load` and
// `refreshTurns` reload the chat; `isUnmounted` says whether the chat window
// is gone — the recording is then stopped and uploaded without its state.
// The owner must call `release()` when it unmounts: it neither leaves the
// microphone open nor throws the recording away.
export function useChatRecorder({mode, load, refreshTurns, isUnmounted}) {
    // A MediaRecorder while the browser records; {native: true} while the server
    // records a meeting (mic and system sound as two tracks, spec 2026-11-27).
    const recording = ref(null)
    // Whether this page may have the server record a meeting. Known before the
    // click: the screen picker must open while the click still counts.
    const nativeMeeting = ref(false)
    // A start on its way to the server: further clicks wait for it (review finding 2).
    let starting = false
    let recordingCleanup = null
    let stopSnapshots = null
    let recordChunks = []
    let screenNotes = []

    async function toggleAutoScreen() {
        const wasOn = store.screenAuto > 0
        const before = {screenAuto: store.screenAuto, seconds: store.autoScreenSeconds}
        const seconds = wasOn ? 0 : (store.autoScreenSeconds || DEFAULT_SCREEN_SECONDS)
        if (wasOn) store.autoScreenSeconds = store.screenAuto || DEFAULT_SCREEN_SECONDS
        store.screenAuto = seconds
        try {
            await api('/api/settings', {
                method: 'PATCH',
                body: JSON.stringify({key: 'screen_auto', value: String(seconds)})
            })
        } catch (error) {
            // The switch goes back to what the server still has.
            store.screenAuto = before.screenAuto
            store.autoScreenSeconds = before.seconds
            notify(error.message, 'error')
            return
        }
        if (wasOn) notify(t('chat.auto_screen.off'), 'info')
        else notify(t('chat.auto_screen.on', {seconds}), 'ok')
    }

    // The server's state: may it record, and does a meeting run there already —
    // after a reload the page finds it and can stop it.
    async function syncNative() {
        try {
            const status = await api('/api/voice/meeting')
            nativeMeeting.value = !!status.native
            if (status.recording && !recording.value && !isUnmounted()) {
                recording.value = {native: true}
                notify(t('voice.native.running', {clock: clock(status.seconds)}), 'info')
            } else if (!status.recording && recording.value?.native) {
                // Stopped elsewhere (another tab, the app closing): the button follows.
                recording.value = null
            }
        } catch (_) {
            nativeMeeting.value = false
        }
    }

    function clock(seconds) {
        const total = Math.max(0, Math.floor(Number(seconds) || 0))
        return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`
    }

    syncNative()

    // getDisplayMedia must be called while the click gesture is still active.
    // This function starts the request immediately; the caller awaits it later.
    // With the server recording the sound, the browser only takes pictures.
    function startDisplayRequest(withAudio = true) {
        if (mode.value !== 'MEETING' || !Number(store.screenAuto)) return null
        if (!navigator.mediaDevices?.getDisplayMedia) return Promise.resolve({error: t('chat.screen.unavailable')})
        try {
            return navigator.mediaDevices.getDisplayMedia({video: true, audio: withAudio})
                .then(display => ({display}))
                .catch(error => ({error: error?.message || error?.name || String(error)}))
        } catch (error) {
            return Promise.resolve({error: error?.message || error?.name || String(error)})
        }
    }

    async function recordingStream(mic, displayRequest) {
        if (!displayRequest) return {
            stream: mic,
            cleanup: null,
            sharedAudio: false,
            display: null,
            displayError: null
        }
        const result = await displayRequest
        const display = result?.display || null
        const displayError = result?.error || null
        if (!display) return {
            stream: mic,
            cleanup: null,
            sharedAudio: false,
            display: null,
            displayError
        }
        const audioTracks = display.getAudioTracks()
        const cleanup = () => display.getTracks().forEach(track => track.stop())
        if (!audioTracks.length) return {stream: mic, cleanup, sharedAudio: false, display, displayError: null}
        const context = new AudioContext()
        const destination = context.createMediaStreamDestination()
        context.createMediaStreamSource(mic).connect(destination)
        context.createMediaStreamSource(new MediaStream(audioTracks)).connect(destination)
        return {
            stream: destination.stream, sharedAudio: true, display, displayError: null, cleanup: () => {
                display.getTracks().forEach(track => track.stop())
                context.close().catch(() => {
                })
            }
        }
    }

    function startSnapshots(display) {
        const seconds = Math.max(10, Number(store.screenAuto) || DEFAULT_SCREEN_SECONDS)
        const video = document.createElement('video')
        video.muted = true
        video.playsInline = true
        video.style.display = 'none'
        video.srcObject = display
        document.body.appendChild(video)
        const canvas = document.createElement('canvas')
        let stopped = false
        const capture = async () => {
            if (stopped || video.readyState < 2 || !video.videoWidth) return
            canvas.width = video.videoWidth
            canvas.height = video.videoHeight
            canvas.getContext('2d').drawImage(video, 0, 0)
            const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'))
            if (!blob) return
            try {
                const response = await fetch('/api/chat/image', {
                    method: 'POST',
                    headers: {'Content-Type': 'image/png'},
                    body: blob
                })
                if (!response.ok) return
                const result = await response.json()
                if (result.text?.trim()) screenNotes.push(`${t('meeting.screen.label')} (${new Date().toLocaleTimeString(locale(), {
                    hour: '2-digit',
                    minute: '2-digit'
                })}):\n${result.text.trim()}`)
            } catch (_) { /* snapshot is evidence */
            }
        }
        video.addEventListener('loadedmetadata', () => video.play().catch(() => {
        }))
        setTimeout(capture, 1500)
        const timer = setInterval(capture, seconds * 1000)
        return () => {
            stopped = true
            clearInterval(timer)
            video.pause()
            video.srcObject = null
            video.remove()
        }
    }

    function recordingMimeType() {
        // Name the format explicitly: browsers differ in what they record, and the
        // upload needs a type the transcription can open.
        const candidates = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/ogg']
        return candidates.find(type => window.MediaRecorder.isTypeSupported?.(type)) || ''
    }

    // stop() of a recorder that already stopped throws.
    function stopRecorder() {
        const recorder = recording.value
        if (recorder && recorder.state !== 'inactive') recorder.stop()
    }

    async function startNative(displayRequest) {
        const started = await api('/api/voice/meeting/start', {method: 'POST'})
        screenNotes = []
        recording.value = {native: true}
        const result = displayRequest ? await displayRequest : null
        if (isUnmounted()) {
            // The chat closed while the start was under way: a recording nobody
            // can see must not keep running (review finding 6).
            result?.display?.getTracks().forEach(track => track.stop())
            await stopNative()
            return
        }
        if (result?.display) {
            recordingCleanup = () => result.display.getTracks().forEach(track => track.stop())
            stopSnapshots = startSnapshots(result.display)
            notify(t('chat.screen.shared', {seconds: Math.max(10, Number(store.screenAuto) || DEFAULT_SCREEN_SECONDS)}), 'ok')
        } else if (result?.error) {
            notify(t('chat.screen.failed', {error: result.error}), 'error')
        }
        // Only a heard system sound tells the speakers apart (review finding 7).
        notify(t(started?.system_audio ? 'voice.native.recording' : 'voice.native.mic_only'), 'info')
    }

    // The server transcribes on its own; the chat's poll brings the bubble and
    // the words as they come.
    async function stopNative() {
        stopSnapshots?.()
        stopSnapshots = null
        recordingCleanup?.()
        recordingCleanup = null
        recording.value = null
        try {
            const stopped = await api('/api/voice/meeting/stop', {
                method: 'POST',
                body: JSON.stringify({screen_text: screenNotes.join('\n\n')}),
            })
            // Kept until the server has them: a failed stop must not lose them (finding 3).
            screenNotes = []
            notify(t(stopped?.too_short ? 'voice.no_speech' : 'voice.transcribing.long'), 'info')
            if (isUnmounted()) await updateCounts()
            else await refreshTurns()
        } catch (error) {
            notify(t('voice.failed', {error: error.message}), 'error')
            // The server may still be recording: the button shows what it says.
            await syncNative()
        }
    }

    async function toggleRecording() {
        if (recording.value?.native) {
            await stopNative()
            return
        }
        if (recording.value) {
            stopRecorder()
            return
        }
        if (starting) return
        const native = mode.value === 'MEETING' && nativeMeeting.value
        if (native) {
            const displayRequest = startDisplayRequest(false)
            starting = true
            try {
                await startNative(displayRequest)
            } catch (error) {
                displayRequest?.then(result => result.display?.getTracks().forEach(track => track.stop())).catch(() => {
                })
                recording.value = null
                const next = afterNativeStartFailed(error)
                if (next === 'running') {
                    // A meeting already records here (another click, another tab).
                    await syncNative()
                } else if (next === 'browser') {
                    // From the next click on the browser records, as before, without
                    // telling the speakers apart. Not at once — the click no longer
                    // counts after the wait, and the browser would refuse the picker.
                    nativeMeeting.value = false
                    notify(t('voice.native.fallback', {error: error.message}), 'error')
                } else {
                    notify(t('voice.failed', {error: error.message}), 'error')
                    await syncNative()
                }
            } finally {
                starting = false
            }
            return
        }
        if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
            notify(t('voice.unavailable', {error: 'MediaRecorder'}), 'error')
            return
        }
        try {
            // Start the screen picker first: a later await would consume the gesture.
            const displayRequest = startDisplayRequest()
            let mic
            try {
                mic = await navigator.mediaDevices.getUserMedia({audio: true})
            } catch (error) {
                displayRequest?.then(result => result.display?.getTracks().forEach(track => track.stop())).catch(() => {
                })
                throw error
            }
            if (isUnmounted()) {
                // The window was closed while the browser asked for the microphone.
                mic.getTracks().forEach(track => track.stop())
                displayRequest?.then(result => result.display?.getTracks().forEach(track => track.stop())).catch(() => {
                })
                return
            }
            const {stream, cleanup, sharedAudio, display, displayError} = await recordingStream(mic, displayRequest)
            if (isUnmounted()) {
                mic.getTracks().forEach(track => track.stop())
                cleanup?.()
                return
            }
            const mimeType = recordingMimeType()
            // The mode counts as of the start: it may be switched while recording.
            const recordMode = store.chatMode
            const recorder = new MediaRecorder(stream, mimeType ? {mimeType} : undefined)
            recordChunks = []
            screenNotes = []
            recordingCleanup = cleanup
            recorder.ondataavailable = event => {
                if (event.data.size) recordChunks.push(event.data)
            }
            // Runs when the recording ends — also when the window was closed meanwhile
            // (release() stops the recorder). It therefore only uses the closure and
            // the global store, and reloads the chat only while the window still exists.
            recorder.onstop = async () => {
                stopSnapshots?.()
                stopSnapshots = null
                recordingCleanup?.()
                recordingCleanup = null
                mic.getTracks().forEach(track => track.stop())
                recording.value = null
                const blob = new Blob(recordChunks, {type: recorder.mimeType || mimeType || 'audio/webm'})
                if (!blob.size) {
                    notify(t('voice.failed', {error: 'empty recording'}), 'error')
                    return
                }
                notify(t('voice.transcribing.long'), 'info')
                // The server writes the capture before the first word is decoded. Poll
                // while the upload/transcription is running so the bubble appears at
                // once instead of after the whole meeting has been heard.
                const waiting = setInterval(() => refreshTurns().catch(() => {
                }), 400)
                try {
                    const form = new FormData()
                    form.append('audio', blob, `recording.${blob.type.includes('ogg') ? 'ogg' : 'webm'}`)
                    form.append('screen_text', screenNotes.join('\n\n'))
                    const response = await fetch(`/api/chat/record?mode=${recordMode}`, {method: 'POST', body: form})
                    if (!response.ok) {
                        const body = await response.json().catch(() => ({}))
                        throw new Error(errorText(body.detail, response.statusText))
                    }
                    if (isUnmounted()) {
                        // The chat is closed: the capture is waiting there for the next visit.
                        await updateCounts()
                        notify(t('voice.saved'), 'ok')
                    } else {
                        await load()
                    }
                } catch (error) {
                    notify(t('voice.failed', {error: error.message}), 'error')
                } finally {
                    clearInterval(waiting)
                }
            }
            recorder.start(1000)
            recording.value = recorder
            if (display) {
                stopSnapshots = startSnapshots(display)
                notify(t('chat.screen.shared', {seconds: Math.max(10, Number(store.screenAuto) || DEFAULT_SCREEN_SECONDS)}), 'ok')
            } else if (displayError) {
                notify(t('chat.screen.failed', {error: displayError}), 'error')
            }
            notify(sharedAudio ? t('voice.recording.clock', {clock: '0:00'}) : t('voice.recording'), 'info')
        } catch (error) {
            notify(t('voice.unavailable', {error: error.message}), 'error')
        }
    }

    function release() {
        if (recording.value?.native) {
            // Closing the chat ends the meeting as closing it ends a browser
            // recording: stopped, with its screen notes, and transcribed. Decided
            // (spec, review finding 6): otherwise nothing on screen would show
            // that the microphone is still open. A reload keeps it running — the
            // page finds it again and can stop it.
            stopNative()
        } else if (recording.value) {
            // Closing the window must neither leave the microphone open nor throw the
            // recording away: stopping fires onstop, which releases the microphone and
            // the screen share and uploads what was recorded.
            stopRecorder()
        } else {
            stopSnapshots?.()
            recordingCleanup?.()
        }
    }

    return {recording, toggleRecording, toggleAutoScreen, release}
}
