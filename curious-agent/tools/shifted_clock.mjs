// E152: the web UI's node tests under a clock moved forward (the Python side: shifted_clock.py).
//
//     cd webui && CLOCK_SHIFT_DAYS=90 node --import ../curious-agent/tools/shifted_clock.mjs --test tests/*.test.js
//
// `Date.now()` and `new Date()` without arguments answer the real moment plus CLOCK_SHIFT_DAYS; a Date built from
// a value stays that value. `instanceof Date` holds both ways (the class is a subclass of the real one).
const days = Number(process.env.CLOCK_SHIFT_DAYS || 0)
const shift = days * 24 * 60 * 60 * 1000
const RealDate = globalThis.Date

if (shift) {
    class ShiftedDate extends RealDate {
        constructor(...args) {
            if (args.length === 0) super(RealDate.now() + shift)
            else super(...args)
        }

        static now() {
            return RealDate.now() + shift
        }
    }
    globalThis.Date = ShiftedDate
}
