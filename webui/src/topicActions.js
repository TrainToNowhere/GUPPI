// Gestures on a topic (a tag seen as a topic, services/topics.py), shared by
// the statistics' Themen tab and the overview's reminders.
import {api} from './api'
import {notify} from './notify'
import {refreshData, t} from './store'
import {useConfirm} from './composables/useConfirm'

const confirm = useConfirm()

// Letting go of a topic that fell asleep: after one question its open entries
// go to the archive in one move, and the notice can bring exactly these back.
// `row` carries tag (the shown name), search (the tag to act on) and open.
// Resolves to true when the topic was let go.
export async function letGoTopic(row) {
    const ok = await confirm({
        title: t('stats.topics.letgo.title', {tag: row.tag}),
        body: t(`stats.topics.letgo.body.${row.open === 1 ? 'one' : 'other'}`, {n: row.open}),
        confirmLabel: t('stats.topics.letgo'),
    })
    if (!ok) return false
    try {
        const {archived} = await api('/api/topics/let-go', {method: 'POST', body: JSON.stringify({tag: row.search})})
        refreshData()
        notify(t(`stats.topics.letgo.done.${archived.length === 1 ? 'one' : 'other'}`, {
                n: archived.length,
                tag: row.tag
            }),
            'ok', t('action.undo'), async () => {
                await api('/api/items/restore', {method: 'POST', body: JSON.stringify({ids: archived})})
                refreshData()
            })
        return true
    } catch (error) {
        notify(error.message, 'error')
        return false
    }
}

// Done or later for a topic that fell asleep (the overview's reminders): the
// same answers as for one entry, given to each of its sleeping entries. The
// notice takes them back to the exact state before, so the topic sleeps again
// as it did. Resolves to true when something was answered.
export async function answerTopic(row, action) {
    try {
        const {answered} = await api('/api/topics/answer', {
            method: 'POST', body: JSON.stringify({tag: row.search, action}),
        })
        refreshData()
        notify(t(`today.topic.${action}.notice.${answered.length === 1 ? 'one' : 'other'}`, {
                n: answered.length,
                tag: row.tag
            }),
            'ok', t('action.undo'), async () => {
                try {
                    for (const {id, before} of answered) {
                        await api(`/api/selection/${id}/undo`, {method: 'POST', body: JSON.stringify(before)})
                    }
                } catch (error) {
                    notify(error.message, 'error')
                }
                refreshData()
            })
        return answered.length > 0
    } catch (error) {
        notify(error.message, 'error')
        return false
    }
}
