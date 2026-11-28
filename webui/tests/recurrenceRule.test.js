import assert from 'node:assert/strict'
import {test} from 'node:test'
import {ruleLabel} from '../src/recurrenceRule.js'

test('a rule from the phone gets a label with its interval', () => {
    assert.deepEqual(ruleLabel('monthly_weekday:3'), {key: 'item.recurrence.everyN.monthly_weekday', params: {n: 3}})
})

test('the phone\'s "monthly" is the app\'s monthly_date', () => {
    assert.deepEqual(ruleLabel('monthly:2'), {key: 'item.recurrence.everyN.monthly_date', params: {n: 2}})
})

test('an interval of one is the plain rule', () => {
    assert.deepEqual(ruleLabel('yearly'), {key: 'item.recurrence.every1.yearly', params: {}})
})

test('no rule is no label', () => {
    assert.equal(ruleLabel('fortnightly'), null)
    assert.equal(ruleLabel(''), null)
})
