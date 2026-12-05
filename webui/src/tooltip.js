// One fixed tooltip layer for the whole app. A pseudo-element tooltip is
// clipped by every scroll container it sits in (the Gantt, a card list, the
// chat); this layer lives on <body> and is positioned against the hovered
// element's viewport rectangle, so a tooltip is always visible.

const MARGIN = 8
let layer = null
let current = null

function layerEl() {
    if (layer) return layer
    layer = document.createElement('div')
    layer.className = 'app-tooltip'
    layer.setAttribute('aria-hidden', 'true')
    layer.setAttribute('role', 'tooltip')
    document.body.appendChild(layer)
    return layer
}

function show(target) {
    const text = target.getAttribute('data-tip')
    if (!text) return
    const el = layerEl()
    current = target
    el.textContent = text
    el.classList.remove('is-visible')
    // Measure hidden, then place: the tooltip's size depends on its text.
    el.style.left = '0px'
    el.style.top = '0px'
    const anchor = target.getBoundingClientRect()
    const size = el.getBoundingClientRect()
    const right = target.classList.contains('tip--right')
    const up = target.classList.contains('tip--up')
    // The rail on the left edge: the tooltip stands beside the button, centred on it.
    const side = target.classList.contains('tip--side')
    const left = side ? anchor.right + MARGIN : right ? anchor.right - size.width : anchor.left
    const top = side ? anchor.top + (anchor.height - size.height) / 2
        : up ? anchor.top - size.height - MARGIN : anchor.bottom + MARGIN
    el.style.left = `${Math.max(MARGIN, Math.min(left, window.innerWidth - size.width - MARGIN))}px`
    el.style.top = `${Math.max(MARGIN, Math.min(top, window.innerHeight - size.height - MARGIN))}px`
    el.classList.add('is-visible')
}

function hide() {
    current = null
    layer?.classList.remove('is-visible')
}

function closestTip(node) {
    return node instanceof Element ? node.closest('.tip[data-tip]') : null
}

function onOver(event) {
    if (event.pointerType === 'touch') return
    const target = closestTip(event.target)
    if (target && target !== current) show(target)
}

// A finger has no hover: on a phone a tap focused the button and its tooltip stayed over the page (E169). The
// keyboard's focus still shows it.
let touched = false

function onPointerDown(event) {
    touched = event.pointerType === 'touch'
    hide()
}

function onOut(event) {
    const target = closestTip(event.target)
    if (!target) return
    const next = event.relatedTarget instanceof Node ? event.relatedTarget : null
    if (!next || !target.contains(next)) hide()
}

function onFocus(event) {
    if (touched) return
    const target = closestTip(event.target)
    if (target) show(target)
}

function onFocusOut(event) {
    const target = closestTip(event.target)
    if (!target) return
    const next = event.relatedTarget instanceof Node ? event.relatedTarget : null
    if (!next || !target.contains(next)) hide()
}

document.addEventListener('pointerover', onOver, true)
document.addEventListener('pointerout', onOut, true)
document.addEventListener('focusin', onFocus, true)
document.addEventListener('focusout', onFocusOut, true)
document.addEventListener('pointerdown', onPointerDown, true)
window.addEventListener('scroll', hide, true)
window.addEventListener('resize', hide)
window.addEventListener('blur', hide)
