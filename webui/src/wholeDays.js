import {addDays, isoDate, isoTime, parseLocal, toDateKey} from './dates.js'

// An appointment that takes whole days ("Urlaub 04. – 08.10.") is stored the
// way a calendar import stores it (ics_sync._end): all day, from the first day
// at 00:00 to the morning after the last day. The form shows the last day
// itself and no times; these two turn one into the other.

function nextDay(date) {
    return toDateKey(addDays(parseLocal(date), 1))
}

function moment(date, time) {
    return date ? `${date}T${time || '00:00'}` : null
}

// The form fields of an entry's span.
export function spanFromItem(item) {
    if (item?.all_day && item.due_at) {
        const start = isoDate(item.due_at)
        const last = item.end_at ? toDateKey(addDays(parseLocal(item.end_at), -1)) : start
        return {all_day: true, due_date: start, due_time: '', end_date: last > start ? last : '', end_time: ''}
    }
    return {
        all_day: false,
        due_date: isoDate(item?.due_at),
        due_time: isoTime(item?.due_at),
        end_date: isoDate(item?.end_at),
        end_time: isoTime(item?.end_at),
    }
}

// The span as the API takes it. Only an appointment has an end or whole days.
export function spanToPayload(form, isAppointment) {
    if (isAppointment && form.all_day && form.due_date) {
        const last = form.end_date && form.end_date > form.due_date ? form.end_date : form.due_date
        return {all_day: true, due_at: moment(form.due_date, ''), end_at: moment(nextDay(last), '')}
    }
    return {
        all_day: false,
        due_at: moment(form.due_date, form.due_time),
        end_at: isAppointment ? moment(form.end_date, form.end_time) : null,
    }
}
