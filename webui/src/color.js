// The app's colors are CSS variables and may be written in the oklch notation. Mermaid
// cannot read every color space, so a token is resolved to a plain
// rgb value here: the browser paints it onto a 1x1 canvas and the pixel is
// read back. That works the same in every browser, whatever the computed
// value looks like.
let probe = null

function toRgb(value) {
    if (!probe) {
        probe = document.createElement('canvas')
        probe.width = 1
        probe.height = 1
    }
    const ctx = probe.getContext('2d', {willReadFrequently: true})
    ctx.clearRect(0, 0, 1, 1)
    ctx.fillStyle = value
    ctx.fillRect(0, 0, 1, 1)
    const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data
    if (a === 255) return `rgb(${r}, ${g}, ${b})` // color-literal-ok: output format of the conversion
    return `rgba(${r}, ${g}, ${b}, ${Math.round((a / 255) * 100) / 100})` // color-literal-ok: output format of the conversion
}

// The value of a token as rgb; a value that is not a color (a font, say)
// can be read with token().
export function token(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim()
}

export function tokenRgb(name) {
    return toRgb(token(name))
}
