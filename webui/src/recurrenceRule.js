// A recurrence rule as a label: both dialects, the app's own ("weekly:2",
// "monthly_date") and the Android app's ("monthly_weekday:3", "yearly",
// "monthly:2" — n is the interval). Pure, so node tests can run it.

const RULE = /^(daily|weekly|monthly|monthly_date|monthly_weekday|yearly)(?::(\d+))?$/

// The i18n key and its parameters for a rule, or null when it is no rule at all.
export function ruleLabel(rule) {
    const match = RULE.exec(String(rule || '').trim().toLowerCase())
    if (!match) return null
    const kind = match[1] === 'monthly' ? 'monthly_date' : match[1]
    const n = Math.max(1, Number(match[2] || 1))
    if (n === 1) return {key: `item.recurrence.every1.${kind}`, params: {}}
    return {key: `item.recurrence.everyN.${kind}`, params: {n}}
}
