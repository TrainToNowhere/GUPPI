<script setup>
import {nextTick, onBeforeUnmount, onMounted, ref} from 'vue'
import {GridStack, Utils} from 'gridstack'
import 'gridstack/dist/gridstack.min.css'

// Das Raster der Diagramme. GridStack macht daraus ein Dashboard: die
// Kacheln lassen sich am Griff verschieben und an der Ecke in der Größe
// ändern. Die Anordnung merkt sich die App — je Dashboard ein eigener
// Schlüssel, damit sich die beiden Ansichten nicht ins Gehege kommen.
const props = defineProps({
    // Der Schlüssel im lokalen Speicher.
    storageKey: {type: String, required: true},
    // Das Ausgangsraster: gilt, solange nichts gespeichert ist und nach
    // einem "Layout zurücksetzen".
    defaults: {type: Array, default: () => []},
    // Spalten des Rasters.
    columns: {type: Number, default: 20},
    // Höhe einer Rasterzeile in Pixeln.
    cellHeight: {type: Number, default: 20},
})

// Der Abstand zwischen zwei Kacheln: je eine halbe Kachel Lücke.
const MARGIN = 8

// Wo das Raster schmaler wird. GridStack zählt die Spalten selbst —
// dieselben Zahlen braucht die App, um die Kacheln vorher auf die richtige
// Spaltenzahl zu bringen.
const BREAKPOINTS = [
  {w: 1100, c: 10},
  {w: 700, c: 5},
]

const root = ref(null)
let grid = null

function readLayout() {
    try {
        const raw = window.localStorage.getItem(props.storageKey)
        if (!raw) return null
        const parsed = JSON.parse(raw)
        return Array.isArray(parsed) ? parsed : null
    } catch (_) {
        // Ein kaputter oder gesperrter Speicher ist kein Grund für einen Fehler.
        return null
    }
}

function writeLayout(items) {
    try {
        if (items) window.localStorage.setItem(props.storageKey, JSON.stringify(items))
        else window.localStorage.removeItem(props.storageKey)
    } catch (_) { /* gesperrter Speicher: das Layout gilt nur für diese Sitzung */ }
}

// Die Spaltenzahl, in der das Raster gerade steht. GridStack rechnet mit
// dieser Zahl; die App rechnet mit dem Ausgangsraster. Beide Zahlen müssen
// zusammenpassen, sonst verrutscht das Layout, sobald das Fenster schmaler
// oder breiter wird.
function currentColumns() {
    const width = root.value?.clientWidth || 0
    let columns = props.columns
    for (const bp of BREAKPOINTS) {
        if (width && width <= bp.w) columns = bp.c
        else break
    }
    return columns
}

// Ein Layout umrechnen: von einer Spaltenzahl in die andere. Die Anordnung
// bleibt dabei dieselbe, nur die Zahlen ändern sich.
function scaleLayout(items, factor) {
    if (!items?.length || factor === 1) return items
    return items.map(item => ({
        ...item,
        x: Math.round((item.x || 0) * factor),
        w: Math.max(1, Math.round((item.w || 1) * factor)),
        minW: item.minW ? Math.max(1, Math.round(item.minW * factor)) : item.minW,
    }))
}

// Das Layout immer in der Spaltenzahl des Ausgangsrasters ablegen. Sonst
// zerstörrt ein schmales Fenster die Aufteilung, die für breite Fenster
// gedacht war.
function save() {
    if (!grid) return
    const factor = props.columns / (grid.getColumn() || props.columns)
    const items = grid.engine.nodes.map(node => {
        // Die Mindestbreite steht im Ausgangsraster: sie gehört zur Kachel,
        // nicht zu dem Fenster, in dem sie gerade steht.
        const fallback = props.defaults.find(item => item.id === node.id)
        return {
            id: node.id,
            x: Math.round((node.x || 0) * factor),
            y: node.y,
            w: Math.max(1, Math.round((node.w || 1) * factor)),
            h: node.h,
            minW: fallback?.minW,
        }
    })
    writeLayout(items)
}

// Das Ausgangsraster wiederherstellen.
function reset() {
    writeLayout(null)
    if (grid && props.defaults.length) {
        const factor = (grid.getColumn() || props.columns) / props.columns
        grid.load(scaleLayout(props.defaults.map(item => ({...item})), factor), false)
        save()
    }
}

