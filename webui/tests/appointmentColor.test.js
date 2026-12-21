import assert from 'node:assert/strict'
import {test} from 'node:test'
import {appointmentStripe} from '../src/appointmentColor.js'

// #1520 (the user, 2026-12-03): the colour belongs to the appointment's category and is drawn as a
// stripe at the left of its calendar row. No colour, no stripe.

const colors = {Arbeit: 'blue', Arzt: 'red'}

test('an appointment of a coloured category gets its stripe', () => {
    assert.deepEqual(appointmentStripe({category: 'Arbeit'}, colors), {'--appt-stripe': 'var(--appt-blue)'})
})

test('the category is matched whatever its case', () => {
    assert.deepEqual(appointmentStripe({category: 'arzt'}, colors), {'--appt-stripe': 'var(--appt-red)'})
})

test('no category, or one without a colour, draws no stripe', () => {
    assert.equal(appointmentStripe({category: null}, colors), null)
    assert.equal(appointmentStripe({category: 'Urlaub'}, colors), null)
    assert.equal(appointmentStripe({category: 'Arbeit'}, undefined), null)
})

test('a colour off the palette draws no stripe', () => {
    assert.equal(appointmentStripe({category: 'Arbeit'}, {Arbeit: 'url(x)'}), null)
})
