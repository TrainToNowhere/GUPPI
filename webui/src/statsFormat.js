// Number formatting for the statistics page. Everything follows the language
// of the UI (locale() in format.js); an unknown value is a dash, never a zero.
import {locale, weekdayShort} from './format'
import {asDate} from './dates'
import {store, t} from './store'

const DASH = '—'

export function num(value, digits = 0) {
    if (value === null || value === undefined) return DASH
    return Number(value).toLocaleString(locale(), {minimumFractionDigits: digits, maximumFractionDigits: digits})
}

// "3,1 T." — mean days with one decimal.
export function days(value) {
    if (value === null || value === undefined) return DASH
    return t('stats.value.days', {value: num(value, 1)})
}

// Milliseconds as seconds with one decimal.
export function seconds(ms) {
    if (ms === null || ms === undefined) return DASH
    return t('stats.value.seconds', {value: num(ms / 1000, 1)})
}

// Output tokens per second with one decimal: "16,2 t/s".
export function perSecond(value) {
    if (value === null || value === undefined) return DASH
    return t('stats.value.tps', {value: num(value, 1)})
}

// A phase speed (pp/s, tg/s): reading runs in the hundreds, writing in the
// tens — whole numbers from 100 on, one decimal below.
export function rate(value) {
    if (value === null || value === undefined) return DASH
    return num(value, value >= 100 ? 0 : 1)
}

// The line in a key-figure tile: one figure per bucket, oldest first, each
// with a tooltip that names the bucket by its full label (the axes below the
// charts leave some out). A bucket without the figure is a gap, not a zero.
export function trend(buckets, key, format) {
    return (buckets || []).map((bucket) => ({
        value: bucket[key] ?? null,
        tip: t('stats.trend.tip', {label: bucket.label, value: format(bucket[key] ?? null)}),
    }))
}

// A US dollar amount the way the language writes it: "1,50 $" or "$1.50".
function money(text) {
    return store.language === 'de' ? `${text} $` : `$${text}`
}

// Cost in US dollars: exact or unknown (null). Below one cent it is "<0,01 $"
// so a real, tiny price does not read as zero.
export function cost(value) {
    if (value === null || value === undefined) return DASH
    const amount = Number(value)
    const text = amount > 0 && amount < 0.01 ? `<${num(0.01, 2)}` : num(amount, 2)
    return money(text)
}

// Cost with four decimals, for the tooltip of a single request.
export function costPrecise(value) {
    if (value === null || value === undefined) return DASH
    return money(num(value, 4))
}

// Change against the previous period as a signed whole percent; null when
// there is nothing to compare with.
export function change(current, previous) {
    if (!previous) return null
    const percent = Math.round(((current - previous) / previous) * 100)
    return `${percent < 0 ? '−' : '+'}${Math.abs(percent).toLocaleString(locale())}`
}

// Labels under a bar chart: weekday names for the daily buckets of 7 days,
// the week label otherwise; the year has 53 weeks, so only every fourth.
export function bucketLabels(buckets, period) {
    return buckets.map((bucket, index) => {
        if (period === '7d') return weekdayShort(asDate(bucket.start))
        if (period === 'year' && index % 4) return ''
        return bucket.label
    })
}