// Nach einem Datenwechsel neu messen: die Kacheln wachsen mit ihrem Inhalt.
function refresh() {
    if (!grid) return
    grid.batchUpdate()
    grid.engine.nodes.forEach(node => {
        if (Utils.shouldSizeToContent(node)) grid.resizeToContent(node.el)
    })
    grid.batchUpdate(false)
}

// GridStack baut das Raster aus den Höhen, die die Kacheln im Markup
// bekommen. Die stimmen aber nicht: eine Kachel ist so hoch wie ihr Inhalt,
// und den kennt nur der Browser. Also wird vorher gemessen — sonst stünde
// das Raster zuerst schief, bis die Kacheln sich selbst vermessen hätten.
function measureTiles(columns) {
    const board = root.value
    if (!board) return
    board.querySelectorAll('.grid-stack-item').forEach(el => {
        const tile = el.querySelector('.grid-stack-item-content > .tile')
        // Kacheln mit fester Höhe bekommen ihre Höhe vom Raster.
        if (!tile || tile.classList.contains('gs-fixed')) return
        const w = Number(el.getAttribute('gs-w')) || 1
        // Die Breite steht erst nach dem Aufbau fest. Für die Messung muss
        // sie jetzt schon stimmen, sonst bricht der Text anders um.
        el.style.width = (w / columns * 100) + '%'
        const height = tile.getBoundingClientRect().height + MARGIN * 2
        el.setAttribute('gs-h', String(Math.max(1, Math.ceil(height / props.cellHeight))))
    })
}

// Die Kacheln auf die Spaltenzahl bringen, in der das Raster steht.
function scaleTiles(columns) {
    const factor = columns / props.columns
    if (factor === 1) return
    root.value?.querySelectorAll('.grid-stack-item').forEach(el => {
        const w = Number(el.getAttribute('gs-w')) || 1
        const minW = Number(el.getAttribute('gs-min-w')) || 0
        el.setAttribute('gs-w', String(Math.max(1, Math.round(w * factor))))
        if (minW) el.setAttribute('gs-min-w', String(Math.max(1, Math.round(minW * factor))))
    })
}

onMounted(async () => {
    await nextTick()
    // Die Schriften erst laden lassen: sonst misst das Raster mit der
    // Ersatzschrift und die Kacheln stimmen nicht.
    try {
        await Promise.race([document.fonts?.ready, new Promise(resolve => setTimeout(resolve, 800))])
    } catch (_) { /* ohne Schriften läuft es auch */ }
    const columns = currentColumns()
    scaleTiles(columns)
    measureTiles(columns)
    grid = GridStack.init({
        column: props.columns,
        cellHeight: props.cellHeight,
        margin: MARGIN,
        // Die Kacheln bleiben, wo der Nutzer sie hingestellt hat.
        mode: 'float',
        animate: true,
        // Die Höhe einer Kachel folgt ihrem Inhalt: eine Liste mit drei
        // Zeilen ist so hoch wie drei Zeilen, nicht wie die Nachbarkachel.
        sizeToContent: true,
        // Nur der Griff verschiebt eine Kachel — Text bleibt auswählbar.
        handle: '.gs-grip',
        alwaysShowResizeHandle: false,
        // Schmale Fenster bekommen weniger Spalten; die Kacheln skalieren
        // mit, ihre Anordnung bleibt erhalten.
        columnOpts: {
            columnMax: props.columns,
            breakpoints: BREAKPOINTS,
        },
    }, root.value)
    if (!grid) return
    grid.on('change', save)
    grid.on('resizestop', save)
    // Das gespeicherte Layout — sonst das Ausgangsraster.
    const factor = columns / props.columns
    grid.load(scaleLayout(readLayout() || props.defaults.map(item => ({...item})), factor), false)
    // Nach dem ersten Aufbau noch einmal messen: der Inhalt steht dann
    // endgültig.
    requestAnimationFrame(refresh)
})

onBeforeUnmount(() => {
    if (grid) {
        grid.destroy(false)
        grid = null
    }
})

defineExpose({refresh, reset})
</script>

<template>
  <div ref="root" class="grid-stack gs-board">
    <slot/>
  </div>
</template>
