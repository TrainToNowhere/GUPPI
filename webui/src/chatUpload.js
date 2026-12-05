import {t} from './store'
import {notify} from './notify'
import {api, errorText} from './api'
import {locale} from './format'
import {createBusyCounter} from './busyCounter'

// What the file picker offers; the server (services/documents.py) decides what it
// can read and names the type it cannot.
export const FILE_ACCEPT = [
    '.pdf', '.docx', '.xlsx', '.pptx', '.html', '.htm', '.epub',
    '.txt', '.md', '.csv', '.tsv', '.json', '.xml', '.yaml', '.yml', '.log',
    'image/*',
].join(',')

// The upload endpoints answer {text}; a refusal carries {detail}, which may
// not be JSON at all (a proxy page), so the status is checked first.
export async function upload(path, init) {
    const response = await fetch(path, init)
    if (!response.ok) {
        const body = await response.json().catch(() => ({}))
        throw new Error(errorText(body.detail, response.statusText))
    }
    return response.json()
}

export function postImage(blob) {
    return upload('/api/chat/image', {
        method: 'POST',
        headers: {'Content-Type': blob.type || 'image/png'},
        body: blob
    })
}

export function postPath(text) {
    return upload('/api/chat/image-path', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({text})
    })
}

export function postFile(file) {
    return upload('/api/chat/file', {
        method: 'POST',
        headers: {'Content-Type': 'application/octet-stream', 'X-Filename': encodeURIComponent(file.name)},
        body: file
    })
}

// The ways text gets into the chat input from outside: a screenshot, the
// clipboard, a pasted image or image path, a file. `inputText` is the ref of the
// input; what was read is appended to it. `busy` is true while any of them still
// reads: the composer shows it where the user looks, instead of a notice in the
// corner that may leave before the reading is done (E120).
export function createChatUpload(inputText) {
    const {busy, track} = createBusyCounter()

    function addTextBlock(text) {
        const block = `${t('meeting.screen.label')} (${new Date().toLocaleTimeString(locale(), {
            hour: '2-digit',
            minute: '2-digit'
        })}):\n${(text || '').trim()}`
        inputText.value = inputText.value.trim() ? `${inputText.value.trim()}\n\n${block}` : block
    }

    function insertTextBlock(text) {
        addTextBlock(text)
        notify(text ? t('chat.screen.inserted') : t('chat.screen.no_text'), 'ok')
    }

    const insertScreenText = () => track(async () => {
        try {
            const result = await api('/api/chat/screen', {method: 'POST'})
            const text = (result.text || '').trim()
            if (text) {
                addTextBlock(text)
                const preview = text.replace(/\s+/g, ' ').trim()
                notify(t('chat.screen.taken', {text: preview.length > 90 ? `${preview.slice(0, 90)}…` : preview}), 'ok')
            } else {
                notify(t('chat.screen.no_text'), 'info')
            }
        } catch (error) {
            notify(t('chat.screen.failed', {error: error.message}), 'error')
        }
    })

    // The tray has closed itself by the time this runs.
    async function onFilePicked(event) {
        const file = event.target.files?.[0]
        event.target.value = ''
        if (!file) return
        await track(async () => {
            try {
                const text = ((await postFile(file)).text || '').trim()
                if (!text) {
                    notify(t('chat.file.empty', {name: file.name}), 'info')
                    return
                }
                inputText.value = inputText.value.trim() ? `${inputText.value.trim()}\n\n${text}` : text
                notify(t('chat.file.inserted', {name: file.name}), 'ok')
            } catch (error) {
                notify(t('chat.file.failed', {error: error.message}), 'error')
            }
        })
    }

    const insertClipboard = () => track(async () => {
        if (!navigator.clipboard?.read) {
            notify(t('chat.paste.hint'), 'info')
            return
        }
        try {
            for (const item of await navigator.clipboard.read()) {
                const imageType = item.types.find(type => type.startsWith('image/'))
                if (imageType) {
                    insertTextBlock((await postImage(await item.getType(imageType))).text)
                    return
                }
                if (item.types.includes('text/plain')) {
                    const result = await postPath(await (await item.getType('text/plain')).text())
                    if (result.text === null) notify(t('chat.image.none'), 'info'); else insertTextBlock(result.text)
                    return
                }
            }
            notify(t('chat.image.none'), 'info')
        } catch (_) {
            notify(t('chat.image.no_tool'), 'error')
        }
    })

    async function onPaste(event) {
        const item = [...(event.clipboardData?.items || [])].find(entry => entry.type.startsWith('image/'))
        if (item) {
            event.preventDefault()
            const file = item.getAsFile()
            if (!file) return
            await track(async () => {
                try {
                    insertTextBlock((await postImage(file)).text)
                } catch (error) {
                    notify(t('chat.screen.failed', {error: error.message}), 'error')
                }
            })
            return
        }
        const text = event.clipboardData?.getData('text/plain')?.trim()
        if (text && /(?:^|\n)(?:file:\/\/|\/).+\.(?:png|jpe?g|webp|bmp|gif|tiff?)$/i.test(text)) {
            event.preventDefault()
            await track(async () => {
                try {
                    const result = await postPath(text)
                    insertTextBlock(result.text)
                } catch (error) {
                    notify(t('chat.screen.failed', {error: error.message}), 'error')
                }
            })
        }
    }

    return {busy, insertScreenText, onFilePicked, insertClipboard, onPaste}
}
