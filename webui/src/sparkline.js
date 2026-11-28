// The geometry of a key figure's trend line (StatSparkline.vue): a pure
// function, so the cases a tile meets can be tested without a browser.
//
// The drawing box is 100 wide and 32 high; 0 sits on the baseline (y 30), the
// period's peak at the top (y 2). A bucket without a value (no request, so no
// mean time) breaks the line — a gap, not a zero. A point without a known
// neighbour would vanish from a path, so it becomes a dot. A series of zeros is
// a flat line on the baseline: "nothing, all along" is information too.

const BASE = 30
const TOP = 2

export function sparkGeometry(values) {
    const count = values.length
    const known = values.filter((value) => value !== null && value !== undefined)
    const peak = Math.max(...known, 0)
    const has = (index) => index >= 0 && index < count && values[index] !== null && values[index] !== undefined
    const x = (index) => (count > 1 ? (index / (count - 1)) * 100 : 50)
    const y = (value) => (peak > 0 ? BASE - (value / peak) * (BASE - TOP) : BASE)

    let path = ''
    const dots = []
    values.forEach((value, index) => {
        if (!has(index)) return
        path += `${has(index - 1) ? 'L' : 'M'}${x(index).toFixed(2)} ${y(value).toFixed(2)} `
        if (!has(index - 1) && !has(index + 1)) dots.push({index, x: x(index), y: y(value)})
    })

    // A bucket's hover column reaches halfway to its neighbours; the edge
    // columns are half as wide, so the crosshair takes the point's position.
    const step = count > 1 ? 100 / (count - 1) : 100
    const hits = values.map((_, index) => {
        const left = Math.max(0, x(index) - step / 2)
        const right = Math.min(100, x(index) + step / 2)
        const width = right - left
        return {left, width, at: width > 0 ? ((x(index) - left) / width) * 100 : 50}
    })

    const last = has(count - 1) ? {x: x(count - 1), y: y(values[count - 1])} : null
    return {drawn: known.length > 0, path: path.trim(), dots, hits, last}
}
