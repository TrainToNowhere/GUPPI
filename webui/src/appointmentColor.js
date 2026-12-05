// A colour per appointment category (task 1520): the user picks one of a fixed palette in the
// settings; the calendar draws it as a stripe at the left of the row (calendar.css,
// tokens.css --appt-<key>). Keys mirror taxonomy.APPOINTMENT_PALETTE on the backend.
export const APPOINTMENT_PALETTE = ['red', 'orange', 'ochre', 'green', 'teal', 'blue', 'violet', 'pink']

// The inline style that colours a calendar row, or null for no stripe.
export function appointmentStripe(item, colors) {
    const category = String(item?.category || '').toLowerCase()
    if (!category || !colors) return null
    const entry = Object.entries(colors).find(([name]) => name.toLowerCase() === category)
    const key = entry?.[1]
    return APPOINTMENT_PALETTE.includes(key) ? {'--appt-stripe': `var(--appt-${key})`} : null
}

// Dropdown options of a colour setting with their swatch; the empty choice has none.
export function paletteSwatches(options) {
    return options.map((option) => APPOINTMENT_PALETTE.includes(option.value)
        ? {...option, swatch: `var(--appt-${option.value})`}
        : option)
}
